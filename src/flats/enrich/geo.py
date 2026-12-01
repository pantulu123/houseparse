"""Location sanity check: compare each portal pin with its stated postcode (postcodes.io, ONSPD-derived,
OS OpenData licence). Agents sometimes leave a default "London" pin; when pin and postcode disagree by more than
`max_pin_error_m`, the postcode centroid replaces the pin and the listing is flagged. Also fills borough, ward
and LSOA from the postcode.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Any

import httpx

from ..db import now_iso
from .commute import haversine_m

SCHEMA = """
CREATE TABLE IF NOT EXISTS postcode_cache (
  postcode TEXT PRIMARY KEY, lat REAL, lon REAL, lsoa21 TEXT, borough TEXT, ward TEXT, status TEXT, fetched_at TEXT
);
CREATE TABLE IF NOT EXISTS location_checks (
  listing_id INTEGER PRIMARY KEY, pin_lat REAL, pin_lon REAL, postcode TEXT, distance_m REAL,
  corrected INTEGER NOT NULL, checked_at TEXT
);
"""
MAX_PIN_ERROR_M = 1500
MAX_OUTCODE_ERROR_M = 4000     # outcode-only listings: catch gross errors (default pins) only


def lookup_postcodes(conn: sqlite3.Connection, postcodes: set[str], transport: httpx.BaseTransport | None = None,
                     log: Callable[[str], None] = print) -> None:
    conn.executescript(SCHEMA)
    have = {r[0] for r in conn.execute("SELECT postcode FROM postcode_cache")}
    todo = sorted(p for p in postcodes if p and p not in have)
    if not todo:
        return
    with httpx.Client(timeout=30, transport=transport, headers={"User-Agent": "flats-personal-tool/0.1"}) as http:
        for i in range(0, len(todo), 100):
            batch = todo[i:i + 100]
            r = http.post("https://api.postcodes.io/postcodes", json={"postcodes": batch})
            r.raise_for_status()
            for item in r.json().get("result") or []:
                q, res = item.get("query"), item.get("result")
                if res:
                    conn.execute("INSERT OR REPLACE INTO postcode_cache VALUES (?,?,?,?,?,?,?,?)",
                                 (q, res.get("latitude"), res.get("longitude"), (res.get("codes") or {}).get("lsoa21")
                                  or (res.get("codes") or {}).get("lsoa"), res.get("admin_district"),
                                  res.get("admin_ward"), "ok", now_iso()))
                else:
                    conn.execute("INSERT OR REPLACE INTO postcode_cache (postcode,status,fetched_at) VALUES (?,?,?)",
                                 (q, "not_found", now_iso()))
            conn.commit()
    log(f"  postcodes.io: looked up {len(todo)} postcodes")


def lookup_outcodes(conn: sqlite3.Connection, outcodes: set[str], transport: httpx.BaseTransport | None = None) -> None:
    conn.executescript(SCHEMA)
    have = {r[0] for r in conn.execute("SELECT postcode FROM postcode_cache")}
    with httpx.Client(timeout=30, transport=transport, headers={"User-Agent": "flats-personal-tool/0.1"}) as http:
        for oc in sorted(o for o in outcodes if o and o not in have):
            r = http.get(f"https://api.postcodes.io/outcodes/{oc}")
            res = r.json().get("result") if r.status_code == 200 else None
            conn.execute("INSERT OR REPLACE INTO postcode_cache (postcode,lat,lon,borough,status,fetched_at) VALUES (?,?,?,?,?,?)",
                         (oc, res and res.get("latitude"), res and res.get("longitude"),
                          res and ", ".join(res.get("admin_district") or []), "ok" if res else "not_found", now_iso()))
    conn.commit()


def check_locations(conn: sqlite3.Connection, max_error_m: float = MAX_PIN_ERROR_M,
                    transport: httpx.BaseTransport | None = None, log: Callable[[str], None] = print,
                    online: bool = True) -> dict[str, Any]:
    conn.executescript(SCHEMA)
    rows = conn.execute("SELECT id, lat, lon, coalesce(postcode, outcode) AS postcode, postcode IS NOT NULL AS full "
                        "FROM listings WHERE coalesce(postcode, outcode) IS NOT NULL").fetchall()
    if online:
        try:
            lookup_postcodes(conn, {r["postcode"] for r in rows if r["full"]}, transport, log)
            lookup_outcodes(conn, {r["postcode"] for r in rows if not r["full"]}, transport)
        except httpx.HTTPError as e:
            log(f"  postcodes.io unavailable ({e}); location check uses cache only")
    pcs = {r["postcode"]: r for r in conn.execute("SELECT * FROM postcode_cache WHERE status='ok'")}
    corrected = 0
    for r in rows:
        pc = pcs.get(r["postcode"])
        if not pc:
            continue
        prev = conn.execute("SELECT pin_lat, pin_lon FROM location_checks WHERE listing_id=?", (r["id"],)).fetchone()
        # the crawler rewrites the portal pin on every run, so compare against the pin it just wrote
        pin_lat, pin_lon = r["lat"], r["lon"]
        if prev and prev["pin_lat"] is not None and abs(pin_lat - pc["lat"]) < 1e-9 and abs(pin_lon - pc["lon"]) < 1e-9:
            pin_lat, pin_lon = prev["pin_lat"], prev["pin_lon"]       # already corrected earlier
        d = haversine_m(pin_lat, pin_lon, pc["lat"], pc["lon"]) if pin_lat is not None else None
        bad = d is None or d > (max_error_m if r["full"] else MAX_OUTCODE_ERROR_M)
        if r["full"]:
            conn.execute("UPDATE listings SET borough=?, ward=? WHERE id=?", (pc["borough"], pc["ward"], r["id"]))
        if bad:
            conn.execute("UPDATE listings SET lat=?, lon=? WHERE id=?", (pc["lat"], pc["lon"], r["id"]))
            corrected += 1
        conn.execute("INSERT OR REPLACE INTO location_checks VALUES (?,?,?,?,?,?,?)",
                     (r["id"], pin_lat, pin_lon, r["postcode"], round(d) if d is not None else None, int(bad), now_iso()))
    conn.commit()
    return {"checked": len(rows), "pins_corrected": corrected}


def location_values(conn: sqlite3.Connection, lid: int) -> dict[str, Any] | None:
    r = conn.execute("SELECT * FROM location_checks WHERE listing_id=?", (lid,)).fetchone()
    return dict(r) if r else None
