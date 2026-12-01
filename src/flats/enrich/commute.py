"""Commute times (TfL Journey Planner) and nearest stations (TfL StopPoint), cached by 100 m grid cell.

Origins are snapped to the centre of a 100 m British National Grid cell, so neighbouring listings share
one API call; values are therefore marked `estimated`. Journeys are planned to arrive by the configured
time on a reference weekday (next non-holiday Tuesday by default), and cached for `refresh_days`.
Attribution required in the UI: "Powered by TfL Open Data".
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from pyproj import Transformer

from ..config import Config, Destination
from ..db import now_iso

API = "https://api.tfl.gov.uk"
_to_bng = Transformer.from_crs("EPSG:4326", "EPSG:27700", always_xy=True)
_to_wgs = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True)

# Bank holidays (England) and the Christmas-to-New-Year window, when timetables are not typical.
BANK_HOLIDAYS = {
    "2026-12-25", "2026-12-28", "2027-01-01", "2027-03-26", "2027-03-29", "2027-05-03", "2027-05-31",
    "2027-08-30", "2027-12-27", "2027-12-28", "2028-01-03",
}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS station_cache (
  cell_e INTEGER NOT NULL, cell_n INTEGER NOT NULL, radius INTEGER NOT NULL,
  fetched_at TEXT NOT NULL, json TEXT NOT NULL, PRIMARY KEY (cell_e, cell_n, radius)
);
"""

PT_LEG_MODES = {"tube", "bus", "dlr", "elizabeth-line", "overground", "national-rail", "tram", "river-bus",
                "cable-car", "coach", "cycle-hire"}


def reference_date(cfg: Config, today: date | None = None) -> date:
    today = today or datetime.now(UTC).date()
    target = WEEKDAYS.index(cfg.commute.reference_weekday.lower()) if cfg.commute.reference_weekday.lower() in WEEKDAYS else 1
    d = today + timedelta(days=1)
    while True:
        if d.weekday() == target and d.isoformat() not in BANK_HOLIDAYS and not (
            (d.month == 12 and d.day >= 22) or (d.month == 1 and d.day <= 3)
        ):
            return d
        d += timedelta(days=1)


