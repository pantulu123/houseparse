import { useState, type ReactNode } from 'react';
import type { SavedFilter, SortSpec } from '../types';

interface Props {
  total: number | null;
  loading: boolean;
  newSince: boolean;
  hasPrevVisit: boolean;
  onNewSince: (v: boolean) => void;
  shortlisted: boolean;
  onShortlisted: (v: boolean) => void;
  showHidden: boolean;
  onShowHidden: (v: boolean) => void;
  saved: SavedFilter[];
  onSave: (name: string) => void;
  onLoad: (f: SavedFilter) => void;
  onDelete: (f: SavedFilter) => void;
  onExport: () => void;
  sort: SortSpec;
  sortLabel: string;
  children?: ReactNode;
}

export default function TopBar(p: Props) {
  const [sel, setSel] = useState('');
  const selected = p.saved.find((s) => String(s.id) === sel);
  return (
    <header className="topbar">
      <div className="title">Flat finder</div>
      <div className="count">{p.total === null ? '…' : p.total} results{p.loading && <span className="spinner" />}</div>
      <label className="tog" title={p.hasPrevVisit ? '' : 'No previous visit recorded'}>
        <input type="checkbox" checked={p.newSince} onChange={(e) => p.onNewSince(e.target.checked)} /> New since my last visit
      </label>
      <label className="tog"><input type="checkbox" checked={p.shortlisted} onChange={(e) => p.onShortlisted(e.target.checked)} /> Shortlisted only</label>
      <label className="tog"><input type="checkbox" checked={p.showHidden} onChange={(e) => p.onShowHidden(e.target.checked)} /> Show hidden</label>
      {p.children}
      <div className="spacer" />
      <div className="saved">
        <select value={sel} onChange={(e) => {
          setSel(e.target.value);
          const f = p.saved.find((s) => String(s.id) === e.target.value);
          if (f) p.onLoad(f);
        }}>
          <option value="">Saved filters…</option>
          {p.saved.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <button type="button" onClick={() => {
          const name = window.prompt('Name for this filter set:');
          if (name && name.trim()) p.onSave(name.trim());
        }}>Save as…</button>
        <button type="button" disabled={!selected} onClick={() => {
          if (selected && window.confirm(`Delete saved filter "${selected.name}"?`)) { p.onDelete(selected); setSel(''); }
        }}>Delete</button>
      </div>
      <button type="button" onClick={p.onExport}>Export CSV</button>
      <div className="sortind" title="Current sort">Sort: {p.sortLabel} {p.sort.dir === 'asc' ? '↑' : '↓'}</div>
    </header>
  );
}
