"""Load config.yaml into typed settings. Everything user-tunable lives in config.yaml; secrets in .env."""
from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator

ROOT = Path(os.environ.get("FLATS_ROOT", Path(__file__).resolve().parents[2]))


def _todo_to_none(v: Any) -> Any:
    return None if isinstance(v, str) and v.strip().upper() == "TODO" else v


class Destination(BaseModel):
    name: str
    address: str = ""
    postcode: str | None = None
    lat: float | None = None
    lon: float | None = None
    arrive_by: str = "09:00"
    max_minutes_door_to_door: int | None = None
    modes: list[str] = ["tube", "bus", "walking", "cycle"]

    _todo = field_validator("max_minutes_door_to_door", "lat", "lon", mode="before")(_todo_to_none)

    @property
    def key(self) -> str:
        return re.sub(r"[^a-z0-9]+", "_", self.name.lower()).strip("_")


class SearchArea(BaseModel):
    polygon: list[list[float]] | None = None          # [[lon, lat], ...] closed or open ring
    rightmove_regions: dict[str, int] = {}             # name -> REGION id, used when no polygon


class CrawlCfg(BaseModel):
    portals: list[str] = ["rightmove"]
    min_delay_seconds: float = 4
    max_delay_seconds: float = 8
    max_runs_per_24h: int = 2
    max_search_pages_per_query: int = 45
    backoff_base_seconds: float = 30
    backoff_retries: int = 3
    user_agent: str = "flats-personal-tool/0.1 (personal non-commercial use)"
    cache_dir: str = "cache/raw"
    detail_for_all: bool = False   # False: only fetch detail pages for cards that pass bathroom/bedroom criteria


class CommuteCfg(BaseModel):
    reference_weekday: str = "tuesday"
    grid_cell_metres: int = 100
    max_requests_per_minute: int = 40   # anonymous TfL limit is 50; raised automatically with a key
    keyed_requests_per_minute: int = 300
    refresh_days: int = 7
    station_radius_metres: int = 1500


class WalkingCfg(BaseModel):
    detour_factor: float = 1.3
    metres_per_minute: float = 80


class LlmCfg(BaseModel):
    enabled: bool = False
    model: str = "claude-haiku-5-5"
    text_pass: bool = True
    floorplan_pass: bool = True
    use_batch_api: bool = True


class ServerCfg(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000


class Config(BaseModel):
    tenure: str = "rent"
    max_rent_pcm: int | None = None
    min_bedrooms: int | None = None
    max_bedrooms: int | None = None
    min_bathrooms: int | None = None
    exclude_unfurnished: bool = False
    earliest_move_in: date | None = None
    search_area: SearchArea = SearchArea()
    commute_destinations: list[Destination] = []
    must_haves: list[str] = []
    deal_breakers: list[str] = []
    crawl: CrawlCfg = CrawlCfg()
    commute: CommuteCfg = CommuteCfg()
    walking: WalkingCfg = WalkingCfg()
    area: dict[str, Any] = {}
    amenities: dict[str, Any] = {}
    custom_pois: list[dict[str, Any]] = []
    llm: LlmCfg = LlmCfg()
    server: ServerCfg = ServerCfg()
    db_path: str = "flats.db"

    _todo = field_validator(
        "max_rent_pcm", "min_bedrooms", "max_bedrooms", "min_bathrooms", "earliest_move_in", mode="before"
    )(_todo_to_none)

    @field_validator("search_area", mode="before")
    @classmethod
    def _legacy_area(cls, v: Any) -> Any:
        # Accept the original {Borough: region_id} mapping as rightmove_regions.
        if isinstance(v, dict) and v and all(isinstance(x, int) for x in v.values()):
            return {"rightmove_regions": v}
        return v

    def path(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else ROOT / p


class Secrets(BaseModel):
    tfl_app_key: str | None = Field(default=None)
    anthropic_api_key: str | None = None


def load_config(path: str | Path | None = None) -> Config:
    p = Path(path) if path else ROOT / "config.yaml"
    if not p.exists():
        p = ROOT / "config.example.yaml"
    data = yaml.safe_load(p.read_text()) or {}
    return Config.model_validate(data)


def load_secrets() -> Secrets:
    load_dotenv(ROOT / ".env")
    return Secrets(
        tfl_app_key=os.environ.get("TFL_APP_KEY") or None,
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY") or None,
    )
