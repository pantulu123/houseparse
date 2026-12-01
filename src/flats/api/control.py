"""In-app controls so the tool can be used without a terminal (e.g. in GitHub Codespaces):
settings editing (writes config.yaml / .env), and a background "update listings" job (crawl + enrich)
that still obeys every crawler rule (run limit, stop on block).
"""
from __future__ import annotations

import re
import threading
import traceback
from collections import deque
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import yaml
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from ..config import ROOT, Config, load_config
from ..db import connect, now_iso


# -- background job (one at a time, survives app rebuilds) -------------------------

class Job:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.state = "idle"            # idle | running | done | failed | blocked
        self.kind: str | None = None
        self.started_at: str | None = None
        self.finished_at: str | None = None
        self.log: deque[str] = deque(maxlen=300)
        self.summary: dict[str, Any] = {}
        self.error: str | None = None

    def snapshot(self) -> dict[str, Any]:
        return {"state": self.state, "kind": self.kind, "started_at": self.started_at,
                "finished_at": self.finished_at, "log": list(self.log), "summary": self.summary, "error": self.error}


JOB = Job()


def _run_job(crawl: bool, config_path: Path | None) -> None:
    from ..crawl.base import CrawlError, PortalBlocked, RunLimitReached
    from ..crawl.runner import crawl as run_crawl
    from ..enrich.pipeline import enrich as run_enrich

    def log(m: str) -> None:
        JOB.log.append(m)

    try:
        cfg = load_config(config_path)
        conn = connect(cfg.path(cfg.db_path))
        if crawl:
            log("Fetching listings from Rightmove (one request every few seconds)...")
            try:
                JOB.summary["crawl"] = run_crawl(cfg, conn, log=log)
            except RunLimitReached as e:
                log(f"Skipped fetching: {e} Recalculating with existing listings instead.")
                JOB.summary["crawl"] = "skipped: run limit"
            except PortalBlocked as e:
                JOB.state = "blocked"
                JOB.error = str(e)
                log(f"STOPPED: {e}")
                return
            except CrawlError as e:
                JOB.state = "failed"
                JOB.error = str(e)
                log(f"STOPPED: {e}")
                return
        log("Working out commute times, stations and flat details...")
        JOB.summary["enrich"] = run_enrich(cfg, conn, log=log)
        JOB.state = "done"
        log("Finished.")
    except Exception as e:  # noqa: BLE001 - surfaced in the UI
        JOB.state = "failed"
        JOB.error = f"{type(e).__name__}: {e}"
        log(traceback.format_exc(limit=3))
    finally:
        JOB.finished_at = now_iso()


def start_job(crawl: bool, config_path: Path | None = None, run: Callable[..., None] = _run_job) -> dict[str, Any]:
    with JOB.lock:
        if JOB.state == "running":
            raise HTTPException(409, "An update is already running")
        JOB.state, JOB.kind, JOB.error = "running", ("crawl+enrich" if crawl else "enrich"), None
        JOB.started_at, JOB.finished_at = now_iso(), None
        JOB.log.clear()
        JOB.summary = {}
    threading.Thread(target=run, args=(crawl, config_path), daemon=True).start()
    return JOB.snapshot()


# -- settings ---------------------------------------------------------------------

class DestinationIn(BaseModel):
    name: str
    postcode: str | None = None
    address: str | None = None
    lat: float | None = None
    lon: float | None = None
    arrive_by: str = "09:00"
    max_minutes_door_to_door: int | None = None


class SettingsIn(BaseModel):
    max_rent_pcm: int | None = None
    min_bedrooms: int | None = None
    max_bedrooms: int | None = None
    min_bathrooms: int | None = None
    exclude_unfurnished: bool = False
    earliest_move_in: date | None = None
    search_polygon: list[list[float]] | None = None
    destinations: list[DestinationIn] = []


class TflKeyIn(BaseModel):
    key: str


POSTCODE_RE = re.compile(r"^[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}$", re.I)


def geocode_postcode(pc: str, transport: httpx.BaseTransport | None = None) -> tuple[float, float]:
    pc = pc.strip().upper()
    if not POSTCODE_RE.match(pc):
        raise HTTPException(422, f"'{pc}' is not a full UK postcode")
    with httpx.Client(timeout=20, transport=transport) as http:
        r = http.get(f"https://api.postcodes.io/postcodes/{pc.replace(' ', '')}")
    if r.status_code != 200:
        raise HTTPException(422, f"Postcode {pc} not found")
    res = r.json()["result"]
    return float(res["latitude"]), float(res["longitude"])


DEFAULT_MODES = ["tube", "bus", "elizabeth-line", "overground", "dlr", "national-rail", "walking", "cycle"]


