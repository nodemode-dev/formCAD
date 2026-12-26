import type { Vec3 } from '../view3d/types';
import { docUrl, req } from '../u8/net';
import { bim, type Json } from './store';

export type GuideKind = 'x' | 'y' | 'parallel' | 'perpendicular' | 'extension' | 'track' | 'snap' | 'ghost';
export interface Guide { a: Vec3; b: Vec3; kind: GuideKind }
export interface Inferred { p: Vec3; guides: Guide[]; label: string; snap: string }

type P2 = [number, number];
interface Seg { a: P2; b: P2; kind: string; t?: number; id?: string }

const ANGLE = (3 * Math.PI) / 180;
const SNAP_WORDS: Record<string, string> = { end: 'endpoint', corner: 'corner', column: 'column', grid: 'grid crossing', mid: 'midpoint', guide: 'guide', element: 'element corner', on: 'on edge', track: 'tracking' };

function sub(a: P2, b: P2): P2 { return [a[0] - b[0], a[1] - b[1]]; }
function len(a: P2): number { return Math.hypot(a[0], a[1]); }
function dot(a: P2, b: P2): number { return a[0] * b[0] + a[1] * b[1]; }
function unit(a: P2): P2 { const l = len(a) || 1; return [a[0] / l, a[1] / l]; }

function nearestOn(p: P2, s: Seg): { q: P2; t: number; d: number } {
  const ab = sub(s.b, s.a);
  const l2 = dot(ab, ab) || 1e-12;
  const t = dot(sub(p, s.a), ab) / l2;
  const tc = Math.max(0, Math.min(1, t));
  const q: P2 = [s.a[0] + ab[0] * tc, s.a[1] + ab[1] * tc];
  return { q, t, d: len(sub(p, q)) };
}

function project(p: P2, origin: P2, dir: P2): P2 {
  const u = unit(dir);
  const k = dot(sub(p, origin), u);
  return [origin[0] + u[0] * k, origin[1] + u[1] * k];
}

class Inference {
  private points: { at: P2; kind: string }[] = [];
  private segs: Seg[] = [];
  guides: Seg[] = [];
  lock: 'x' | 'y' | null = null;
  private acquired: P2[] = [];
  private rest: { at: P2; t: number } | null = null;
  private lastEdge: Seg | null = null;
  private sig = '';
  private org: P2 = [0, 0];
  private asked = 0;
  columns = new Map<string, P2>();
  private beams = new Map<string, [P2, P2]>();

  async refresh(origin: Vec3, storey: string, force = false): Promise<void> {
    const sig = `${bim.docId}|${storey}|${origin[0]}|${origin[1]}`;
    if ((!force && sig === this.sig) || !bim.docId) return;
    this.sig = sig;
    this.org = [origin[0], origin[1]];
    const r = await req<Json>('GET', `${docUrl(bim.docId, 'building/snap')}?storey=${encodeURIComponent(storey)}`).catch(() => null);
    if (!r || sig !== this.sig) return;
    const o = this.org;
    this.points = ((r.points ?? []) as Json[]).map((q) => ({ at: [Number(q.at[0]) - o[0], Number(q.at[1]) - o[1]] as P2, kind: String(q.kind) }));
    this.segs = ((r.segments ?? []) as Json[]).map((s) => ({ a: [Number(s.a[0]) - o[0], Number(s.a[1]) - o[1]] as P2, b: [Number(s.b[0]) - o[0], Number(s.b[1]) - o[1]] as P2, kind: String(s.kind), t: s.t ? Number(s.t) : undefined, id: String(s.id ?? '') }));
  }

  /** Reads the axes of the columns and beams of every storey, for members that are drawn from one to the other. */
  async members(origin: Vec3): Promise<void> {
    const id = bim.docId, seq = ++this.asked;
    const r = await req<Json>('GET', docUrl(id, 'building/snap')).catch(() => null);
    if (!r || id !== bim.docId || seq !== this.asked) return;
    const at = (p: Json): P2 => [Number(p[0]) - origin[0], Number(p[1]) - origin[1]];
    this.columns = new Map(((r.points ?? []) as Json[]).filter((p) => p.kind === 'column').map((p) => [String(p.id), at(p.at as Json)]));
    this.beams = new Map(((r.segments ?? []) as Json[]).filter((s) => s.kind === 'beam').map((s) => [String(s.id), [at(s.a as Json), at(s.b as Json)]]));
  }

