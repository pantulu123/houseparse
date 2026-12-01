# London rental flat aggregator: Phase 0 plan and verification

Date checked: 2026-12-01. Repo `/home/user/houseparse` is empty (no commits). Python 3.13 and `uv` and Node 22 exist in this container; the project will pin Python 3.12 through `uv`.

## 0. Context

You want a local, single-user app that pulls London rental listings into SQLite, enriches each one with data the portals do not filter on (commute, flat specifics, area quality, amenities and vibe), and shows a map and list UI where every enriched field is a filter or a ranking weight. This document is the Phase 0 deliverable: plan, source verification, portal terms positions, API keys needed, and schema. No app code is written until you approve.

### Decisions already made by you
| Topic | Decision |
|---|---|
| Phase 1 listing source | Rightmove adapter, built under your crawler rules. You accept the terms position in section 3. |
| Zoopla and OnTheMarket | Kept in the adapter interface, deferred. Revisited with you in Phase 4. |

### Inputs I still need from you (before Phase 1 starts)
1. Fill the `TODO` fields in `MY CRITERIA`: `max_rent_pcm`, `min_bedrooms`, `max_bedrooms`, `earliest_move_in`, `max_minutes_door_to_door`.
2. Rightmove location ids. I could not verify `REGION^93971` (Lambeth), `REGION^61518` (Southwark) or `REGION^93980` (Westminster) from any public source, and I have not called Rightmove's typeahead endpoint. Easiest fix: in your browser, run one Rightmove rental search per borough with your price and bedroom limits and paste me the three result-page URLs. I read the ids from those. No automated lookup needed.
3. A TfL API key (section 5). Free, takes about 5 minutes.
4. Read the full TfL Transport Data Service licence in a browser (tfl.gov.uk blocked my fetch with a Cloudflare challenge, so I have only search excerpts of it).

### Things that need your attention
- **All four portals' terms prohibit automated access.** Details in section 3. You have chosen to proceed with Rightmove. Rightmove can withdraw access or restrict an IP at its sole discretion (clause 10.1). I will stop the adapter on the first challenge, 403 or login wall, as you specified.
- **LLM step conflicts with your localhost-only rule.** Sending listing descriptions and floorplan images to the Claude API means scraped content leaves your machine. It stays off by default and needs your explicit opt-in in Phase 3. Cost estimate is in section 6.
- **EPC address data has a restricted-purpose licence.** Details in section 4. Decision deferred to Phase 3.

---

## 1. Architecture

```
houseparse/
  config.yaml            # your criteria + tunables (loaded at start, no code edits needed)
  .env                   # secrets only (git-ignored)
  pyproject.toml         # uv, Python 3.12
  src/flats/
    cli.py               # flats crawl | enrich | serve | refresh-data | digest
    config.py            # pydantic models for config.yaml
    db.py, schema.sql    # SQLite schema applied idempotently on connect
    features.py          # FEATURE REGISTRY: one place defining every filterable/rankable field
    crawl/
      base.py            # PortalAdapter ABC, polite HTTP client, disk cache, run limiter
      rightmove.py       # Phase 1
      openrent.py, zoopla.py, onthemarket.py   # Phase 4 (subject to your decision)
    extract/             # deterministic regex/keyword extractors, then optional LLM + vision
    enrich/
      commute.py         # TfL Journey Planner + station lookup, grid-cell cache
      area.py            # crime, noise, air, flood, green, broadband, rent benchmark
      amenities.py       # OSM-derived POI distances and counts, LSOA vibe indices
      epc.py             # certificate matching
      geo.py             # LSOA point-in-polygon, EPSG:27700 transforms, percentile tables
    dedupe.py            # Phase 4
    api/                 # FastAPI: /listings, /features, /filters, /actions, /export.csv
  web/                   # Vite + React + TypeScript + MapLibre GL
  data/                  # downloaded static datasets (git-ignored)
  cache/raw/             # raw HTTP responses keyed by URL + timestamp (git-ignored)
  tests/ + tests/fixtures/
  docs/                  # data-sources.md, schema.sql, plan.md
  CLAUDE.md, README.md
```

