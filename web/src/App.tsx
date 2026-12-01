import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from './api';
import type {
  Feature, FilterSetting, Filters, ListingRow, ListingState, LonLat, Meta, SavedFilter,
  SavedSpec, SearchRequest, SearchResponse, SortSpec,
} from './types';
import TopBar from './components/TopBar';
import FilterPanel from './components/FilterPanel';
import MapView from './components/MapView';
import ListingTable from './components/ListingTable';
import DetailDrawer from './components/DetailDrawer';
import { SettingsPanel, UpdateButton } from './components/Controls';

const PAGE = 50;

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [features, setFeatures] = useState<Feature[]>([]);
  const [filters, setFilters] = useState<Filters | null>(null);
  const [polygon, setPolygon] = useState<LonLat[] | null>(null);
  const [drawing, setDrawing] = useState(false);
  const [newSince, setNewSince] = useState(false);
  const [onlyShort, setOnlyShort] = useState(false);
  const [showHidden, setShowHidden] = useState(false);
  const [userSort, setUserSort] = useState<SortSpec | null>(null);
  const [offset, setOffset] = useState(0);
  const [prevVisit, setPrevVisit] = useState<string | null>(null);
  const [saved, setSaved] = useState<SavedFilter[]>([]);
  const [result, setResult] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [showSettings, setShowSettings] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const seq = useRef(0);

  const reloadData = useCallback(async (resetFilters: boolean) => {
    try {
      const [m, f, d] = await Promise.all([api.meta(), api.features(), api.defaultFilters()]);
      setMeta(m); setFeatures(f);
      if (resetFilters) setFilters(d);
      setRefresh((x) => x + 1);
    } catch (e) { setError((e as Error).message); }
  }, []);
  const onJobFinished = useCallback(() => { reloadData(false); }, [reloadData]);

  // initial load
  useEffect(() => {
    (async () => {
      try {
        const [m, f, d, sf] = await Promise.all([api.meta(), api.features(), api.defaultFilters(), api.savedFilters()]);
        setMeta(m); setFeatures(f); setFilters(d); setSaved(sf);
        try {
          const v = await api.visit();
          setPrevVisit(v.previous_visit);
        } catch { setPrevVisit(m.previous_visit); }
      } catch (e) { setError((e as Error).message); }
    })();
  }, []);

  const hasSoft = useMemo(() => !!filters && Object.values(filters).some((f) => f.mode === 'soft'), [filters]);
  const sort: SortSpec = userSort ?? (hasSoft ? { key: 'score', dir: 'desc' } : { key: 'rent_pcm', dir: 'asc' });

  const spec: SavedSpec | null = useMemo(() => filters && ({
    filters, polygon, include_hidden: showHidden, only_shortlisted: onlyShort,
    new_since: newSince ? prevVisit : null, sort,
  }), [filters, polygon, showHidden, onlyShort, newSince, prevVisit, sort.key, sort.dir]); // eslint-disable-line react-hooks/exhaustive-deps

  const request: SearchRequest | null = useMemo(() => spec && { ...spec, offset, limit: PAGE }, [spec, offset]);
  const reqKey = request ? JSON.stringify(request) : '';

  useEffect(() => {
    if (!request) return;
    const mine = ++seq.current;
    setLoading(true);
    const t = setTimeout(async () => {
      try {
        const r = await api.search(request);
        if (mine !== seq.current) return;
        setResult(r); setError(null);
      } catch (e) {
        if (mine === seq.current) setError((e as Error).message);
      } finally {
        if (mine === seq.current) setLoading(false);
      }
    }, 300);
    return () => clearTimeout(t);
  }, [reqKey, refresh]); // eslint-disable-line react-hooks/exhaustive-deps

  const changeFilter = useCallback((key: string, s: FilterSetting) => {
    setFilters((f) => ({ ...(f ?? {}), [key]: s }));
    setOffset(0);
  }, []);

  const resetPage = <T,>(set: (v: T) => void) => (v: T) => { set(v); setOffset(0); };

  const onSort = (key: string) => {
    setOffset(0);
    setUserSort(sort.key === key ? { key, dir: sort.dir === 'asc' ? 'desc' : 'asc' } : { key, dir: key === 'score' ? 'desc' : 'asc' });
  };

  const patchRowState = (id: number, s: ListingState) => {
    setResult((r) => r && { ...r, items: r.items.map((i) => (i.id === id ? { ...i, state: s } : i)) });
    setRefresh((x) => x + 1); // shortlist/hidden toggles change the result set
  };
  const rowAction = async (row: ListingRow, p: Partial<ListingState>) => {
    try { patchRowState(row.id, await api.setState(row.id, p)); } catch (e) { setError((e as Error).message); }
  };

  const doSave = async (name: string) => {
    if (!spec) return;
    try { await api.saveFilter(name, spec); setSaved(await api.savedFilters()); } catch (e) { setError((e as Error).message); }
  };
  const doLoad = (f: SavedFilter) => {
    const s = f.spec;
    setFilters(s.filters ?? {});
    setPolygon(s.polygon ?? null);
    setShowHidden(!!s.include_hidden);
    setOnlyShort(!!s.only_shortlisted);
    setNewSince(!!s.new_since);
    setUserSort(s.sort ?? null);
    setOffset(0);
  };
  const doDelete = async (f: SavedFilter) => {
    try { await api.deleteFilter(f.id); setSaved(await api.savedFilters()); } catch (e) { setError((e as Error).message); }
  };
  const doExport = async () => {
    if (!request) return;
    try {
      const blob = await api.exportCsv(request);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = 'flats-export.csv';
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { setError((e as Error).message); }
  };

  const sortLabel = features.find((f) => f.key === sort.key)?.label ?? (sort.key === 'score' ? 'Score' : sort.key);
  const selRow = result?.items.find((i) => i.id === selected);

  return (
    <div className="app">
      <TopBar
        total={result ? result.total : null} loading={loading}
        newSince={newSince} hasPrevVisit={!!prevVisit} onNewSince={resetPage(setNewSince)}
        shortlisted={onlyShort} onShortlisted={resetPage(setOnlyShort)}
        showHidden={showHidden} onShowHidden={resetPage(setShowHidden)}
        saved={saved} onSave={doSave} onLoad={doLoad} onDelete={doDelete} onExport={doExport}
        sort={sort} sortLabel={sortLabel}
      >
        <UpdateButton onFinished={onJobFinished} />
        <button type="button" onClick={() => setShowSettings(true)}>Settings</button>
      </TopBar>
      {showSettings && (
        <SettingsPanel drawnPolygon={polygon} onClose={() => setShowSettings(false)}
          onSaved={(areaChanged) => {
            setShowSettings(false);
            reloadData(true);
            setNotice(areaChanged
              ? 'Settings saved. Press "Update listings" to fetch listings for the new search area.'
              : 'Settings saved. Press "Recalculate" to update commute times, or "Update listings" to fetch new listings.');
          }} />
      )}
      {notice && (
        <div className="banner info"><span>{notice}</span><button type="button" onClick={() => setNotice(null)}>×</button></div>
      )}
      {meta && meta.counts.total === 0 && (
        <div className="banner info"><span>No listings yet. Open <b>Settings</b> to set your criteria, office postcode and
          search area (draw it on the map first), then press <b>Update listings</b>. The first update takes about 30 to 40 minutes.</span></div>
      )}
      {error && (
        <div className="banner error">
          <span>{error}</span><button type="button" onClick={() => setError(null)}>×</button>
        </div>
      )}
      <div className="cols">
        {filters ? (
          <FilterPanel features={features} filters={filters} onChange={changeFilter}
            drawing={drawing} hasPolygon={!!polygon}
            onDraw={() => setDrawing(true)} onClearArea={() => { setPolygon(null); setOffset(0); }} />
        ) : <aside className="filters"><p className="muted pad">{error ? '' : 'Loading…'}</p></aside>}
        <main className="center">
          {meta ? (
            <MapView
              points={result?.points ?? []} selectedId={selected} onSelect={setSelected}
              searchPolygon={meta.search_polygon} destinations={meta.destinations}
              polygon={polygon} drawing={drawing}
              onDrawDone={(ring) => { setDrawing(false); if (ring) { setPolygon(ring); setOffset(0); } }}
            />
          ) : <div className="mapwrap" />}
        </main>
        <section className="right">
          <ListingTable
            features={features} items={result?.items ?? []} total={result?.total ?? 0}
            offset={offset} limit={PAGE} loading={loading} sort={sort} onSort={onSort}
            selectedId={selected} onSelect={setSelected}
            onShortlist={(r) => rowAction(r, { shortlisted: !r.state.shortlisted })}
            onHide={(r) => rowAction(r, { hidden: !r.state.hidden })}
            onPage={setOffset}
          />
          {selected !== null && (
            <DetailDrawer key={selected} id={selected} row={selRow} destinations={meta?.destinations ?? []} features={features}
              onClose={() => setSelected(null)} onState={patchRowState} />
          )}
        </section>
      </div>
    </div>
  );
}
