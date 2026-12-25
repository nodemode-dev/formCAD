import type { Viewport3D } from '../view3d/viewport';
import type { Vec3 } from '../view3d/types';
import { lineParam, planeHit, type Ray } from '../u8/geo';
import { direct } from './api';
import { add, AIMED, clean, cross, dist, dot, flatten, len, mul, planeAt, STORED, sub, unit, type Plane } from './vec';

export type LineKind = 'x' | 'y' | 'z' | 'parallel' | 'perpendicular' | 'from' | 'free';
export interface GuideLine { a: Vec3; b: Vec3; kind: LineKind }
export interface Found { p: Vec3; label: string; guides: GuideLine[]; mark: 'point' | 'mid' | 'center' | 'edge' | 'face' | 'line' | 'none'; free: boolean }

interface Way { dir: Vec3; kind: LineKind; label: string }

const NEAR = 9;
const REST = 350;
const LABEL: Record<string, string> = { vertex: 'Endpoint', midpoint: 'Midpoint', center: 'Centre', other: 'Point' };
const WORLD: Way[] = [
  { dir: [1, 0, 0], kind: 'x', label: 'On the x axis' },
  { dir: [0, 1, 0], kind: 'y', label: 'On the y axis' },
  { dir: [0, 0, 1], kind: 'z', label: 'On the z axis' },
];

export class Inference3d {
  lock: Way | null = null;
  extra: Vec3[] = [];
  private acquired: Vec3[] = [];
  private rest: { p: Vec3; t: number } | null = null;
  private edgeDir: Vec3 | null = null;
  private held: Way | null = null;
  private crossed: { rows: unknown; at: Vec3[] } = { rows: null, at: [] };

  constructor(private readonly vp: Viewport3D) {}

  reset(): void { this.lock = null; this.held = null; this.acquired = []; this.rest = null; this.extra = []; }

  lockTo(axis: 'x' | 'y' | 'z' | 'edge' | null): void {
    const next = axis === null ? null : axis === 'edge' ? (this.edgeDir ? { dir: this.edgeDir, kind: 'parallel' as const, label: 'Parallel to the edge' } : null) : WORLD.find((w) => w.kind === axis) ?? null;
    this.lock = next && this.lock && this.lock.kind === next.kind ? null : next;
  }

  hold(on: boolean): void { this.lock = on ? this.lock ?? this.held : null; }

  private gap(px: number, py: number, p: Vec3): number {
    const q = this.vp.project(p);
    return q ? Math.hypot(q.x - px, q.y - py) : Infinity;
  }

  private along(ray: Ray, from: Vec3, dir: Vec3): Vec3 | null {
    const k = lineParam(ray, from, dir);
    return k === null ? null : add(from, mul(dir, k));
  }

  private points(): Array<{ p: Vec3; kind: string }> {
    const out: Array<{ p: Vec3; kind: string }> = [{ p: [0, 0, 0], kind: 'origin' }];
    for (const p of this.extra) out.push({ p, kind: 'vertex' });
    const s = direct.state;
    if (s) {
      for (const g of s.guides) out.push({ p: g.from, kind: 'guide' }, { p: g.to, kind: 'guide' });
      for (const p of this.crossings()) out.push({ p, kind: 'guide' });
      for (const d of s.drawings) for (const c of d.curves) {
        const n = c.points.length;
        if (c.kind === 'circle') continue;
        if (n <= 6) for (const p of c.points) out.push({ p, kind: 'vertex' });
        else out.push({ p: c.points[0], kind: 'vertex' }, { p: c.points[n - 1], kind: 'vertex' });
        for (let i = 0; n <= 6 && i + 1 < n; i++) out.push({ p: mul(add(c.points[i], c.points[i + 1]), 0.5), kind: 'midpoint' });
      }
    }
    return out;
  }

  private crossings(): Vec3[] {
    const rows = direct.state?.guides ?? [];
    if (rows === this.crossed.rows) return this.crossed.at;
    const at: Vec3[] = [];
    const some = rows.slice(-60);
    for (let i = 0; i < some.length; i++) for (let j = i + 1; j < some.length; j++) {
      const u = sub(some[i].to, some[i].from), v = sub(some[j].to, some[j].from), w = sub(some[j].from, some[i].from);
      const n = cross(u, v), size = dot(n, n);
      if (size < 1e-12 * dot(u, u) * dot(v, v) || Math.abs(dot(w, n)) / Math.sqrt(size) > 1e-6 * Math.max(1, len(w))) continue;
      const k = dot(cross(w, v), n) / size, m = dot(cross(w, u), n) / size;
      if (k > -1e-9 && k < 1 + 1e-9 && m > -1e-9 && m < 1 + 1e-9) at.push(add(some[i].from, mul(u, k)));
    }
    this.crossed = { rows, at };
    return at;
  }

