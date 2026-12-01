-- London rental flat aggregator: SQLite schema (applied by flats.db on first connect)
-- Filter spec (saved_filters.spec_json, also sent by the UI), per feature:
--   {mode: 'hard'|'soft'|'off', min, max, values[], missing: 'include'|'exclude'|'only', weight}
PRAGMA foreign_keys = ON;

-- Crawl bookkeeping --------------------------------------------------------
CREATE TABLE IF NOT EXISTS crawl_runs (
  id INTEGER PRIMARY KEY, portal TEXT NOT NULL,
  started_at TEXT NOT NULL, finished_at TEXT,
  status TEXT NOT NULL CHECK (status IN ('running','ok','aborted','blocked')),
  search_pages INTEGER DEFAULT 0, detail_pages INTEGER DEFAULT 0,
  new_listings INTEGER DEFAULT 0, changed_listings INTEGER DEFAULT 0,
  delisted INTEGER DEFAULT 0, notes TEXT
);
CREATE TABLE IF NOT EXISTS adapter_state (
  portal TEXT PRIMARY KEY, blocked INTEGER NOT NULL DEFAULT 0,
  blocked_at TEXT, block_evidence_path TEXT, terms_ack_at TEXT
);
CREATE TABLE IF NOT EXISTS raw_responses (          -- index of cache/raw files
  id INTEGER PRIMARY KEY, portal TEXT NOT NULL, url TEXT NOT NULL,
  fetched_at TEXT NOT NULL, status INTEGER NOT NULL, path TEXT NOT NULL,
  sha256 TEXT NOT NULL, run_id INTEGER REFERENCES crawl_runs(id)
);
CREATE INDEX IF NOT EXISTS ix_raw_url ON raw_responses(url, fetched_at);