Key design choices (defaults, with reasons):

- **Feature registry (`features.py`)** is the single source of truth. Each feature has key, label, group (Basics, Commute, Flat, Area, Amenities), type (number, bool, category), unit, direction (higher or lower is better), source tag and whether it is filterable and rankable. The API, the filter panel, the table columns and the score all generate from it. Adding a filter later is one registry entry plus one extractor.
- **Provenance everywhere.** Every enriched value is stored as a row in `enrichments` with `source`, `confidence` (`exact`, `estimated`, `unknown`), `as_of` and an optional JSON `detail` (for example EPC candidate count). A derived table `listing_features` is rebuilt by `flats enrich` for fast filtering and sorting.
- **Canonical listing plus source listings.** `source_listings` holds one row per portal listing; `listings` holds the canonical flat. In Phase 1 they are 1:1. Phase 4 de-duplication merges several source rows under one canonical row without schema change.
- **Spatial: Python, not SpatiaLite.** Shapely STRtree, pyproj (EPSG:4326 to 27700), SciPy cKDTree and rasterio. Simpler to install and test than an extension. Spatial indexes are built in memory from files in `data/`.
- **Percentiles "against all London".** `refresh-data` evaluates each metric at all ~5,000 London LSOA centroids once and stores the distribution. A listing's percentile is its rank in that distribution.
- **Walking minutes** (amenities): straight-line metres x 1.3 detour factor / 80 m per minute, all three values in `config.yaml`. Network routing only if you ask.
- **Commute reference day:** the next non-bank-holiday Tuesday at your `arrive_by` time, recomputed weekly and stored with each result so numbers are comparable.
- **Frontend:** React + TypeScript + Vite, MapLibre GL, no UI framework. Basemap: OpenFreeMap `liberty` style (no key, no stated request limits, attribution auto-added). Fallback: a local Protomaps PMTiles extract.
- **Tests:** pytest only against saved fixtures in `tests/fixtures/`; a pytest fixture blocks sockets so no test can hit a live site.
- **Subagents:** Sonnet only, at most 20 at once, no Opus without asking. Five Sonnet agents were used for this research. Later: parallel dataset loaders in Phase 2, extractor and test drafting in Phases 1 and 3.

### Crawler rules as enforced in code (not just convention)
| Your rule | Implementation |
|---|---|
| One request every few seconds with jitter | Uniform 4 to 8 s sleep between requests, per portal |
| One connection per portal | Single `httpx.Client`, no concurrency, no HTTP/2 multiplexing tricks |
| At most two crawl runs per day | `crawl_runs` table; a third start in a rolling 24 h is refused |
| Backoff on 429/5xx | Exponential from 30 s, 3 retries, then the run aborts and is recorded as `aborted` |
| Stop on challenge, CAPTCHA, login wall, 403 | Detector on status 403, Cloudflare/DataDome markers, redirects to login. Marks `adapter_state.blocked=1` with the evidence saved; the adapter will not run again until you clear it with `flats crawl --clear-block rightmove`. No proxies, no header or fingerprint spoofing, no CAPTCHA solving |
| Cache every raw response | `cache/raw/<portal>/<sha1(url)>/<UTC timestamp>.html` plus an index row; parsers re-run from cache with `flats crawl --from-cache` |
| Search pages first, detail pages only if new or changed | Change key from search card (price, update stamp); detail fetched only if listing is new or key changed |
| Only inside your outer bounds | Query built from `config.yaml` area, price ceiling and bedroom range; no full-London crawl; hard page cap per query |
| Honest client | A plain descriptive User-Agent with no personal details. No browser impersonation |
| Parsers fail loudly | Each parser asserts the expected JSON path or keys exist and raises `PageShapeChanged` with the URL and the missing path |
| Personal use, localhost only | Server binds 127.0.0.1; every listing links back to its portal page; CSV export is local |

