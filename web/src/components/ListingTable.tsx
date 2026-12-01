import { useEffect, useMemo, useRef, useState } from 'react';
import type { Feature, ListingRow, SortSpec } from '../types';
import { fmtMoney, fmtValue } from '../format';

export const FIXED_KEYS = { rent: 'rent_pcm', beds: 'bedrooms', baths: 'bathrooms' };
const SKIP_DEFAULT = new Set(['rent_pcm', 'rent', 'bedrooms', 'bathrooms']);
const LS_KEY = 'houseparse.columns';

function loadCols(): string[] | null {
  try {
    const raw = localStorage.getItem(LS_KEY);
    if (!raw) return null;
    const v = JSON.parse(raw);
    return Array.isArray(v) ? v.filter((x) => typeof x === 'string') : null;
  } catch { return null; }
}
function saveCols(c: string[]) {
  try { localStorage.setItem(LS_KEY, JSON.stringify(c)); } catch { /* ignore */ }
}

interface Props {
  features: Feature[];
  items: ListingRow[];
  total: number;
  offset: number;
  limit: number;
  loading: boolean;
  sort: SortSpec;
  onSort: (key: string) => void;
  selectedId: number | null;
  onSelect: (id: number) => void;
  onShortlist: (row: ListingRow) => void;
  onHide: (row: ListingRow) => void;
  onPage: (offset: number) => void;
}

function Cell({ f, row }: { f: Feature | undefined; row: ListingRow }) {
  if (!f) return <td className="muted">–</td>;
  const v = row.values[f.key];
  const conf = row.conf[f.key];
  const unknown = v === null || v === undefined || conf === 'unknown';
  if (unknown) return <td className="num muted">–</td>;
  const est = conf === 'estimated';
  const cls = (f.kind === 'num' ? 'num' : '') + (est ? ' est' : '') + (typeof v === 'boolean' ? ' bool' : '');
  return <td className={cls} title={est ? 'estimated' : undefined}>{est && <span className="approx">≈</span>}{fmtValue(f, v)}</td>;
}

