import { useMemo, useState } from 'react';
import type { Feature, FilterSetting, Filters, Group, Missing, Mode } from '../types';

const GROUP_ORDER: Group[] = ['Basics', 'Commute', 'Flat', 'Area', 'Amenities'];

interface Props {
  features: Feature[];
  filters: Filters;
  onChange: (key: string, s: FilterSetting) => void;
  drawing: boolean;
  hasPolygon: boolean;
  onDraw: () => void;
  onClearArea: () => void;
}

const OFF: FilterSetting = { mode: 'off', missing: 'include' };

function stepFor(f: Feature): number {
  return f.decimals > 0 ? Math.pow(10, -f.decimals) : 1;
}

function numOrNull(s: string): number | null {
  if (s.trim() === '') return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

function RangeSlider({ f, s, onChange }: { f: Feature; s: FilterSetting; onChange: (s: FilterSetting) => void }) {
  const lo = f.stats.min, hi = f.stats.max;
  if (lo === null || hi === null || lo === hi) return null;
  const step = stepFor(f);
  const curMin = Math.min(Math.max(s.min ?? lo, lo), hi);
  const curMax = Math.max(Math.min(s.max ?? hi, hi), lo);
  const pct = (v: number) => ((v - lo) / (hi - lo)) * 100;
  return (
    <div className="range">
      <div className="range-track">
        <div className="range-fill" style={{ left: pct(curMin) + '%', right: 100 - pct(curMax) + '%' }} />
      </div>
      <input type="range" min={lo} max={hi} step={step} value={curMin}
        onChange={(e) => {
          const v = Math.min(Number(e.target.value), curMax);
          onChange({ ...s, min: v <= lo ? null : v });
        }} />
      <input type="range" min={lo} max={hi} step={step} value={curMax}
        onChange={(e) => {
          const v = Math.max(Number(e.target.value), curMin);
          onChange({ ...s, max: v >= hi ? null : v });
        }} />
    </div>
  );
}

function Seg<T extends string>({ value, options, onChange }: {
  value: T; options: [T, string][]; onChange: (v: T) => void;
}) {
  return (
    <div className="seg">
      {options.map(([v, label]) => (
        <button key={v} type="button" className={v === value ? 'on' : ''} onClick={() => onChange(v)}>{label}</button>
      ))}
    </div>
  );
}

function FeatureRow({ f, s, onChange }: { f: Feature; s: FilterSetting; onChange: (s: FilterSetting) => void }) {
  const setMode = (mode: Mode) => {
    if (mode === 'off') return onChange({ ...s, mode });
    const next: FilterSetting = { ...s, mode };
    if (f.kind === 'bool' && (!s.values || s.values.length === 0)) next.values = ['true'];
    if (mode === 'soft' && next.weight === undefined) next.weight = 5;
    onChange(next);
  };
  const cats = f.values.length ? f.values : Object.keys(f.stats.categories);
  const toggleCat = (c: string) => {
    const cur = s.values ?? [];
    onChange({ ...s, values: cur.includes(c) ? cur.filter((x) => x !== c) : [...cur, c] });
  };
  return (
    <div className={'frow' + (s.mode !== 'off' ? ' active' : '')}>
      <div className="frow-head">
        <span className="flabel" title={f.help}>
          {f.label}{f.unit ? <span className="unit"> ({f.unit})</span> : null}
        </span>
        <Seg<Mode> value={s.mode} onChange={setMode}
          options={[['off', 'Off'], ['hard', 'Must'], ['soft', 'Prefer']]} />
      </div>
      {s.mode !== 'off' && (
        <div className="frow-body">
          {f.kind === 'num' && (
            <>
              <div className="minmax">
                <input type="number" placeholder={f.stats.min !== null ? String(f.stats.min) : 'min'} value={s.min ?? ''}
                  step={stepFor(f)} onChange={(e) => onChange({ ...s, min: numOrNull(e.target.value) })} />
                <span>–</span>
                <input type="number" placeholder={f.stats.max !== null ? String(f.stats.max) : 'max'} value={s.max ?? ''}
                  step={stepFor(f)} onChange={(e) => onChange({ ...s, max: numOrNull(e.target.value) })} />
              </div>
              <RangeSlider f={f} s={s} onChange={onChange} />
            </>
          )}
          {f.kind === 'bool' && (
            <Seg<'true' | 'false'> value={s.values?.[0] === 'false' ? 'false' : 'true'}
              onChange={(v) => onChange({ ...s, values: [v] })} options={[['true', 'Yes'], ['false', 'No']]} />
          )}
          {f.kind === 'cat' && (
            <div className="cats">
              {cats.map((c) => (
                <label key={c}>
                  <input type="checkbox" checked={(s.values ?? []).includes(c)} onChange={() => toggleCat(c)} />
                  <span>{c}</span>
                  {f.stats.categories[c] !== undefined && <span className="count">{f.stats.categories[c]}</span>}
                </label>
              ))}
            </div>
          )}
          {s.mode === 'hard' && (
            <Seg<Missing> value={s.missing} onChange={(missing) => onChange({ ...s, missing })}
              options={[['include', 'Include unknown'], ['exclude', 'Exclude unknown'], ['only', 'Only unknown']]} />
          )}
          {s.mode === 'soft' && (
            <label className="weight">
              <span>Weight</span>
              <input type="range" min={0} max={10} step={1} value={s.weight ?? 5}
                onChange={(e) => onChange({ ...s, weight: Number(e.target.value) })} />
              <b>{s.weight ?? 5}</b>
            </label>
          )}
          <div className="known">known {f.stats.known}/{f.stats.total}</div>
        </div>
      )}
    </div>
  );
}

export default function FilterPanel({ features, filters, onChange, drawing, hasPolygon, onDraw, onClearArea }: Props) {
  const [q, setQ] = useState('');
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const groups = useMemo(() => {
    const ql = q.trim().toLowerCase();
    const byGroup = new Map<string, Feature[]>();
    for (const f of features) {
      if (ql && !f.label.toLowerCase().includes(ql)) continue;
      const arr = byGroup.get(f.group) ?? [];
      arr.push(f);
      byGroup.set(f.group, arr);
    }
    const extra = [...byGroup.keys()].filter((g) => !GROUP_ORDER.includes(g as Group));
    return [...GROUP_ORDER, ...extra].filter((g) => byGroup.has(g)).map((g) => [g, byGroup.get(g)!] as const);
  }, [features, q]);

  return (
    <aside className="filters">
      <div className="area-tools">
        <button type="button" className={drawing ? 'primary' : ''} onClick={onDraw} disabled={drawing}>
          {drawing ? 'Drawing…' : 'Draw area'}
        </button>
        <button type="button" onClick={onClearArea} disabled={!hasPolygon}>Clear area</button>
      </div>
      <input className="fsearch" type="search" placeholder="Search filters…" value={q} onChange={(e) => setQ(e.target.value)} />
      {groups.map(([g, fs]) => {
        const open = q.trim() !== '' || !collapsed[g];
        const activeN = fs.filter((f) => (filters[f.key]?.mode ?? 'off') !== 'off').length;
        return (
          <section key={g}>
            <h3 onClick={() => setCollapsed({ ...collapsed, [g]: !collapsed[g] })}>
              <span className="caret">{open ? '▾' : '▸'}</span> {g}
              {activeN > 0 && <span className="badge-n">{activeN}</span>}
            </h3>
            {open && fs.map((f) => (
              <FeatureRow key={f.key} f={f} s={filters[f.key] ?? OFF} onChange={(s) => onChange(f.key, s)} />
            ))}
          </section>
        );
      })}
      {groups.length === 0 && <p className="muted pad">No matching filters.</p>}
    </aside>
  );
}