  /** The place on the axis of a beam nearest to a point: an end or the foot of the square from `prev` when it is that near. */
  onBeam(id: string, p: Vec3, prev: Vec3 | null, tol: number): P2 | null {
    const ends = this.beams.get(id);
    if (!ends) return null;
    const s: Seg = { a: ends[0], b: ends[1], kind: 'beam' }, q = nearestOn([p[0], p[1]], s).q, foot = prev && nearestOn([prev[0], prev[1]], s);
    const near = [ends[0], ends[1], ...(foot && foot.t > 0 && foot.t < 1 && foot.d > 1 ? [foot.q] : [])].map((x) => ({ x, d: len(sub(x, q)) })).filter((x) => x.d < tol).sort((a, b) => a.d - b.d)[0];
    return near ? near.x : q;
  }

  /** The way a straight wall can go when other walls meet it: square to itself. Null for anything that is free. */
  square(id: string): P2 | null {
    const own = this.segs.filter((s) => s.t && s.id === id), w = own.length === 1 ? own[0] : null;
    if (!w) return null;
    const met = this.segs.some((s) => s.t && s.id !== id && ([[w.a, s], [w.b, s], [s.a, w], [s.b, w]] as Array<[P2, Seg]>).some(([p, o]) => nearestOn(p, o).d <= Math.max(w.t ?? 0, s.t ?? 0) * 0.51));
    const u = unit(sub(w.b, w.a));
    return met ? [-u[1], u[0]] : null;
  }

  addGuide(a: Vec3, b: Vec3): void { this.guides.push({ a: [a[0], a[1]], b: [b[0], b[1]], kind: 'guide' }); }
  clearGuides(): void { this.guides = []; this.acquired = []; }
  reset(): void { this.acquired = []; this.rest = null; this.lastEdge = null; }

