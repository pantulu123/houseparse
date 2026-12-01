export type Kind = 'num' | 'bool' | 'cat';
export type Confidence = 'exact' | 'estimated' | 'unknown';
export type Group = 'Basics' | 'Commute' | 'Flat' | 'Area' | 'Amenities';
export type Mode = 'hard' | 'soft' | 'off';
export type Missing = 'include' | 'exclude' | 'only';
export type Status = 'contacted' | 'viewed' | 'rejected';
export type LonLat = [number, number];

export interface Feature {
  key: string;
  label: string;
  group: Group;
  kind: Kind;
  unit: string;
  better: 'high' | 'low' | null;
  decimals: number;
  column: boolean;
  base: boolean;
  values: string[];
  help: string;
  stats: {
    min: number | null;
    max: number | null;
    known: number;
    total: number;
    categories: Record<string, number>;
  };
}

export interface FilterSetting {
  mode: Mode;
  min?: number | null;
  max?: number | null;
  values?: string[];
  missing: Missing;
  weight?: number;
}

export type Filters = Record<string, FilterSetting>;

export interface SortSpec {
  key: string;
  dir: 'asc' | 'desc';
}

export interface SearchRequest {
  filters: Filters;
  polygon?: LonLat[] | null;
  include_hidden?: boolean;
  only_shortlisted?: boolean;
  new_since?: string | null;
  include_delisted?: boolean;
  sort?: SortSpec;
  offset?: number;
  limit?: number;
}

export type SavedSpec = Omit<SearchRequest, 'offset' | 'limit'>;

export interface ListingState {
  shortlisted: boolean;
  hidden: boolean;
  status: Status | null;
  note: string | null;
}

export interface ScoreItem {
  key: string;
  label: string;
  weight: number;
  value: unknown;
  points: number;
}

export type Value = number | string | boolean | null;

export interface ListingRow {
  id: number;
  lat: number | null;
  lon: number | null;
  title: string;
  address: string;
  url: string;
  portal: string;
  thumbnail: string | null;
  first_seen: string;
  is_new: boolean;
  state: ListingState;
  score: number | null;
  score_breakdown: ScoreItem[];
  values: Record<string, Value>;
  conf: Record<string, Confidence>;
}

export interface MapPoint {
  id: number;
  lat: number;
  lon: number;
  score: number | null;
  rent_pcm: number | null;
}

export interface SearchResponse {
  total: number;
  items: ListingRow[];
  points: MapPoint[];
}

export interface Destination {
  key: string;
  name: string;
  lat: number;
  lon: number;
  arrive_by: string;
  max_minutes: number;
}

export interface Meta {
  criteria: unknown;
  destinations: Destination[];
  search_polygon: LonLat[] | null;
  last_crawl: string | null;
  previous_visit: string | null;
  counts: { active: number; total: number; hidden: number; shortlisted: number };
  attribution: string[];
}

export interface Source {
  portal: string;
  url: string;
  first_seen: string;
  last_seen: string;
  delisted_at: string | null;
}

export interface Enrichment {
  key: string;
  label: string;
  group: string;
  value: unknown;
  source: string;
  confidence: Confidence;
  as_of: string | null;
  detail: unknown;
}

export interface Station {
  name: string;
  kind: string;
  walk_min: number | null;
  distance_m: number | null;
  lines: string[];
  zone: string | number | null;
}

export interface Commute {
  dest: string;
  mode: string;
  minutes: number | null;
  changes: number | null;
  walk_min: number | null;
  modes_used: string[] | string | null;
  status: string | null;
}

export interface ListingDetail {
  id: number;
  title: string;
  address: string;
  url: string;
  portal: string;
  lat: number | null;
  lon: number | null;
  first_seen?: string;
  last_seen?: string;
  description: string | null;
  key_features: string[];
  images: string[];
  floorplans: string[];
  epc_graphic_url: string | null;
  sources: Source[];
  rent_history: { observed_at: string; rent_pcm: number | null }[];
  enrichments: Enrichment[];
  stations: Station[];
  commutes: Commute[];
  state: ListingState;
  [k: string]: unknown;
}

export interface SavedFilter {
  id: number;
  name: string;
  spec: SavedSpec;
  created_at: string;
}

export interface VisitResponse {
  previous_visit: string | null;
  now: string;
}

export interface DestinationSetting {
  name: string; postcode: string | null; address?: string | null; lat: number | null; lon: number | null;
  arrive_by: string; max_minutes_door_to_door: number | null;
}

export interface Settings {
  max_rent_pcm: number | null; min_bedrooms: number | null; max_bedrooms: number | null; min_bathrooms: number | null;
  exclude_unfurnished: boolean; earliest_move_in: string | null; search_polygon: LonLat[] | null;
  destinations: DestinationSetting[]; tfl_key_set?: boolean;
}

export interface JobStatus {
  state: 'idle' | 'running' | 'done' | 'failed' | 'blocked'; kind: string | null;
  started_at: string | null; finished_at: string | null; log: string[]; error: string | null;
  summary: Record<string, unknown>;
}