-- Canonical listing (one per flat) -----------------------------------------
CREATE TABLE IF NOT EXISTS listings (
  id INTEGER PRIMARY KEY,
  title TEXT, address TEXT, lat REAL, lon REAL, postcode TEXT, outcode TEXT,
  lsoa21 TEXT, borough TEXT, ward TEXT,
  rent_pcm INTEGER, deposit INTEGER, bedrooms INTEGER, bathrooms INTEGER,
  property_type TEXT, furnished TEXT, available_from TEXT, min_tenancy_months INTEGER,
  agent TEXT, first_listed TEXT, description TEXT,
  key_features_json TEXT, image_urls_json TEXT, floorplan_urls_json TEXT, epc_graphic_url TEXT,
  first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, delisted_at TEXT,
  days_on_market INTEGER, price_dropped INTEGER DEFAULT 0, content_hash TEXT,
  let_type TEXT, portal_updated_at TEXT, detail_fetched_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_listings_geo ON listings(lat, lon);
CREATE INDEX IF NOT EXISTS ix_listings_active ON listings(delisted_at, rent_pcm);

-- Per-portal record (many per canonical listing after Phase 4 de-dup) ------
CREATE TABLE IF NOT EXISTS source_listings (
  id INTEGER PRIMARY KEY,
  listing_id INTEGER NOT NULL REFERENCES listings(id),
  portal TEXT NOT NULL, portal_listing_id TEXT NOT NULL, url TEXT NOT NULL,
  first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, delisted_at TEXT,
  change_key TEXT,                    -- from search card: price + update stamp
  raw_payload_json TEXT,              -- parsed structured payload as received
  raw_response_id INTEGER REFERENCES raw_responses(id),
  UNIQUE (portal, portal_listing_id)
);
CREATE TABLE IF NOT EXISTS rent_history (
  id INTEGER PRIMARY KEY, listing_id INTEGER NOT NULL REFERENCES listings(id),
  source_listing_id INTEGER REFERENCES source_listings(id),
  observed_at TEXT NOT NULL, rent_pcm INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS dedupe_links (           -- Phase 4
  listing_id INTEGER NOT NULL, merged_listing_id INTEGER NOT NULL,
  score REAL, signals_json TEXT, decided_by TEXT, PRIMARY KEY (listing_id, merged_listing_id)
);

-- Enrichment with provenance -------------------------------------------------
CREATE TABLE IF NOT EXISTS enrichments (
  listing_id INTEGER NOT NULL REFERENCES listings(id),
  feature_key TEXT NOT NULL,          -- must exist in features.py registry
  value_num REAL, value_text TEXT, value_bool INTEGER,
  percentile REAL,                    -- vs all London, where applicable
  source TEXT NOT NULL,               -- e.g. 'rightmove:struct','regex:description','tfl:journey','defra:r4','llm:haiku-5-5'
  confidence TEXT NOT NULL CHECK (confidence IN ('exact','estimated','unknown')),
  as_of TEXT NOT NULL, detail_json TEXT,
  PRIMARY KEY (listing_id, feature_key)
);
-- listing_features is not declared here: `flats enrich` rebuilds it with one column per
-- feature in features.py (plus <key>__conf), so it always matches the registry.

-- Commute -----------------------------------------------------------------
CREATE TABLE IF NOT EXISTS commute_cache (
  cell_e INTEGER NOT NULL, cell_n INTEGER NOT NULL,      -- 100 m British National Grid cell
  dest_name TEXT NOT NULL, mode_set TEXT NOT NULL, ref_date TEXT NOT NULL, arrive_by TEXT NOT NULL,
  total_min INTEGER, changes INTEGER, walk_start_min INTEGER, walk_end_min INTEGER,
  modes_used TEXT, fare_pence INTEGER, status TEXT NOT NULL,   -- ok | no_route | disambiguation | error
  fetched_at TEXT NOT NULL, raw_json TEXT,
  PRIMARY KEY (cell_e, cell_n, dest_name, mode_set, ref_date, arrive_by)
);
CREATE TABLE IF NOT EXISTS stations (
  id TEXT PRIMARY KEY,                 -- NaPTAN id
  name TEXT, lat REAL, lon REAL, kind TEXT CHECK (kind IN ('tube','overground','elizabeth','dlr','national_rail')),
  lines_json TEXT, zone TEXT, source TEXT
);
CREATE TABLE IF NOT EXISTS listing_stations (
  listing_id INTEGER NOT NULL REFERENCES listings(id), station_id TEXT NOT NULL REFERENCES stations(id),
  kind TEXT NOT NULL, walk_min REAL NOT NULL, rank INTEGER NOT NULL,
  PRIMARY KEY (listing_id, kind, rank)
);

-- Area and amenity reference data -----------------------------------------
CREATE TABLE IF NOT EXISTS area_metrics (           -- evaluated at every London LSOA centroid
  lsoa21 TEXT NOT NULL, metric TEXT NOT NULL, value REAL, percentile REAL, source TEXT, as_of TEXT,
  PRIMARY KEY (lsoa21, metric)
);
CREATE TABLE IF NOT EXISTS metric_distributions (   -- sorted sample for percentile lookup
  metric TEXT PRIMARY KEY, n INTEGER, quantiles_json TEXT, built_at TEXT
);
CREATE TABLE IF NOT EXISTS lsoa_vibe (
  lsoa21 TEXT PRIMARY KEY, high_street REAL, nightlife REAL, quiet REAL, green REAL,
  median_age REAL, private_renter_share REAL, tags_json TEXT, inputs_json TEXT
);
CREATE TABLE IF NOT EXISTS rent_benchmarks (
  area_code TEXT NOT NULL, area_name TEXT, bedrooms TEXT NOT NULL,
  median REAL, lower_q REAL, upper_q REAL, as_of TEXT, PRIMARY KEY (area_code, bedrooms)
);
CREATE TABLE IF NOT EXISTS custom_poi_matches (     -- 'must be near' points from config.yaml
  listing_id INTEGER NOT NULL, poi_key TEXT NOT NULL, name TEXT, brand TEXT,
  distance_m REAL, walk_min REAL, PRIMARY KEY (listing_id, poi_key)
);

-- EPC and LLM -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS epc_matches (
  listing_id INTEGER PRIMARY KEY REFERENCES listings(id),
  candidate_count INTEGER, certificate_no TEXT, band TEXT, floor_area_sqm REAL,
  heating TEXT, floor_level TEXT, flat_storey_count INTEGER, lodged TEXT, match_basis_json TEXT
);
CREATE TABLE IF NOT EXISTS llm_cache (
  content_hash TEXT NOT NULL, task TEXT NOT NULL CHECK (task IN ('text','floorplan')),
  model TEXT NOT NULL, result_json TEXT NOT NULL, input_tokens INTEGER, output_tokens INTEGER,
  created_at TEXT NOT NULL, PRIMARY KEY (content_hash, task, model)
);

-- User state (survives crawls) --------------------------------------------
CREATE TABLE IF NOT EXISTS listing_state (
  listing_id INTEGER PRIMARY KEY REFERENCES listings(id),
  shortlisted INTEGER DEFAULT 0, hidden INTEGER DEFAULT 0,
  status TEXT CHECK (status IN ('contacted','viewed','rejected') OR status IS NULL),
  note TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS saved_filters (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, spec_json TEXT NOT NULL, created_at TEXT
);
CREATE TABLE IF NOT EXISTS visits (id INTEGER PRIMARY KEY, visited_at TEXT NOT NULL);
