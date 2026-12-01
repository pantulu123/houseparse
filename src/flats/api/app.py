"""FastAPI app. Binds to 127.0.0.1 only (see cli.serve). Contract: docs/api.md."""
from __future__ import annotations

import csv
import io
import json
import sqlite3
from bisect import bisect_left, bisect_right
from datetime import UTC, date, datetime
from pathlib import Path
from collections.abc import Callable
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from shapely.geometry import Point, Polygon
from shapely.prepared import prep

from ..config import ROOT, Config, load_config, load_secrets
from ..db import connect, now_iso
from ..enrich import commute as cm
from ..features import Feature, Registry, build_registry

ATTRIBUTION = [
    "Listings: Rightmove (links back to each listing; personal use only)",
    "Powered by TfL Open Data",
    "Map data © OpenStreetMap contributors; tiles OpenFreeMap",
]


class FilterSetting(BaseModel):
    mode: Literal["hard", "soft", "off"] = "off"
    min: float | None = None
    max: float | None = None
    values: list[str] | None = None
    missing: Literal["include", "exclude", "only"] = "include"
    weight: float | None = None


class SortSpec(BaseModel):
    key: str = "rent_pcm"
    dir: Literal["asc", "desc"] = "asc"


class SearchRequest(BaseModel):
    filters: dict[str, FilterSetting] = {}
    polygon: list[list[float]] | None = None
    include_hidden: bool = False
    only_shortlisted: bool = False
    new_since: str | None = None
    include_delisted: bool = False
    include_outside_area: bool = False
    sort: SortSpec | None = None
    offset: int = 0
    limit: int = 50


class StateUpdate(BaseModel):
    shortlisted: bool | None = None
    hidden: bool | None = None
    status: Literal["contacted", "viewed", "rejected", ""] | None = None
    note: str | None = None


class SavedFilterIn(BaseModel):
    name: str
    spec: dict[str, Any]


class Point2(BaseModel):
    lat: float
    lon: float


# -- data loading ---------------------------------------------------------------

def _bool_out(v: Any) -> Any:
    return bool(v) if v is not None else None


def load_rows(conn: sqlite3.Connection, reg: Registry, today: date | None = None) -> list[dict[str, Any]]:
    today = today or datetime.now(UTC).date()
    listings = conn.execute(
        """SELECT l.*, s.portal, s.url, st.shortlisted, st.hidden, st.status, st.note
           FROM listings l JOIN source_listings s ON s.listing_id = l.id
           LEFT JOIN listing_state st ON st.listing_id = l.id
           GROUP BY l.id"""
    ).fetchall()
    enr: dict[int, dict[str, sqlite3.Row]] = {}
    for e in conn.execute("SELECT * FROM enrichments"):
        enr.setdefault(e["listing_id"], {})[e["feature_key"]] = e
    rows = []
    for r in listings:
        values: dict[str, Any] = {}
        conf: dict[str, str] = {}
        for f in reg.features:
            v: Any = None
            c = "unknown"
            if f.base:
                v = r[f.key] if f.key in r.keys() else None
                if f.kind == "bool":
                    v = _bool_out(v)
                c = "exact" if v is not None else "unknown"
            elif f.key == "available_in_days":
                av = r["available_from"]
                if av:
                    v = max((date.fromisoformat(av) - today).days, 0)
                    c = "exact"
            else:
                e = enr.get(r["id"], {}).get(f.key)
                if e is not None:
                    v = e["value_num"] if e["value_num"] is not None else (
                        e["value_text"] if e["value_text"] is not None else _bool_out(e["value_bool"]))
                    if f.kind == "num" and isinstance(v, float) and f.decimals == 0:
                        v = int(round(v))
                    c = e["confidence"]
            values[f.key] = v
            conf[f.key] = c
        imgs = json.loads(r["image_urls_json"] or "[]")
        rows.append({
            "id": r["id"], "lat": r["lat"], "lon": r["lon"], "title": r["title"] or "", "address": r["address"] or "",
            "url": r["url"], "portal": r["portal"], "thumbnail": imgs[0] if imgs else None,
            "first_seen": r["first_seen"], "delisted_at": r["delisted_at"],
            "state": {"shortlisted": bool(r["shortlisted"]), "hidden": bool(r["hidden"]),
                      "status": r["status"], "note": r["note"]},
            "values": values, "conf": conf,
        })
    return rows


