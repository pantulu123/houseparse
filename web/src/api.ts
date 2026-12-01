import type {
  Feature, Filters, ListingDetail, ListingState, Meta, SavedFilter, SavedSpec,
  SearchRequest, SearchResponse, VisitResponse, Settings, JobStatus,
} from './types';
import { mockApi } from './mock';

export const MOCK = new URLSearchParams(location.search).get('mock') === '1';

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let text = '';
    try {
      text = await res.text();
      const j = JSON.parse(text);
      if (j && j.detail) text = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail);
    } catch { /* keep raw text */ }
    throw new Error(`${method} ${path} failed (${res.status})${text ? ': ' + text : ''}`);
  }
  return (await res.json()) as T;
}

const real = {
  meta: () => req<Meta>('GET', '/api/meta'),
  features: () => req<Feature[]>('GET', '/api/features'),
  defaultFilters: () => req<Filters>('GET', '/api/default-filters'),
  search: (r: SearchRequest) => req<SearchResponse>('POST', '/api/search', r),
  listing: (id: number) => req<ListingDetail>('GET', `/api/listings/${id}`),
  setState: (id: number, patch: Partial<ListingState>) =>
    req<ListingState>('POST', `/api/listings/${id}/state`, patch),
  savedFilters: () => req<SavedFilter[]>('GET', '/api/saved-filters'),
  saveFilter: (name: string, spec: SavedSpec) =>
    req<SavedFilter>('POST', '/api/saved-filters', { name, spec }),
  deleteFilter: (id: number) => req<{ ok: boolean }>('DELETE', `/api/saved-filters/${id}`),
  visit: () => req<VisitResponse>('POST', '/api/visit'),
  settings: () => req<Settings>('GET', '/api/settings'),
  saveSettings: (s: Settings) => req<Settings>('PUT', '/api/settings', s),
  saveTflKey: (key: string) => req<{ tfl_key_set: boolean }>('PUT', '/api/settings/tfl-key', { key }),
  startJob: (crawl: boolean) => req<JobStatus>('POST', `/api/jobs/refresh?crawl=${crawl}`),
  job: () => req<JobStatus>('GET', '/api/jobs/current'),
  exportCsv: async (r: SearchRequest): Promise<Blob> => {
    const res = await fetch('/api/export.csv', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(r),
    });
    if (!res.ok) throw new Error(`Export failed (${res.status}): ${await res.text()}`);
    return res.blob();
  },
};

export type Api = typeof real;
export const api: Api = MOCK ? (mockApi as Api) : real;
