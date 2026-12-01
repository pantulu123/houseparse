import { useEffect, useState } from 'react';
import { api } from '../api';
import type { Destination, Feature, ListingDetail, ListingRow, ListingState, Status } from '../types';
import { daysBetween, fmtAny, fmtDate, fmtMoney, fmtValue, htmlToText } from '../format';

interface Props {
  id: number;
  row: ListingRow | undefined;
  destinations: Destination[];
  features: Feature[];
  onClose: () => void;
  onState: (id: number, s: ListingState) => void;
}

const GROUP_ORDER = ['Basics', 'Commute', 'Flat', 'Area', 'Amenities'];

function Sparkline({ pts }: { pts: number[] }) {
  if (pts.length < 2) return null;
  const w = 120, h = 28, min = Math.min(...pts), max = Math.max(...pts), span = max - min || 1;
  const d = pts.map((v, i) => `${i === 0 ? 'M' : 'L'}${(i / (pts.length - 1)) * w},${h - 3 - ((v - min) / span) * (h - 6)}`).join(' ');
  return <svg width={w} height={h} className="spark"><path d={d} fill="none" stroke="currentColor" strokeWidth="1.5" /></svg>;
}

function Carousel({ images }: { images: string[] }) {
  const [i, setI] = useState(0);
  if (images.length === 0) return <div className="nophoto">No photos</div>;
  const n = images.length, cur = ((i % n) + n) % n;
  return (
    <div className="carousel">
      <img src={images[cur]} alt={`Photo ${cur + 1}`} />
      {n > 1 && (
        <>
          <button type="button" className="prev" onClick={() => setI(cur - 1)}>‹</button>
          <button type="button" className="next" onClick={() => setI(cur + 1)}>›</button>
        </>
      )}
      <span className="cnt">{cur + 1} / {n}</span>
    </div>
  );
}