Rightmove adapter specifics (all unverified until I look at one real page after your go-ahead; I will show you the page shape before relying on it):
- Use only paths robots.txt allows: `/property-to-rent/find.html` and `/properties/<id>`. Never `map.html`, `draw-a-search.html`, `contactBranch`, `mediaViewer`, or `/api/*` (only `/api/property-search/*` is allowed, and I will not use it without telling you).
- Third-party write-ups say search pages carry `__NEXT_DATA__` (results at `props.pageProps.searchResults.properties`) and detail pages carry a `PAGE_MODEL` variable with `propertyData`. One of two forms may be stale; I will confirm on one page.
- Results cap around 1,050 per query (about 42 pages), so queries are split by borough and, if needed, price band.
- Rough crawl cost (estimate): first run is a few hours (about 5 s per request, detail pages for every new listing); later runs are minutes because only new or changed listings get detail fetches.

---

## 2. Data-source verification summary

Full detail is in Appendix A (it becomes `docs/data-sources.md`). One-line status per source:

| Source | Status | Access | Licence | Note |
|---|---|---|---|---|
| Rightmove | Terms prohibit | HTML pages, no API for individuals | Site IP reserved | Section 3 |
| OpenRent | Terms prohibit "harvest" | HTML, no API found | Site IP reserved | Section 3 |
| Zoopla | Terms prohibit | Cloudflare reported; legacy API closed | Site IP reserved | Deferred |
| OnTheMarket | Terms prohibit unless self-identifying and robots-compliant | robots.txt disallows the search parameters we need | Site IP reserved | Deferred |
| TfL Unified API | Live, verified by real calls | `app_key` query param, free | TfL OGL v2 variant, "Powered by TfL Open Data" | 500 req/min with key, 50 anonymous |
| police.uk | Live, verified | No key; bulk `latest.zip` (1.6 GB, all forces, rolling 36 months) | OGL v3 | Use bulk, not API |
| Defra noise Round 4 (2022) | Live, verified by a point query | WMS GetFeatureInfo and WCS, 10 m grid | OGL v3 | Replaces "Round 3" |
| Aircraft noise | Substitute | Defra Round 4 airport noise (Heathrow, London City layers) | OGL | Airport-published contours are PDF only |
| LAEI 2022 (air) | Live | London Datastore CSV/ASCII, 20 m grid | OGL v3 | 2019 version superseded |
| Flood (EA) | Live, renamed NaFRA2 | WMS, OGC API, area downloads | OGL v3 | Flood Zones is a planning product, secondary |
| Green space | Live | OS Open Greenspace GPKG (59 MB) + OSM | OGL v3 / ODbL | GiGL open data withdrawn Oct 2025 |
| OS Open Roads (A-road flag) | Live | GPKG 1 GB | OGL v3 | Alternative: OSM `ref=A*` |
| Ofcom Connected Nations | Partly verified | Site blocks scripts; manual download of 121 postcode CSVs | Not confirmed | No postcode-level speeds since 2024 |
| ONS rents | Changed | New "Private rent price median and quartiles" dataset launched 2026-11-18 | OGL v3 | Old VOA series discontinued 2023 |
| postcodes.io / ONSPD | Live | Optional; LSOA by local point-in-polygon instead | MIT code; OGL + OS/Royal Mail data | Reverse geocode returns nearest postcode's LSOA, not containing LSOA |
| ONS LSOA 2021 boundaries | Live | Open Geography Portal GPKG (BGC) | OGL v3 | ArcGIS REST needs a token, use downloads |
| Census 2021 (Nomis) | Live | TS007A age, TS054 tenure, direct zips | OGL | About 10 MB |
| Geofabrik Greater London | Live | PBF 125 MB, daily | ODbL 1.0 | Used for POIs, greenery, rail lines |
| EPC (new service) | Live (beta), old site retired | GOV.UK One Login, bearer token; monthly bulk zip | OGL v3 for most fields, **address fields restricted** | Section 4 |
| Council tax bands | No open source | Use portal-provided band only | n/a | VOA refuses bulk disclosure |
| OpenFreeMap basemap | Live | No key | ODbL / OpenMapTiles | Attribution auto |
| Isochrones | **TfL has none** | See section 4 | | Default: skip overlay until you choose |