def feature_stats(reg: Registry, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for f in reg.features:
        vals = [r["values"][f.key] for r in rows]
        known = [v for v in vals if v is not None]
        st: dict[str, Any] = {"min": None, "max": None, "known": len(known), "total": len(vals), "categories": {}}
        if f.kind == "num" and known:
            st["min"], st["max"] = min(known), max(known)
        elif f.kind in ("cat", "bool"):
            cats: dict[str, int] = {}
            for v in known:
                k = str(v).lower() if isinstance(v, bool) else str(v)
                cats[k] = cats.get(k, 0) + 1
            st["categories"] = dict(sorted(cats.items(), key=lambda kv: -kv[1]))
        out.append({**f.to_dict(), "stats": st})
    return out


# -- filtering and scoring ---------------------------------------------------------

def _matches(f: Feature, s: FilterSetting, v: Any) -> bool:
    if v is None:
        return s.missing in ("include", "only")
    if s.missing == "only":
        return False
    if f.kind == "num":
        if s.min is not None and v < s.min:
            return False
        if s.max is not None and v > s.max:
            return False
        return True
    if f.kind == "bool":
        if not s.values:
            return True
        return ("true" if v else "false") in [x.lower() for x in s.values]
    if not s.values:
        return True
    return str(v) in s.values


def _points(f: Feature, s: FilterSetting, v: Any, sorted_known: list[float], span: float) -> float:
    if v is None:
        return 0.5
    if f.kind == "num":
        if s.min is not None or s.max is not None:
            lo = s.min if s.min is not None else float("-inf")
            hi = s.max if s.max is not None else float("inf")
            if lo <= v <= hi:
                return 1.0
            dist = (lo - v) if v < lo else (v - hi)
            return max(0.0, 1.0 - dist / (span or 1.0))
        if not sorted_known or f.better is None:
            return 0.5
        n = len(sorted_known)
        rank = (bisect_left(sorted_known, v) + bisect_right(sorted_known, v) - 1) / 2 / max(n - 1, 1)
        rank = min(max(rank, 0.0), 1.0)
        return rank if f.better == "high" else 1.0 - rank
    if f.kind == "bool":
        want = (s.values or ["true"])[0].lower() == "true"
        return 1.0 if bool(v) == want else 0.0
    if s.values:
        return 1.0 if str(v) in s.values else 0.0
    if f.values and str(v) in f.values:          # ordinal categories listed best-first
        return 1.0 - f.values.index(str(v)) / max(len(f.values) - 1, 1)
    return 0.5


def run_search(reg: Registry, rows: list[dict[str, Any]], req: SearchRequest,
               area: Any = None) -> tuple[list[dict[str, Any]], int]:
    """`area`: prepared polygon of the configured search area (buffered); listings outside it are excluded
    unless include_outside_area (e.g. a pin corrected to a postcode elsewhere)."""
    poly = None
    if req.polygon and len(req.polygon) >= 3:
        poly = prep(Polygon([(p[0], p[1]) for p in req.polygon]))
    sel = []
    for r in rows:
        if r["delisted_at"] and not req.include_delisted:
            continue
        if area is not None and not req.include_outside_area and (
                r["lat"] is None or not area.contains(Point(r["lon"], r["lat"]))):
            continue
        if r["state"]["hidden"] and not req.include_hidden:
            continue
        if req.only_shortlisted and not r["state"]["shortlisted"]:
            continue
        if req.new_since and r["first_seen"] <= req.new_since:
            continue
        if poly is not None and (r["lat"] is None or not poly.contains(Point(r["lon"], r["lat"]))):
            continue
        ok = True
        for key, s in req.filters.items():
            if s.mode != "hard" or key not in reg:
                continue
            if not _matches(reg[key], s, r["values"].get(key)):
                ok = False
                break
        if ok:
            sel.append(r)

    soft = [(reg[k], s) for k, s in req.filters.items() if s.mode == "soft" and k in reg]
    prepared = []
    for f, s in soft:
        known = sorted(r["values"][f.key] for r in sel if r["values"].get(f.key) is not None) if f.kind == "num" else []
        span = (known[-1] - known[0]) if len(known) > 1 else 1.0
        prepared.append((f, s, known, span, s.weight if s.weight is not None else 5.0))
    out = []
    for r in sel:
        breakdown, num, den = [], 0.0, 0.0
        for f, s, known, span, w in prepared:
            v = r["values"].get(f.key)
            p = _points(f, s, v, known, span)
            breakdown.append({"key": f.key, "label": f.label, "weight": w, "value": v, "points": round(p, 3)})
            num += w * p
            den += w
        is_new = bool(req.new_since and r["first_seen"] > req.new_since)
        out.append({**r, "score": round(100 * num / den, 1) if den else None, "score_breakdown": breakdown,
                    "is_new": is_new})

    sort = req.sort or (SortSpec(key="score", dir="desc") if prepared else SortSpec())

    def keyf(r: dict[str, Any]) -> tuple:
        if sort.key == "score":
            v = r["score"]
        elif sort.key in ("first_seen", "id"):
            v = r[sort.key]
        else:
            v = r["values"].get(sort.key)
        if v is None:
            return (1, 0)
        if isinstance(v, bool):
            v = int(v)
        return (0, v if sort.dir == "asc" else (-v if isinstance(v, (int, float)) else v))

    if sort.dir == "desc" and out and not all(isinstance(keyf(r)[1], (int, float)) for r in out):
        known = sorted([r for r in out if keyf(r)[0] == 0], key=lambda r: keyf(r)[1], reverse=True)
        out = known + [r for r in out if keyf(r)[0] == 1]
    else:
        out.sort(key=keyf)
    return out, len(out)


def default_filters(cfg: Config, reg: Registry) -> dict[str, dict[str, Any]]:
    f: dict[str, dict[str, Any]] = {}

    def hard(key: str, **kw: Any) -> None:
        if key in reg:
            f[key] = {"mode": "hard", "missing": "include", **kw}

    if cfg.max_rent_pcm:
        hard("rent_pcm", max=cfg.max_rent_pcm)
    if cfg.min_bedrooms is not None or cfg.max_bedrooms is not None:
        hard("bedrooms", min=cfg.min_bedrooms, max=cfg.max_bedrooms)
    if cfg.min_bathrooms is not None:
        hard("bathrooms", min=cfg.min_bathrooms)
    if cfg.exclude_unfurnished:
        hard("furnished", values=["Furnished", "Part furnished", "Furnished or unfurnished, landlord is flexible"])
    for d in cfg.commute_destinations:
        k = f"commute_{d.key}_pt_min"
        if d.max_minutes_door_to_door:
            hard(k, max=d.max_minutes_door_to_door)
        elif k in reg:
            f[k] = {"mode": "soft", "missing": "include", "weight": 5}
    tokens = {
        "outdoor_space": ("outdoor_any", {"values": ["true"]}),
        "lift": ("lift", {"values": ["true"]}),
        "ground_floor": ("floor_level", {"min": 1}),            # as a deal breaker
        "electric_heating_only": ("heating", {"values": ["gas_central", "communal", "underfloor", "heat_pump"]}),
    }
    for t in cfg.must_haves + cfg.deal_breakers:
        if t in tokens:
            hard(tokens[t][0], **tokens[t][1])
        elif t.startswith("min_") and t.endswith("_sqm"):
            hard("floor_area_sqm", min=float(t[4:-4]))
    return f


# -- app factory ------------------------------------------------------------------

def create_app(cfg: Config | None = None, db_path: str | Path | None = None,
               config_path: Path | None = None, reload: Callable[[], None] | None = None) -> FastAPI:
    cfg = cfg or load_config(config_path)
    reg = build_registry(cfg)
    dbp = Path(db_path) if db_path else cfg.path(cfg.db_path)
    app = FastAPI(title="flats", docs_url="/api/docs", openapi_url="/api/openapi.json")
    cache: dict[str, Any] = {"ver": None, "rows": []}
    area = prep(Polygon(cfg.search_area.polygon).buffer(0.002)) if cfg.search_area.polygon else None  # ~150 m

    def db() -> sqlite3.Connection:
        return connect(dbp)

    def rows() -> list[dict[str, Any]]:
        conn = db()
        try:
            ver = conn.execute(
                "SELECT (SELECT count(*) FROM listings), (SELECT max(last_seen) FROM listings),"
                " (SELECT max(as_of) FROM enrichments), (SELECT max(updated_at) FROM listing_state),"
                " (SELECT count(*) FROM enrichments), (SELECT count(*) FROM listing_state)").fetchone()
            ver = tuple(ver) + (datetime.now(UTC).date().isoformat(),)
            if ver != cache["ver"]:
                cache["rows"], cache["ver"] = load_rows(conn, reg), ver
            return cache["rows"]
        finally:
            conn.close()

    @app.get("/api/meta")
    def meta() -> dict[str, Any]:
        conn = db()
        try:
            last = conn.execute("SELECT * FROM crawl_runs ORDER BY id DESC LIMIT 1").fetchone()
            prev = conn.execute("SELECT visited_at FROM visits ORDER BY id DESC LIMIT 1").fetchone()
            counts = conn.execute(
                "SELECT (SELECT count(*) FROM listings WHERE delisted_at IS NULL),(SELECT count(*) FROM listings),"
                "(SELECT count(*) FROM listing_state WHERE hidden=1),(SELECT count(*) FROM listing_state WHERE shortlisted=1)"
            ).fetchone()
        finally:
            conn.close()
        ring = cfg.search_area.polygon
        return {
            "criteria": cfg.model_dump(include={"max_rent_pcm", "min_bedrooms", "max_bedrooms", "min_bathrooms",
                                                "exclude_unfurnished", "earliest_move_in", "must_haves", "deal_breakers"},
                                       mode="json"),
            "destinations": [{"key": d.key, "name": d.name, "lat": d.lat, "lon": d.lon, "arrive_by": d.arrive_by,
                              "max_minutes": d.max_minutes_door_to_door} for d in cfg.commute_destinations],
            "search_polygon": (ring + [ring[0]]) if ring else None,
            "last_crawl": dict(last) if last else None,
            "previous_visit": prev[0] if prev else None,
            "counts": dict(zip(["active", "total", "hidden", "shortlisted"], counts)),
            "attribution": ATTRIBUTION,
            "tfl_key": bool(load_secrets().tfl_app_key),
        }

    @app.get("/api/features")
    def features() -> list[dict[str, Any]]:
        live = [r for r in rows() if not r["delisted_at"]]
        return feature_stats(reg, live)

    @app.get("/api/default-filters")
    def defaults() -> dict[str, Any]:
        return default_filters(cfg, reg)

    def _row_out(r: dict[str, Any]) -> dict[str, Any]:
        return {k: r[k] for k in ("id", "lat", "lon", "title", "address", "url", "portal", "thumbnail", "first_seen",
                                  "is_new", "state", "score", "score_breakdown", "values", "conf")}

    @app.post("/api/search")
    def search(req: SearchRequest) -> dict[str, Any]:
        res, total = run_search(reg, rows(), req, area)
        page = res[req.offset: req.offset + max(1, min(req.limit, 500))]
        return {
            "total": total,
            "items": [_row_out(r) for r in page],
            "points": [{"id": r["id"], "lat": r["lat"], "lon": r["lon"], "score": r["score"],
                        "rent_pcm": r["values"].get("rent_pcm")} for r in res if r["lat"] is not None],
        }

    @app.post("/api/export.csv")
    def export(req: SearchRequest) -> Response:
        res, _ = run_search(reg, rows(), req, area)
        buf = io.StringIO()
        w = csv.writer(buf)
        keys = [f.key for f in reg.features]
        w.writerow(["id", "url", "title", "address", "lat", "lon", "score", *keys])
        for r in res:
            w.writerow([r["id"], r["url"], r["title"], r["address"], r["lat"], r["lon"], r["score"],
                        *[r["values"].get(k) for k in keys]])
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="flats-export.csv"'})

    @app.get("/api/listings/{lid}")
    def listing(lid: int) -> dict[str, Any]:
        conn = db()
        try:
            r = conn.execute("SELECT * FROM listings WHERE id=?", (lid,)).fetchone()
            if not r:
                raise HTTPException(404, "listing not found")
            sources = [dict(s) for s in conn.execute(
                "SELECT portal, url, first_seen, last_seen, delisted_at FROM source_listings WHERE listing_id=?", (lid,))]
            hist = [dict(h) for h in conn.execute(
                "SELECT observed_at, rent_pcm FROM rent_history WHERE listing_id=? ORDER BY observed_at", (lid,))]
            enr = []
            for e in conn.execute("SELECT * FROM enrichments WHERE listing_id=?", (lid,)):
                f = reg.by_key.get(e["feature_key"])
                v = e["value_num"] if e["value_num"] is not None else (
                    e["value_text"] if e["value_text"] is not None else _bool_out(e["value_bool"]))
                enr.append({"key": e["feature_key"], "label": f.label if f else e["feature_key"],
                            "group": f.group if f else "Other", "value": v, "source": e["source"],
                            "confidence": e["confidence"], "as_of": e["as_of"],
                            "detail": json.loads(e["detail_json"]) if e["detail_json"] else None})
            stations = []
            for s in conn.execute(
                "SELECT ls.kind, ls.walk_min, st.* FROM listing_stations ls JOIN stations st ON st.id = ls.station_id "
                "WHERE ls.listing_id=? ORDER BY ls.rank", (lid,)):
                d = cm.haversine_m(r["lat"], r["lon"], s["lat"], s["lon"]) if r["lat"] is not None else None
                stations.append({"name": s["name"], "kind": s["kind"], "walk_min": s["walk_min"],
                                 "distance_m": round(d) if d is not None else None,
                                 "lines": json.loads(s["lines_json"] or "[]"), "zone": s["zone"]})
            commutes = []
            if r["lat"] is not None:
                cell = cm.cell_of(r["lat"], r["lon"], cfg.commute.grid_cell_metres)
                for c in conn.execute("SELECT * FROM commute_cache WHERE cell_e=? AND cell_n=? ORDER BY fetched_at DESC",
                                      cell):
                    if any(x["dest"] == c["dest_name"] and x["mode"] == c["mode_set"].split(":")[0] for x in commutes):
                        continue
                    extra = json.loads(c["raw_json"] or "{}")
                    commutes.append({"dest": c["dest_name"], "mode": c["mode_set"].split(":")[0], "minutes": c["total_min"],
                                     "changes": c["changes"], "walk_min": extra.get("walk_total_min"),
                                     "modes_used": c["modes_used"], "status": c["status"], "route": extra.get("summary"),
                                     "ref_date": c["ref_date"], "arrive_by": c["arrive_by"]})
            st = conn.execute("SELECT * FROM listing_state WHERE listing_id=?", (lid,)).fetchone()
        finally:
            conn.close()
        out = {k: r[k] for k in r.keys() if not k.endswith("_json")}
        out.update({
            "key_features": json.loads(r["key_features_json"] or "[]"),
            "images": json.loads(r["image_urls_json"] or "[]"),
            "floorplans": json.loads(r["floorplan_urls_json"] or "[]"),
            "sources": sources, "rent_history": hist, "enrichments": enr, "stations": stations, "commutes": commutes,
            "state": {"shortlisted": bool(st["shortlisted"]) if st else False, "hidden": bool(st["hidden"]) if st else False,
                      "status": st["status"] if st else None, "note": st["note"] if st else None},
        })
        return out

    @app.post("/api/listings/{lid}/state")
    def set_state(lid: int, upd: StateUpdate) -> dict[str, Any]:
        conn = db()
        try:
            if not conn.execute("SELECT 1 FROM listings WHERE id=?", (lid,)).fetchone():
                raise HTTPException(404, "listing not found")
            conn.execute("INSERT OR IGNORE INTO listing_state (listing_id, shortlisted, hidden) VALUES (?,0,0)", (lid,))
            fields = upd.model_dump(exclude_unset=True)
            if "status" in fields and fields["status"] == "":
                fields["status"] = None
            for k, v in fields.items():
                conn.execute(f"UPDATE listing_state SET {k}=? WHERE listing_id=?",
                             (int(v) if isinstance(v, bool) else v, lid))
            conn.execute("UPDATE listing_state SET updated_at=? WHERE listing_id=?", (now_iso(), lid))
            conn.commit()
            st = conn.execute("SELECT * FROM listing_state WHERE listing_id=?", (lid,)).fetchone()
            return {"shortlisted": bool(st["shortlisted"]), "hidden": bool(st["hidden"]), "status": st["status"],
                    "note": st["note"]}
        finally:
            conn.close()

    @app.get("/api/saved-filters")
    def saved() -> list[dict[str, Any]]:
        conn = db()
        try:
            return [{"id": s["id"], "name": s["name"], "spec": json.loads(s["spec_json"]), "created_at": s["created_at"]}
                    for s in conn.execute("SELECT * FROM saved_filters ORDER BY name")]
        finally:
            conn.close()

    @app.post("/api/saved-filters")
    def save_filter(body: SavedFilterIn) -> dict[str, Any]:
        conn = db()
        try:
            conn.execute("INSERT INTO saved_filters (name, spec_json, created_at) VALUES (?,?,?) "
                         "ON CONFLICT(name) DO UPDATE SET spec_json=excluded.spec_json",
                         (body.name, json.dumps(body.spec), now_iso()))
            conn.commit()
            s = conn.execute("SELECT * FROM saved_filters WHERE name=?", (body.name,)).fetchone()
            return {"id": s["id"], "name": s["name"], "spec": json.loads(s["spec_json"]), "created_at": s["created_at"]}
        finally:
            conn.close()

    @app.delete("/api/saved-filters/{fid}")
    def delete_filter(fid: int) -> dict[str, bool]:
        conn = db()
        try:
            conn.execute("DELETE FROM saved_filters WHERE id=?", (fid,))
            conn.commit()
            return {"ok": True}
        finally:
            conn.close()

    @app.post("/api/visit")
    def visit() -> dict[str, Any]:
        conn = db()
        try:
            prev = conn.execute("SELECT visited_at FROM visits ORDER BY id DESC LIMIT 1").fetchone()
            now = now_iso()
            conn.execute("INSERT INTO visits (visited_at) VALUES (?)", (now,))
            conn.commit()
            return {"previous_visit": prev[0] if prev else None, "now": now}
        finally:
            conn.close()

    @app.post("/api/calc/commute")
    def calc_commute(p: Point2) -> dict[str, Any]:
        conn = db()
        client = cm.TflClient(cfg, load_secrets().tfl_app_key)
        try:
            conn.executescript(cm.SCHEMA)
            cell = cm.cell_of(p.lat, p.lon, cfg.commute.grid_cell_metres)
            when = cm.reference_date(cfg)
            out: dict[str, Any] = {}
            for d in cfg.commute_destinations:
                res: dict[str, Any] = {}
                for kind, (modes, extra) in cm.mode_sets(d).items():
                    rec = cm.commute_for_cell(conn, cfg, client, cell, d, kind, modes, extra, when)
                    if rec:
                        res[f"{kind}_min"] = rec["total_min"]
                        if kind == "pt":
                            res["pt_changes"] = rec["changes"]
                            res["pt_walk_min"] = json.loads(rec["raw_json"] or "{}").get("walk_total_min")
                            res["pt_route"] = json.loads(rec["raw_json"] or "{}").get("summary")
                out[d.key] = res
            return out
        finally:
            conn.close()

    @app.get("/api/calc/stations")
    def calc_stations(lat: float, lon: float) -> list[dict[str, Any]]:
        conn = db()
        client = cm.TflClient(cfg, load_secrets().tfl_app_key)
        try:
            cell = cm.cell_of(lat, lon, cfg.commute.grid_cell_metres)
            stations = cm.stations_for_cell(conn, cfg, client, cell) or []
            feats, near = cm.station_features(cfg, lat, lon, stations)
            return near
        finally:
            conn.close()

    from . import control
    control.register(app, lambda: cfg, config_path or ROOT / "config.yaml", reload or (lambda: None))

    dist = ROOT / "web" / "dist"
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> Response:
            f = dist / path
            if path and f.is_file():
                return FileResponse(f)
            return FileResponse(dist / "index.html")
    else:
        @app.get("/", include_in_schema=False)
        def no_ui() -> JSONResponse:
            return JSONResponse({"message": "UI not built. Run: cd web && npm install && npm run build"})

    return app


class ReloadableApp:
    """ASGI wrapper so the Settings panel can change config.yaml and the app rebuilds without a restart."""

    def __init__(self, config_path: Path | None = None):
        self.config_path = config_path or ROOT / "config.yaml"
        self.app = self._build()

    def _build(self) -> FastAPI:
        return create_app(load_config(self.config_path), config_path=self.config_path, reload=self.reload)

    def reload(self) -> None:
        self.app = self._build()

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        await self.app(scope, receive, send)
