"""Polite HTTP client, raw-response cache and run limiter shared by every portal adapter.

The crawler rules are enforced here rather than left to convention:
  * one request at a time per portal, with a random 4-8 s gap (configurable);
  * exponential backoff on 429 / 5xx, then the run aborts;
  * any 401/403, bot challenge, CAPTCHA or login redirect blocks the adapter until a human clears it;
  * every response body is written to cache/raw/<portal>/<sha1(url)>/<timestamp>.html and indexed;
  * at most `max_runs_per_24h` live runs per portal.
No proxies, header spoofing, fingerprint tricks or CAPTCHA solving: the client identifies itself honestly.
"""
from __future__ import annotations

import abc
import hashlib
import random
import re
import sqlite3
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from ..config import Config
from ..db import now_iso


class CrawlError(Exception):
    pass


class PortalBlocked(CrawlError):
    """The portal served a challenge, CAPTCHA, login wall or 403. Stop and tell the user."""


class PageShapeChanged(CrawlError):
    """The page no longer has the structure the parser expects."""

    def __init__(self, url: str, missing: str):
        super().__init__(f"Page shape changed at {url}: expected {missing}")
        self.url, self.missing = url, missing


class RunLimitReached(CrawlError):
    pass


BLOCK_MARKERS = re.compile(
    r"cf-chl|challenge-platform|cf_chl_opt|Just a moment\.\.\.|g-recaptcha|h-captcha|px-captcha|"
    r"datadome|Access Denied|Request unsuccessful\. Incapsula|Pardon Our Interruption",
    re.IGNORECASE,
)
LOGIN_PATH = re.compile(r"/(login|sign-?in|account/logon)", re.IGNORECASE)


@dataclass
class Fetched:
    url: str
    status: int
    text: str
    fetched_at: str
    raw_id: int | None = None
    from_cache: bool = False


