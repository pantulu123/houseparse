# flats: personal London rental finder

Pulls Rightmove rental listings inside your search area into a local SQLite database, enriches each one
(commute times by TfL, nearest stations and fare zone, floor area, floor level, lift, outdoor space, council tax
band, porter, building type and more, each with its source and confidence) and serves a map + table UI where
every field is a filter or a ranking weight. Single user, localhost only, personal non-commercial use.
Read `docs/data-sources.md` (portal terms) before running the crawler.

## No terminal? Use GitHub Codespaces
Open the repo on github.com, click **Code > Codespaces > Create codespace**, wait for setup, and the app opens in a
browser tab. Then use **Settings** and **Update listings** inside the app. Step-by-step: `docs/codespaces.md`.

## Setup (local machine, with a terminal)
```bash
uv sync                                   # Python 3.12 deps
cd web && npm install && npm run build && cd ..
cp config.example.yaml config.yaml        # then edit: criteria, polygon, commute destinations
cp .env.example .env                      # optional: TFL_APP_KEY raises the TfL rate limit (free)
```

## Run (or use the Update listings / Recalculate buttons and the Settings panel in the app)
```bash
.venv/bin/flats crawl     # search pages, then detail pages for new/changed listings (max 2 runs per day)
.venv/bin/flats enrich    # flat specifics + TfL commute and stations (cached per 100 m)
.venv/bin/flats serve     # open http://127.0.0.1:8000
```
`flats run` does crawl + enrich. `flats status` shows recent runs. If Rightmove serves a challenge or 403, the
crawler stops and records the evidence; review it, then `flats crawl --clear-block rightmove`.

## Keys
| Key | Needed for | Where |
|---|---|---|
| `TFL_APP_KEY` (optional, free) | Faster commute enrichment (500/min instead of 50/min) | https://api-portal.tfl.gov.uk/signup, subscribe to "500 requests data plan" |
| `ANTHROPIC_API_KEY` | Phase 3 optional LLM extraction (off by default) | https://platform.claude.com |

## Tests
`.venv/bin/pytest -q`. Tests never touch the network and use synthetic fixtures only.

## Attribution
Powered by TfL Open Data. Map data © OpenStreetMap contributors, tiles by OpenFreeMap. Listings link back to Rightmove.