### Substitutes and changes to your brief
- **Aircraft contours:** your named Heathrow and London City contours exist only as PDFs. Substitute: Defra Round 4 airport noise, which has per-airport layers for both.
- **Noise "Round 3":** superseded by Round 4 (published 2024), which now covers all roads and railways, not only major ones.
- **Council tax band:** no open dataset. The filter works only when the portal states the band; otherwise `unknown`.
- **Local rent benchmark:** use the new ONS median and quartiles dataset (borough x bedroom). Whether it includes studios is unverified; studios would be `unknown`.
- **Broadband speeds:** Ofcom stopped publishing postcode-level performance in 2024. Postcode level gives availability (full fibre/gigabit); speeds only at local-authority level. Manual download needed.
- **Commute isochrones:** TfL offers none. Options in section 4. Default: pins coloured by commute minutes, plus an optional isochrone layer if you provide a TravelTime key (its free tier is for development and evaluation, non-commercial).
- **Green cover share:** an index built from OS Open Greenspace + OSM, labelled `estimated`.

### Items I could not verify (carried into the doc as UNVERIFIED)
TfL licence full text and any storage clause; Rightmove query parameters beyond `locationIdentifier`, `index`, `channel`, `sortType`, `radius`; Rightmove borough region ids; OpenRent page data format; Zoopla and OnTheMarket robots.txt in full; Ofcom licence and column names; EPC JSON field list, per-authority download and cost; Met police monthly file size; flood and noise download formats; whether structured outputs work with the Batch API.

Method limit: the fetch tool summarises pages, so "verbatim" quotes are short excerpts. Rightmove and OpenRent robots.txt are exact `curl` copies. Please read each portal's terms yourself, not only my summary.

---

## 3. Portal terms and robots.txt positions (for your decision)

I give what the pages say. I am not giving legal advice. Your decision stands for Rightmove; the others are listed so the record is complete.

