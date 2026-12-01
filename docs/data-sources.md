# Data sources

All entries checked on 2026-12-01 unless marked. UNVERIFIED means I could not confirm the point from the provider's own page. Method limit: the research tooling summarises pages, so quoted clauses are short excerpts. The Rightmove and OpenRent robots.txt files are exact `curl` copies. Read each portal's terms yourself before relying on this summary. Nothing here is legal advice.

## Summary table

| Source | URL | Access method | Licence | Refresh | Checked |
|---|---|---|---|---|---|
| Rightmove | https://www.rightmove.co.uk | HTML pages (no API for individuals) | Site IP reserved; terms prohibit automation (section 2) | Crawl at most 2 runs/day | 2026-12-01 |
| OpenRent | https://www.openrent.co.uk | HTML pages (no API found, UNVERIFIED) | Site IP reserved; terms prohibit "harvesting" | Deferred to Phase 4 | 2026-12-01 |
| Zoopla | https://www.zoopla.co.uk | HTML (Cloudflare reported); legacy API closed | Terms prohibit scraping | Deferred to Phase 4 | 2026-12-01 |
| OnTheMarket | https://www.onthemarket.com | HTML; no public API | Terms prohibit unless self-identifying and robots-compliant | Deferred to Phase 4 | 2026-12-01 |
| TfL Unified API | https://api.tfl.gov.uk | REST, `app_key` query param, free | TfL open data licence (OGL v2 variant), "Powered by TfL Open Data" | Commute weekly per grid cell | 2026-12-01 |
| police.uk | https://data.police.uk | Bulk `latest.zip` (API as fallback), no key | OGL v3 | Monthly | 2026-12-01 |
| Defra noise Round 4 | https://www.gov.uk/government/publications/strategic-noise-mapping-2022 | WMS/WCS, 10 m grid | OGL v3 | 5-yearly | 2026-12-01 |
| Aircraft noise (substitute) | Defra airport noise Round 4 (same WMS family) | WMS/WCS | OGL | 5-yearly | 2026-12-01 |
| LAEI 2022 | https://data.london.gov.uk/dataset/london-atmospheric-emissions-inventory-laei-2022-2lg5g | CSV/ASCII download | OGL v3 | Irregular | 2026-12-01 |
| EA flood (NaFRA2) | https://environment.data.gov.uk | WMS, OGC API, area download | OGL v3 | As needed | 2026-12-01 |
| OS Open Greenspace | https://www.ordnancesurvey.co.uk/products/os-open-greenspace | GPKG download | OGL v3 | 6-monthly | 2026-12-01 |
| OS Open Roads | https://www.ordnancesurvey.co.uk/products/os-open-roads | GPKG download (about 1 GB) | OGL v3 | 6-monthly | 2026-12-01 |
| Ofcom Connected Nations | https://www.ofcom.org.uk | Manual download of postcode CSVs | UNVERIFIED | Twice a year | 2026-12-01 |
| ONS rents | https://www.ons.gov.uk/peoplepopulationandcommunity/housing/datasets/privaterentpricemedianandquartilesenglandandwales | XLSX download | OGL v3 | UNVERIFIED (first release 2026-11-18) | 2026-12-01 |
| ONS LSOA 2021 boundaries | https://geoportal.statistics.gov.uk | GPKG download | OGL v3 + OS notice | Rare | 2026-12-01 |
| postcodes.io / ONSPD | https://api.postcodes.io | REST, no key (optional use) | MIT code; OGL with Royal Mail and OS notices | ONSPD quarterly | 2026-12-01 |
| Census 2021 (Nomis) | https://www.nomisweb.co.uk/sources/census_2021_bulk | Direct zips | OGL | Static | 2026-12-01 |
| Geofabrik Greater London | https://download.geofabrik.de/europe/united-kingdom/england/greater-london.html | PBF download | ODbL 1.0 | Daily | 2026-12-01 |
| EPC register | https://get-energy-performance-data.communities.gov.uk | API (bearer token) and bulk zip, GOV.UK One Login | OGL v3; address fields restricted | Monthly bulk (1st) | 2026-12-01 |
| Council tax bands | n/a | No open bulk source | n/a | n/a | 2026-12-01 |
| OpenFreeMap basemap | https://openfreemap.org | Style URL, no key | ODbL / OpenMapTiles | Continuous | 2026-12-01 |
| Claude API (optional) | https://platform.claude.com/docs/en/about-claude/pricing | REST, API key | Anthropic terms | n/a | 2026-12-01 |