def settings_out(cfg: Config, tfl_key_set: bool) -> dict[str, Any]:
    return {
        "max_rent_pcm": cfg.max_rent_pcm, "min_bedrooms": cfg.min_bedrooms, "max_bedrooms": cfg.max_bedrooms,
        "min_bathrooms": cfg.min_bathrooms, "exclude_unfurnished": cfg.exclude_unfurnished,
        "earliest_move_in": cfg.earliest_move_in.isoformat() if cfg.earliest_move_in else None,
        "search_polygon": cfg.search_area.polygon,
        "destinations": [{"name": d.name, "postcode": getattr(d, "postcode", None), "address": d.address,
                          "lat": d.lat, "lon": d.lon, "arrive_by": d.arrive_by,
                          "max_minutes_door_to_door": d.max_minutes_door_to_door} for d in cfg.commute_destinations],
        "tfl_key_set": tfl_key_set,
    }


def write_settings(path: Path, body: SettingsIn, current: Config,
                   transport: httpx.BaseTransport | None = None) -> None:
    raw: dict[str, Any] = yaml.safe_load(path.read_text()) if path.exists() else {}
    if not raw:
        example = ROOT / "config.example.yaml"
        raw = yaml.safe_load(example.read_text()) if example.exists() else {}
    for k in ("max_rent_pcm", "min_bedrooms", "max_bedrooms", "min_bathrooms", "exclude_unfurnished"):
        raw[k] = getattr(body, k)
    raw["earliest_move_in"] = body.earliest_move_in.isoformat() if body.earliest_move_in else None
    if body.search_polygon is not None:
        ring = [[round(p[0], 6), round(p[1], 6)] for p in body.search_polygon]
        if len(ring) > 1 and ring[0] == ring[-1]:
            ring = ring[:-1]
        if len(ring) < 3:
            raise HTTPException(422, "Search area needs at least 3 points")
        raw["search_area"] = {"polygon": ring, "rightmove_regions": {}}
    old = {d.name: d for d in current.commute_destinations}
    dests = []
    for d in body.destinations:
        lat, lon = d.lat, d.lon
        prev = old.get(d.name)
        if d.postcode and (lat is None or (prev is not None and getattr(prev, "postcode", None) != d.postcode)):
            lat, lon = geocode_postcode(d.postcode, transport)
        if lat is None or lon is None:
            raise HTTPException(422, f"Destination '{d.name}' needs a postcode")
        dests.append({"name": d.name, "postcode": d.postcode, "address": d.address or d.postcode or "",
                      "lat": lat, "lon": lon, "arrive_by": d.arrive_by,
                      "max_minutes_door_to_door": d.max_minutes_door_to_door,
                      "modes": list(prev.modes) if prev else DEFAULT_MODES})
    raw["commute_destinations"] = dests
    header = "# Edited from the app's Settings panel. Hand edits are fine too.\n"
    path.write_text(header + yaml.safe_dump(raw, sort_keys=False, allow_unicode=True))


def write_env_key(env_path: Path, name: str, value: str) -> None:
    lines = env_path.read_text().splitlines() if env_path.exists() else []
    lines = [ln for ln in lines if not ln.startswith(f"{name}=")] + [f"{name}={value.strip()}"]
    env_path.write_text("\n".join(lines) + "\n")


def register(app: FastAPI, get_cfg: Callable[[], Config], config_path: Path, reload: Callable[[], None]) -> None:
    import os

    from ..config import load_secrets

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return settings_out(get_cfg(), bool(load_secrets().tfl_app_key))

    @app.put("/api/settings")
    def put_settings(body: SettingsIn) -> dict[str, Any]:
        if JOB.state == "running":
            raise HTTPException(409, "Wait for the running update to finish before changing settings")
        write_settings(config_path, body, get_cfg())
        reload()
        return settings_out(get_cfg(), bool(load_secrets().tfl_app_key))

    @app.put("/api/settings/tfl-key")
    def put_key(body: TflKeyIn) -> dict[str, bool]:
        if not re.fullmatch(r"[A-Za-z0-9]{16,64}", body.key.strip()):
            raise HTTPException(422, "That does not look like a TfL app key")
        write_env_key(ROOT / ".env", "TFL_APP_KEY", body.key)
        os.environ["TFL_APP_KEY"] = body.key.strip()
        return {"tfl_key_set": True}

    @app.post("/api/jobs/refresh")
    def refresh(crawl: bool = True) -> dict[str, Any]:
        return start_job(crawl, config_path)

    @app.get("/api/jobs/current")
    def current() -> dict[str, Any]:
        return JOB.snapshot()