def cell_of(lat: float, lon: float, size: int = 100) -> tuple[int, int]:
    e, n = _to_bng.transform(lon, lat)
    return int(e // size), int(n // size)


def cell_centre(cell: tuple[int, int], size: int = 100) -> tuple[float, float]:
    lon, lat = _to_wgs.transform(cell[0] * size + size / 2, cell[1] * size + size / 2)
    return round(lat, 6), round(lon, 6)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def walk_minutes(cfg: Config, metres: float) -> float:
    return round(metres * cfg.walking.detour_factor / cfg.walking.metres_per_minute, 1)


@dataclass
class Journey:
    status: str                      # ok | no_route | disambiguation | error
    total_min: int | None = None
    changes: int | None = None
    walk_start_min: int | None = None
    walk_end_min: int | None = None
    walk_total_min: int | None = None
    modes_used: list[str] = field(default_factory=list)
    fare_pence: int | None = None
    summary: str = ""
    walk_only_min: int | None = None    # duration of an all-walking option TfL offered, if any


def parse_journeys(payload: dict[str, Any]) -> Journey:
    t = payload.get("$type", "")
    if "Disambiguation" in t:
        return Journey("disambiguation")
    journeys = payload.get("journeys") or []
    if not journeys:
        return Journey("no_route")
    walk_only = [x.get("duration") for x in journeys
                 if x.get("legs") and all((lg.get("mode") or {}).get("id") == "walking" for lg in x["legs"])]
    j = min(journeys, key=lambda x: x.get("duration") or 10**6)
    legs = j.get("legs") or []
    modes = [(lg.get("mode") or {}).get("id") for lg in legs]
    ride = [m for m in modes if m != "walking"]
    walks = [lg.get("duration") or 0 for lg, m in zip(legs, modes) if m == "walking"]
    names = []
    for lg, m in zip(legs, modes):
        if m == "walking":
            names.append(f"walk {lg.get('duration')}m")
        else:
            ro = (lg.get("routeOptions") or [{}])[0].get("name") or m
            names.append(f"{ro} {lg.get('duration')}m")
    fare = (j.get("fare") or {}).get("totalCost")
    return Journey(
        "ok",
        total_min=j.get("duration"),
        changes=max(len(ride) - 1, 0),
        walk_start_min=legs[0].get("duration") if modes and modes[0] == "walking" and len(legs) > 1 else 0,
        walk_end_min=legs[-1].get("duration") if modes and modes[-1] == "walking" and len(legs) > 1 else 0,
        walk_total_min=sum(walks),
        modes_used=sorted({m for m in ride if m}),
        fare_pence=fare,
        summary=" → ".join(names),
        walk_only_min=min(walk_only) if walk_only else None,
    )


class TflClient:
    def __init__(self, cfg: Config, app_key: str | None, transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.cfg, self.app_key, self.sleep = cfg, app_key, sleep
        rpm = cfg.commute.keyed_requests_per_minute if app_key else cfg.commute.max_requests_per_minute
        self.min_gap = 60.0 / max(rpm, 1)
        self._last = 0.0
        self._lock = threading.Lock()
        self.http = httpx.Client(timeout=40, transport=transport,
                                 headers={"User-Agent": "flats-personal-tool/0.1"})
        self.calls = 0

    def get(self, path: str, params: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if self.app_key:
            params = {**params, "app_key": self.app_key}
        for attempt in range(4):
            with self._lock:                      # one shared request budget across worker threads
                slot = max(self._last + self.min_gap, time.monotonic())
                self._last = slot
            wait = slot - time.monotonic()
            if wait > 0:
                self.sleep(wait)
            r = self.http.get(API + path, params=params)
            self.calls += 1
            if r.status_code == 429 or r.status_code >= 500:
                self.sleep(20 * (2 ** attempt))
                continue
            try:
                return r.status_code, r.json()
            except ValueError:
                return r.status_code, {}
        return 599, {}

    def journey(self, o: tuple[float, float], d: tuple[float, float], modes: list[str], when: date,
                arrive_by: str, extra: dict[str, Any] | None = None) -> Journey:
        params = {"timeIs": "Arriving", "date": when.strftime("%Y%m%d"), "time": arrive_by.replace(":", ""),
                  "mode": ",".join(modes), **(extra or {})}
        status, payload = self.get(f"/Journey/JourneyResults/{o[0]},{o[1]}/to/{d[0]},{d[1]}", params)
        if status == 300:
            return Journey("disambiguation")
        if status == 404:
            return Journey("no_route")
        if status != 200:
            return Journey("error", summary=f"HTTP {status}")
        return parse_journeys(payload)

    def stops_near(self, lat: float, lon: float, radius: int) -> list[dict[str, Any]]:
        status, payload = self.get("/StopPoint", {"lat": lat, "lon": lon, "radius": radius, "returnLines": "true",
                                                  "stopTypes": "NaptanMetroStation,NaptanRailStation"})
        if status != 200:
            raise RuntimeError(f"TfL StopPoint HTTP {status}")
        return payload.get("stopPoints") or []


# -- mode sets ---------------------------------------------------------------

def mode_sets(dest: Destination) -> dict[str, tuple[list[str], dict[str, Any]]]:
    pt = [m for m in dest.modes if m not in ("cycle", "walking")]
    out: dict[str, tuple[list[str], dict[str, Any]]] = {}
    if pt:
        out["pt"] = (pt + ["walking"], {})
    if "cycle" in dest.modes:
        out["cycle"] = (["cycle"], {"cyclePreference": "AllTheWay"})
    # No separate walk call: TfL refuses walk-only journeys beyond a few km (404), and its public-transport
    # results already include an all-walking option when walking is reasonable (see Journey.walk_only_min).
    return out


def cached_commute(conn: sqlite3.Connection, cfg: Config, cell: tuple[int, int], dest: Destination,
                   mode_set: str) -> dict[str, Any] | None:
    since = (datetime.now(UTC) - timedelta(days=cfg.commute.refresh_days)).replace(microsecond=0).isoformat()
    row = conn.execute(
        """SELECT * FROM commute_cache WHERE cell_e=? AND cell_n=? AND dest_name=? AND mode_set=? AND arrive_by=?
           AND fetched_at>=? AND status IN ('ok','no_route') ORDER BY fetched_at DESC LIMIT 1""",
        (cell[0], cell[1], dest.key, mode_set, dest.arrive_by, since),
    ).fetchone()
    return dict(row) if row else None


def commute_for_cell(conn: sqlite3.Connection, cfg: Config, client: TflClient | None, cell: tuple[int, int],
                     dest: Destination, kind: str, modes: list[str], extra: dict[str, Any],
                     when: date) -> dict[str, Any] | None:
    mode_set = f"{kind}:{','.join(modes)}"
    row = cached_commute(conn, cfg, cell, dest, mode_set)
    if row:
        return row
    if client is None or dest.lat is None or dest.lon is None:
        return None
    o = cell_centre(cell, cfg.commute.grid_cell_metres)
    j = client.journey(o, (dest.lat, dest.lon), modes, when, dest.arrive_by, extra)
    return store_commute(conn, cell, dest, mode_set, when, o, j)


def store_commute(conn: sqlite3.Connection, cell: tuple[int, int], dest: Destination, mode_set: str, when: date,
                  o: tuple[float, float], j: Journey) -> dict[str, Any]:
    rec = {"cell_e": cell[0], "cell_n": cell[1], "dest_name": dest.key, "mode_set": mode_set,
           "ref_date": when.isoformat(), "arrive_by": dest.arrive_by, "total_min": j.total_min,
           "changes": j.changes, "walk_start_min": j.walk_start_min, "walk_end_min": j.walk_end_min,
           "modes_used": ",".join(j.modes_used), "fare_pence": j.fare_pence, "status": j.status,
           "fetched_at": now_iso(),
           "raw_json": json.dumps({"summary": j.summary, "walk_total_min": j.walk_total_min, "origin": o,
                                   "walk_only_min": j.walk_only_min})}
    conn.execute(f"INSERT OR REPLACE INTO commute_cache ({','.join(rec)}) VALUES ({','.join('?' * len(rec))})",
                 tuple(rec.values()))
    conn.commit()
    return rec


def prefetch(conn: sqlite3.Connection, cfg: Config, client: TflClient, cells: set[tuple[int, int]], when: date,
             workers: int = 4, log: Callable[[str], None] = print) -> int:
    """Fetch every missing (cell, destination, mode) journey and station lookup concurrently, sharing the
    client's request budget. Results are written to the caches from this thread."""
    conn.executescript(SCHEMA)
    size = cfg.commute.grid_cell_metres
    jobs: list[tuple[str, tuple]] = []
    for cell in sorted(cells):
        for dest in cfg.commute_destinations:
            if dest.lat is None or dest.lon is None:
                continue
            for kind, (modes, extra) in mode_sets(dest).items():
                ms = f"{kind}:{','.join(modes)}"
                if not cached_commute(conn, cfg, cell, dest, ms):
                    jobs.append(("j", (cell, dest, ms, modes, extra)))
        if stations_for_cell(conn, cfg, None, cell) is None:
            jobs.append(("s", (cell,)))
    log(f"  {len(jobs)} TfL requests needed ({len(cells)} cells); the rest come from cache")

    def run(job: tuple[str, tuple]) -> tuple[tuple[str, tuple], Any]:
        kind, a = job
        try:
            if kind == "j":
                cell, dest, ms, modes, extra = a
                o = cell_centre(cell, size)
                return job, (o, client.journey(o, (dest.lat, dest.lon), modes, when, dest.arrive_by, extra))
            lat, lon = cell_centre(a[0], size)
            return job, client.stops_near(lat, lon, cfg.commute.station_radius_metres)
        except Exception as e:  # noqa: BLE001 - recorded and retried next run
            return job, e

    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for job, res in ex.map(run, jobs):
            done += 1
            if isinstance(res, Exception):
                log(f"  TfL request failed ({res}); will retry next run")
            elif job[0] == "j":
                cell, dest, ms, _, _ = job[1]
                store_commute(conn, cell, dest, ms, when, res[0], res[1])
            else:
                store_stations(conn, cfg, job[1][0], res)
            if done % 50 == 0 or done == len(jobs):
                log(f"  TfL {done}/{len(jobs)}")
    return len(jobs)


# -- stations -----------------------------------------------------------------

KIND_ORDER = ["tube", "elizabeth", "overground", "dlr", "national_rail"]


def station_kinds(stop: dict[str, Any]) -> list[str]:
    modes = set(stop.get("modes") or [])
    kinds = []
    if "tube" in modes:
        kinds.append("tube")
    if "elizabeth-line" in modes:
        kinds.append("elizabeth")
    if "overground" in modes:
        kinds.append("overground")
    if "dlr" in modes:
        kinds.append("dlr")
    if "national-rail" in modes:
        kinds.append("national_rail")
    return kinds


def zone_of(stop: dict[str, Any]) -> str | None:
    for a in stop.get("additionalProperties") or []:
        if (a.get("key") or "").lower() == "zone":
            return a.get("value")
    return None


def stations_for_cell(conn: sqlite3.Connection, cfg: Config, client: TflClient | None,
                      cell: tuple[int, int]) -> list[dict[str, Any]] | None:
    conn.executescript(SCHEMA)
    radius = cfg.commute.station_radius_metres
    since = (datetime.now(UTC) - timedelta(days=60)).replace(microsecond=0).isoformat()
    row = conn.execute("SELECT json FROM station_cache WHERE cell_e=? AND cell_n=? AND radius=? AND fetched_at>=?",
                       (cell[0], cell[1], radius, since)).fetchone()
    if row:
        return json.loads(row[0])
    if client is None:
        return None
    lat, lon = cell_centre(cell, cfg.commute.grid_cell_metres)
    return store_stations(conn, cfg, cell, client.stops_near(lat, lon, radius))


def store_stations(conn: sqlite3.Connection, cfg: Config, cell: tuple[int, int],
                   stops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    radius = cfg.commute.station_radius_metres
    out = []
    for s in stops:
        kinds = station_kinds(s)
        if not kinds:
            continue
        out.append({"id": s.get("naptanId") or s.get("id"), "name": s.get("commonName"),
                    "lat": s.get("lat"), "lon": s.get("lon"), "kinds": kinds,
                    "lines": sorted({ln.get("name") for ln in s.get("lines") or [] if ln.get("name")}),
                    "zone": zone_of(s)})
        conn.execute("INSERT OR REPLACE INTO stations (id,name,lat,lon,kind,lines_json,zone,source) VALUES (?,?,?,?,?,?,?,?)",
                     (out[-1]["id"], out[-1]["name"], out[-1]["lat"], out[-1]["lon"], kinds[0],
                      json.dumps(out[-1]["lines"]), out[-1]["zone"], "tfl:stoppoint"))
    conn.execute("INSERT OR REPLACE INTO station_cache VALUES (?,?,?,?,?)",
                 (cell[0], cell[1], radius, now_iso(), json.dumps(out)))
    conn.commit()
    return out


def zone_number(z: str | None) -> float | None:
    if not z:
        return None
    nums = [int(x) for x in re.findall(r"\d+", z)]
    return float(min(nums)) if nums else None


def station_features(cfg: Config, lat: float, lon: float, stations: list[dict[str, Any]]) -> tuple[dict[str, float | None], list[dict[str, Any]]]:
    """Per-listing station metrics computed from the exact listing point to each cached station."""
    ranked = []
    for s in stations:
        if s.get("lat") is None:
            continue
        d = haversine_m(lat, lon, s["lat"], s["lon"])
        ranked.append({**s, "distance_m": round(d), "walk_min": walk_minutes(cfg, d)})
    ranked.sort(key=lambda s: s["distance_m"])
    feats: dict[str, float | None] = {}

    def nearest(kind: str | None) -> dict[str, Any] | None:
        return next((s for s in ranked if kind is None or kind in s["kinds"]), None)

    for key, kind in [("nearest_station_min", None), ("nearest_tube_min", "tube"),
                      ("nearest_elizabeth_min", "elizabeth"), ("nearest_overground_min", "overground"),
                      ("nearest_rail_min", "national_rail")]:
        s = nearest(kind)
        feats[key] = s["walk_min"] if s else None
    near10 = [s for s in ranked if s["walk_min"] <= 10]
    feats["stations_within_10min"] = float(len({s["name"] for s in near10}))
    feats["lines_within_10min"] = float(len({ln for s in near10 for ln in s["lines"]}))
    s0 = nearest(None)
    feats["fare_zone"] = zone_number(s0.get("zone")) if s0 else None
    return feats, ranked[:8]
