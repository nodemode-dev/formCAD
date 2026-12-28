import type { Json } from './store';

export type Box = [number, number, number, number];
export type Align = 'left' | 'centre' | 'right' | 'top' | 'middle' | 'bottom' | 'spread-x' | 'spread-y';
export type SortKey = 'page' | 'id' | 'kind' | 'text' | 'author' | 'status' | 'when' | 'colour';
export interface Reading { length: number; perimeter: number; area: number; angle: number | null; crossed: boolean }
export interface Style { colour: string; width: number; opacity: number; fill: string; font_size: number }

export const FRAMED = new Set(['cloud', 'rect', 'highlight', 'ellipse', 'textbox', 'image', 'link', 'underline', 'strikeout', 'squiggly']);
export const CLOSED = new Set(['polygon', 'area', 'volume']);
/** The subject of a box whose contents are to be taken out of the file. The engine knows it by the same words. */
export const REMOVAL = 'Remove for good';
export const WORDY = new Set(['text', 'textbox', 'callout']);
/** Shapes that can carry words and are whole without them. */
export const SPOKEN = new Set(['cloud', 'rect', 'ellipse', 'polygon', 'line', 'arrow', 'polyline', 'ink', 'highlight', 'image']);

export function boxOf(pts: number[][]): Box {
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

export const joined = (boxes: Box[]): Box => boxOf(boxes.flatMap((b) => [[b[0], b[1]], [b[2], b[3]]]));

export function alignShifts(boxes: Box[], how: Align): number[][] {
  if (!boxes.length) return [];
  const all = joined(boxes);
  if (how === 'spread-x' || how === 'spread-y') {
    const a = how === 'spread-x' ? 0 : 1, order = boxes.map((_b, i) => i).sort((p, q) => boxes[p][a] + boxes[p][a + 2] - boxes[q][a] - boxes[q][a + 2]);
    const room = all[a + 2] - all[a] - boxes.reduce((n, b) => n + b[a + 2] - b[a], 0), gap = room / Math.max(1, boxes.length - 1);
    const out = boxes.map(() => [0, 0]);
    let at = all[a];
    for (const i of order) { out[i][a] = at - boxes[i][a]; at += boxes[i][a + 2] - boxes[i][a] + gap; }
    return out;
  }
  return boxes.map((b) => {
    if (how === 'left') return [all[0] - b[0], 0];
    if (how === 'right') return [all[2] - b[2], 0];
    if (how === 'centre') return [(all[0] + all[2] - b[0] - b[2]) / 2, 0];
    if (how === 'top') return [0, all[1] - b[1]];
    if (how === 'bottom') return [0, all[3] - b[3]];
    return [0, (all[1] + all[3] - b[1] - b[3]) / 2];
  });
}

export function keepOn(box: Box, by: number[], page: readonly [number, number]): number[] {
  const axis = (k: 0 | 1): number => Math.min(Math.max(by[k], Math.min(0, -box[k])), Math.max(0, page[k] - box[k + 2]));
  return [axis(0), axis(1)];
}

export function pasteShift(box: Box, page: readonly [number, number], at: number[] | null, samePage: boolean, times: number): number[] {
  const want = at ? [at[0] - (box[0] + box[2]) / 2, at[1] - (box[1] + box[3]) / 2] : samePage ? [5 * times, 5 * times] : [0, 0];
  const on = (k: 0 | 1): number => Math.max(-box[k], Math.min(want[k], page[k] - box[k + 2]));
  return [on(0), on(1)];
}

function crosses(a: number[], b: number[], r: Box): boolean {
  let lo = 0, hi = 1;
  for (const k of [0, 1] as const) {
    const d = b[k] - a[k];
    if (Math.abs(d) < 1e-12) { if (a[k] < r[k] || a[k] > r[k + 2]) return false; continue; }
    const u = (r[k] - a[k]) / d, v = (r[k + 2] - a[k]) / d;
    lo = Math.max(lo, Math.min(u, v)); hi = Math.min(hi, Math.max(u, v));
    if (lo > hi) return false;
  }
  return true;
}

export function caught(m: Json, r: Box, touching: boolean): boolean {
  const pts = m.pts as number[][], b = boxOf(pts);
  if (b[0] >= r[0] && b[1] >= r[1] && b[2] <= r[2] && b[3] <= r[3]) return true;
  if (!touching) return false;
  let ring = pts;
  if (FRAMED.has(String(m.kind))) ring = [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]], [b[0], b[1]]];
  else if (CLOSED.has(String(m.kind))) ring = [...pts, pts[0]];
  return ring.slice(1).some((p, i) => crosses(ring[i], p, r));
}

