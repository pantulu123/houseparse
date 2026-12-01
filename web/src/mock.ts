// Dev-only mock, active only with ?mock=1. Entirely synthetic data and invented addresses.
import type {
  Confidence, Feature, Filters, ListingDetail, ListingRow, ListingState, Meta, SavedFilter,
  SavedSpec, SearchRequest, SearchResponse, Value, VisitResponse,
} from './types';

let seed = 42;
const rnd = () => ((seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296);
const pick = <T,>(a: T[]) => a[Math.floor(rnd() * a.length)];

const FURN = ['furnished', 'unfurnished', 'part-furnished'];
interface Raw { row: ListingRow }

const N = 140;
const states = new Map<number, ListingState>();
const raws: Raw[] = [];
for (let i = 1; i <= N; i++) {
  const lat = 51.43 + rnd() * 0.14, lon = -0.25 + rnd() * 0.25;
  const beds = Math.floor(rnd() * 3);
  const rent = Math.round((1100 + beds * 450 + rnd() * 900) / 25) * 25;
  const known = (p: number) => rnd() < p;
  const values: Record<string, Value> = {
    rent_pcm: rent, bedrooms: beds, bathrooms: 1 + (rnd() < 0.2 ? 1 : 0),
    size_sqm: known(0.7) ? Math.round(30 + beds * 15 + rnd() * 25) : null,
    furnished: known(0.8) ? pick(FURN) : null,
    garden: known(0.8) ? rnd() < 0.25 : null,
    price_dropped: rnd() < 0.12,
    commute_work_min: known(0.9) ? Math.round(15 + rnd() * 55) : null,
    station_walk_min: Math.round(2 + rnd() * 18),
    supermarket_m: Math.round(100 + rnd() * 1200),
  };
  const conf: Record<string, Confidence> = {};
  for (const k of Object.keys(values)) {
    conf[k] = values[k] === null ? 'unknown' : k === 'size_sqm' && rnd() < 0.4 ? 'estimated' : 'exact';
  }
  const state: ListingState = { shortlisted: false, hidden: false, status: null, note: null };
  states.set(i, state);
  raws.push({
    row: {
      id: i, lat, lon, title: `${beds === 0 ? 'Studio' : beds + ' bed flat'}, Example Road ${i}`,
      address: `${i} Example Road, Testville`, url: 'https://example.invalid/listing/' + i, portal: 'mock',
      thumbnail: null, first_seen: new Date(Date.now() - rnd() * 40 * 86400000).toISOString(),
      is_new: false, state, score: null, score_breakdown: [], values, conf,
    },
  });
}

const F = (key: string, label: string, group: Feature['group'], kind: Feature['kind'], unit: string,
  better: Feature['better'], decimals: number, column: boolean, extra: Partial<Feature> = {}): Feature => {
  const vals = raws.map((r) => r.row.values[key]).filter((v) => v !== null && v !== undefined);
  const nums = vals.filter((v): v is number => typeof v === 'number');
  const cats: Record<string, number> = {};
  vals.forEach((v) => { cats[String(v)] = (cats[String(v)] ?? 0) + 1; });
  return {
    key, label, group, kind, unit, better, decimals, column, base: group === 'Basics', values: [], help: label + ' (mock)',
    stats: { min: nums.length ? Math.min(...nums) : null, max: nums.length ? Math.max(...nums) : null,
      known: vals.length, total: N, categories: kind === 'num' ? {} : cats },
    ...extra,
  };
};

const features: Feature[] = [
  F('rent_pcm', 'Rent', 'Basics', 'num', '£', 'low', 0, true),
  F('bedrooms', 'Bedrooms', 'Basics', 'num', '', null, 0, true),
  F('bathrooms', 'Bathrooms', 'Basics', 'num', '', 'high', 0, true),
  F('price_dropped', 'Price reduced', 'Basics', 'bool', '', null, 0, false),
  F('commute_work_min', 'Commute to Work', 'Commute', 'num', 'min', 'low', 0, true),
  F('size_sqm', 'Floor area', 'Flat', 'num', 'm²', 'high', 0, true),
  F('furnished', 'Furnishing', 'Flat', 'cat', '', null, 0, false, { values: FURN }),
  F('garden', 'Garden', 'Flat', 'bool', '', null, 0, false),
  F('station_walk_min', 'Station walk', 'Area', 'num', 'min', 'low', 0, true),
  F('supermarket_m', 'Nearest supermarket', 'Amenities', 'num', 'm', 'low', 0, false),
];

const defaults: Filters = {
  rent_pcm: { mode: 'hard', min: null, max: 2600, missing: 'include' },
  bedrooms: { mode: 'hard', min: 1, max: null, missing: 'include' },
  commute_work_min: { mode: 'soft', min: null, max: null, missing: 'include', weight: 7 },
  size_sqm: { mode: 'soft', min: null, max: null, missing: 'include', weight: 4 },
};

const meta: Meta = {
  criteria: {},
  destinations: [{ key: 'work', name: 'Work (mock)', lat: 51.515, lon: -0.09, arrive_by: '09:00', max_minutes: 45 }],
  search_polygon: [[-0.26, 51.42], [-0.0, 51.42], [-0.0, 51.58], [-0.26, 51.58], [-0.26, 51.42]],
  last_crawl: new Date().toISOString(), previous_visit: new Date(Date.now() - 7 * 86400000).toISOString(),
  counts: { active: N, total: N, hidden: 0, shortlisted: 0 }, attribution: ['Mock data'],
};

function inPoly(x: number, y: number, ring: [number, number][]): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

function search(r: SearchRequest): SearchResponse {
  let rows = raws.map((x) => ({ ...x.row, state: states.get(x.row.id)! }));
  rows = rows.filter((row) => {
    if (!r.include_hidden && row.state.hidden) return false;
    if (r.only_shortlisted && !row.state.shortlisted) return false;
    if (r.polygon && r.polygon.length > 2 && row.lat !== null && row.lon !== null && !inPoly(row.lon, row.lat, r.polygon)) return false;
    for (const [k, f] of Object.entries(r.filters)) {
      if (f.mode !== 'hard') continue;
      const v = row.values[k];
      if (v === null || v === undefined) {
        if (f.missing === 'exclude') return false;
        continue;
      }
      if (f.missing === 'only') return false;
      if (typeof v === 'number') {
        if (f.min != null && v < f.min) return false;
        if (f.max != null && v > f.max) return false;
      } else if (f.values && f.values.length && !f.values.includes(String(v))) return false;
    }
    return true;
  });
  const soft = Object.entries(r.filters).filter(([, f]) => f.mode === 'soft');
  const fByKey = new Map(features.map((f) => [f.key, f]));
  rows = rows.map((row) => {
    if (!soft.length) return { ...row, score: null, score_breakdown: [] };
    let sw = 0, sp = 0;
    const bd = soft.map(([k, f]) => {
      const w = f.weight ?? 5, feat = fByKey.get(k)!, v = row.values[k];
      let p = 0.5;
      if (typeof v === 'number' && feat.stats.min !== null && feat.stats.max !== null && feat.stats.max > feat.stats.min) {
        p = (v - feat.stats.min) / (feat.stats.max - feat.stats.min);
        if (feat.better === 'low') p = 1 - p;
      } else if (typeof v === 'boolean') p = String(v) === (f.values?.[0] ?? 'true') ? 1 : 0;
      sw += w; sp += w * p;
      return { key: k, label: feat.label, weight: w, value: v, points: p };
    });
    return { ...row, score: sw ? (100 * sp) / sw : null, score_breakdown: bd };
  });
  const s = r.sort ?? { key: 'rent_pcm', dir: 'asc' as const };
  const val = (row: ListingRow): number | string => {
    if (s.key === 'score') return row.score ?? -1;
    if (s.key === 'first_seen') return row.first_seen;
    const v = row.values[s.key];
    return v === null || v === undefined ? -Infinity : typeof v === 'boolean' ? Number(v) : v;
  };
  rows.sort((a, b) => (val(a) < val(b) ? -1 : val(a) > val(b) ? 1 : 0) * (s.dir === 'asc' ? 1 : -1));
  const off = r.offset ?? 0, lim = r.limit ?? 50;
  return {
    total: rows.length, items: rows.slice(off, off + lim),
    points: rows.filter((x) => x.lat !== null && x.lon !== null).map((x) => ({
      id: x.id, lat: x.lat as number, lon: x.lon as number, score: x.score,
      rent_pcm: x.values.rent_pcm as number | null,
    })),
  };
}

const delay = <T,>(v: T): Promise<T> => new Promise((res) => setTimeout(() => res(v), 120));
let saved: SavedFilter[] = [];

export const mockApi = {
  meta: () => delay(meta),
  features: () => delay(features),
  defaultFilters: () => delay(defaults),
  search: (r: SearchRequest) => delay(search(r)),
  listing: (id: number): Promise<ListingDetail> => {
    const row = raws.find((x) => x.row.id === id)!.row;
    const d: ListingDetail = {
      id, title: row.title, address: row.address, url: row.url, portal: 'mock', lat: row.lat, lon: row.lon,
      description: 'Bright flat with plenty of light.<br />Close to transport.<br><b>Mock</b> description only.',
      key_features: ['Mock feature one', 'Mock feature two'], images: [], floorplans: [], epc_graphic_url: null,
      sources: [{ portal: 'mock', url: row.url, first_seen: row.first_seen, last_seen: new Date().toISOString(), delisted_at: null }],
      rent_history: [
        { observed_at: row.first_seen, rent_pcm: ((row.values.rent_pcm as number) ?? 0) + 100 },
        { observed_at: new Date().toISOString(), rent_pcm: row.values.rent_pcm as number },
      ],
      enrichments: Object.entries(row.values).map(([k, v]) => {
        const f = features.find((x) => x.key === k);
        return { key: k, label: f?.label ?? k, group: f?.group ?? 'Flat', value: v, source: 'mock', confidence: row.conf[k] ?? 'unknown', as_of: null, detail: k === 'size_sqm' ? { method: 'mock' } : null };
      }),
      stations: [{ name: 'Example Park', kind: 'tube', walk_min: 6, distance_m: 480, lines: ['Central'], zone: 2 }],
      commutes: [{ dest: 'work', mode: 'pt', minutes: row.values.commute_work_min as number, changes: 1, walk_min: 8, modes_used: ['tube', 'walk'], status: 'ok' }],
      state: states.get(id)!,
    };
    return delay(d);
  },
  setState: (id: number, patch: Partial<ListingState>) => {
    const s = { ...states.get(id)!, ...patch };
    states.set(id, s);
    return delay(s);
  },
  savedFilters: () => delay(saved),
  saveFilter: (name: string, spec: SavedSpec) => {
    saved = saved.filter((s) => s.name !== name);
    const f = { id: Date.now(), name, spec, created_at: new Date().toISOString() };
    saved.push(f);
    return delay(f);
  },
  deleteFilter: (id: number) => { saved = saved.filter((s) => s.id !== id); return delay({ ok: true }); },
  visit: (): Promise<VisitResponse> => delay({ previous_visit: meta.previous_visit, now: new Date().toISOString() }),
  settings: () => delay({ max_rent_pcm: 4000, min_bedrooms: 2, max_bedrooms: null, min_bathrooms: 2, exclude_unfurnished: true,
    earliest_move_in: null, search_polygon: null, destinations: [], tfl_key_set: false }),
  saveSettings: (s: unknown) => delay(s),
  saveTflKey: () => delay({ tfl_key_set: true }),
  startJob: () => delay({ state: 'done', kind: 'enrich', started_at: null, finished_at: null, log: ['mock'], error: null, summary: {} }),
  job: () => delay({ state: 'idle', kind: null, started_at: null, finished_at: null, log: [], error: null, summary: {} }),
  exportCsv: (r: SearchRequest) => delay(new Blob(['id,rent\n' + search({ ...r, limit: 9999 }).items.map((i) => `${i.id},${i.values.rent_pcm}`).join('\n')], { type: 'text/csv' })),
};
