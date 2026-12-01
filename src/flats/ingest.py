"""Write crawled cards and detail pages into SQLite, keeping history.

History kept per listing: first_seen, last_seen, every rent change (rent_history), delisting date,
re-listing (delisted_at cleared), days on market (from the portal's first-visible date when given),
and a price_dropped flag (current rent below the highest rent observed).
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import UTC, date, datetime
from typing import Any

from .crawl.base import Card
from .db import now_iso


def _iso_date(s: str | None, today: date | None = None) -> str | None:
    if not s:
        return None
    s = s.strip()
    if s.lower() == "now":
        return (today or datetime.now(UTC).date()).isoformat()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        d, mth, y = map(int, m.groups())
        try:
            return date(y, mth, d).isoformat()
        except ValueError:
            return None
    m = re.match(r"\d{4}-\d{2}-\d{2}", s)
    return m.group(0) if m else None


def upsert_card(conn: sqlite3.Connection, portal: str, card: Card) -> tuple[int, int, bool, bool]:
    """Returns (listing_id, source_listing_id, is_new, changed)."""
    f, now = card.fields, now_iso()
    row = conn.execute(
        "SELECT id, listing_id, change_key FROM source_listings WHERE portal=? AND portal_listing_id=?",
        (portal, card.portal_listing_id),
    ).fetchone()
    if row is None:
        cur = conn.execute(
            """INSERT INTO listings (title,address,lat,lon,postcode,outcode,rent_pcm,bedrooms,bathrooms,
               property_type,agent,first_listed,description,key_features_json,image_urls_json,first_seen,last_seen,
               portal_updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (f["title"], f["address"], f["lat"], f["lon"], f["postcode"], f["outcode"], f["rent_pcm"],
             f["bedrooms"], f["bathrooms"], f["property_type"], f["agent"], f["first_listed"], f.get("summary"),
             json.dumps(f["key_features"]), json.dumps(f["image_urls"]), now, now, f["portal_updated_at"]),
        )
        lid = int(cur.lastrowid)
        cur = conn.execute(
            """INSERT INTO source_listings (listing_id,portal,portal_listing_id,url,first_seen,last_seen,change_key,
               raw_payload_json) VALUES (?,?,?,?,?,?,?,?)""",
            (lid, portal, card.portal_listing_id, card.url, now, now, card.change_key, json.dumps({"card": card.payload})),
        )
        sid = int(cur.lastrowid)
        if f["rent_pcm"] is not None:
            conn.execute("INSERT INTO rent_history (listing_id,source_listing_id,observed_at,rent_pcm) VALUES (?,?,?,?)",
                         (lid, sid, now, f["rent_pcm"]))
        return lid, sid, True, True

    lid, sid = row["listing_id"], row["id"]
    changed = row["change_key"] != card.change_key
    payload = json.loads(conn.execute("SELECT raw_payload_json FROM source_listings WHERE id=?", (sid,)).fetchone()[0] or "{}")
    payload["card"] = card.payload
    conn.execute(
        "UPDATE source_listings SET last_seen=?, delisted_at=NULL, change_key=?, raw_payload_json=? WHERE id=?",
        (now, card.change_key, json.dumps(payload), sid),
    )
    _record_rent(conn, lid, sid, f["rent_pcm"], now)
    conn.execute(
        """UPDATE listings SET last_seen=?, delisted_at=NULL, title=coalesce(?,title), address=coalesce(?,address),
           lat=coalesce(?,lat), lon=coalesce(?,lon), rent_pcm=coalesce(?,rent_pcm), bedrooms=coalesce(?,bedrooms),
           bathrooms=coalesce(?,bathrooms), agent=coalesce(?,agent), portal_updated_at=?,
           first_listed=coalesce(first_listed, ?) WHERE id=?""",
        (now, f["title"], f["address"], f["lat"], f["lon"], f["rent_pcm"], f["bedrooms"], f["bathrooms"],
         f["agent"], f["portal_updated_at"], f["first_listed"], lid),
    )
    return lid, sid, False, changed


