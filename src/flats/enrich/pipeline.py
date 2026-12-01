"""`flats enrich`: turn stored listings into enrichments with provenance.

Order of precedence when several sources give the same feature:
    exact portal structured field > exact text statement > estimated inference.
Every value written to `enrichments` carries source, confidence (exact | estimated | unknown) and as_of.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ..config import Config, load_secrets
from ..crawl.rightmove import clean_text
from ..db import now_iso
from . import commute as cm
from . import geo

CONF_RANK = {"exact": 2, "estimated": 1, "unknown": 0}
SOURCE_RANK = {"postcodes.io": 3, "rightmove:struct": 3, "regex:text": 2, "derived": 2, "tfl:journey": 2, "tfl:stoppoint": 2}
SQFT_PER_SQM = 10.7639


@dataclass
class Val:
    value: Any
    source: str
    confidence: str
    detail: dict[str, Any] | None = None


def _better(a: Val, b: Val) -> bool:
    return (CONF_RANK[a.confidence], SOURCE_RANK.get(a.source, 1)) > (CONF_RANK[b.confidence], SOURCE_RANK.get(b.source, 1))


# -- structured portal fields ------------------------------------------------------

def _size_sqm(sizings: list[dict[str, Any]]) -> tuple[float, str] | None:
    """Prefer the sq ft figure (Rightmove rounds sq m to whole numbers); ignore ranges, acres and hectares."""
    sqm = sqft = None
    for s in sizings or []:
        unit = (s.get("unit") or s.get("displayUnit") or "").lower().replace(".", "").replace(" ", "")
        lo, hi = s.get("minimumSize"), s.get("maximumSize")
        v = hi if lo in (None, 0) else lo
        if not v or (lo and hi and abs(hi - lo) > 1):
            continue
        if unit in ("sqft", "sqfeet"):
            sqft = (round(float(v) / SQFT_PER_SQM, 1), f"{v} sq ft")
        elif unit in ("sqm", "m2", "sqmetres"):
            sqm = (round(float(v), 1), f"{v} sq m")
    return sqft or sqm


def plausible_area(sqm: float, bedrooms: int | None) -> bool:
    """Reject agent typos: below ~12 m2 per bedroom + 13 m2, or above 500 m2."""
    return (12 * max(bedrooms or 0, 1) + 13) <= sqm <= 500


def structured_values(detail: dict[str, Any]) -> dict[str, Val]:
    out: dict[str, Val] = {}
    src = "rightmove:struct"
    band = (detail.get("council_tax_band") or "").strip().upper()
    if re.fullmatch(r"[A-H]", band):
        out["council_tax_band"] = Val(band, src, "exact")
    size = _size_sqm(detail.get("sizings") or [])
    if size:
        out["floor_area_sqm"] = Val(size[0], src, "exact", {"stated": size[1]})
    feats = detail.get("features") or {}

    def joined(k: str) -> str:
        v = feats.get(k) or []
        return " | ".join(x if isinstance(x, str) else json.dumps(x) for x in v).lower()

    parking = joined("parking")
    if parking:
        out["parking"] = Val(not re.search(r"\bno parking\b|^none$", parking), src, "exact", {"stated": parking})
    garden = joined("garden")
    if garden:
        if "communal" in garden or "shared" in garden:
            out["communal_garden"] = Val(True, src, "exact", {"stated": garden})
        if "private" in garden or "rear" in garden or "front" in garden:
            out["private_garden"] = Val(True, src, "exact", {"stated": garden})
        if "terrace" in garden:
            out["terrace"] = Val(True, src, "exact", {"stated": garden})
        if "balcony" in garden and "juliet" not in garden:
            out["balcony"] = Val(True, src, "exact", {"stated": garden})
    heating = joined("heating")
    if heating:
        for pat, v in [(r"communal|district", "communal"), (r"gas|combi", "gas_central"),
                       (r"heat pump", "heat_pump"), (r"electric|storage", "electric"), (r"underfloor", "underfloor")]:
            if re.search(pat, heating):
                out["heating"] = Val(v, src, "exact", {"stated": heating})
                break
        if "double glaz" in heating:
            out["double_glazing"] = Val(True, src, "exact")
    access = joined("accessibility")
    if re.search(r"\blift\b", access):
        out["lift"] = Val(True, src, "exact", {"stated": access})
    epc = (detail.get("epc_urls") or [None])[0] or ""
    m = re.search(r"energy-certificate/([\d-]{20,})", epc)
    if m:
        out["_epc_certificate"] = Val(m.group(1), src, "exact")
    return out


def text_values(description: str, key_features: list[str]) -> dict[str, Val]:
    try:
        from ..extract.rules import extract_text_features
    except ImportError:
        return {}
    out = {}
    for k, e in extract_text_features(description or "", key_features or []).items():
        out[k] = Val(e.value, e.source, e.confidence, {"evidence": e.evidence})
    return out


def derived_values(row: sqlite3.Row, vals: dict[str, Val]) -> dict[str, Val]:
    out: dict[str, Val] = {}
    area = vals.get("floor_area_sqm")
    rent = row["rent_pcm"]
    if area and area.value:
        conf = area.confidence
        out["floor_area_sqft"] = Val(round(area.value * SQFT_PER_SQM), "derived", conf, {"from": "floor_area_sqm"})
        if rent:
            sqft = area.value * SQFT_PER_SQM
            out["rent_per_sqft_year"] = Val(round(rent * 12 / sqft, 2), "derived", conf,
                                            {"formula": "rent_pcm*12 / sq ft"})
            out["rent_per_sqm_month"] = Val(round(rent / area.value, 2), "derived", conf,
                                            {"formula": "rent_pcm / m²"})
    outdoor = [vals[k] for k in ("balcony", "terrace", "roof_terrace", "private_garden", "communal_garden")
               if k in vals and vals[k].value is True]
    if outdoor and "outdoor_any" not in vals:
        best = max(outdoor, key=lambda v: CONF_RANK[v.confidence])
        out["outdoor_any"] = Val(True, "derived", best.confidence)
    return out


# -- main ----------------------------------------------------------------------

def enrich(cfg: Config, conn: sqlite3.Connection, with_commute: bool = True, log: Callable[[str], None] = print,
           client: cm.TflClient | None = None, listing_ids: list[int] | None = None) -> dict[str, int]:
    conn.executescript(cm.SCHEMA)
    loc = geo.check_locations(conn, log=log, online=True)
    log(f"Location check: {loc['checked']} pins compared with postcodes, {loc['pins_corrected']} corrected")
    secrets = load_secrets()
    if with_commute and client is None:
        client = cm.TflClient(cfg, secrets.tfl_app_key)
    when = cm.reference_date(cfg)
    rows = conn.execute(
        "SELECT l.*, s.raw_payload_json FROM listings l JOIN source_listings s ON s.listing_id=l.id "
        + ("WHERE l.id IN (%s)" % ",".join("?" * len(listing_ids)) if listing_ids else "WHERE l.delisted_at IS NULL"),
        listing_ids or [],
    ).fetchall()
    stats: dict[str, int] = defaultdict(int)
    cells = {cm.cell_of(r["lat"], r["lon"], cfg.commute.grid_cell_metres) for r in rows if r["lat"] is not None}
    if with_commute and client is not None:
        log(f"Commute: {len(rows)} listings in {len(cells)} grid cells, reference day {when.isoformat()}"
            + ("" if secrets.tfl_app_key else "; no TFL_APP_KEY so throttled to the anonymous limit"))
        cm.prefetch(conn, cfg, client, cells, when, log=log)
    for i, r in enumerate(rows, 1):
        lid = r["id"]
        payload = json.loads(r["raw_payload_json"] or "{}")
        detail = payload.get("detail") or {}
        vals: dict[str, Val] = {}

        def offer(cands: dict[str, Val]) -> None:
            for k, v in cands.items():
                if v.value is None:
                    continue
                if k not in vals or _better(v, vals[k]):
                    vals[k] = v

        offer(structured_values(detail))
        lc = geo.location_values(conn, lid)
        if lc:
            vals["pin_mismatch"] = Val(bool(lc["corrected"]), "postcodes.io", "exact",
                                       {"pin_to_postcode_m": lc["distance_m"], "postcode": lc["postcode"],
                                        "note": "pin replaced by postcode centroid" if lc["corrected"] else "pin agrees with postcode"})
        kf = json.loads(r["key_features_json"] or "[]")
        offer(text_values(clean_text(r["description"]), kf))
        area = vals.get("floor_area_sqm")
        if area and not plausible_area(float(area.value), r["bedrooms"]):
            stats["floor_area_rejected"] += 1
            del vals["floor_area_sqm"]
        offer(derived_values(r, vals))

        if r["lat"] is not None:
            cell = cm.cell_of(r["lat"], r["lon"], cfg.commute.grid_cell_metres)
            for dest in cfg.commute_destinations:
                for kind, (modes, extra) in cm.mode_sets(dest).items():
                    rec = cm.commute_for_cell(conn, cfg, None, cell, dest, kind, modes, extra, when)
                    if not rec:
                        continue
                    stats["commute_values"] += 1
                    if rec["status"] != "ok":
                        continue
                    detail_j = {"ref_date": rec["ref_date"], "arrive_by": rec["arrive_by"],
                                "modes_used": rec["modes_used"], **json.loads(rec["raw_json"] or "{}")}
                    vals[f"commute_{dest.key}_{kind}_min"] = Val(rec["total_min"], "tfl:journey", "estimated", detail_j)
                    if kind == "pt":
                        vals[f"commute_{dest.key}_pt_changes"] = Val(rec["changes"], "tfl:journey", "estimated", detail_j)
                        raw = json.loads(rec["raw_json"] or "{}")
                        if raw.get("walk_total_min") is not None:
                            vals[f"commute_{dest.key}_pt_walk_min"] = Val(raw["walk_total_min"], "tfl:journey", "estimated", detail_j)
                        if raw.get("walk_only_min") is not None:
                            vals[f"commute_{dest.key}_walk_min"] = Val(raw["walk_only_min"], "tfl:journey", "estimated",
                                                                       {**detail_j, "note": "all-walking option in TfL results"})
                if f"commute_{dest.key}_walk_min" not in vals and dest.lat is not None:
                    m = cm.haversine_m(r["lat"], r["lon"], dest.lat, dest.lon)
                    vals[f"commute_{dest.key}_walk_min"] = Val(round(cm.walk_minutes(cfg, m)), "derived", "estimated",
                                                               {"method": "straight line x detour / walking speed",
                                                                "metres": round(m)})
            try:
                stations = cm.stations_for_cell(conn, cfg, None, cell)
            except RuntimeError as e:
                log(f"  stations lookup failed for listing {lid}: {e}")
                stations = None
            if stations is not None:
                feats, near = cm.station_features(cfg, r["lat"], r["lon"], stations)
                for k, v in feats.items():
                    if v is not None:
                        vals[k] = Val(v, "tfl:stoppoint", "estimated",
                                      {"method": "straight line x detour / walking speed"})
                conn.execute("DELETE FROM listing_stations WHERE listing_id=?", (lid,))
                for rank, s in enumerate(near):
                    conn.execute("INSERT OR REPLACE INTO listing_stations VALUES (?,?,?,?,?)",
                                 (lid, s["id"], ",".join(s["kinds"]), s["walk_min"], rank))

        now = now_iso()
        conn.execute("DELETE FROM enrichments WHERE listing_id=?", (lid,))
        for k, v in vals.items():
            value = v.value
            conn.execute(
                "INSERT INTO enrichments (listing_id,feature_key,value_num,value_text,value_bool,source,confidence,as_of,detail_json)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (lid, k,
                 float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None,
                 value if isinstance(value, str) else None,
                 int(value) if isinstance(value, bool) else None,
                 v.source, v.confidence, now, json.dumps(v.detail) if v.detail else None),
            )
        conn.commit()
        stats["listings"] += 1
        stats["values"] += len(vals)
        if i % 25 == 0 or i == len(rows):
            log(f"  enriched {i}/{len(rows)}" + (f" (TfL calls so far: {client.calls})" if client else ""))
    if client:
        stats["tfl_calls"] = client.calls
    return dict(stats)
