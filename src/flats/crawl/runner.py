"""Run one crawl: search pages first, then detail pages only for new or changed listings."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable

from ..config import Config
from ..ingest import apply_detail, mark_delisted, refresh_days_on_market, upsert_card
from .base import (
    CrawlError,
    Fetched,
    PageShapeChanged,
    PoliteClient,
    PortalAdapter,
    PortalBlocked,
    finish_run,
    latest_cached,
    start_run,
)
from .rightmove import RightmoveAdapter

ADAPTERS: dict[str, type[PortalAdapter]] = {"rightmove": RightmoveAdapter}


def crawl(cfg: Config, conn: sqlite3.Connection, portal: str = "rightmove", from_cache: bool = False,
          max_details: int | None = None, log: Callable[[str], None] = print,
          client: PoliteClient | None = None) -> dict[str, int]:
    if portal not in cfg.crawl.portals:
        raise CrawlError(f"{portal} is not enabled in config.crawl.portals")
    adapter = ADAPTERS[portal](cfg)
    run_id = start_run(conn, cfg, portal, live=not from_cache)
    if not from_cache and client is None:
        client = PoliteClient(portal, cfg, conn, run_id)
    elif client is not None:
        client.run_id = run_id

    def fetch(url: str, expect: str) -> Fetched | None:
        if from_cache:
            return latest_cached(conn, portal, url)
        assert client is not None
        return client.get(url, expect=expect)

    counts = {"search_pages": 0, "detail_pages": 0, "new_listings": 0, "changed_listings": 0, "delisted": 0}
    seen: set[int] = set()
    todo: list[tuple[int, int, object]] = []
    complete = True
    try:
        for first in adapter.search_urls():
            queue = [first]
            while queue:
                url = queue.pop(0)
                page = fetch(url, "__NEXT_DATA__")
                if page is None:
                    complete = False
                    log(f"  no cached copy of {url}")
                    continue
                cards, more = adapter.parse_search(url, page.text)
                queue.extend(more)
                counts["search_pages"] += 1
                for card in cards:
                    lid, sid, is_new, changed = upsert_card(conn, portal, card)
                    if sid in seen:
                        continue                      # featured listings repeat across pages
                    seen.add(sid)
                    counts["new_listings"] += is_new
                    counts["changed_listings"] += (changed and not is_new)
                    has_detail = conn.execute("SELECT detail_fetched_at FROM listings WHERE id=?", (lid,)).fetchone()[0]
                    if adapter.wants_detail(card) and (is_new or changed or not has_detail):
                        todo.append((lid, sid, card))
                conn.commit()
                log(f"  search page {counts['search_pages']}: {len(cards)} cards, {len(todo)} detail pages queued")
        if max_details is not None:
            todo = todo[:max_details]
        for i, (lid, sid, card) in enumerate(todo, 1):
            url = adapter.detail_url(card)  # type: ignore[arg-type]
            page = fetch(url, "PAGE_MODEL")
            if page is None:
                continue
            apply_detail(conn, lid, sid, adapter.parse_detail(url, page.text), page.raw_id)
            conn.commit()
            counts["detail_pages"] += 1
            if i % 10 == 0 or i == len(todo):
                log(f"  detail {i}/{len(todo)}")
        if complete and not from_cache:
            counts["delisted"] = mark_delisted(conn, portal, seen)
        refresh_days_on_market(conn)
        conn.commit()
        finish_run(conn, run_id, "ok", **counts)
        return counts
    except PortalBlocked:
        finish_run(conn, run_id, "blocked", **counts)
        raise
    except (PageShapeChanged, CrawlError, Exception):
        finish_run(conn, run_id, "aborted", **counts)
        raise
    finally:
        if client is not None and not from_cache:
            client.close()
