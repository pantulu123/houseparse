# HTTP API (FastAPI, served on 127.0.0.1)

All JSON. The UI is built from `/api/features`; nothing about individual filters is hard-coded in the frontend.

## Types

```ts
type Kind = 'num' | 'bool' | 'cat';
type Confidence = 'exact' | 'estimated' | 'unknown';

interface Feature {
  key: string; label: string;
  group: 'Basics' | 'Commute' | 'Flat' | 'Area' | 'Amenities';
  kind: Kind; unit: string; better: 'high' | 'low' | null; decimals: number;
  column: boolean;          // show as a table column by default
  base: boolean; values: string[]; help: string;
  stats: { min: number | null; max: number | null; known: number; total: number;
           categories: Record<string, number> };   // counts for cat/bool ("true"/"false")
}

interface FilterSetting {
  mode: 'hard' | 'soft' | 'off';
  min?: number | null; max?: number | null;     // num
  values?: string[];                             // cat: allowed values; bool: ['true'] or ['false']
  missing: 'include' | 'exclude' | 'only';       // how unknown values are treated (hard mode)
  weight?: number;                               // soft mode, 0..10, default 5
}

interface SearchRequest {
  filters: Record<string, FilterSetting>;
  polygon?: [number, number][] | null;           // [lon, lat] ring drawn on the map
  include_hidden?: boolean;                       // default false
  only_shortlisted?: boolean;
  new_since?: string | null;                      // ISO timestamp: only listings first seen after it
  include_delisted?: boolean;                     // default false
  sort?: { key: string; dir: 'asc' | 'desc' };    // key is a feature key or 'score' or 'first_seen'
  offset?: number; limit?: number;                // default 0 / 50
}

interface ListingRow {
  id: number; lat: number | null; lon: number | null;
  title: string; address: string; url: string; portal: string; thumbnail: string | null;
  first_seen: string; is_new: boolean;            // is_new: first seen after SearchRequest.new_since
  state: { shortlisted: boolean; hidden: boolean; status: 'contacted' | 'viewed' | 'rejected' | null; note: string | null };
  score: number | null;                           // 0..100, null when no soft criteria
  score_breakdown: { key: string; label: string; weight: number; value: unknown; points: number }[];  // points 0..1
  values: Record<string, number | string | boolean | null>;
  conf: Record<string, Confidence>;
}

interface SearchResponse {
  total: number;
  items: ListingRow[];                            // the requested page
  points: { id: number; lat: number; lon: number; score: number | null; rent_pcm: number | null }[];  // every match, for the map
}
```

## Endpoints

| Method | Path | Body / query | Returns |
|---|---|---|---|
| GET | `/api/meta` | | `{criteria, destinations: [{key,name,lat,lon,arrive_by,max_minutes}], search_polygon: [lon,lat][] \| null, last_crawl, previous_visit, counts: {active,total,hidden,shortlisted}, attribution: string[]}` |
| GET | `/api/features` | | `Feature[]` |
| GET | `/api/default-filters` | | `Record<string, FilterSetting>` built from config criteria |
| POST | `/api/search` | `SearchRequest` | `SearchResponse` |
| GET | `/api/listings/{id}` | | detail: listing fields + `description, key_features[], images[], floorplans[], epc_graphic_url, sources[{portal,url,first_seen,last_seen,delisted_at}], rent_history[{observed_at,rent_pcm}], enrichments[{key,label,group,value,source,confidence,as_of,detail}], stations[{name,kind,walk_min,distance_m,lines[],zone}], commutes[{dest,mode,minutes,changes,walk_min,modes_used,status}], state` |
| POST | `/api/listings/{id}/state` | partial `{shortlisted?, hidden?, status?, note?}` | state |
| GET | `/api/saved-filters` | | `[{id,name,spec,created_at}]` where spec is a SearchRequest without paging |
| POST | `/api/saved-filters` | `{name, spec}` | saved filter (upsert by name) |
| DELETE | `/api/saved-filters/{id}` | | `{ok:true}` |
| POST | `/api/visit` | | `{previous_visit, now}`; UI calls once on load |
| POST | `/api/export.csv` | `SearchRequest` (paging ignored) | `text/csv` of all matches |
| POST | `/api/calc/commute` | `{lat, lon}` | `{[destKey]: {pt_min, pt_changes, pt_walk_min, cycle_min, walk_min}}` live TfL (cached by 100 m cell) |
| GET | `/api/settings` | | criteria, `search_polygon`, `destinations[{name,postcode,lat,lon,arrive_by,max_minutes_door_to_door}]`, `tfl_key_set` |
| PUT | `/api/settings` | same shape | writes `config.yaml` (postcodes geocoded via postcodes.io) and rebuilds the app |
| PUT | `/api/settings/tfl-key` | `{key}` | writes `TFL_APP_KEY` to `.env` |
| POST | `/api/jobs/refresh` | `?crawl=true\|false` | starts crawl + enrich (or enrich only) in the background; 409 if one is running |
| GET | `/api/jobs/current` | | `{state: idle\|running\|done\|failed\|blocked, kind, started_at, finished_at, log[], summary, error}` |
| GET | `/api/calc/stations` | `?lat&lon` | nearest stations with lines, zone, walking minutes |

Scoring: for every feature in `soft` mode, each listing gets `points` in 0..1 (numeric: percentile rank among the hard-filtered set in the "better" direction, or 1/0 inside/outside the [min,max] band when a band is set; bool: 1 if value matches preferred, 0 otherwise; cat: 1 if in `values`). Unknown values score 0.5. `score = 100 * Σ(weight·points) / Σweight`.
