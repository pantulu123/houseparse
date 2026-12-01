import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import type { DestinationSetting, JobStatus, LonLat, Settings } from '../types';

/* "Update listings" button with live progress. Runs crawl + enrich on the server. */
export function UpdateButton({ onFinished }: { onFinished: () => void }) {
  const [job, setJob] = useState<JobStatus | null>(null);
  const [open, setOpen] = useState(false);
  const wasRunning = useRef(false);

  useEffect(() => {
    let stop = false;
    const tick = async () => {
      try {
        const j = await api.job();
        if (stop) return;
        setJob(j);
        if (wasRunning.current && j.state !== 'running') onFinished();
        wasRunning.current = j.state === 'running';
      } catch { /* server restarting */ }
    };
    tick();
    const t = setInterval(tick, 2000);
    return () => { stop = true; clearInterval(t); };
  }, [onFinished]);

  const start = async (crawl: boolean) => {
    try { setJob(await api.startJob(crawl)); wasRunning.current = true; setOpen(true); }
    catch (e) { alert((e as Error).message); }
  };
  const running = job?.state === 'running';
  const last = job?.log[job.log.length - 1];
  const label = running ? 'Updating…' : 'Update listings';
  const status = !job || job.state === 'idle' ? '' :
    job.state === 'running' ? (last ?? '') :
    job.state === 'done' ? 'Last update finished' :
    job.state === 'blocked' ? 'Stopped: Rightmove blocked the request' : 'Update failed';

  return (
    <div className="ctl">
      <button type="button" className="primary" disabled={running} onClick={() => start(true)}
        title="Fetch new and changed listings from Rightmove (max twice a day), then recalculate everything">{label}</button>
      <button type="button" disabled={running} onClick={() => start(false)}
        title="Recalculate commute, stations and flat details for current listings without fetching">Recalculate</button>
      {status && <button type="button" className={'jobstat ' + (job?.state ?? '')} onClick={() => setOpen(!open)}>{status.slice(0, 70)}</button>}
      {open && job && (
        <div className="joblog" onClick={(e) => e.stopPropagation()}>
          <div className="jobhead"><b>{job.kind ?? 'Update'}: {job.state}</b><button type="button" onClick={() => setOpen(false)}>×</button></div>
          {job.error && <p className="err">{job.error}</p>}
          <pre>{job.log.join('\n') || 'No output yet.'}</pre>
        </div>
      )}
    </div>
  );
}

const num = (v: string): number | null => (v.trim() === '' ? null : Number(v));