@dataclass
class PoliteClient:
    portal: str
    cfg: Config
    conn: sqlite3.Connection
    run_id: int | None = None
    sleep: Callable[[float], None] = time.sleep
    transport: httpx.BaseTransport | None = None
    _last_request: float = field(default=0.0, init=False)
    _client: httpx.Client | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        self._client = httpx.Client(
            headers={"User-Agent": self.cfg.crawl.user_agent, "Accept-Language": "en-GB,en;q=0.8"},
            timeout=30,
            follow_redirects=True,
            http2=False,
            transport=self.transport,
        )

    def close(self) -> None:
        if self._client:
            self._client.close()

    # -- pacing ------------------------------------------------------------
    def _pace(self) -> None:
        gap = random.uniform(self.cfg.crawl.min_delay_seconds, self.cfg.crawl.max_delay_seconds)
        wait = self._last_request + gap - time.monotonic()
        if self._last_request and wait > 0:
            self.sleep(wait)
        self._last_request = time.monotonic()

    # -- fetching ------------------------------------------------------------
    def get(self, url: str, expect: str | None = None) -> Fetched:
        """Fetch with pacing, backoff and block detection. `expect` is a substring that a
        healthy page contains (used to tell a challenge page from a shape change)."""
        attempt = 0
        while True:
            self._pace()
            assert self._client is not None
            resp = self._client.get(url)
            fetched_at = now_iso()
            raw_id = self._save_raw(url, resp.status_code, resp.text, fetched_at)
            status = resp.status_code
            if status in (429,) or 500 <= status < 600:
                if BLOCK_MARKERS.search(resp.text[:20000]):
                    self._block(url, status, raw_id, "challenge page with %d" % status)
                attempt += 1
                if attempt > self.cfg.crawl.backoff_retries:
                    raise CrawlError(f"{status} from {url} after {attempt - 1} retries")
                self.sleep(self.cfg.crawl.backoff_base_seconds * (2 ** (attempt - 1)))
                continue
            if status in (401, 403, 407):
                self._block(url, status, raw_id, f"HTTP {status}")
            if LOGIN_PATH.search(str(resp.url.path)) and not LOGIN_PATH.search(httpx.URL(url).path):
                self._block(url, status, raw_id, f"redirected to login page {resp.url}")
            if expect and expect not in resp.text and BLOCK_MARKERS.search(resp.text[:50000]):
                self._block(url, status, raw_id, "bot challenge / CAPTCHA markers and no listing data")
            if status >= 400:
                raise CrawlError(f"HTTP {status} from {url}")
            return Fetched(url, status, resp.text, fetched_at, raw_id)

    def _save_raw(self, url: str, status: int, text: str, fetched_at: str) -> int:
        h = hashlib.sha1(url.encode()).hexdigest()[:20]
        d = self.cfg.path(self.cfg.crawl.cache_dir) / self.portal / h
        d.mkdir(parents=True, exist_ok=True)
        path = d / (fetched_at.replace(":", "").replace("+0000", "Z") + ".html")
        path.write_text(text, encoding="utf-8")
        cur = self.conn.execute(
            "INSERT INTO raw_responses (portal,url,fetched_at,status,path,sha256,run_id) VALUES (?,?,?,?,?,?,?)",
            (self.portal, url, fetched_at, status, str(path), hashlib.sha256(text.encode()).hexdigest(), self.run_id),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def _block(self, url: str, status: int, raw_id: int | None, why: str) -> None:
        path = self.conn.execute("SELECT path FROM raw_responses WHERE id=?", (raw_id,)).fetchone()
        self.conn.execute(
            "INSERT INTO adapter_state (portal, blocked, blocked_at, block_evidence_path) VALUES (?,1,?,?) "
            "ON CONFLICT(portal) DO UPDATE SET blocked=1, blocked_at=excluded.blocked_at, "
            "block_evidence_path=excluded.block_evidence_path",
            (self.portal, now_iso(), path[0] if path else None),
        )
        self.conn.commit()
        raise PortalBlocked(f"{self.portal}: {why} at {url}. Adapter stopped; evidence saved. "
                            f"Clear with `flats crawl --clear-block {self.portal}` after reviewing.")


def latest_cached(conn: sqlite3.Connection, portal: str, url: str) -> Fetched | None:
    row = conn.execute(
        "SELECT id, status, path, fetched_at FROM raw_responses WHERE portal=? AND url=? AND status=200 "
        "ORDER BY fetched_at DESC LIMIT 1",
        (portal, url),
    ).fetchone()
    if not row or not Path(row["path"]).exists():
        return None
    return Fetched(url, row["status"], Path(row["path"]).read_text(encoding="utf-8"), row["fetched_at"],
                   row["id"], from_cache=True)


# -- run bookkeeping ---------------------------------------------------------

def assert_not_blocked(conn: sqlite3.Connection, portal: str) -> None:
    row = conn.execute("SELECT blocked, blocked_at, block_evidence_path FROM adapter_state WHERE portal=?",
                       (portal,)).fetchone()
    if row and row["blocked"]:
        raise PortalBlocked(f"{portal} adapter is blocked since {row['blocked_at']} "
                            f"(evidence: {row['block_evidence_path']}). Review, then `flats crawl --clear-block {portal}`.")


def start_run(conn: sqlite3.Connection, cfg: Config, portal: str, live: bool) -> int:
    if live:
        assert_not_blocked(conn, portal)
        since = (datetime.now(UTC) - timedelta(hours=24)).replace(microsecond=0).isoformat()
        n = conn.execute(
            "SELECT COUNT(*) FROM crawl_runs WHERE portal=? AND started_at>=? AND (notes IS NULL OR notes NOT LIKE 'from-cache%')",
            (portal, since),
        ).fetchone()[0]
        if n >= cfg.crawl.max_runs_per_24h:
            raise RunLimitReached(f"{portal}: {n} live runs in the last 24 h (limit {cfg.crawl.max_runs_per_24h}).")
    cur = conn.execute("INSERT INTO crawl_runs (portal, started_at, status, notes) VALUES (?,?,?,?)",
                       (portal, now_iso(), "running", None if live else "from-cache"))
    conn.commit()
    return int(cur.lastrowid)


def finish_run(conn: sqlite3.Connection, run_id: int, status: str, **counts: Any) -> None:
    sets = ", ".join(f"{k}=?" for k in counts)
    conn.execute(f"UPDATE crawl_runs SET finished_at=?, status=?{', ' + sets if sets else ''} WHERE id=?",
                 (now_iso(), status, *counts.values(), run_id))
    conn.commit()


# -- adapter interface ---------------------------------------------------------

@dataclass
class Card:
    """A listing as seen on a search results page."""
    portal_listing_id: str
    url: str
    change_key: str
    fields: dict[str, Any]
    payload: dict[str, Any]


class PortalAdapter(abc.ABC):
    portal: str

    def __init__(self, cfg: Config):
        self.cfg = cfg

    @abc.abstractmethod
    def search_urls(self) -> Iterator[str]:
        """First-page URLs for every query needed to cover the configured search area."""

    @abc.abstractmethod
    def parse_search(self, url: str, html: str) -> tuple[list[Card], list[str]]:
        """Return the cards on this page and the URLs of further pages (only from the first page)."""

    @abc.abstractmethod
    def parse_detail(self, url: str, html: str) -> dict[str, Any]:
        """Return normalised listing fields from a detail page."""

    @abc.abstractmethod
    def detail_url(self, card: Card) -> str: ...

    def wants_detail(self, card: Card) -> bool:
        return True