export default function DetailDrawer({ id, row, destinations, features, onClose, onState }: Props) {
  const [d, setD] = useState<ListingDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [state, setState] = useState<ListingState | null>(null);
  const [note, setNote] = useState('');

  useEffect(() => {
    let alive = true;
    setD(null); setErr(null); setState(null);
    api.listing(id).then((x) => {
      if (!alive) return;
      setD(x); setState(x.state); setNote(x.state.note ?? '');
    }).catch((e: Error) => alive && setErr(e.message));
    return () => { alive = false; };
  }, [id]);

  const patch = async (p: Partial<ListingState>) => {
    try {
      const s = await api.setState(id, p);
      setState(s); onState(id, s);
    } catch (e) { setErr((e as Error).message); }
  };

  const destName = (k: string) => destinations.find((x) => x.key === k)?.name ?? k;
  const rent = row ? (row.values.rent_pcm as number | null) : null;
  const history = d?.rent_history ?? [];
  const curRent = rent ?? (history.length ? history[history.length - 1].rent_pcm : null);
  const firstSeen = d?.sources.length ? d.sources.map((s) => s.first_seen).sort()[0] : (d?.first_seen ?? row?.first_seen);
  const lastSeen = d?.sources.length ? d.sources.map((s) => s.last_seen).sort().slice(-1)[0] : d?.last_seen;

  const groups = new Map<string, ListingDetail['enrichments']>();
  d?.enrichments.forEach((e) => { const a = groups.get(e.group) ?? []; a.push(e); groups.set(e.group, a); });
  const groupNames = [...GROUP_ORDER.filter((g) => groups.has(g)), ...[...groups.keys()].filter((g) => !GROUP_ORDER.includes(g))];

  const commuteByDest = new Map<string, ListingDetail['commutes']>();
  d?.commutes.forEach((c) => { const a = commuteByDest.get(c.dest) ?? []; a.push(c); commuteByDest.set(c.dest, a); });

  return (
    <div className="drawer">
      <div className="drawer-head">
        <div>
          <h2>{d?.title ?? row?.title ?? 'Loading…'}</h2>
          <div className="muted">{d?.address ?? row?.address}</div>
          <div className="drawer-rent">{fmtMoney(curRent)} <span className="muted">pcm</span></div>
          <div className="srcs">
            {(d?.sources ?? []).map((s, k) => (
              <a key={k} href={s.url} target="_blank" rel="noopener noreferrer">
                View on {s.portal.charAt(0).toUpperCase() + s.portal.slice(1)} ↗{s.delisted_at ? ' (delisted)' : ''}
              </a>
            ))}
            {d && d.sources.length === 0 && <a href={d.url} target="_blank" rel="noopener noreferrer">View listing ↗</a>}
          </div>
        </div>
        <button type="button" className="close" onClick={onClose} aria-label="Close">×</button>
      </div>
      <div className="drawer-body">
        {err && <div className="banner error">{err}</div>}
        {!d && !err && <p className="muted pad">Loading…</p>}
        {d && state && (
          <>
            <div className="actions">
              <button type="button" onClick={() => patch({ shortlisted: !state.shortlisted })}>{state.shortlisted ? '★ Shortlisted' : '☆ Shortlist'}</button>
              <button type="button" onClick={() => patch({ hidden: !state.hidden })}>{state.hidden ? 'Unhide' : 'Hide'}</button>
              <label>Status{' '}
                <select value={state.status ?? ''} onChange={(e) => patch({ status: (e.target.value || null) as Status | null })}>
                  <option value="">none</option>
                  <option value="contacted">contacted</option>
                  <option value="viewed">viewed</option>
                  <option value="rejected">rejected</option>
                </select>
              </label>
            </div>
            <textarea className="note" placeholder="Notes…" value={note} onChange={(e) => setNote(e.target.value)}
              onBlur={() => { if (note !== (state.note ?? '')) patch({ note }); }} />

            <Carousel images={d.images} />
            {d.floorplans.length > 0 && (
              <div className="floorplans">
                {d.floorplans.map((u, k) => (
                  <a key={k} href={u} target="_blank" rel="noopener noreferrer"><img src={u} alt={`Floorplan ${k + 1}`} /></a>
                ))}
              </div>
            )}

            {row && row.score_breakdown.length > 0 && (
              <section>
                <h4>Score {row.score !== null ? Math.round(row.score) : ''}</h4>
                <table className="kv">
                  <thead><tr><th>Criterion</th><th>Weight</th><th>Value</th><th>Points</th></tr></thead>
                  <tbody>
                    {row.score_breakdown.map((b) => (
                      <tr key={b.key}>
                        <td>{b.label}</td><td className="num">{b.weight}</td><td>{fmtAny(b.value)}</td>
                        <td className="barcell"><div className="bar"><div style={{ width: Math.round(b.points * 100) + '%' }} /></div><span>{b.points.toFixed(2)}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}

            {groupNames.map((g) => (
              <section key={g}>
                <h4>{g}</h4>
                <table className="kv">
                  <tbody>
                    {groups.get(g)!.map((e) => (
                      <tr key={e.key} title={e.detail ? JSON.stringify(e.detail, null, 1) : undefined}>
                        <td>{e.label}</td>
                        <td className={e.confidence === 'estimated' ? 'est' : e.confidence === 'unknown' ? 'muted' : ''}>{(() => { const f = features.find((x) => x.key === e.key); return f ? fmtValue(f, e.value as never) : fmtAny(e.value); })()}</td>
                        <td className="muted">{e.source}</td>
                        <td><span className={'conf ' + e.confidence}>{e.confidence}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            ))}

            {d.commutes.length > 0 && (
              <section>
                <h4>Commute</h4>
                {[...commuteByDest.entries()].map(([dest, cs]) => (
                  <div key={dest} className="commute">
                    <b>{destName(dest)}</b>
                    <table className="kv">
                      <thead><tr><th>Mode</th><th>Min</th><th>Changes</th><th>Walk</th><th>Via</th></tr></thead>
                      <tbody>
                        {cs.map((c, k) => (
                          <tr key={k}>
                            <td>{c.mode}{c.status && c.status !== 'ok' ? ` (${c.status})` : ''}</td>
                            <td className="num">{fmtAny(c.minutes)}</td><td className="num">{fmtAny(c.changes)}</td>
                            <td className="num">{fmtAny(c.walk_min)}</td>
                            <td>{Array.isArray(c.modes_used) ? c.modes_used.join(', ') : fmtAny(c.modes_used)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ))}
              </section>
            )}

            {d.stations.length > 0 && (
              <section>
                <h4>Nearby stations</h4>
                <table className="kv">
                  <thead><tr><th>Name</th><th>Kind</th><th>Walk</th><th>Lines</th><th>Zone</th></tr></thead>
                  <tbody>
                    {d.stations.map((s, k) => (
                      <tr key={k}>
                        <td>{s.name}</td><td>{s.kind}</td><td className="num">{s.walk_min === null ? '–' : s.walk_min + ' min'}</td>
                        <td>{s.lines.join(', ')}</td><td>{fmtAny(s.zone)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}

            <section>
              <h4>History</h4>
              <div className="hist">
                <div>First seen: {fmtDate(firstSeen)}{firstSeen ? ` (${daysBetween(firstSeen)} days on market)` : ''}</div>
                <div>Last seen: {fmtDate(lastSeen)}</div>
                {history.length > 0 && (
                  <div className="rh">
                    <Sparkline pts={history.map((h) => h.rent_pcm ?? 0).filter((v) => v > 0)} />
                    <ul>
                      {history.map((h, k) => <li key={k}>{fmtDate(h.observed_at)}: {fmtMoney(h.rent_pcm)}</li>)}
                    </ul>
                  </div>
                )}
              </div>
            </section>

            {d.key_features.length > 0 && (
              <section>
                <h4>Key features</h4>
                <ul className="kf">{d.key_features.map((k, i) => <li key={i}>{k}</li>)}</ul>
              </section>
            )}
            {d.description && (
              <section>
                <h4>Description</h4>
                <p className="desc">{htmlToText(d.description)}</p>
              </section>
            )}
            {d.epc_graphic_url && (
              <section>
                <h4>EPC</h4>
                <a href={d.epc_graphic_url} target="_blank" rel="noopener noreferrer"><img className="epc" src={d.epc_graphic_url} alt="EPC graphic" /></a>
              </section>
            )}
          </>
        )}
      </div>
    </div>
  );
}