/** The area inside an outline. Where it crosses itself, every part counts once. */
export function covered(pts: number[][]): { area: number; crossed: boolean } {
  const n = pts.length, edge = pts.map((p, i) => [p, pts[(i + 1) % n]]), plain = Math.abs(edge.reduce((s, [p, q]) => s + p[0] * q[1] - q[0] * p[1], 0)) / 2;
  if (n < 4 || n > 300) return { area: plain, crossed: false };
  const ys = pts.map((p) => p[1]);
  let hits = 0;
  for (let i = 0; i < n; i++) for (let j = i + 2; j < n; j++) {
    if (!i && j === n - 1) continue;
    const [a, b] = edge[i], [c, d] = edge[j], r = [b[0] - a[0], b[1] - a[1]], s = [d[0] - c[0], d[1] - c[1]], den = r[0] * s[1] - r[1] * s[0];
    if (Math.abs(den) < 1e-12) continue;
    const u = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den, v = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den;
    if (u >= 0 && u <= 1 && v >= 0 && v <= 1) { ys.push(a[1] + r[1] * u); hits++; }
  }
  if (!hits) return { area: plain, crossed: false };
  ys.sort((a, b) => a - b);
  let area = 0;
  for (let k = 1; k < ys.length; k++) {
    const high = ys[k] - ys[k - 1], y = (ys[k] + ys[k - 1]) / 2;
    if (high < 1e-9) continue;
    const cut = edge.filter(([p, q]) => (p[1] > y) !== (q[1] > y)).map(([p, q]) => [p[0] + ((q[0] - p[0]) * (y - p[1])) / (q[1] - p[1]), q[1] > p[1] ? 1 : -1]).sort((a, b) => a[0] - b[0]);
    let wind = 0;
    for (let i = 0; i + 1 < cut.length; i++) { wind += cut[i][1]; if (wind) area += (cut[i + 1][0] - cut[i][0]) * high; }
  }
  return { area, crossed: Math.abs(area - plain) > 1e-6 * Math.max(area, 1) };
}

export function read(pts: number[][], scale: number): Reading {
  const seg = (a: number[], b: number[]): number => Math.hypot(b[0] - a[0], b[1] - a[1]);
  const length = pts.slice(1).reduce((n, p, i) => n + seg(pts[i], p), 0) * scale;
  const perimeter = pts.length > 2 ? length + seg(pts[pts.length - 1], pts[0]) * scale : length;
  const inside = covered(pts), area = inside.area * scale * scale / 1e6;
  let angle: number | null = null;
  if (pts.length > 2) {
    const [a, o, b] = pts.slice(-3), u = [a[0] - o[0], a[1] - o[1]], v = [b[0] - o[0], b[1] - o[1]];
    if (Math.hypot(u[0], u[1]) && Math.hypot(v[0], v[1])) angle = Math.abs(Math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])) * 180 / Math.PI;
  }
  return { length, perimeter, area, angle, crossed: inside.crossed };
}

const RANK: Record<string, number> = { Open: 0, Accepted: 1, Rejected: 2, Completed: 3, Cancelled: 4 };
const idNumber = (m: Json): number => Number(String(m.id).replace(/\D+/g, '')) || 0;

export function sortMarks(rows: Json[], key: SortKey, down: boolean, order: (set: string) => number = () => 0): Json[] {
  const by = (a: Json, b: Json): number => {
    if (key === 'page') return order(String(a.set)) - order(String(b.set)) || Number(a.page) - Number(b.page);
    if (key === 'id') return 0;
    if (key === 'status') return (RANK[String(a.status ?? 'Open')] ?? 9) - (RANK[String(b.status ?? 'Open')] ?? 9);
    if (key === 'when') return Date.parse(String(a.when)) - Date.parse(String(b.when));
    return String(a[key] ?? '').localeCompare(String(b[key] ?? ''), undefined, { numeric: true, sensitivity: 'base' });
  };
  return [...rows].sort((a, b) => (by(a, b) || idNumber(a) - idNumber(b)) * (down ? -1 : 1));
}

export interface Filter { set: string; page: number; status: string; author: string; kind: string; words: string }

export function filterMarks(rows: Json[], f: Partial<Filter>): Json[] {
  const words = (f.words ?? '').toLowerCase().split(/\s+/).filter(Boolean);
  return rows.filter((m) => {
    if (f.set && m.set !== f.set) return false;
    if (f.page && Number(m.page) !== f.page) return false;
    if (f.status && String(m.status ?? 'Open') !== f.status) return false;
    if (f.author && m.author !== f.author) return false;
    if (f.kind && m.kind !== f.kind) return false;
    if (!words.length) return true;
    const all = `${m.id} ${m.text ?? ''} ${m.subject ?? ''} ${m.author ?? ''} ${((m.replies ?? []) as Json[]).map((r) => r.text).join(' ')}`.toLowerCase();
    return words.every((w) => all.includes(w));
  });
}

export function wrapWords(text: string, width: number, size: number): string[] {
  const most = Math.max(1, Math.floor(width / (size * 0.52))), out: string[] = [];
  for (const line of text.split('\n')) {
    let row = '';
    for (const word of line.split(' ')) {
      if (row && row.length + 1 + word.length > most) { out.push(row); row = word; } else row = row ? `${row} ${word}` : word;
      while (row.length > most) { out.push(row.slice(0, most)); row = row.slice(most); }
    }
    out.push(row);
  }
  return out;
}

export function windowed(count: number, rowHeight: number, scroll: number, view: number, spare = 6): [number, number] {
  const first = Math.max(0, Math.min(count, Math.floor(scroll / rowHeight) - spare));
  return [first, Math.min(count, Math.ceil((scroll + view) / rowHeight) + spare)];
}