**Rightmove** (https://www.rightmove.co.uk/c/terms-of-use/, "Last Updated: February 2026")
- 5.2: you must not "use bots, crawlers, scrapers or other automated programs or means to access or collect data".
- 5.5.1: without prior written consent from Rightmove's Legal team you must not extract information "other than by means of direct human interaction ... using either: (a) a web browser which is directly accessing the Platform; or (b) the App".
- 5.7: consent, where given, can be withdrawn without notice. 10.1: Rightmove may restrict users at its sole discretion.
- 8.3: personal users may not "copy, reproduce, redistribute ... store ... or otherwise exploit any material" without written consent.
- No personal or non-commercial carve-out for automation. No reported enforcement against individuals found. No official API or feed for individuals (the Real Time Datafeed is for agents).
- robots.txt: search (`/property-to-rent/find.html`) and details (`/properties/<id>`) not disallowed; `map.html`, `draw-a-search.html`, `contactBranch`, `mediaViewer`, `/api/*` (except `/api/property-search/*`) disallowed; no crawl-delay; GPTBot and CCBot blocked.
- Reported bot defences (vendor claims, conflicting): Cloudflare or Akamai, session validation, rate limits.

**OpenRent** (https://www.openrent.co.uk/terms, no date shown)
- 1.1.5: "You will not use software or any other means to harvest information from the website." 1.1.7: no copying material without permission.
- No mention of robots, personal use or an exemption. robots.txt (complete) does not disallow search or listing pages. No official API found.

**Zoopla** (https://www.zoopla.co.uk/terms/, November 2023)
- Prohibits conducting or permitting "text or data mining or web scraping", and viewing content "with any automated software without our consent" and access "via any other than manual means" (AUP 3.1.6, 3.1.7). Personal-use downloading of page extracts is allowed, automation is not.
- robots.txt disallows `/search/`, `/property/`, `/api/*` and the `radius=`, `q=` parameters; I could not confirm the `/to-rent/` search paths. Legacy public API closed. Cloudflare challenges reported for scripts (which would trigger your stop rule).

**OnTheMarket** (https://www.onthemarket.com/terms/, no date; footer CoStar Group 2026)
- 3.3: no "automated program" or "web crawler" unless it "identifies itself uniquely in the User Agent field" and is "fully compliant with the Robots Exclusion Protocol"; anything else is "strictly unauthorised".
- robots.txt disallows `min-price`, `max-price`, `min-bedrooms`, `max-bedrooms`, `radius` parameters, which is what a bounded crawl would use. No public API.

### Per-portal call needed
| Portal | Status | When |
|---|---|---|
| Rightmove | You decided to proceed | Phase 1 |
| OpenRent | Not yet decided | Phase 4 |
| Zoopla, OnTheMarket | Deferred by you | Phase 4 |

---

## 4. Open design questions with my default

| Question | Default if you do not object |
|---|---|
| EPC cross-check licence | EPC non-address fields are OGL. Address and postcode fields come under OS/Royal Mail terms limited to listed purposes (property management, energy efficiency research and similar); a personal flat search is not obviously one of them. Default: skip EPC in Phases 1 and 2 and ask you in Phase 3. If you proceed, use the monthly bulk file locally, match on postcode, never display or export EPC addresses, store only certificate number, band, floor area, heating, floor level, storey count, lodgement date and candidate count. |
| Isochrone overlay | TfL has none. Options: (a) TravelTime free key (120 hits/min; dev and non-commercial; London public transport coverage unverified), (b) sample a grid of TfL journeys (costly and slow), (c) colour pins by commute minutes only. Default: (c) now, (a) in Phase 2 if you supply a key. |
| Defra noise access | Default: download a London clip via WCS into GeoTIFF in `refresh-data` (10 m grid, around 16 million cells per layer), fall back to cached WMS GetFeatureInfo at 100 m cells. Format of the WCS download is unverified, I test it in Phase 2. |
| Crime source | Default: `latest.zip` from data.police.uk (1.6 GB, filtered to Met and City of London), counted within 400 m locally. Fallback: manual custom download. Crime locations are snapped to map points, so counts are approximate. City of London Police has gaps in Jun and Sep 2025. |
| Ofcom data | Manual one-time download (site blocks scripts). `refresh-data` will print instructions and read a folder. |

---

## 5. API keys and accounts you need

| Key | Needed by | Where | Cost | `.env` name |
|---|---|---|---|---|
| TfL `app_key` | Phase 1 | https://api-portal.tfl.gov.uk/signup, confirm email, Products, subscribe to "500 requests data plan", Profile, copy key. App id no longer needed. Unused accounts are deleted after a year. | Free | `TFL_APP_KEY` |
| Anthropic API key | Phase 3, optional | https://platform.claude.com | Paid, see section 6 | `ANTHROPIC_API_KEY` |
| GOV.UK One Login + EPC bearer token | Phase 3, only if you approve EPC use | https://get-energy-performance-data.communities.gov.uk (My account page shows the token; bulk download also needs login) | Believed free, unconfirmed | `EPC_BEARER_TOKEN` |
| TravelTime app id + key | Phase 2, optional | https://docs.traveltime.com | Free dev tier | `TRAVELTIME_APP_ID`, `TRAVELTIME_API_KEY` |

No key needed: police.uk, postcodes.io, Defra and EA services, LAEI, Geofabrik, Nomis, ONS, OS OpenData downloads (not verified whether OS asks for a key for its downloads API, I will test), OpenFreeMap. Ofcom needs a manual browser download.

---

## 6. LLM extraction cost (Haiku 5.5, id `claude-haiku-5-5`, prices checked 2026-12-01)

Prices per million tokens: input $0.10, output $0.50; Batch API half of each. Sonnet 5.5 for reference: $2 / $10.

| Pass | Tokens per listing | Standard per 1,000 | Batch per 1,000 |
|---|---|---|---|
| Text (description, 1,800 in, 300 out) | 2,100 | $0.33 | $0.165 |
| Floorplan vision (1,300 image + 300 prompt in, 150 out) | 1,750 | $0.235 | $0.118 |
| Both | | **$0.565** | **$0.283** |

- Haiku 5.5 uses a tokenizer that can produce up to about 30% more tokens, so the "both" standard cost may reach about $0.73 per 1,000. I will measure with the token-count endpoint before enabling.
- Thinking tokens bill as output; I will set effort explicitly to keep it at the estimate.
- Same model at Sonnet 5.5 prices: about $11.30 per 1,000 for both passes standard.
- Results cached by content hash in `llm_cache`; each listing processed once. Switchable off in `config.yaml` (`llm.enabled: false` default).
- Structured JSON via `output_config.format` json_schema, supported on this model. Batch API compatibility with structured outputs is unverified.
- Privacy: descriptions and images leave localhost when enabled. Needs your opt-in.

---

## 7. Phases and acceptance checks

Each phase runs end to end and is demonstrated before the next. At the end of each I give a short note: works, estimated rather than exact, missing, recommended next.

**Phase 0 (this document).** After you approve: I write `docs/data-sources.md` (Appendix A), `docs/schema.sql` (Appendix B), `docs/plan.md`, `config.example.yaml`, `.env.example`, `.gitignore`. No app code. Then I stop and wait for your inputs in section 0.

**Phase 1. Rightmove, core value.**
- Project scaffold, config loader, schema, feature registry.
- First action: fetch ONE Rightmove search page and ONE detail page (cached), show you the page shape and extraction points, before writing the parser.
- Adapter, history (first seen, last seen, rent changes, delisting, days on market, price-drop flag), fixtures and tests.
- Deterministic flat-specifics extractors (area, floor, lift, outdoor space, EPC and heating text, council tax band, bills, pets, parking, furnishing, kitchen, building type, bathrooms, aspect).
- TfL commute (public transport, cycle, walk) with 100 m grid-cell cache; nearest stations with lines, walking minutes and zone.
- FastAPI + UI with Basics, Commute, Flat filters; hard-filter and soft-weight modes, three-way missing-data setting, score breakdown, listing drawer, shortlist/hide/note/status, saved filters, "new since last visit", CSV export.
- **Check:** one command (`flats crawl && flats enrich && flats serve`), open localhost, filter to rent under ceiling, commute within limit, stated floor area above a threshold, sorted by rent per sq ft.

**Phase 2. Area quality.** All section C layers, London LSOA percentiles, map overlays (crime, noise, air; commute isochrones if a key is supplied). **Check:** five listings you pick, raw source values shown next to what the app displays.

**Phase 3. Amenities, vibe, LLM, EPC.** OSM-derived amenities and custom POIs, LSOA indices and plain-English tags with underlying numbers, optional LLM and floorplan pass (after you approve cost and the data-leaves-localhost point), EPC matching (after your licence decision). **Check:** coverage report (floor area, floor level, outdoor space, EPC) before and after LLM, plus 20 listings for hand-checking.

**Phase 4. More portals and upkeep.** Adapters you approve then, de-duplication (proximity, rent, bedrooms, agent, image/description similarity), scheduled crawl respecting two runs per day, daily HTML digest of new listings matching saved filters (email optional). **Check:** duplicate-rate report and a sample of merged listings.

### Verification of this planning phase
Nothing is executed. The checks are: every source row in Appendix A has URL, licence, method, cadence and date; each portal has a terms summary; the key list is complete; the schema covers every field and history item in your brief. Phase 1 onward is tested with pytest on fixtures, and demonstrated by running the real pipeline on localhost.

---

Appendix A is `docs/data-sources.md`. Appendix B is `docs/schema.sql`.