export default function ListingTable(p: Props) {
  const [cols, setCols] = useState<string[] | null>(loadCols);
  const [pickerOpen, setPickerOpen] = useState(false);
  const pickerRef = useRef<HTMLDivElement>(null);
  const byKey = useMemo(() => new Map(p.features.map((f) => [f.key, f])), [p.features]);

  const defaultCols = useMemo(
    () => p.features.filter((f) => f.column && !SKIP_DEFAULT.has(f.key)).map((f) => f.key), [p.features]);
  const activeCols = (cols ?? defaultCols).filter((k) => byKey.has(k));

  useEffect(() => {
    if (!pickerOpen) return;
    const h = (e: MouseEvent) => { if (!pickerRef.current?.contains(e.target as Node)) setPickerOpen(false); };
    document.addEventListener('mousedown', h);
    return () => document.removeEventListener('mousedown', h);
  }, [pickerOpen]);

  const toggleCol = (k: string) => {
    const cur = cols ?? defaultCols;
    const next = cur.includes(k) ? cur.filter((x) => x !== k) : [...cur, k];
    setCols(next);
    saveCols(next);
  };

  const th = (key: string, label: string, cls = '') => (
    <th key={key} className={'sortable ' + cls} onClick={() => p.onSort(key)}>
      {label}{p.sort.key === key && <span className="arrow">{p.sort.dir === 'asc' ? ' ▲' : ' ▼'}</span>}
    </th>
  );

  const page = Math.floor(p.offset / p.limit) + 1;
  const pages = Math.max(1, Math.ceil(p.total / p.limit));

  return (
    <div className="ltable">
      <div className="ltable-bar">
        <span className="muted">{p.total === 0 ? '0' : `${p.offset + 1}–${Math.min(p.offset + p.limit, p.total)}`} of {p.total}</span>
        <div className="spacer" />
        <div className="picker" ref={pickerRef}>
          <button type="button" onClick={() => setPickerOpen(!pickerOpen)}>Columns ▾</button>
          {pickerOpen && (
            <div className="picker-menu">
              {p.features.map((f) => (
                <label key={f.key}>
                  <input type="checkbox" checked={activeCols.includes(f.key)} onChange={() => toggleCol(f.key)} /> {f.label}
                </label>
              ))}
              <button type="button" onClick={() => { setCols(null); saveCols([]); try { localStorage.removeItem(LS_KEY); } catch { /* ignore */ } }}>Reset</button>
            </div>
          )}
        </div>
      </div>
      <div className={'ltable-scroll' + (p.loading ? ' dim' : '')}>
        <table>
          <thead>
            <tr>
              <th className="thumbcol" />
              {th(FIXED_KEYS.rent, 'Rent', 'num')}
              {th(FIXED_KEYS.beds, 'Beds', 'num')}
              {th(FIXED_KEYS.baths, 'Baths', 'num')}
              {th('score', 'Score', 'num')}
              {activeCols.map((k) => th(k, byKey.get(k)!.label, byKey.get(k)!.kind === 'num' ? 'num' : ''))}
              <th className="actcol" />
            </tr>
          </thead>
          <tbody>
            {p.items.map((r) => {
              const dropped = r.values.price_dropped === true;
              return (
                <tr key={r.id} className={(r.id === p.selectedId ? 'sel ' : '') + (r.state.hidden ? 'hid' : '')}
                  onClick={() => p.onSelect(r.id)}>
                  <td className="thumbcol">
                    <div className="thumb">
                      {r.thumbnail ? <img src={r.thumbnail} alt="" loading="lazy" /> : <div className="nothumb" />}
                      <div className="badges">
                        {r.is_new && <span className="b new">NEW</span>}
                        {dropped && <span className="b drop" title="Price reduced">↓£</span>}
                        {r.state.shortlisted && <span className="b star">★</span>}
                      </div>
                    </div>
                  </td>
                  <td className="num strong" title={r.address}>
                    {fmtMoney(r.values[FIXED_KEYS.rent] as number | null)}
                    <div className="addr">{r.address}</div>
                  </td>
                  <Cell f={byKey.get(FIXED_KEYS.beds) ?? { key: FIXED_KEYS.beds, decimals: 0, unit: '', kind: 'num' } as Feature} row={r} />
                  <Cell f={byKey.get(FIXED_KEYS.baths) ?? { key: FIXED_KEYS.baths, decimals: 0, unit: '', kind: 'num' } as Feature} row={r} />
                  <td className="num">{r.score === null ? <span className="muted">–</span> : <b>{Math.round(r.score)}</b>}</td>
                  {activeCols.map((k) => <Cell key={k} f={byKey.get(k)} row={r} />)}
                  <td className="actcol" onClick={(e) => e.stopPropagation()}>
                    <button type="button" className="ib" title="Shortlist" onClick={() => p.onShortlist(r)}>{r.state.shortlisted ? '★' : '☆'}</button>
                    <button type="button" className="ib" title={r.state.hidden ? 'Unhide' : 'Hide'} onClick={() => p.onHide(r)}>
                      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                        <path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12z" /><circle cx="12" cy="12" r="3" />
                        {!r.state.hidden && <path d="M3 3l18 18" />}
                      </svg>
                    </button>
                    <a className="ib" title="Open on portal" href={r.url} target="_blank" rel="noopener noreferrer">↗</a>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {p.items.length === 0 && !p.loading && <p className="muted pad">No listings match.</p>}
      </div>
      <div className="pager">
        <button type="button" disabled={p.offset === 0} onClick={() => p.onPage(Math.max(0, p.offset - p.limit))}>‹ Prev</button>
        <span>Page {page} / {pages}</span>
        <button type="button" disabled={p.offset + p.limit >= p.total} onClick={() => p.onPage(p.offset + p.limit)}>Next ›</button>
      </div>
    </div>
  );
}