/* Settings: criteria, search area, commute destinations, TfL key. Writes config.yaml on the server. */
export function SettingsPanel({ drawnPolygon, onClose, onSaved }: {
  drawnPolygon: LonLat[] | null; onClose: () => void; onSaved: (areaChanged: boolean) => void;
}) {
  const [s, setS] = useState<Settings | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [key, setKey] = useState('');
  const [keyMsg, setKeyMsg] = useState<string | null>(null);
  const [areaChanged, setAreaChanged] = useState(false);

  useEffect(() => { api.settings().then(setS).catch((e) => setErr((e as Error).message)); }, []);
  if (!s) return <div className="modal"><div className="sheet"><p className="pad">{err ?? 'Loading…'}</p></div></div>;

  const set = <K extends keyof Settings>(k: K, v: Settings[K]) => setS({ ...s, [k]: v });
  const setDest = (i: number, patch: Partial<DestinationSetting>) =>
    set('destinations', s.destinations.map((d, j) => (j === i ? { ...d, ...patch } : d)));

  const save = async () => {
    setSaving(true); setErr(null);
    try {
      const body = { ...s, destinations: s.destinations.map((d) => ({ ...d, postcode: d.postcode?.trim() || null })) };
      await api.saveSettings(body);
      onSaved(areaChanged);
    } catch (e) { setErr((e as Error).message); } finally { setSaving(false); }
  };
  const saveKey = async () => {
    try { await api.saveTflKey(key); setKeyMsg('Saved.'); setKey(''); set('tfl_key_set', true); }
    catch (e) { setKeyMsg((e as Error).message); }
  };

  return (
    <div className="modal" onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()}>
        <div className="sheethead"><h3>Settings</h3><button type="button" onClick={onClose}>×</button></div>

        <h4>What you are looking for</h4>
        <div className="grid2">
          <label>Max rent (£ pcm)<input type="number" value={s.max_rent_pcm ?? ''} onChange={(e) => set('max_rent_pcm', num(e.target.value))} /></label>
          <label>Earliest move-in<input type="date" value={s.earliest_move_in ?? ''} onChange={(e) => set('earliest_move_in', e.target.value || null)} /></label>
          <label>Min bedrooms<input type="number" min={0} value={s.min_bedrooms ?? ''} onChange={(e) => set('min_bedrooms', num(e.target.value))} /></label>
          <label>Max bedrooms<input type="number" min={0} value={s.max_bedrooms ?? ''} placeholder="no limit" onChange={(e) => set('max_bedrooms', num(e.target.value))} /></label>
          <label>Min bathrooms<input type="number" min={0} value={s.min_bathrooms ?? ''} onChange={(e) => set('min_bathrooms', num(e.target.value))} /></label>
          <label className="chk"><input type="checkbox" checked={s.exclude_unfurnished} onChange={(e) => set('exclude_unfurnished', e.target.checked)} /> Exclude unfurnished</label>
        </div>

        <h4>Search area</h4>
        <p className="muted">{s.search_polygon ? `Area set (${s.search_polygon.length} points). Listings are fetched only inside it.` : 'No area set yet.'}</p>
        <button type="button" disabled={!drawnPolygon}
          title={drawnPolygon ? '' : 'Close Settings, use "Draw area" on the map, then come back'}
          onClick={() => { set('search_polygon', drawnPolygon); setAreaChanged(true); }}>
          Use the area I drew on the map
        </button>
        {!drawnPolygon && <span className="muted small"> Draw an area on the map first.</span>}

        <h4>Commute destinations</h4>
        {s.destinations.map((d, i) => (
          <div className="dest" key={i}>
            <input placeholder="Name" value={d.name} onChange={(e) => setDest(i, { name: e.target.value })} />
            <input placeholder="Postcode e.g. W1J 6BD" value={d.postcode ?? ''} onChange={(e) => setDest(i, { postcode: e.target.value, lat: null, lon: null })} />
            <label>arrive by<input type="time" value={d.arrive_by} onChange={(e) => setDest(i, { arrive_by: e.target.value })} /></label>
            <label>max min<input type="number" value={d.max_minutes_door_to_door ?? ''} onChange={(e) => setDest(i, { max_minutes_door_to_door: num(e.target.value) })} /></label>
            <button type="button" onClick={() => set('destinations', s.destinations.filter((_, j) => j !== i))}>Remove</button>
            {d.lat === null && !d.postcode && <span className="muted small">needs a postcode</span>}
          </div>
        ))}
        <button type="button" onClick={() => set('destinations', [...s.destinations,
          { name: 'Office', postcode: '', lat: null, lon: null, arrive_by: '09:00', max_minutes_door_to_door: null }])}>+ Add destination</button>

        <h4>TfL key (optional)</h4>
        <p className="muted small">Without a key, commute times are fetched at TfL's anonymous limit (slower).
          Get a free key at api-portal.tfl.gov.uk (sign up, Products, "500 requests data plan", then Profile).
          {s.tfl_key_set ? ' A key is set.' : ''}</p>
        <div className="row"><input placeholder="Paste app key" value={key} onChange={(e) => setKey(e.target.value)} />
          <button type="button" disabled={!key.trim()} onClick={saveKey}>Save key</button>{keyMsg && <span className="small">{keyMsg}</span>}</div>

        {err && <p className="err">{err}</p>}
        <div className="sheetfoot">
          <button type="button" onClick={onClose}>Cancel</button>
          <button type="button" className="primary" disabled={saving} onClick={save}>{saving ? 'Saving…' : 'Save settings'}</button>
        </div>
      </div>
    </div>
  );
}