## 1. Substitutions and changes from the original brief

- Aircraft contours: Heathrow and London City contours exist as airport-published PDFs only. Substitute: Defra Round 4 airport noise, which has per-airport layers for both.
- Noise "Round 3" is superseded by Round 4 (published 2024-10-22), which covers all roads and railways.
- Council tax band: no open dataset. Value is only known when the portal states it, otherwise `unknown`.
- Local rent benchmark: new ONS dataset (borough by bedroom, median and quartiles). Studio coverage UNVERIFIED.
- Broadband: no postcode-level performance data since 2024. Postcode level gives availability only. Manual download.
- Commute isochrones: TfL has none. Default is pins coloured by commute minutes; optional TravelTime layer if a key is supplied.
- Green cover share: index built from OS Open Greenspace and OSM, labelled `estimated`.
- GiGL open greenspace data was withdrawn in October 2025 and is not used.

## 2. Listing portals: terms and robots.txt positions

Personal, non-commercial, localhost-only use. Never republish. Every listing links back to its portal page. The crawler stops on any challenge, CAPTCHA, login wall or 403 and does not use proxies, spoofing or CAPTCHA solving.

### Rightmove (decision: proceed in Phase 1, made by the user)
- Terms: https://www.rightmove.co.uk/c/terms-of-use/ ("Last Updated: February 2026").
- 5.2: must not "use bots, crawlers, scrapers or other automated programs or means to access or collect data or other content from or otherwise interact with the Platform".
- 5.5.1: without prior written consent from Rightmove's Legal team, must not extract information "other than by means of direct human interaction ... using either: (a) a web browser which is directly accessing the Platform; or (b) the App".
- 5.7: consent can be withdrawn without notice. 10.1: Rightmove may restrict users at its sole discretion.
- 8.3: personal users may not copy, store or republish material without written consent.
- No personal or non-commercial exception for automation. No reported enforcement against individuals found.
- API: none for individuals. The Real Time Datafeed is an agent upload feed requiring an agreement and mutual TLS.
- robots.txt (https://www.rightmove.co.uk/robots.txt): `/property-to-rent/find.html` and `/properties/<id>` are not disallowed. Disallowed: `/property-to-rent/map.html?*`, `/property-to-rent/draw-a-search.html?*`, `contactBranch.html*`, `/property/mediaViewer.html?*`, `/property/view.html*`, `/api/*` (except `Allow: /api/property-search/*`), `/user/*`, `/rss/*`. No crawl-delay. GPTBot and CCbot blocked.
- Reported bot defences: Cloudflare or Akamai (vendor claims conflict), session validation, rate limiting.
- **Verified on 2026-12-01 against live pages (2 probe requests, then the Phase 1 crawl):**
  - Search: `/property-to-rent/find.html?locationIdentifier=...&channel=RES_LET&maxPrice=&minBedrooms=&sortType=6&index=<offset>` returns `<script id="__NEXT_DATA__">` with `props.pageProps.searchResults.{properties[], resultCount, pagination.options[], searchParameters}`. 24 results per page plus a repeated featured listing.
  - A drawn polygon works as `locationIdentifier=USERDEFINEDAREA^{"polylines":"<Google encoded polyline>"}` on find.html (robots-allowed path). This replaces the borough REGION ids, which remain unverified.
  - Bathrooms and furnishing are not search parameters; they are filtered locally (`searchParameters` echoes `furnishTypes` but it is not used, to keep the outer bound broad).
  - Search card fields: id, bedrooms, bathrooms, location lat/lon, price {amount, frequency, displayPrices}, propertySubType, firstVisibleDate, listingUpdate {reason, date}, keyFeatures, images, customer (agent), summary.
  - Detail: `/properties/<id>` has `window.__PAGE_MODEL = {"data": "<json string>", "encoding": "on"}`. `data` is a flattened array; element 0 is the root and every value inside objects and arrays is an index into the array. `propertyData` includes text.description, keyFeatures, images, floorplans, epcGraphs (a link to find-energy-certificate.service.gov.uk with the certificate number), lettings {letAvailableDate, deposit, minimumTermInMonths, letType, furnishType}, livingCosts.councilTaxBand, sizings, nearestStations, address {outcode, incode}, location {latitude, longitude, pinType}, status {published, archived}, features {parking, garden, heating, accessibility}.
  - No challenge, CAPTCHA or 403 was served to the honest User-Agent during these requests.
- **Notice embedded in the page data:** both payloads carry `termsOfUse`: "This Application Programming Interface (API) is for the use of Rightmove Group Limited only. No other individual or business may link to, or make use of, this API without the express written permission of Rightmove's Legal Team. Any unauthorised use of this API will constitute a breach of Rightmove's Terms of Use ... and Rightmove will enforce its rights to the fullest extent permitted by law." Shown to the user on 2026-12-01; the user's decision to proceed for personal use stands.

### OpenRent (not yet decided)
- Terms: https://www.openrent.co.uk/terms (no date shown).
- 1.1.5: "You will not use software or any other means to harvest information from the website." 1.1.7: no copying material without permission. No mention of robots, spiders or personal use.
- robots.txt (https://www.openrent.co.uk/robots.txt, complete): single `User-agent: *` block disallowing account, affiliate, privacy, report and referee paths. Search and listing pages not disallowed. No crawl-delay.
- No official API found (UNVERIFIED). Page data format UNVERIFIED. Parameters seen in third-party actors: `term`, `prices_min`, `prices_max`, `bedrooms_min`, `bedrooms_max`, `skip`; one actor contradicts this.

### Zoopla (deferred to Phase 4)
- Terms: https://www.zoopla.co.uk/terms/ (November 2023).
- Prohibits conducting or permitting "text or data mining or web scraping" and bots, spiders, scrapers; AUP 3.1.6 "to view it with any automated software without our consent"; 3.1.7 "to access via any other than manual means". Personal-use extracts of pages are allowed; automation is not.
- robots.txt: disallows `/search/`, `/property/`, `/api/*`, and `radius=`, `q=`, `keywords=` parameters among others. `/to-rent/property/` search paths not confirmed either way (full file not read).
- Public listings API appears closed (secondary sources). Cloudflare challenges reported for scripted requests, which would trigger the stop rule.
- Ownership: Houseful (ZPG). Current ultimate ownership UNVERIFIED.

### OnTheMarket (deferred to Phase 4)
- Terms: https://www.onthemarket.com/terms/ (no date; footer CoStar Group 2026).
- 3.3: no automated program, spider or web crawler unless it "identifies itself uniquely in the User Agent field" and is "fully compliant with the Robots Exclusion Protocol"; otherwise "strictly unauthorised". 2.2: no storing material without consent. 8.7: domestic and private use only.
- robots.txt disallows `*max-bedrooms=`, `*min-bedrooms=`, `*max-price=`, `*min-price=`, `*radius=`, `*prop-types=`, `*sort-field=`, `*view=map` and more, which are the parameters a bounded crawl would use. Sitemaps listed.
- No public API; the Real Time Datafeed is for agents. Page data: `__NEXT_DATA__` reported by third parties (UNVERIFIED).
- Owner: CoStar Group (acquisition completed 2023-12-12).

## 3. TfL Unified API

- URL: https://api.tfl.gov.uk ; portal https://api-portal.tfl.gov.uk . Auth: `app_key` query parameter only. The swagger still lists `app_id`, which is stale. Free registration.
- Registration: sign up, confirm email, Products, subscribe to the "500 requests data plan", Profile shows the keys. Accounts with no request for a year are deleted.
- Rate limit: 50 requests per minute anonymous; 500 per minute with key; higher on request. Over-limit status UNVERIFIED (likely 429). An excerpt of the TfL data service page mentions 300 calls per minute per feed, UNVERIFIED.
- Licence: TfL Transport Data Service licence, based on OGL v2 with TfL amendments (search excerpts only; the page is behind a Cloudflare challenge). Attribution: "Powered by TfL Open Data". TfL may revise terms without notice. No implication of TfL endorsement. No storage or caching clause seen in excerpts. The user should read the full text in a browser. Page: https://tfl.gov.uk/corporate/terms-and-conditions/transport-data-service
- Verified by live calls on 2026-12-01: journeys, cycle and walk modes, StopPoint radius search with lines and `Zone`.
- Journey Planner: `GET /Journey/JourneyResults/{from}/to/{to}` with `lat,lon` for both ends, `timeIs=Arriving`, `date=yyyyMMdd`, `time=HHmm`, `mode=...`. Verified mode ids: `tube, bus, dlr, elizabeth-line, overground, national-rail, walking, cycle, cycle-hire, tram, river-bus, coach, cable-car` (there is no `overground-train`).
- Response: `journeys[].duration` (minutes), `legs[].mode.id`, `legs[].duration`, `legs[].distance`, `fare.fares[].lowZone/highZone`. No interchange count: derive from non-walking legs minus one. Cycle and walking use the same endpoint with `mode=cycle` or `mode=walking`.
- Gotcha: free-text locations can return HTTP 300 with a `DisambiguationResult`. Use coordinates and branch on the response type.
- Stations: `GET /StopPoint?lat&lon&stopTypes=NaptanMetroStation,NaptanRailStation&radius&returnLines=true`. Fare zone is in `additionalProperties` with key `Zone` (multi-zone like `2+3`). Bulk `/StopPoint/Mode/...` calls gave a 500 and a timeout in testing, so the station table is built once from NaPTAN locations (OGL v3, https://www.gov.uk/government/publications/national-public-transport-access-node-schema) plus per-station detail calls, validated in Phase 1.
- Response headers suggest `max-age=150, s-maxage=300`.
- Isochrones: none in the TfL API. Options: TravelTime free key (120 hits per minute, "Free forever for research, development and evaluation", non-commercial; London public transport coverage UNVERIFIED), r5py or OpenTripPlanner with a self-built London GTFS (heavy), or no isochrone overlay.
- 2025 to 2026 changes: portal moved to api-portal.tfl.gov.uk, `app_id` dropped, a station status breaking change (does not affect Journey or StopPoint search).

## 4. Area quality

### Crime: police.uk
- Docs: https://data.police.uk/docs/ . No auth. OGL v3. API limit 15 requests per second with burst 30 (429 over). Point queries use a fixed 1-mile radius. Polygon queries returning over 10,000 crimes give 503.
- Bulk: https://data.police.uk/data/archive/latest.zip (1.6 GB, 45 forces, rolling 36 months, latest month 2026-09). Columns: Crime ID, Month, Reported by, Falls within, Longitude, Latitude, LSOA code, LSOA name, Crime type, Last outcome category. LSOA codes are 2021 based.
- Locations are snapped to map points with at least 8 addresses, so radius counts are approximate. City of London Police supplied no data for June or September 2025.
- Method: filter bulk to Metropolitan and City of London, 12 full months, count within 400 m locally. Fallback: manual custom download at https://data.police.uk/data/ .
- Attribution: "Contains public sector information licensed under the Open Government Licence v3.0."

### Noise: Defra Round 4 (2022 data)
- https://www.gov.uk/government/publications/strategic-noise-mapping-2022 . OGL v3. 10 m grid at 4 m height, EPSG:27700, Lden and Lnight (cut-offs 40 dB and 35 dB).
- Road WMS: `https://environment.data.gov.uk/spatialdata/road-noise-all-metrics-england-round-4/wms` (WCS at `/wcs`). Rail WMS: `https://environment.data.gov.uk/spatialdata/noise-data/wms`. Airport WMS: `https://environment.data.gov.uk/spatialdata/airport-noise-all-metrics-england-round-4/wms` (layers include `Airport_Noise_Heathrow_Lden`, `Airport_Noise_LondonCity_*`).
- Point query by WMS GetFeatureInfo was tested live (road Lden 55.63 dB at a Westminster point). An empty result is assumed to mean below cut-off (inferred, not documented).
- Rate limits and WCS download format UNVERIFIED. Modelled values, not measurements.
- A-road flag: OS Open Roads GPKG, `roadClassification = 'A Road'`, 25 to 30 m buffer. Download `https://api.os.uk/downloads/v1/products/OpenRoads/downloads?area=GB&format=GeoPackage&redirect`. Attribution "Contains OS data © Crown copyright and database right [year]". Alternative: OSM `highway` with `ref=A*`.
- Surface rail: OSM `railway=rail` excluding tunnels (ODbL). Network Rail track data terms UNVERIFIED.

### Aircraft noise
- Substitute: Defra Round 4 airport noise (above). Airport-published contours (Heathrow annual reports, London City) are PDFs; no GIS download found (heathrow.com blocked the fetch, UNVERIFIED). Older gov.uk DXF contours (2008 to 2015) are stale.

### Air quality: LAEI 2022
- https://data.london.gov.uk/dataset/london-atmospheric-emissions-inventory-laei-2022-2lg5g . Modelled 2022 annual mean NO2, PM2.5, PM10, 20 m grid. Concentrations CSV 180 MB zipped, ESRI 128 MB, ASCII 133 MB. OGL v3. Last updated 2026-05-19. LAEI 2019 superseded. Grid CRS UNVERIFIED.

### Flood: Environment Agency (NaFRA2)
- RoFRS: https://www.data.gov.uk/dataset/943d2bbb-aa08-45d1-96cb-42556cd01d94/risk-of-flooding-from-rivers-and-sea2 (updated 2026-11-04).
- RoFSW: https://www.data.gov.uk/dataset/0d6fa1f4-0c82-4c91-8667-a549e8e3ca2d/risk-of-flooding-from-surface-water3 ; WMS `https://environment.data.gov.uk/spatialdata/nafra2-risk-of-flooding-from-surface-water/wms`.
- Flood Zones 2 and 3: OGC API Features `https://environment.data.gov.uk/spatialdata/flood-map-for-planning-flood-zones/ogc/features/v1`. A planning product that ignores defences, so secondary.
- OGL v3. Attribution "© Environment Agency copyright and/or database right 2025. All rights reserved." Likelihood bands High, Medium, Low, Very Low. Download formats and rate limits UNVERIFIED.

### Green space
- OS Open Greenspace GPKG (59 MB): `https://api.os.uk/downloads/v1/products/OpenGreenspace/downloads?area=GB&format=GeoPackage&redirect` . OGL v3. Six-monthly. Used for distance to nearest park above a minimum area.
- Green cover share: OS Open Greenspace plus OSM `natural=wood`, `landuse=forest|grass`, `leisure=park|garden`, `natural=scrub|heath`; an index labelled `estimated`.
- Whether OS asks for a key for its downloads API is UNVERIFIED; tested at first use.

### Broadband: Ofcom Connected Nations
- Spring 2026 update (published 2026-05-13, data as at January 2026). 121 files named `202601_fixed_postcode_coverage_r2_XX.csv`, about 165 MB, one row per postcode. Ofcom blocks scripted fetches, so manual download into `data/ofcom/`.
- No postcode-level performance file since 2024. Column names and licence UNVERIFIED (data.gov.uk lists "License not specified").

### Local rent benchmark: ONS
- New dataset launched 2026-11-18: https://www.ons.gov.uk/peoplepopulationandcommunity/housing/datasets/privaterentpricemedianandquartilesenglandandwales ; XLSX 1.2 MB; median and quartiles by bedroom category for local geographies; OGL v3; model-based predicted prices. Studio and room coverage UNVERIFIED.
- Old VOA private rental market summary statistics discontinued (last period Oct 2022 to Sep 2023).
- Attribution "Source: Office for National Statistics licensed under the Open Government Licence v.3.0".

### Geography and Census
- ONS LSOA (December 2021) boundaries, BGC V5 recommended, from the Open Geography Portal. OGL v3 with OS notice. The ArcGIS REST service needed a token, so use downloads. Point-in-polygon locally in EPSG:27700.
- postcodes.io (used from Phase 1 for pin checks): https://api.postcodes.io , no key, bulk up to 100 per request, rate limit UNVERIFIED, MIT code, GB postcode data under OS OpenData terms with Royal Mail and ONS notices. Reverse geocode returns the nearest postcode's LSOA, not the containing LSOA. Used to check every portal pin against its stated postcode (agents sometimes leave a default central-London pin; >1.5 km for full postcodes or >4 km for outcode-only listings => postcode/outcode centroid used and `pin_mismatch` flagged) and to fill borough and ward.
- ONSPD: August 2026 edition, OGL v3 with notices "Contains Royal Mail data © Royal Mail copyright and database right [year]" and "Contains OS data © Crown copyright and database right [year]". Optional.
- Census 2021 via Nomis: `https://www.nomisweb.co.uk/output/census/2021/census2021-ts007a.zip` (age, 5.7 MB) and `census2021-ts054.zip` (tenure, 4.1 MB). LSOA CSV inside each. OGL. "Source: Office for National Statistics".

## 5. Amenities and maps

- Geofabrik: `greater-london-latest.osm.pbf` (125 MB), updated daily, ODbL 1.0, "© OpenStreetMap contributors". Used for supermarkets, gyms, pharmacies, GPs, parks, cafes, restaurants, pubs, bars, shops, late-night venues, surface rail lines, greenery. Overpass is not used.
- Basemap: OpenFreeMap `https://tiles.openfreemap.org/styles/liberty`, no key, no stated limits, "as-is", attribution added by MapLibre. Fallback: local Protomaps PMTiles extract (ODbL). OSM tile servers are not used (policy forbids bulk and offline use).

## 6. EPC register

- Service: https://get-energy-performance-data.communities.gov.uk (beta). The old site `epc.opendatacommunities.org` now returns a 301 to this service. A retirement date of 2026-05-30 appeared in one summary and is UNVERIFIED.
- Sign-up: GOV.UK One Login; the bearer token is on the "my account" page. Bulk download also needs login. Cost not stated; treated as free (UNVERIFIED).
- API base: `https://api.get-energy-performance-data.communities.gov.uk/api/`. Header `Authorization: Bearer <token>`. Rate limit 6,000 requests per 5 minutes per IP and token. Search by postcode, UPRN, address, council; page size up to 5,000.
- Bulk: `GET /api/files/domestic/csv` returns a 302 to a zip of the full domestic set split by year (an example value suggests about 2.9 GB), regenerated on the 1st of each month. Per-authority downloads UNVERIFIED.
- CSV fields needed: `CURRENT_ENERGY_RATING`, `TOTAL_FLOOR_AREA`, `MAINHEAT_DESCRIPTION`, `PROPERTY_TYPE`, `BUILT_FORM`, `CONSTRUCTION_AGE_BAND`, `FLOOR_LEVEL`, `FLAT_STOREY_COUNT`, `FLAT_TOP_STOREY`, `NUMBER_HABITABLE_ROOMS`, `UPRN`, `LODGEMENT_DATE`. From March 2026 `LMK_KEY` is replaced by certificate numbers that cannot be linked to the old keys. Keep the latest certificate per property. UPRNs are unreliable for flats. JSON API field list UNVERIFIED.
- Licence: https://get-energy-performance-data.communities.gov.uk/guidance/licensing-restrictions . OGL v3 for non-address fields. Address fields (address lines, postcode) are under OS and Royal Mail terms limited to listed purposes (property management, energy efficiency research, promoting efficiency improvements, enforcement, crime prevention and legal proceedings). A personal flat search is not obviously one of them. Other uses need an OS or Royal Mail licence. Address-level data is treated as personal data. Decision deferred to Phase 3.
- Council tax bands: no bulk open dataset. VOA response of 2025-09-04 refuses bulk disclosure. Use the portal-stated band only.

## 7. Claude API (optional, Phase 3)

- Pricing and models: https://platform.claude.com/docs/en/about-claude/pricing , `/models/overview`. `claude-haiku-5-5`: $0.10 input and $0.50 output per million tokens; Batch API half; cache read $0.01. `claude-sonnet-5-5`: $2 and $10.
- Images cost `ceil(width/28) x ceil(height/28)` tokens (1000x1000 px is about 1,296). Max 8000x8000 px and 10 MB.
- Structured outputs via `output_config.format = {type: "json_schema", schema}` are supported on both models. Batch API compatibility with structured outputs UNVERIFIED.
- Haiku 5.5 may produce up to about 30% more tokens for the same text; measure with token counting. Thinking tokens bill as output, so set effort explicitly.

| Cost per 1,000 listings (Haiku 5.5) | Standard | Batch |
|---|---|---|
| Text (1,800 in, 300 out) | $0.33 | $0.165 |
| Floorplan vision (1,600 in, 150 out) | $0.235 | $0.1175 |
| Both | $0.565 | $0.2825 |

Up to about $0.73 per 1,000 for both passes standard if the tokenizer inflation is the full 30%. Sonnet 5.5 for both passes: about $11.30 standard.

## 8. Reference product

GeoGlider (https://www.geoglider.com): location filters for commute (TravelTime), crime (Police.uk), amenities, schools, capital growth and yield; property filters for budget, square footage, parking and renovation; EPC and square footage data; saved and hidden entries and alerts. No API or export mentioned (UNVERIFIED beyond that).

## 9. Items I could not verify

TfL licence full text and any storage clause; TfL over-limit status code; Rightmove borough region ids (not needed with a polygon); OpenRent page data format and API existence; Zoopla and OnTheMarket robots.txt in full; Ofcom licence and column names; EPC JSON field list, per-authority downloads and cost; Met police monthly file size; flood and noise download formats; LAEI grid CRS; whether structured outputs work with the Batch API; whether OS downloads need a key; London public transport coverage on TravelTime.
