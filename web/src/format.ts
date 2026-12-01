import type { Feature, Value } from './types';

export function fmtNum(v: number, decimals: number): string {
  return v.toLocaleString('en-GB', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

export function fmtValue(f: Feature | undefined, v: Value | undefined): string {
  if (v === null || v === undefined) return '–';
  if (typeof v === 'boolean') return v ? '✓' : '✗';
  if (typeof v === 'number') {
    const d = f ? f.decimals : 0;
    const u = f?.unit ?? '';
    if (u === '£' || u === '£/month' || u === '£pcm') return '£' + fmtNum(v, d);
    return fmtNum(v, d) + (u ? ' ' + u : '');
  }
  return String(v);
}

export function fmtMoney(v: number | null | undefined): string {
  return v === null || v === undefined ? '–' : '£' + Math.round(v).toLocaleString('en-GB');
}

export function fmtDate(s: string | null | undefined): string {
  if (!s) return '–';
  const d = new Date(s);
  return isNaN(d.getTime()) ? s : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

export function daysBetween(a: string, b: Date = new Date()): number {
  return Math.max(0, Math.floor((b.getTime() - new Date(a).getTime()) / 86400000));
}

/** Turn description HTML into plain text: <br> -> newline, strip other tags. */
export function htmlToText(s: string | null | undefined): string {
  if (!s) return '';
  return s
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/p>/gi, '\n')
    .replace(/<[^>]*>/g, '')
    .replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

export function fmtAny(v: unknown): string {
  if (v === null || v === undefined) return '–';
  if (typeof v === 'boolean') return v ? '✓' : '✗';
  if (typeof v === 'number') return fmtNum(v, Number.isInteger(v) ? 0 : 2);
  if (typeof v === 'string') return v;
  return JSON.stringify(v);
}

export function scoreColor(score: number | null): string {
  if (score === null) return '#3b82f6';
  const s = Math.max(0, Math.min(100, score));
  const lerp = (a: number[], b: number[], t: number) => a.map((x, i) => Math.round(x + (b[i] - x) * t));
  const red = [0xd7, 0x30, 0x27], yel = [0xfe, 0xe0, 0x8b], grn = [0x1a, 0x98, 0x50];
  const c = s < 50 ? lerp(red, yel, s / 50) : lerp(yel, grn, (s - 50) / 50);
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}
