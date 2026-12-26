import type { Vec3 } from '../view3d/types';
import { planeHit, worldPerPixel } from '../u8/geo';
import { direct, type Args, type Area, type Drawing } from './api';
import { flatFace, type Found } from './infer3d';
import type { DirectTools, Tool } from './manager';
import { onFace } from './picked';
import { PushTool, unitName } from './push';
import { length as parse, two as sizes } from './units';
import { add, AIMED, at, clean, cross, dist, dot, flatten, fmt, len, mul, niceStep, planeAt, sub, unit, uv, type Plane } from './vec';

export type ShapeKind = 'line' | 'rect' | 'circle' | 'polygon' | 'arc' | 'freehand';

const MOVED = 5;
const HINT: Record<ShapeKind, string> = {
  line: 'Click points on a face or the ground. Shift holds the direction, arrows lock an axis.',
  rect: 'Click two corners, or drag. Type two sizes such as 40 x 30.',
  circle: 'Click the centre, then the edge, or type a radius.',
  polygon: 'Click the centre, then a corner, or type a radius.',
  arc: 'Click both ends, then pull the arc out.',
  freehand: 'Draw with the button held down. The stroke becomes lines and arcs.',
};
const NAME: Record<ShapeKind, string> = { line: 'Length', rect: 'Sizes', circle: 'Radius', polygon: 'Radius', arc: 'Height', freehand: '' };