def _record_rent(conn: sqlite3.Connection, lid: int, sid: int, rent: int | None, now: str) -> None:
    if rent is None:
        return
    last = conn.execute("SELECT rent_pcm FROM rent_history WHERE listing_id=? ORDER BY observed_at DESC, id DESC LIMIT 1",
                        (lid,)).fetchone()
    if last is None or last[0] != rent:
        conn.execute("INSERT INTO rent_history (listing_id,source_listing_id,observed_at,rent_pcm) VALUES (?,?,?,?)",
                     (lid, sid, now, rent))
    peak = conn.execute("SELECT max(rent_pcm) FROM rent_history WHERE listing_id=?", (lid,)).fetchone()[0]
    conn.execute("UPDATE listings SET price_dropped=? WHERE id=?", (1 if peak and rent < peak else 0, lid))


def apply_detail(conn: sqlite3.Connection, lid: int, sid: int, d: dict[str, Any], raw_id: int | None) -> None:
    now = now_iso()
    payload = json.loads(conn.execute("SELECT raw_payload_json FROM source_listings WHERE id=?", (sid,)).fetchone()[0] or "{}")
    payload["detail"] = d
    conn.execute("UPDATE source_listings SET raw_payload_json=?, raw_response_id=? WHERE id=?",
                 (json.dumps(payload), raw_id, sid))
    if not d.get("published", True):
        conn.execute("UPDATE source_listings SET delisted_at=coalesce(delisted_at, ?) WHERE id=?", (now, sid))
        conn.execute("UPDATE listings SET delisted_at=coalesce(delisted_at, ?) WHERE id=?", (now, lid))
    conn.execute(
        """UPDATE listings SET description=?, title=coalesce(?,title), key_features_json=?,
           image_urls_json=CASE WHEN ? = '[]' THEN image_urls_json ELSE ? END, floorplan_urls_json=?, epc_graphic_url=?,
           deposit=?, min_tenancy_months=?, available_from=?, let_type=?, furnished=?,
           bedrooms=coalesce(?,bedrooms), bathrooms=coalesce(?,bathrooms), property_type=coalesce(?,property_type),
           address=coalesce(?,address), postcode=coalesce(?,postcode), outcode=coalesce(?,outcode),
           lat=coalesce(?,lat), lon=coalesce(?,lon), agent=coalesce(?,agent), detail_fetched_at=?,
           content_hash=? WHERE id=?""",
        (d["description"], d.get("title"), json.dumps(d["key_features"]), json.dumps(d["image_urls"]),
         json.dumps(d["image_urls"]), json.dumps(d["floorplan_urls"]), (d["epc_urls"] or [None])[0],
         d.get("deposit"), d.get("min_tenancy_months"), _iso_date(d.get("available_from")), d.get("let_type"),
         d.get("furnished"), d.get("bedrooms"), d.get("bathrooms"), d.get("property_type"), d.get("address"),
         d.get("postcode"), d.get("outcode"), d.get("lat"), d.get("lon"), d.get("agent"), now,
         hashlib.sha1((d["description"] + "\n".join(d["key_features"])).encode()).hexdigest(), lid),
    )
    if d.get("rent_pcm"):
        conn.execute("UPDATE listings SET rent_pcm=? WHERE id=?", (d["rent_pcm"], lid))
        _record_rent(conn, lid, sid, d["rent_pcm"], now)


def mark_delisted(conn: sqlite3.Connection, portal: str, seen_source_ids: set[int]) -> int:
    now = now_iso()
    rows = conn.execute("SELECT id, listing_id FROM source_listings WHERE portal=? AND delisted_at IS NULL",
                        (portal,)).fetchall()
    gone = [r for r in rows if r["id"] not in seen_source_ids]
    for r in gone:
        conn.execute("UPDATE source_listings SET delisted_at=? WHERE id=?", (now, r["id"]))
        # canonical listing is delisted only when no source is still live
        live = conn.execute("SELECT 1 FROM source_listings WHERE listing_id=? AND delisted_at IS NULL",
                            (r["listing_id"],)).fetchone()
        if not live:
            conn.execute("UPDATE listings SET delisted_at=? WHERE id=?", (now, r["listing_id"]))
    return len(gone)


def refresh_days_on_market(conn: sqlite3.Connection) -> None:
    conn.execute(
        """UPDATE listings SET days_on_market = CAST(julianday(coalesce(delisted_at, 'now'))
           - julianday(substr(coalesce(first_listed, first_seen),1,19)) AS INTEGER)"""
    )
