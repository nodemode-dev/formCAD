import { api, type UnderlayLines } from '../io/api';
import { docStore } from '../ui/doc-store';
import { sysvars } from '../ui/sysvar-store';
import { RTree } from './spatial';
import type { DisplayItem, Geom, Prim, Pt, Rect } from './types';

type Curve = { k: 'l' | 'a' | 's'; v: number[] };
interface Page { w: number; h: number; curves: Curve[]; tree: RTree }

const MAX_NEAR = 150;
const KEEP = 12;
const pages = new Map<string, Page | null>();

function build(got: UnderlayLines): Page {
  const curves: Curve[] = [...got.lines.map((v): Curve => ({ k: 'l', v })), ...got.arcs.map((v): Curve => ({ k: 'a', v })), ...got.splines.map((v): Curve => ({ k: 's', v }))];
  const bounds = curves.map(({ k, v }): Rect => {
    const end = k === 'a' ? 4 : v.length;
    let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
    for (let i = 0; i < end; i += 2) {
      x0 = Math.min(x0, v[i]);
      y0 = Math.min(y0, v[i + 1]);
      x1 = Math.max(x1, v[i]);
      y1 = Math.max(y1, v[i + 1]);
    }
    if (k !== 'a') return [x0, y0, x1, y1];
    const half = Math.hypot(v[2] - v[0], v[3] - v[1]) / 2;
    const b = Math.abs(v[4]);
    const r = (half * (1 + b * b)) / (2 * Math.max(b, 1e-9));
    const mx = (v[0] + v[2]) / 2;
    const my = (v[1] + v[3]) / 2;
    const side = (r - half * b) / Math.max(half, 1e-9);
    const s = v[4] > 0 ? 1 : -1;
    const cx = mx - ((v[3] - v[1]) / 2) * side * s;
    const cy = my + ((v[2] - v[0]) / 2) * side * s;
    return [cx - r, cy - r, cx + r, cy + r];
  });
  return { w: got.w, h: got.h, curves, tree: RTree.build(bounds) };
}

function pageOf(it: DisplayItem, prim: Extract<Prim, { t: 'img' }>): Page | null {
  const id = docStore.activeId;
  if (!id || it.h === null) return null;
  const key = `${id}|${it.h}|${prim.v}`;
  const hit = pages.get(key);
  if (hit !== undefined) return hit;
  pages.set(key, null);
  if (pages.size > KEEP) pages.delete(pages.keys().next().value as string);
  void api.underlayLines(id, it.h).then((got) => { pages.set(key, build(got)); }, () => undefined);
  return null;
}

function inside(ring: number[], p: Pt): boolean {
  let hit = false;
  for (let i = 0, j = ring.length - 2; i < ring.length; j = i, i += 2) {
    if (ring[i + 1] > p[1] !== ring[j + 1] > p[1] && p[0] < ((ring[j] - ring[i]) * (p[1] - ring[i + 1])) / (ring[j + 1] - ring[i + 1]) + ring[i]) hit = !hit;
  }
  return hit;
}

export function linesNear(it: DisplayItem, rect: Rect): DisplayItem[] {
  if (it.kind !== 'underlay' || sysvars.num('PDFOSNAP', 1) === 0) return [];
  const prim = it.prims?.find((p): p is Extract<Prim, { t: 'img' }> => p.t === 'img');
  if (!prim || !prim.pdf) return [];
  if (prim.clip && !inside(prim.clip, [(rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2])) return [];
  const page = pageOf(it, prim);
  if (!page) return [];
  const [ox, oy, rx, ry, tx, ty] = prim.pts;
  const [ax, ay, bx, by] = [(rx - ox) / page.w, (ry - oy) / page.w, (tx - ox) / page.h, (ty - oy) / page.h];
  const det = ax * by - ay * bx;
  if (Math.abs(det) < 1e-300) return [];
  const at = (x: number, y: number): Pt => [ox + ax * x + bx * y, oy + ay * x + by * y];
  const back = (x: number, y: number): Pt => [((x - ox) * by - (y - oy) * bx) / det, (ax * (y - oy) - ay * (x - ox)) / det];
  const local = [back(rect[0], rect[1]), back(rect[2], rect[1]), back(rect[2], rect[3]), back(rect[0], rect[3])];
  const xs = local.map((p) => p[0]);
  const ys = local.map((p) => p[1]);
  const out: DisplayItem[] = [];
  page.tree.query(Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys), (i) => {
    if (out.length >= MAX_NEAR) return;
    const { k, v } = page.curves[i];
    const pts: Pt[] = [];
    for (let j = 0; j + 1 < (k === 'a' ? 4 : v.length); j += 2) pts.push(at(v[j], v[j + 1]));
    const geom: Geom = k === 'l' ? { type: 'line', p1: pts[0], p2: pts[1] }
      : k === 'a' ? arc(pts[0], pts[1], det > 0 ? v[4] : -v[4])
        : { type: 'spline', degree: 3, knots: [0, 0, 0, 0, 1, 1, 1, 1], ctrl: pts, weights: null, fit: null, closed: false };
    out.push({ ...it, kind: 'underlay-line', geom, prims: [], grips: [], bounds: rect });
  });
  return out;
}

function arc(p: Pt, q: Pt, bulge: number): Geom {
  const sweep = 4 * Math.atan(bulge);
  const half = Math.hypot(q[0] - p[0], q[1] - p[1]) / 2;
  const r = half / Math.sin(Math.abs(sweep) / 2);
  const side = Math.cos(sweep / 2) * r;
  const s = bulge > 0 ? 1 : -1;
  const c: Pt = [(p[0] + q[0]) / 2 - ((q[1] - p[1]) / (2 * half)) * side * s, (p[1] + q[1]) / 2 + ((q[0] - p[0]) / (2 * half)) * side * s];
  const a = Math.atan2(p[1] - c[1], p[0] - c[0]);
  const b = Math.atan2(q[1] - c[1], q[0] - c[0]);
  return bulge > 0 ? { type: 'arc', c, r, a0: a, a1: b } : { type: 'arc', c, r, a0: b, a1: a };
}