export function arcPoints(a: Vec3, m: Vec3, b: Vec3, pl: Plane): Vec3[] {
  const [ax, ay] = uv(a, pl), [mx, my] = uv(m, pl), [bx, by] = uv(b, pl);
  const d = 2 * (ax * (my - by) + mx * (by - ay) + bx * (ay - my));
  if (Math.abs(d) < 1e-12) return [a, b];
  const A = ax * ax + ay * ay, M = mx * mx + my * my, B = bx * bx + by * by;
  const cx = (A * (my - by) + M * (by - ay) + B * (ay - my)) / d, cy = (A * (bx - mx) + M * (ax - bx) + B * (mx - ax)) / d;
  const r = Math.hypot(ax - cx, ay - cy);
  const a0 = Math.atan2(ay - cy, ax - cx), a1 = Math.atan2(my - cy, mx - cx), a2 = Math.atan2(by - cy, bx - cx);
  const turn = (x: number): number => ((x % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI);
  let sweep = turn(a2 - a0);
  if (turn(a1 - a0) > sweep) sweep -= 2 * Math.PI;
  return Array.from({ length: 33 }, (_x, i) => at(cx + r * Math.cos(a0 + (sweep * i) / 32), cy + r * Math.sin(a0 + (sweep * i) / 32), pl));
}

export class DrawTool implements Tool {
  readonly id: string;
  private plane: Plane | null = null;
  private body: number | null = null;
  private face: number | null = null;
  private pts: Vec3[] = [];
  private now: Vec3 | null = null;
  private from: { x: number; y: number } | null = null;
  private strokePts: Vec3[] = [];
  private static sides = 6;
  private static stay = false;

  constructor(private readonly host: DirectTools, private readonly kind: ShapeKind) { this.id = kind; }

  start(): void { this.host.vp.canvas.style.cursor = 'crosshair'; this.words(); }
  stop(): void { this.clear(); }

  private words(): void {
    const s = this.host.strip;
    s.say(HINT[this.kind]);
    s.value(this.kind === 'freehand' ? null : NAME[this.kind], this.size(), unitName());
    s.set([
      ...(this.kind === 'polygon' ? [{ id: 'less', label: '−', title: 'Fewer sides', on: false }, { id: 'sides', label: String(DrawTool.sides), title: 'Sides', on: false }, { id: 'more', label: '+', title: 'More sides', on: false }] : []),
      { id: 'stay', label: 'Keep drawing', title: 'Stay in this tool after a closed shape instead of going on to pull it', on: DrawTool.stay },
    ]);
  }

  private ground(): Plane {
    const p = this.host.vp.plane;
    return { origin: p.origin, x: p.x, y: cross(p.z, p.x), n: p.z };
  }

  private size(): string {
    const a = this.pts[0], b = this.now, pl = this.plane;
    if (!a || !b || !pl) return '';
    if (this.kind === 'rect') { const [u, v] = this.spans(a, b, pl); return `${fmt(Math.abs(u))} x ${fmt(Math.abs(v))}`; }
    if (this.kind === 'arc') return this.pts.length > 1 ? fmt(Math.abs(this.bulge(b))) : '';
    return fmt(dist(this.pts[this.pts.length - 1], b));
  }

  private spans(a: Vec3, b: Vec3, pl: Plane): [number, number] { const d = sub(b, a); return [dot(d, pl.x), dot(d, pl.y)]; }

  private bulge(p: Vec3): number {
    const [a, b] = this.pts, pl = this.plane as Plane;
    const side = cross(pl.n, unit(sub(b, a)));
    return dot(sub(p, mul(add(a, b), 0.5)), side);
  }

  private look(px: number, py: number): Found | null {
    const vp = this.host.vp;
    const inf = this.host.infer;
    if (!this.plane) {
      const under = inf.planeUnder(px, py, this.ground());
      const seen = under.face === null ? vp.look(px, py) : null;
      const f = inf.solve(px, py, seen && (seen.edge || seen.snap) ? null : under.plane, null);
      if (f) this.host.vp.light(under.face !== null && under.body !== null ? [{ body: under.body, face: under.face }] : []);
      return f && f.free ? { ...f, p: this.round(f.p, under.plane) } : f;
    }
    if (this.pts.length === 1) this.settle(px, py);
    const free = this.kind === 'rect' || this.kind === 'circle' || this.kind === 'polygon' || (this.kind === 'arc' && this.pts.length > 1);
    inf.extra = this.pts;
    const f = inf.solve(px, py, this.plane, free ? null : this.pts[this.pts.length - 1] ?? null);
    return f && f.free ? { ...f, p: this.round(f.p, this.plane) } : f;
  }

  /** Two corners of a body off the plane so far: draw in the face that holds both, or over its opening. */
  private reach(px: number, py: number): boolean {
    const vp = this.host.vp, a = this.pts[0], snap = vp.look(px, py).snap, pl = this.plane as Plane;
    const v = snap ? vp.bodyViews.get(snap.body) : undefined;
    if (!snap || !v) return false;
    const near = 1e-5 * Math.max(1, len(a), len(snap.p));
    if (Math.abs(dot(sub(snap.p, pl.origin), pl.n)) <= near) return false;
    let best: { n: Vec3; face: number } | null = null;
    for (const face of v.faceIds) {
      const n = flatFace(vp, snap.body, face);
      if (!n || Math.abs(dot(sub(a, v.faceCentroid(face)), n)) > near || Math.abs(dot(sub(snap.p, a), n)) > near) continue;
      if (!best || Math.abs(n[2]) > Math.abs(best.n[2])) best = { n, face };
    }
    if (!best) return false;
    const over = !onFace(v, best.face, mul(add(a, snap.p), 0.5), best.n);
    this.plane = planeAt(a, best.n);
    this.body = over ? null : snap.body;
    this.face = over ? null : best.face;
    return true;
  }

  private settle(px: number, py: number, more: Vec3[] = []): void {
    if (!more.length && this.reach(px, py)) return;
    const under = this.host.infer.planeUnder(px, py, this.ground());
    if (under.face === null || (under.face === this.face && under.body === this.body)) return;
    const pl = under.plane;
    const size = Math.max(1, ...[this.pts[0], ...more].map(len));
    if ([this.pts[0], ...more].some((p) => Math.abs(dot(sub(p, pl.origin), pl.n)) > 1e-5 * size)) return;
    this.plane = { ...pl, origin: this.pts[0] };
    this.body = under.body;
    this.face = under.face;
  }

  private round(p: Vec3, pl: Plane): Vec3 {
    const base = this.pts[this.pts.length - 1] ?? flatten([0, 0, 0], pl);
    const step = niceStep(worldPerPixel(this.host.vp, p) * 4);
    if (this.kind === 'circle' || this.kind === 'polygon' || this.kind === 'line') {
      const d = sub(p, base);
      if (this.pts.length && len(d) > 1e-9) return add(base, mul(unit(d), Math.max(step, Math.round(len(d) / step) * step)));
    }
    const [u, v] = this.spans(base, p, pl);
    const off = dot(sub(p, base), pl.n);
    return clean(add(add(base, add(mul(pl.x, Math.round(u / step) * step), mul(pl.y, Math.round(v / step) * step))), mul(pl.n, off)), AIMED);
  }

  private show(f: Found | null): void {
    const l = this.host.layer;
    l.found = f;
    if (f) this.now = f.p;
    l.chain = this.shape(this.now);
    l.chainClosed = this.kind === 'rect' || this.kind === 'circle' || this.kind === 'polygon';
    const s = this.size();
    l.tag = s ? `${s} ${unitName()}`.trim() : '';
    l.tagAt = f?.p ?? null;
    if (this.kind !== 'freehand') this.host.strip.value(NAME[this.kind], s, unitName());
    this.host.vp.invalidate();
  }

  private shape(p: Vec3 | null): Vec3[] {
    const pl = this.plane, a = this.pts[0];
    if (!pl || !a || !p) return [];
    if (this.kind === 'line') return [...this.pts, p];
    if (this.kind === 'arc') return this.pts.length < 2 ? [a, p] : arcPoints(a, this.top(p), this.pts[1], pl);
    if (this.kind === 'rect') { const [u, v] = this.spans(a, p, pl); return [a, add(a, mul(pl.x, u)), add(a, add(mul(pl.x, u), mul(pl.y, v))), add(a, mul(pl.y, v))]; }
    const n = this.kind === 'circle' ? 64 : DrawTool.sides;
    const r = sub(p, a);
    const s = cross(pl.n, r);
    return Array.from({ length: n }, (_x, i) => add(a, add(mul(r, Math.cos((2 * Math.PI * i) / n)), mul(s, Math.sin((2 * Math.PI * i) / n)))));
  }

  private top(p: Vec3): Vec3 {
    const [a, b] = this.pts, pl = this.plane as Plane;
    return add(mul(add(a, b), 0.5), mul(cross(pl.n, unit(sub(b, a))), this.bulge(p)));
  }

  hover(px: number, py: number): boolean { this.show(this.look(px, py)); return true; }

  press(px: number, py: number): boolean {
    this.from = { x: px, y: py };
    if (this.kind === 'freehand') {
      const under = this.host.infer.planeUnder(px, py, this.ground());
      this.plane = under.plane;
      this.body = under.body;
      this.face = under.face;
      this.strokePts = [];
      this.sample(px, py);
      return true;
    }
    const f = this.look(px, py);
    if (!f) return false;
    if (!this.pts.length) {
      const under = this.host.infer.planeUnder(px, py, this.ground());
      this.body = under.body;
      this.face = under.face;
      this.plane = { ...under.plane, origin: f.p };
      this.pts = [f.p];
      this.host.infer.extra = this.pts;
      this.show({ ...f });
      return true;
    }
    this.show(f);
    this.from = null;
    void this.take(f.p);
    return true;
  }

  private sample(px: number, py: number): void {
    const pl = this.plane as Plane;
    const p = planeHit(this.host.vp.rayAt(px, py), pl.origin, pl.n);
    if (!p) return;
    this.strokePts.push(p);
    const l = this.host.layer;
    l.found = null;
    l.chain = this.strokePts;
    l.chainClosed = false;
    this.host.vp.invalidate();
  }

  drag(px: number, py: number): void {
    if (this.kind === 'freehand') { this.sample(px, py); return; }
    this.show(this.look(px, py));
  }

  release(px: number, py: number): void {
    const f = this.from;
    this.from = null;
    if (this.kind === 'freehand') { void this.finishStroke(); return; }
    if (!f || this.pts.length !== 1 || Math.hypot(px - f.x, py - f.y) < MOVED || !this.now) return;
    void this.take(this.now);
  }

  click(): boolean { return true; }

  private target(): Args {
    const pl = this.plane as Plane;
    return this.body !== null && this.face !== null ? { body: this.body, face: this.face } : { plane: { origin: pl.origin, normal: pl.n, x: pl.x } };
  }

  private async take(p: Vec3): Promise<void> {
    if (this.host.busy) return;
    const last = this.pts[this.pts.length - 1];
    if (dist(p, last) < 1e-9) return;
    if (this.body === null && this.pts.length === 1) { const m = this.host.vp.project(mul(add(last, p), 0.5)); if (m) this.settle(m.x, m.y, [p]); }
    if (this.kind === 'arc' && this.pts.length === 1) { this.pts.push(p); this.show(null); return; }
    if (this.kind === 'arc') { if (Math.abs(this.bulge(p)) < 1e-9) return; await this.send([{ type: 'arc', a: this.pts[0], m: this.top(p), b: this.pts[1] }], false); return; }
    if (this.kind === 'line') { await this.send([{ type: 'line', a: last, b: p }], true); return; }
    if (this.kind === 'circle') { await this.send([{ type: 'circle', c: this.pts[0], r: dist(p, this.pts[0]) }], false); return; }
    const ring = this.shape(p);
    if (this.kind === 'rect') { const [u, v] = this.spans(this.pts[0], p, this.plane as Plane); if (Math.min(Math.abs(u), Math.abs(v)) < 1e-9) return; }
    await this.send([{ type: 'poly', points: ring }], false);
  }

  private areas(): Array<{ d: Drawing; a: Area }> { return (direct.state?.drawings ?? []).flatMap((d) => d.regions.map((a) => ({ d, a }))); }

  private async send(shapes: Args[], chain: boolean): Promise<void> {
    const had = new Set(this.areas().map(({ d, a }) => `${d.id}:${a.at.map((v) => v.toFixed(5)).join()}:${a.area.toFixed(6)}`));
    const made = await this.host.run('facedraw', { ...this.target(), shapes });
    if (!made && this.host.tool === this) { this.clear(); this.words(); }
    if (!made) return;
    const fresh = this.areas().filter(({ d, a }) => d.id === made.id && !had.has(`${d.id}:${a.at.map((v) => v.toFixed(5)).join()}:${a.area.toFixed(6)}`));
    if (fresh.length) { this.done(fresh); return; }
    if (this.host.tool !== this) return;
    if (!chain) { this.clear(); this.words(); return; }
    this.pts.push(shapes[0].b as Vec3);
    this.host.infer.lock = null;
    this.show(null);
  }

  private done(fresh: Array<{ d: Drawing; a: Area }>): void {
    const here = this.host.tool === this;
    if (here) this.clear();
    if (here && DrawTool.stay) { this.words(); return; }
    const best = fresh.reduce((x, y) => (y.a.area < x.a.area ? y : x));
    const push = this.host.handOver(this, 'push');
    if (push instanceof PushTool) push.aim(best.a, best.d);
  }

  private async finishStroke(): Promise<void> {
    const pts = this.strokePts;
    if (pts.length < 3 || !this.plane) { this.clear(); this.words(); return; }
    const made = await this.host.run('facestroke', { ...this.target(), points: pts });
    const spot = made?.at as Vec3 | undefined;
    if (made?.closed && spot) {
      const row = this.areas().filter(({ d }) => d.id === made.id).sort((x, y) => dist(x.a.at, spot) - dist(y.a.at, spot));
      if (row.length) { this.done(row.slice(0, 1)); return; }
    }
    if (this.host.tool !== this) return;
    this.clear();
    this.words();
  }

  private clear(): void {
    this.plane = null;
    this.body = this.face = null;
    this.pts = [];
    this.now = null;
    this.strokePts = [];
    this.host.infer.reset();
    this.host.layer.clear();
    this.host.vp.light([]);
  }

  value(text: string): void {
    const pl = this.plane, a = this.pts[this.pts.length - 1], b = this.now;
    if (!pl || !a) return;
    if (this.kind === 'rect') {
      const two = sizes(text);
      const u0 = b ? Math.sign(this.spans(a, b, pl)[0]) || 1 : 1, v0 = b ? Math.sign(this.spans(a, b, pl)[1]) || 1 : 1;
      if (!two.length) return;
      void this.take(add(a, add(mul(pl.x, two[0] * u0), mul(pl.y, (two[1] ?? two[0]) * v0))));
      return;
    }
    const v = parse(text);
    if (v === null || v === 0) return;
    if (this.kind === 'arc' && this.pts.length > 1) {
      const side = cross(pl.n, unit(sub(this.pts[1], this.pts[0])));
      void this.take(add(mul(add(this.pts[0], this.pts[1]), 0.5), mul(side, v * (b && this.bulge(b) < 0 ? -1 : 1))));
      return;
    }
    const d = b && dist(a, b) > 1e-9 ? unit(sub(b, a)) : pl.x;
    void this.take(add(a, mul(d, v)));
  }

  key(e: KeyboardEvent): boolean {
    const inf = this.host.infer;
    if (e.key === 'Shift') { if (!e.repeat) { inf.hold(true); const up = (): void => { inf.hold(false); window.removeEventListener('keyup', up, true); }; window.addEventListener('keyup', up, true); } return true; }
    const lock = ({ ArrowRight: 'x', ArrowLeft: 'y', ArrowUp: 'z', ArrowDown: 'edge' } as const)[e.key as 'ArrowRight'];
    if (lock && this.pts.length) { inf.lockTo(lock); return true; }
    return false;
  }

  chip(id: string): void {
    if (id === 'stay') DrawTool.stay = !DrawTool.stay;
    else if (id === 'less') DrawTool.sides = Math.max(3, DrawTool.sides - 1);
    else if (id === 'more') DrawTool.sides = Math.min(64, DrawTool.sides + 1);
    this.words();
    this.show(null);
  }

  cancel(): boolean {
    if (!this.pts.length && !this.strokePts.length) return false;
    this.clear();
    this.words();
    return true;
  }
}