  private onGuide(px: number, py: number, ray: Ray, plane: Plane | null): Vec3 | null {
    let best: Vec3 | null = null, near = NEAR;
    for (const g of direct.state?.guides ?? []) {
      const way = sub(g.to, g.from);
      const k = lineParam(ray, g.from, way);
      if (k === null || k < 0 || k > 1) continue;
      const p = add(g.from, mul(way, k)), d = this.gap(px, py, p);
      if (d < near && (!plane || Math.abs(dot(sub(p, plane.origin), plane.n)) < 1e-6 * Math.max(1, len(p)))) { near = d; best = p; }
    }
    return best;
  }

  planeUnder(px: number, py: number, fallback: Plane): { plane: Plane; body: number | null; face: number | null } {
    const hit = this.vp.look(px, py).face;
    if (hit) {
      const flat = flatFace(this.vp, hit.body.data.id, hit.face);
      if (flat) return { plane: planeAt(hit.point, flat), body: hit.body.data.id, face: hit.face };
    }
    return { plane: fallback, body: null, face: null };
  }

  solve(px: number, py: number, plane: Plane | null, prev: Vec3 | null, now = performance.now()): Found | null {
    const f = this.seek(px, py, plane, prev, now);
    return f ? { ...f, p: clean(f.p, f.mark === 'point' || f.mark === 'mid' || f.mark === 'center' ? STORED : AIMED) } : null;
  }

  private seek(px: number, py: number, plane: Plane | null, prev: Vec3 | null, now: number): Found | null {
    const vp = this.vp;
    const ray = vp.rayAt(px, py);
    const seen = vp.look(px, py);
    const guides: GuideLine[] = [];
    if (seen.edge) {
      const v = seen.edge.body;
      const r = v.segmentsOf(seen.edge.edge);
      if (r && r[1] <= 1) {
        const e = v.data.edges.positions, o = r[0] * 6;
        this.edgeDir = unit([e[o + 3] - e[o], e[o + 4] - e[o + 1], e[o + 5] - e[o + 2]]);
      }
    }
    let base = plane ? planeHit(ray, plane.origin, plane.n) : seen.face?.point ?? null;
    if (!base) base = planeHit(ray, prev ?? [0, 0, 0], this.facing());
    if (!base) return null;

    let snap: { p: Vec3; label: string; mark: Found['mark'] } | null = null;
    if (seen.snap) snap = { p: seen.snap.p, label: LABEL[seen.snap.kind] ?? 'Point', mark: seen.snap.kind === 'midpoint' ? 'mid' : seen.snap.kind === 'center' ? 'center' : 'point' };
    let near = NEAR;
    if (!snap) for (const c of this.points()) {
      const g = this.gap(px, py, c.p);
      if (g < near) { near = g; snap = { p: c.p, label: c.kind === 'origin' ? 'Origin' : c.kind === 'guide' ? 'Guide' : LABEL[c.kind] ?? 'Point', mark: c.kind === 'midpoint' ? 'mid' : 'point' }; }
    }

    if (this.lock && prev) {
      const on = snap ? add(prev, mul(this.lock.dir, dot(sub(snap.p, prev), this.lock.dir) / dot(this.lock.dir, this.lock.dir))) : this.along(ray, prev, this.lock.dir);
      if (on) {
        guides.push({ a: prev, b: on, kind: this.lock.kind });
        if (snap) guides.push({ a: snap.p, b: on, kind: 'from' });
        return { p: on, label: snap ? `${snap.label}, ${this.lock.label.toLowerCase()}` : this.lock.label, guides, mark: 'line', free: false };
      }
    }

    if (snap) {
      this.settle(snap.p, now);
      const off = plane ? Math.abs(dot(sub(snap.p, plane.origin), plane.n)) : 0;
      if (plane && off > 1e-6 * Math.max(1, len(snap.p))) {
        const p = flatten(snap.p, plane);
        guides.push({ a: snap.p, b: p, kind: 'from' });
        return { p, label: `From ${snap.label.toLowerCase()}`, guides, mark: snap.mark, free: false };
      }
      return { p: snap.p, label: snap.label, guides, mark: snap.mark, free: false };
    }
    this.rest = null;

    const ways = this.ways(plane, prev);
    if (prev) {
      let best: { p: Vec3; way: Way; g: number } | null = null;
      for (const w of ways) {
        const q = this.along(ray, prev, w.dir);
        if (!q || dist(q, prev) < 1e-9) continue;
        const g = this.gap(px, py, q);
        if (g < NEAR && (!best || g < best.g - 1.5)) best = { p: q, way: w, g };
      }
      if (best) {
        this.held = best.way;
        let p = best.p;
        let label = best.way.label;
        guides.push({ a: prev, b: p, kind: best.way.kind });
        for (const a of this.acquired) {
          const k = dot(sub(a, prev), best.way.dir);
          const q = add(prev, mul(best.way.dir, k));
          if (this.gap(px, py, q) < NEAR && dist(q, a) > 1e-9) {
            p = q;
            guides[0].b = q;
            guides.push({ a, b: q, kind: 'from' });
            label = `${label}, from a point`;
            break;
          }
        }
        return { p, label, guides, mark: 'line', free: false };
      }
    }
    this.held = null;
    for (const a of this.acquired) {
      for (const w of ways) {
        const q = this.along(ray, a, w.dir);
        if (!q || dist(q, a) < 1e-9) continue;
        if (this.gap(px, py, q) < NEAR) {
          const p = plane ? flatten(q, plane) : q;
          guides.push({ a, b: p, kind: 'from' });
          return { p, label: 'From a point', guides, mark: 'line', free: false };
        }
      }
    }
    const beside = this.onGuide(px, py, ray, plane);
    if (beside) return { p: beside, label: 'Guide', guides, mark: 'line', free: false };
    if (seen.edge) {
      const e = seen.edge.point;
      if (!plane || Math.abs(dot(sub(e, plane.origin), plane.n)) < 1e-4 * Math.max(1, len(e))) return { p: e, label: 'On edge', guides, mark: 'edge', free: false };
    }
    return { p: base, label: seen.face && (!plane || Math.abs(dot(sub(seen.face.point, plane.origin), plane.n)) < 1e-4 * Math.max(1, len(base))) ? 'On face' : '', guides, mark: seen.face ? 'face' : 'none', free: true };
  }

