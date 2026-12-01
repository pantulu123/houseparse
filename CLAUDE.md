# CLAUDE.md

Personal, single-user London rental flat finder (GeoGlider-style filters at listing level). Rightmove only for now.
Runs locally; never expose data beyond 127.0.0.1. **The GitHub repo is public: never commit scraped data,
`config.yaml`, `.env`, `flats.db`, `cache/` or `data/`. Test fixtures must be synthetic (see `tests/fakes.py`).**

## Working with the user
- The user has **no git or terminal access**. Claude does all git work (commit, push) and never asks the user to run
  commands. The user runs the app through GitHub Codespaces (`.devcontainer/`, guide in `docs/codespaces.md`) and
  the in-app Settings panel / Update listings / Recalculate buttons (`src/flats/api/control.py`).
- Anything new must be usable from the UI without a terminal.

## Commands
- `uv sync` (Python 3.12) ; `cd web && npm install && npm run build`
- `.venv/bin/flats crawl` live crawl (max 2 per 24 h) · `--from-cache` re-parse cached pages · `--clear-block rightmove`
- `.venv/bin/flats enrich` structured + text + derived + TfL commute/stations · `--no-commute` uses cache only
- `.venv/bin/flats serve` API + built UI on http://127.0.0.1:8000 (API docs at /api/docs)
- `.venv/bin/flats run` crawl then enrich · `.venv/bin/flats status`
- `.venv/bin/pytest -q` (all tests offline; `tests/conftest.py` blocks sockets) · `.venv/bin/ruff check src tests`
- UI dev: `cd web && npm run dev` (proxies /api to :8000); `?mock=1` uses synthetic data, no backend

## Architecture
- `src/flats/config.py` typed `config.yaml` (criteria, polygon, destinations, tunables). `TODO` values load as None.
- `src/flats/features.py` **feature registry**: single source of truth for filters, columns, scoring. Commute
  features are generated per destination. Add a feature here, then write its value into `enrichments`.
- `src/flats/schema.sql` applied on every connect (idempotent). `listings` = canonical flat, `source_listings` =
  per-portal record with raw payload, `rent_history`, `enrichments` (value + source + confidence + as_of + detail).
- `src/flats/crawl/base.py` PoliteClient: pacing 4-8 s, backoff on 429/5xx, stop + persist block on 401/403/
  challenge/login, raw cache `cache/raw/<portal>/<sha1>/<ts>.html`, run limiter. No evasion of any kind.
- `src/flats/crawl/rightmove.py` search via `__NEXT_DATA__` (polygon as `USERDEFINEDAREA^{"polylines":...}`),
  detail via `window.__PAGE_MODEL` (flattened index-referenced JSON, see `decode_page_model`). Parsers raise
  `PageShapeChanged` with the missing path.
- `src/flats/ingest.py` upserts, rent history, delisting/relisting, days on market, price-drop flag.
- `src/flats/extract/rules.py` deterministic text extractors (regex), unknown => key omitted, never guessed False.
- `src/flats/enrich/pipeline.py` merges sources by confidence then source rank; `enrich/commute.py` TfL Journey
  Planner (pt / cycle / walk) and StopPoint, cached per 100 m BNG cell (values marked `estimated`).
- `src/flats/enrich/geo.py` pin-vs-postcode check (postcodes.io), fills borough/ward; bad pins replaced and flagged.
- `src/flats/api/app.py` FastAPI; listings outside the configured polygon (150 m margin) are excluded by default; search is in-memory over all listings (fast at this scale). Contract: `docs/api.md`.
- `src/flats/api/control.py` Settings (writes `config.yaml`/`.env`), background update job (crawl + enrich, one at a
  time, obeys run limit and block rules). `ReloadableApp` rebuilds the app after a settings change.
- `web/` React + TS + MapLibre (OpenFreeMap tiles). UI is generated from `/api/features`.

## Conventions
- Confidence: `exact` = stated by portal or text; `estimated` = inferred, snapped (commute) or derived from estimates.
- New data sources: verify endpoint, licence and limits first; record in `docs/data-sources.md` with date.
- Subagents: Sonnet only, at most 20 at once; ask before using Opus.
- Phases: see `docs/plan.md`. Phase 1 done = crawl + enrich + UI with Basics/Commute/Flat filters.
