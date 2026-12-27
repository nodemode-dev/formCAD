import type { Json } from './store';

export type P2 = [number, number];
export interface Eye { cx: number; cy: number; k: number; w: number; h: number }
export interface Inks { text: string; soft: string; muted: string; accent: string; pick: string; back: string; field: string; line: string; bad: string; glass: string; font: string }

export const px = (e: Eye, p: readonly number[]): P2 => [(p[0] - e.cx) * e.k + e.w / 2, e.h / 2 - (p[1] - e.cy) * e.k];
export const world = (e: Eye, x: number, y: number): P2 => [(x - e.w / 2) / e.k + e.cx, (e.h / 2 - y) / e.k + e.cy];

const FILL: Record<string, number> = { 'AR-CONC': 0.36, ANSI31: 0.26, ANSI32: 0.6, ANSI33: 0.46, NET: 0.1, DOTS: 0.16 };
const WIDE: Record<string, number> = { 'A-CUT': 1.8, 'A-CUT-LAYR': 0.7, 'A-DOOR': 1.3, 'A-DETL': 1.3, 'A-DEMO': 1.4 };
const DASH: Record<string, number[]> = { 'A-GRID': [12, 4, 2, 4], 'A-OVHD': [6, 4], 'A-HOLE': [6, 4], 'A-DEMO': [7, 4], 'A-LEVL': [7, 4] };

function colour(layer: string, ink: Inks): string {
  if (layer === 'A-CUT') return ink.text;
  if (layer === 'A-GLAZ') return ink.glass;
  if (layer === 'A-DEMO' || layer === 'A-ANNO-LOST') return ink.bad;
  if (layer === 'A-DIMS' || layer === 'A-DOOR' || layer === 'A-STAIR' || layer === 'A-AREA-IDEN' || layer === 'A-TAGS') return ink.soft;
  return ink.muted;
}

function out(e: Eye, q: P2, pad: number): boolean { return q[0] < -pad || q[1] < -pad || q[0] > e.w + pad || q[1] > e.h + pad; }

function trace(g: CanvasRenderingContext2D, e: Eye, pts: number[][], closed: boolean): boolean {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const at = pts.map((p) => { const q = px(e, p); x0 = Math.min(x0, q[0]); y0 = Math.min(y0, q[1]); x1 = Math.max(x1, q[0]); y1 = Math.max(y1, q[1]); return q; });
  if (x1 < 0 || y1 < 0 || x0 > e.w || y0 > e.h) return false;
  at.forEach((q, i) => (i ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1])));
  if (closed) g.closePath();
  return true;
}

/** Draws what a plan consists of. With `faint` only its cut walls, as the storey below shows through. */
export function drawPrims(g: CanvasRenderingContext2D, e: Eye, prims: Json[], scale: number, ink: Inks, faint = false): void {
  g.save();
  g.lineJoin = 'round';
  for (const p of prims) {
    if (p.k !== 'h' || (faint && !String(p.L).startsWith('A-CUT'))) continue;
    g.beginPath();
    let any = false;
    for (const l of p.loops as number[][][]) any = trace(g, e, l, true) || any;
    if (!any) continue;
    g.fillStyle = ink.text;
    g.globalAlpha = faint ? 0.1 : p.solid ? 0.4 : FILL[String(p.pattern)] ?? 0.26;
    g.fill('evenodd');
  }
  g.globalAlpha = faint ? 0.3 : 1;
  for (const p of prims) {
    const L = String(p.L);
    if (p.k === 'h' || p.k === 't' || (faint && L !== 'A-CUT')) continue;
    g.beginPath();
    if (p.k === 'c' || p.k === 'a') {
      const c = px(e, p.c as number[]), r = Number(p.r) * e.k;
      if (out(e, c, r)) continue;
      if (p.k === 'c') g.arc(c[0], c[1], r, 0, Math.PI * 2);
      else g.arc(c[0], c[1], r, -Number(p.a0 ?? 0), -Number(p.a1 ?? 0), true);
    } else if (!trace(g, e, p.pts as number[][], p.k === 'pg')) continue;
    g.strokeStyle = colour(L, ink);
    g.lineWidth = WIDE[L] ?? 1;
    g.setLineDash(DASH[L] ?? []);
    g.stroke();
    if (p.arrow) {
      const pts = p.pts as number[][], b = px(e, pts[pts.length - 1]), a = px(e, pts[pts.length - 2]), t = Math.atan2(b[1] - a[1], b[0] - a[0]), n = Math.max(5, 2.5 * scale * e.k);
      g.setLineDash([]);
      g.beginPath();
      g.moveTo(b[0] - n * Math.cos(t - 0.4), b[1] - n * Math.sin(t - 0.4));
      g.lineTo(b[0], b[1]);
      g.lineTo(b[0] - n * Math.cos(t + 0.4), b[1] - n * Math.sin(t + 0.4));
      g.stroke();
    }
  }
  g.setLineDash([]);
  g.globalAlpha = 1;
  if (!faint) for (const p of prims) if (p.k === 't') word(g, e, p, scale, ink);
  g.restore();
}