  solve(raw: Vec3, prev: Vec3 | null, tol: number, ghost: Vec3 | null = null, corners: Vec3[] = []): Inferred {
    const z = raw[2];
    const v = (q: P2): Vec3 => [q[0], q[1], z];
    let p: P2 = [raw[0], raw[1]];
    const guides: Guide[] = [];
    let snap = '';
    const segs = [...this.segs, ...this.guides];
    let best: { at: P2; kind: string } | null = null;
    let bd = tol;
    for (const q of this.points) { const d = len(sub(q.at, p)); if (d < bd) { bd = d; best = q; } }
    for (const s of segs) {
      const mid: P2 = [(s.a[0] + s.b[0]) / 2, (s.a[1] + s.b[1]) / 2];
      const d = len(sub(mid, p));
      if (d < bd && s.kind !== 'grid') { bd = d; best = { at: mid, kind: 'mid' }; }
      if (s.kind === 'guide') for (const e of [s.a, s.b]) { const de = len(sub(e, p)); if (de < bd) { bd = de; best = { at: e, kind: 'guide' }; } }
    }
    if (ghost && len(sub([ghost[0], ghost[1]], p)) < bd) { best = { at: [ghost[0], ghost[1]], kind: 'ghost' }; }
    if (!best && corners.length) best = { at: [corners[0][0], corners[0][1]], kind: 'element' };
    const now = performance.now();
    if (best) {
      p = best.at;
      snap = best.kind === 'ghost' ? 'suggestion' : SNAP_WORDS[best.kind] ?? best.kind;
      if (!this.rest || len(sub(this.rest.at, p)) > 1e-6) this.rest = { at: p, t: now };
      else if (now - this.rest.t > 350 && !this.acquired.some((a) => len(sub(a, p)) < 1e-6)) { this.acquired = [...this.acquired.slice(-1), p]; }
    } else {
      this.rest = null;
      let hovered: Seg | null = null;
      let hd = tol * 3;
      for (const s of segs) { const n = nearestOn(p, s); if (n.d < hd) { hd = n.d; hovered = s; } }
      if (hovered) this.lastEdge = hovered;
      let done = false;
      if (prev) {
        const a: P2 = [prev[0], prev[1]];
        const d = sub(p, a);
        const ang = Math.atan2(d[1], d[0]);
        const axis = this.lock ?? (Math.abs(Math.sin(ang)) < Math.sin(ANGLE) ? 'x' : Math.abs(Math.cos(ang)) < Math.sin(ANGLE) ? 'y' : null);
        if (axis && len(d) > tol) {
          p = project(p, a, axis === 'x' ? [1, 0] : [0, 1]);
          guides.push({ a: v(a), b: v(p), kind: axis });
          snap = axis === 'x' ? 'on the x axis' : 'on the y axis';
          done = true;
        } else if (this.lastEdge && len(d) > tol) {
          const e = unit(sub(this.lastEdge.b, this.lastEdge.a));
          const c = Math.abs(dot(unit(d), e));
          if (c > Math.cos(ANGLE)) {
            p = project(p, a, e);
            guides.push({ a: v(a), b: v(p), kind: 'parallel' }, { a: v(this.lastEdge.a), b: v(this.lastEdge.b), kind: 'parallel' });
            snap = 'parallel';
            done = true;
          } else if (c < Math.sin(ANGLE)) {
            p = project(p, a, [-e[1], e[0]]);
            guides.push({ a: v(a), b: v(p), kind: 'perpendicular' }, { a: v(this.lastEdge.a), b: v(this.lastEdge.b), kind: 'perpendicular' });
            snap = 'perpendicular';
            done = true;
          }
        }
      }
      if (!done) {
        for (const ac of this.acquired) {
          if (Math.abs(p[0] - ac[0]) < tol) { p = [ac[0], p[1]]; guides.push({ a: v(ac), b: v(p), kind: 'track' }); snap = 'tracking'; }
          if (Math.abs(p[1] - ac[1]) < tol) { p = [p[0], ac[1]]; guides.push({ a: v(ac), b: v(p), kind: 'track' }); snap = 'tracking'; }
        }
      }
      if (!snap) {
        for (const s of segs) {
          const n = nearestOn(p, s);
          const dir = sub(s.b, s.a);
          const off = len(sub(p, project(p, s.a, dir)));
          if ((n.t < 0 || n.t > 1) && off < tol && s.kind !== 'grid') {
            p = project(p, s.a, dir);
            guides.push({ a: v(n.t < 0 ? s.a : s.b), b: v(p), kind: 'extension' });
            snap = 'extension';
            break;
          }
          if (n.d < tol && n.t >= 0 && n.t <= 1) { p = n.q; snap = SNAP_WORDS.on; break; }
        }
      }
    }
    let label = snap;
    if (prev) {
      const d = sub(p, [prev[0], prev[1]]);
      const deg = ((Math.atan2(d[1], d[0]) * 180) / Math.PI + 360) % 360;
      label = `${Math.round(len(d))} mm · ${deg.toFixed(1)}°${snap ? ` · ${snap}` : ''}`;
    }
    if (this.lock) label = `${label}${label ? ' · ' : ''}${this.lock} locked`;
    return { p: v(p), guides, label, snap };
  }

  wallAt(p: Vec3): { a: number[]; b: number[]; t: number } | null {
    let best: Seg | null = null, bd = 1000;
    for (const s of this.segs) if (s.t) { const n = nearestOn([p[0], p[1]], s); if (n.d < bd) { bd = n.d; best = s; } }
    return best ? { a: best.a, b: best.b, t: best.t ?? 200 } : null;
  }

  guideLines(z: number): Guide[] { return this.guides.map((s) => ({ a: [s.a[0], s.a[1], z], b: [s.b[0], s.b[1], z], kind: 'snap' as GuideKind })); }
}

export const infer = new Inference();