  private settle(p: Vec3, now: number): void {
    if (!this.rest || dist(this.rest.p, p) > 1e-9) { this.rest = { p, t: now }; return; }
    if (now - this.rest.t > REST && !this.acquired.some((a) => dist(a, p) < 1e-9)) this.acquired = [...this.acquired.slice(-2), p];
  }

  private ways(plane: Plane | null, prev: Vec3 | null): Way[] {
    const out: Way[] = [];
    for (const w of WORLD) if (!plane || Math.abs(dot(w.dir, plane.n)) < 1e-6) out.push(w);
    if (plane && out.length < 2) out.push({ dir: plane.x, kind: 'parallel', label: 'Along the face' }, { dir: plane.y, kind: 'perpendicular', label: 'Up the face' });
    if (this.edgeDir && prev) {
      const e = plane ? sub(this.edgeDir, mul(plane.n, dot(this.edgeDir, plane.n))) : this.edgeDir;
      if (len(e) > 0.1) {
        const d = unit(e);
        const fresh = (v: Vec3): boolean => !out.some((w) => Math.abs(dot(w.dir, v)) > 0.99999);
        if (fresh(d)) out.push({ dir: d, kind: 'parallel', label: 'Parallel to the edge' });
        if (plane) { const s = cross(plane.n, d); if (fresh(s)) out.push({ dir: s, kind: 'perpendicular', label: 'Square to the edge' }); }
      }
    }
    return out;
  }

  private facing(): Vec3 {
    const d = this.vp.rig.direction();
    return [d.x, d.y, d.z];
  }
}

const flats = new WeakMap<object, Map<number, Vec3 | null>>();

export function flatFace(vp: Viewport3D, body: number, face: number): Vec3 | null {
  const v = vp.bodyViews.get(body);
  if (!v) return null;
  let map = flats.get(v.data);
  if (!map) { map = new Map(); flats.set(v.data, map); }
  const had = map.get(face);
  if (had !== undefined) return had;
  const n = v.data.normals, ix = v.data.indices;
  let first: Vec3 | null = null;
  let flat = true;
  for (const tri of v.trianglesOf(face)) {
    for (let k = 0; k < 3 && flat; k++) {
      const i = ix[tri * 3 + k] * 3;
      const q: Vec3 = [n[i], n[i + 1], n[i + 2]];
      if (!first) first = unit(q);
      else if (dot(first, unit(q)) < 0.99999) flat = false;
    }
    if (!flat) break;
  }
  const out = flat ? first : null;
  map.set(face, out);
  return out;
}