function word(g: CanvasRenderingContext2D, e: Eye, p: Json, scale: number, ink: Inks): void {
  const size = Number(p.h ?? 2.5) * scale * e.k * 1.25, q = px(e, p.p as number[]);
  if (size < 5 || size > 400 || out(e, q, 200)) return;
  g.save();
  g.translate(q[0], q[1]);
  if (p.rot) g.rotate((-Number(p.rot) * Math.PI) / 180);
  g.font = `${size.toFixed(1)}px ${ink.font}`;
  const al = String(p.al ?? 'bl');
  g.textAlign = al[1] === 'c' ? 'center' : al[1] === 'r' ? 'right' : 'left';
  g.textBaseline = al[0] === 'm' ? 'middle' : al[0] === 't' ? 'top' : 'alphabetic';
  g.fillStyle = p.L === 'A-AREA-IDEN' && Number(p.h) >= 3 ? ink.text : colour(String(p.L), ink);
  g.fillText(String(p.s), 0, 0);
  if (p.box) { const w = g.measureText(String(p.s)).width + size * 0.8; g.strokeStyle = g.fillStyle; g.lineWidth = 1; g.strokeRect(-w / 2, -size * 0.85, w, size * 1.7); }
  g.restore();
}

export function ringPath(g: CanvasRenderingContext2D, e: Eye, rings: number[][][]): void { g.beginPath(); for (const r of rings) trace(g, e, r, true); }

export function pill(g: CanvasRenderingContext2D, q: P2, s: string, ink: Inks, hot = false): [number, number, number, number] {
  g.font = `12px ${ink.font}`;
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  const w = Math.ceil(g.measureText(s).width) + 12, r: [number, number, number, number] = [q[0] - w / 2, q[1] - 10, w, 20];
  g.fillStyle = hot ? ink.accent : ink.field;
  g.strokeStyle = ink.accent;
  g.lineWidth = 1;
  g.setLineDash([]);
  g.beginPath();
  g.roundRect(r[0], r[1], w, 20, 4);
  g.fill();
  g.stroke();
  g.fillStyle = hot ? ink.back : ink.text;
  g.fillText(s, q[0], q[1] + 0.5);
  return r;
}

export function inside(p: readonly number[], ring: number[][]): boolean {
  let c = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const a = ring[i], b = ring[j];
    if ((a[1] > p[1]) !== (b[1] > p[1]) && p[0] < ((b[0] - a[0]) * (p[1] - a[1])) / (b[1] - a[1]) + a[0]) c = !c;
  }
  return c;
}

export const areaOf = (ring: number[][]): number => Math.abs(ring.reduce((n, a, i) => { const b = ring[(i + 1) % ring.length]; return n + a[0] * b[1] - b[0] * a[1]; }, 0)) / 2;

/** The nearest thing under a point: small things win over large ones, rooms and floors come last. */
export function hitAt(picks: Json[], p: readonly number[], tol: number): Json | null {
  const last = (k: string): number => (k === 'space' ? 1 : ['slab', 'roof', 'ceiling', 'mass'].includes(k) ? 2 : 0);
  let best: Json | null = null, score: [number, number] = [9, Infinity];
  for (const x of picks) {
    const rings = x.rings as number[][][], rank = last(String(x.kind));
    const on = rings.some((r) => inside(p, r) || (rank === 0 && r.some((a, i) => { const b = r[(i + 1) % r.length], dx = b[0] - a[0], dy = b[1] - a[1], u = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy || 1))); return Math.hypot(a[0] + u * dx - p[0], a[1] + u * dy - p[1]) < tol; })));
    if (!on || ((x.holes ?? []) as number[][][]).some((r) => inside(p, r))) continue;
    const size = rings.reduce((n, r) => n + areaOf(r), 0);
    if (rank < score[0] || (rank === score[0] && size < score[1])) { best = x; score = [rank, size]; }
  }
  return best;
}
