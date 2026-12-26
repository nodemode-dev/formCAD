import { view3d } from '../view3d/mount';
import type { BodyView } from '../view3d/body-view';
import { DEFAULT_BODY_COLOR } from '../view3d/kit';
import type { Vec3 } from '../view3d/types';
import { api } from '../io/api';
import { docStore } from '../ui/doc-store';
import { t } from '../ui/i18n';
import { lineParam, worldPerPixel } from '../u8/geo';
import { direct, type Area, type Args, type Drawing } from './api';
import { edgeTarget, NoShape, wayFor, wayNamed, type EdgeTarget } from './edge-grab';
import { flatFace } from './infer3d';
import { Trial, type DirectTools, type Tool } from './manager';
import { Lift, patchOfArea, patchOfFace, Ring } from './shapes';
import { length as parse, typed } from './units';
import { add, at, cross, dist, dot, fmt, len, mul, neat, niceStep, planeAt, STORED, sub, unit, uv } from './vec';

type Mode = 'same' | 'add' | 'new' | 'follow' | 'ridge' | 'hollow';

interface AreaTarget { kind: 'area'; drawing: Drawing; area: Area; point: Vec3; dir: Vec3 }
interface FaceTarget { kind: 'face'; body: number; face: number; point: Vec3; dir: Vec3 }
interface TubeTarget { kind: 'tube'; body: number; face: number; point: Vec3; dir: Vec3; axis: Vec3; centre: Vec3; radius: number; hole: boolean }
type Target = AreaTarget | FaceTarget | TubeTarget | EdgeTarget;

interface Live { target: Target; d: number; x0: number; y0: number; start: number; steep: boolean; perPx: number; moved: boolean; sticky: boolean; typed: boolean; locked: boolean; shape: Lift | Ring | NoShape; label: string }

const FAR = 4;
const TWICE = 450;
const SURE = 24;
const UNITS: Record<number, string> = { 1: 'in', 2: 'ft', 4: 'mm', 5: 'cm', 6: 'm', 14: 'dm' };

export const unitName = (): string => {
  const mm = direct.state?.mm ?? 1;
  const k = ([[25.4, 1], [304.8, 2], [1, 4], [10, 5], [1000, 6], [100, 14]] as const).find(([v]) => Math.abs(v - mm) < 1e-6);
  return k ? UNITS[k[1]] : '';
};

export function tubeOf(v: BodyView, face: number): { axis: Vec3; centre: Vec3; radius: number; hole: boolean } | null {
  const ps: Vec3[] = [], ns: Vec3[] = [];
  const seen = new Set<number>();
  for (const tri of v.trianglesOf(face)) for (let k = 0; k < 3; k++) {
    const i = v.data.indices[tri * 3 + k];
    if (seen.has(i)) continue;
    seen.add(i);
    ps.push([v.data.positions[i * 3], v.data.positions[i * 3 + 1], v.data.positions[i * 3 + 2]]);
    ns.push(unit([v.data.normals[i * 3], v.data.normals[i * 3 + 1], v.data.normals[i * 3 + 2]]));
  }
  let far = -1, best = 0;
  for (let i = 1; i < ns.length; i++) { const s = len(cross(ns[0], ns[i])); if (s > best) { best = s; far = i; } }
  if (far < 0 || best < 0.05) return null;
  const axis = unit(cross(ns[0], ns[far]));
  const pl = planeAt(ps[0], axis);
  let sx = 0, sy = 0, sxx = 0, syy = 0, sxy = 0, sxz = 0, syz = 0, sz = 0;
  const flat = ps.map((p) => uv(p, pl));
  for (const [x, y] of flat) { const z = x * x + y * y; sx += x; sy += y; sxx += x * x; syy += y * y; sxy += x * y; sxz += x * z; syz += y * z; sz += z; }
  const n = flat.length;
  const a = sxx - sx * sx / n, b = sxy - sx * sy / n, c = syy - sy * sy / n, d = (sxz - sx * sz / n) / 2, e = (syz - sy * sz / n) / 2;
  const det = a * c - b * b;
  if (Math.abs(det) < 1e-18) return null;
  const cx = (d * c - e * b) / det, cy = (e * a - d * b) / det;
  const radius = Math.sqrt(flat.reduce((s, [x, y]) => s + (x - cx) ** 2 + (y - cy) ** 2, 0) / n);
  const centre = at(cx, cy, pl);
  let out = 0;
  for (let i = 0; i < n; i++) {
    const r = Math.hypot(flat[i][0] - cx, flat[i][1] - cy);
    if (Math.abs(r - radius) > radius * 2e-3 || Math.abs(dot(ns[i], axis)) > 0.02) return null;
    out += dot(ns[i], sub(ps[i], centre));
  }
  return { axis, centre, radius, hole: out < 0 };
}

export class PushTool implements Tool {
  readonly id = 'push';
  private live: Live | null = null;
  private hot: Target | null = null;
  private mode: Mode = 'same';
  private last: { d: number; of: (v: number) => number; run: (d: number) => Promise<boolean> } | null = null;
  private readonly trial: Trial;
  private ready: Target | null = null;
  private rest: [number, number] | null = null;
  private spot: [number, number] = [0, 0];
  private pressed = 0;
  private static kept: { doc: string; d: number } | null = null;

  private get before(): number | null { return PushTool.kept?.doc === docStore.activeId ? PushTool.kept.d : null; }

  constructor(private readonly host: DirectTools) {
    this.trial = new Trial(host, (bodies, changed) => {
      const l = this.live;
      if (!l || l.target.kind === 'area' && !l.target.drawing.face) return;
      host.layer.exact(bodies);
      host.vp.setProxyBody(changed[0] ?? null);
      l.shape.group.visible = bodies.length === 0;
    }, () => {
      const l = this.live;
      if (!l || (l.target.kind !== 'edge' && !this.shaping)) return;
      host.layer.exact(null);
      host.vp.setProxyBody(null);
      host.layer.tag = `${this.shown(l)} ${unitName()} · ${t('Not possible here')}`;
      host.vp.invalidate();
    });
  }

  private get shaping(): boolean { return this.mode === 'ridge' || this.mode === 'hollow'; }

  private shone = '';
  private done: ((d: number) => void) | null = null;

  hold(body: number, face: number, point: Vec3, dir: Vec3, done: (d: number) => void): void {
    this.ready = { kind: 'face', body, face, point, dir };
    this.done = done;
  }

  start(): void { this.words(); }

  stop(): void { this.drop(); this.last = null; }

  aim(area: Area, drawing: Drawing): void {
    this.ready = { kind: 'area', drawing, area, point: area.at, dir: drawing.normal };
    this.host.layer.heat(area);
    this.words();
  }

  private words(): void {
    const s = this.host.strip;
    const l = this.live;
    const tube = l?.target.kind === 'tube';
    s.say(l ? (l.typed ? 'Press Enter to accept the distance.' : l.sticky ? 'Move and click to finish, or type a distance.' : 'Let go to finish. Ctrl changes the result, arrows set the direction.') : this.before !== null ? 'Drag a face, an edge or a corner. Double click a face to repeat the last distance.' : 'Drag a face, a drawn area, a line, an edge or a corner. A round face changes its radius.');
    s.value(tube ? 'Radius' : 'Distance', l ? this.shown(l) : this.last ? fmt(this.last.d) : '', unitName());
    const area = l?.target.kind === 'area' || (!l && this.ready?.kind === 'area');
    s.set(l?.target.kind === 'edge' ? [] : [
      { id: 'same', label: area ? 'Join or cut' : 'Move face', title: area ? 'Pull out to add, push in to cut' : 'Stretch the solid in one feature', on: this.mode === 'same' },
      ...(area ? [] : [{ id: 'follow', label: 'Follow sides', title: 'The faces beside it stretch in their own direction', on: this.mode === 'follow' },
        { id: 'ridge', label: 'Ridge', title: 'Raise the middle of the face, so a flat roof becomes a gable', on: this.mode === 'ridge' },
        { id: 'hollow', label: 'Hollow', title: 'Open this face and leave walls as thick as you drag or type', on: this.mode === 'hollow' },
        { id: 'add', label: 'New step', title: 'Start a new extrusion from this face (Ctrl)', on: this.mode === 'add' }]),
      { id: 'new', label: 'New body', title: 'Keep the result as its own body (Ctrl)', on: this.mode === 'new' },
    ]);
  }

  private shown(l: Live): string { return fmt(l.target.kind === 'tube' ? this.radius(l.target, l.d) : l.d); }

  private radius(t: TubeTarget, d: number): number { return t.hole ? t.radius - d : t.radius + d; }

  private find(px: number, py: number): Target | null {
    const vp = this.host.vp;
    const held = this.mode === 'same' ? edgeTarget(vp, this.host.layer, px, py) : null;
    if (held) return held;
    const area = this.host.layer.areaAt(px, py);
    const face = vp.look(px, py).face;
    if (area && (!face || dist(area.point, vp.rayAt(px, py).origin) <= face.distance * (1 + 2e-3))) {
      const n = area.drawing.normal;
      return { kind: 'area', drawing: area.drawing, area: area.area, point: area.point, dir: n };
    }
    if (!face) return null;
    const body = face.body.data.id;
    const n = flatFace(vp, body, face.face);
    if (n) return { kind: 'face', body, face: face.face, point: face.point, dir: n };
    const tube = tubeOf(face.body, face.face);
    if (!tube) return null;
    const w = sub(face.point, tube.centre);
    const out = unit(sub(w, mul(tube.axis, dot(w, tube.axis))));
    return { kind: 'tube', body, face: face.face, point: face.point, dir: tube.hole ? mul(out, -1) : out, ...tube };
  }

  private glow(t: Target | null): void {
    this.host.layer.heat(t?.kind === 'area' ? t.area : null);
    const e = t?.kind === 'edge' ? t : null;
    this.host.vp.light(t && t.kind !== 'area' && !e ? [{ body: t.body, face: t.face }] : [], e?.edge ? [{ body: e.body, edge: e.edge }] : []);
    this.host.layer.chain = e && !e.edge ? e.ends : [];
    this.host.layer.found = e?.what === 'corner' ? { p: e.point, label: '', guides: [], mark: 'point', free: false } : null;
    this.host.vp.canvas.style.cursor = t ? 'grab' : '';
    const seen = e && !e.edge ? e.ends.join() : '';
    if (seen !== this.shone) this.host.vp.invalidate();
    this.shone = seen;
  }

  hover(px: number, py: number): boolean {
    if (this.live) { if (this.live.sticky && !this.live.typed) this.track(px, py); return true; }
    if (this.rest && Math.hypot(px - this.rest[0], py - this.rest[1]) > FAR) this.rest = null;
    this.spot = [px, py];
    this.hot = this.find(px, py);
    if (this.hot) this.ready = null;
    if (!this.ready) this.glow(this.hot);
    return true;
  }

  press(px: number, py: number): boolean {
    if (this.live) return true;
    const t = this.done && this.ready ? this.ready : this.find(px, py);
    if (!t) return false;
    this.pressed = performance.now();
    this.begin(t, px, py);
    return true;
  }

  private begin(t: Target, px: number, py: number): void {
    const vp = this.host.vp;
    this.ready = null;
    this.glow(t);
    const ray = vp.rayAt(px, py);
    const steep = Math.abs(dot(unit(ray.direction), t.dir)) > 0.97;
    const body = t.kind === 'area' ? null : vp.bodyViews.get(t.body) ?? null;
    const colour = body?.data.color || DEFAULT_BODY_COLOR;
    const shape = t.kind === 'edge' ? new NoShape() : t.kind === 'tube' && body ? new Ring(body, t.face, t.axis, t.centre, vp.kit.palette)
      : new Lift(t.kind === 'area' ? patchOfArea(t.area, t.drawing.normal) : patchOfFace(body as BodyView, t.face, t.dir), vp.kit.palette, colour, t.kind !== 'area' || t.drawing.face);
    this.host.layer.work.add(shape.group);
    this.host.layer.veil(t.kind === 'area');
    shape.group.visible = false;
    this.live = { target: t, d: 0, x0: px, y0: py, start: lineParam(ray, t.point, t.dir) ?? 0, steep, perPx: worldPerPixel(vp, t.point), moved: false, sticky: false, typed: false, locked: false, shape, label: '' };
    vp.canvas.style.cursor = 'grabbing';
    if (t.kind !== 'area') this.host.made({ handle: t.body });
    this.words();
  }

  drag(px: number, py: number): void {
    const l = this.live;
    if (!l || l.typed) return;
    if (!l.moved && Math.hypot(px - l.x0, py - l.y0) < FAR) return;
    l.moved = true;
    this.track(px, py);
  }

  private track(px: number, py: number): void {
    const l = this.live as Live;
    this.spot = [px, py];
    const vp = this.host.vp;
    const t = l.target;
    if (t.kind === 'edge' && !l.locked) {
      const dx = px - l.x0, dy = py - l.y0;
      if (Math.hypot(dx, dy) > SURE) l.locked = true;
      this.turn(l, t, wayFor(vp, t, dx, dy));
    }
    let d = l.steep ? (l.y0 - py) * l.perPx : (lineParam(vp.rayAt(px, py), t.point, t.dir) ?? l.start) - l.start;
    const step = niceStep(l.perPx * 4);
    l.label = '';
    const snap = vp.look(px, py).snap;
    const up = snap && (t.kind === 'area' || snap.body !== t.body || t.kind === 'face' || t.kind === 'edge') ? dot(sub(snap.p, t.point), t.dir) : null;
    if (t.kind !== 'tube' && up !== null && Math.abs(up) > step / 100) { d = neat(up, STORED, Math.max(Math.abs(up), ...(snap as { p: Vec3 }).p.map(Math.abs))); l.label = 'Up to the point'; }
    else if (this.before !== null && Math.abs(d - this.before) < l.perPx * 5) { d = this.before; l.label = 'Same as before'; }
    else if (t.kind === 'tube') { const r = Math.max(step, Math.round(this.radius(t, d) / step) * step); d = t.hole ? t.radius - r : r - t.radius; }
    else d = Math.round(d / step) * step;
    this.show(d);
  }

  private turn(l: Live, t: EdgeTarget, way: Vec3): void {
    if (t.dir === way) return;
    t.dir = way;
    const ray = this.host.vp.rayAt(l.x0, l.y0);
    l.steep = Math.abs(dot(unit(ray.direction), way)) > 0.97;
    l.start = lineParam(ray, t.point, way) ?? 0;
  }

  private show(d: number): void {
    const l = this.live as Live;
    l.d = d;
    const line = l.target.kind === 'edge' ? l.target : null;
    if (line) this.host.layer.chain = line.ends.map((p) => add(p, mul(line.dir, d)));
    if (line) this.host.layer.extraGuides = [{ a: line.point, b: add(line.point, mul(line.dir, d)), kind: Math.abs(line.dir[2]) > 0.999 ? 'z' : Math.abs(line.dir[0]) > 0.999 ? 'x' : Math.abs(line.dir[1]) > 0.999 ? 'y' : 'from' }];
    l.shape.set(l.target.kind === 'tube' && l.target.hole ? -d : d);
    if (!l.shape.group.visible && !this.exacting && !this.shaping) l.shape.group.visible = true;
    this.host.layer.tag = `${this.shown(l)} ${unitName()}`.trim();
    this.host.layer.tagAt = add(l.target.point, mul(l.target.dir, d));
    this.host.layer.found = null;
    if (l.label) this.host.layer.tag = `${this.host.layer.tag} · ${t(l.label)}`;
    this.host.strip.value(l.target.kind === 'tube' ? 'Radius' : 'Distance', this.shown(l), unitName());
    const ask = this.exact(l, d);
    if (ask && Math.abs(d) > 1e-9) this.trial.ask(ask.what, ask.args);
    this.host.vp.invalidate();
  }

  private get exacting(): boolean { return this.host.vp.proxyBody !== null; }

  private exact(l: Live, d: number): { what: string; args: Args } | null {
    const t = l.target;
    if (t.kind === 'edge') return { what: 'moveedge', args: { ...t.held, vector: mul(t.dir, d) } };
    if (t.kind === 'face' && this.mode === 'hollow') return { what: 'hollow', args: { body: t.body, faces: [t.face], thickness: Math.abs(d) } };
    if (t.kind === 'face' && this.mode === 'ridge') return { what: 'moveedge', args: { body: t.body, face: t.face, middle: 'long', distance: d } };
    if (t.kind === 'tube') return this.radius(t, d) > 0 ? { what: 'radius', args: { body: t.body, faces: [t.face], radius: this.radius(t, d) } } : null;
    if (t.kind === 'face' && (this.mode === 'same' && d < 0 || this.mode === 'follow')) return { what: 'push', args: { body: t.body, faces: [t.face], distance: d, follow: this.mode === 'follow' } };
    if (t.kind === 'area' && t.drawing.face && d < 0 && this.mode === 'same') return { what: 'pull', args: { sketch: t.drawing.id, at: t.area.at, distance: d, result: 'auto' } };
    return null;
  }

  release(px: number, py: number): void {
    const l = this.live;
    if (!l) return;
    if (l.sticky) {
      if (l.typed) { void this.commit(); return; }
      const twice = this.before !== null && performance.now() - this.pressed < TWICE && Math.hypot(px - l.x0, py - l.y0) < FAR;
      if (twice) this.show(this.before as number); else this.track(px, py);
      void this.commit();
      return;
    }
    if (l.moved) { void this.commit(); return; }
    l.sticky = true;
    l.moved = true;
    this.words();
  }

  click(): boolean { return true; }

  private action(t: Target, mode: Mode): { command: string; args: (d: number) => Args } {
    if (t.kind === 'edge') return { command: 'moveedge', args: (d) => ({ ...t.held, ...t.spent, vector: mul(t.dir, d) }) };
    if (t.kind === 'face' && mode === 'hollow') return { command: 'shell', args: (d) => ({ body: t.body, faces: [t.face], value: Math.abs(d) }) };
    if (t.kind === 'face' && mode === 'ridge') return { command: 'moveedge', args: (d) => ({ body: t.body, face: t.face, middle: 'long', distance: d }) };
    if (t.kind === 'area') return { command: 'facepull', args: (d) => ({ sketch: t.drawing.id, at: t.area.at, distance: d, result: mode === 'new' ? 'new' : 'auto' }) };
    if (t.kind === 'tube') return { command: 'pushpull', args: (d) => ({ body: t.body, faces: [t.face], radius: this.radius(t, d) }) };
    if (mode === 'add' || mode === 'new') return { command: 'pushpull', args: (d) => ({ body: t.body, faces: [t.face], distance: d, result: mode === 'add' && d < 0 ? 'cut' : mode }) };
    return { command: 'pushpull', args: (d) => ({ body: t.body, faces: [t.face], distance: d, follow: mode === 'follow' }) };
  }

  private async commit(): Promise<void> {
    const l = this.live;
    if (!l) return;
    const done = this.done;
    if (Math.abs(l.d) < 1e-9) { this.drop(); this.words(); done?.(0); return; }
    this.trial.stop();
    const act = this.action(l.target, this.mode);
    const d = l.d;
    const made = await this.host.run(act.command, act.args(d));
    this.drop();
    if (made) { PushTool.kept = { doc: docStore.activeId ?? '', d }; const t = l.target; this.last = { d, of: (v) => this.from(t, v), run: async (v) => !!(await this.host.run(act.command, act.args(v))) }; this.rest = this.spot; }
    if (made && this.shaping) this.mode = 'same';
    this.words();
    done?.(made && l.target.kind === 'face' ? d : 0);
  }

  private drop(): void {
    this.trial.stop();
    const l = this.live;
    this.live = null;
    this.ready = null;
    if (l) { this.host.layer.work.remove(l.shape.group); l.shape.dispose(); }
    this.host.layer.exact(null);
    this.host.vp.setProxyBody(null);
    this.host.layer.tag = '';
    this.host.layer.tagAt = null;
    this.host.layer.extraGuides = [];
    this.host.layer.veil(false);
    this.glow(null);
  }

  typing(text: string): void {
    const v = parse(text);
    if (!this.live) {
      if (this.last && this.rest) return;
      const t = this.ready ?? this.hot;
      if (!t) return;
      const at = this.host.vp.project(t.point) ?? { x: this.host.vp.size.w / 2, y: this.host.vp.size.h / 2 };
      this.begin(t, at.x, at.y);
      (this.live as Live | null)!.sticky = true;
    }
    const l = this.live as unknown as Live;
    l.typed = true;
    if (v !== null) this.show(this.from(l.target, v));
    this.words();
  }

  private from(t: Target, v: number): number { return t.kind === 'tube' ? (t.hole ? t.radius - v : v - t.radius) : v; }

  value(text: string): void {
    const v = typed(text);
    const l = this.live;
    if (l) {
      if (v === null) { l.typed = false; this.words(); return; }
      this.show(this.from(l.target, v));
      void this.commit();
      return;
    }
    if (v !== null && this.last) void this.again(v);
  }

  private async again(v: number): Promise<void> {
    const id = docStore.activeId;
    const last = this.last;
    if (!id || !last) return;
    this.host.busy = true;
    try { await api.undo(id); await Promise.all([view3d()?.refresh(), direct.load()]); } catch { return; } finally { this.host.busy = false; }
    if (await last.run(last.of(v))) { last.d = last.of(v); PushTool.kept = { doc: id, d: last.d }; }
    this.rest = this.spot;
    this.words();
  }

  key(e: KeyboardEvent): boolean {
    if (e.key === 'Control' && !e.repeat) {
      const order: Mode[] = this.live?.target.kind === 'area' ? ['same', 'new'] : ['same', 'add', 'new'];
      this.chip(order[(order.indexOf(this.mode) + 1) % order.length]);
      return true;
    }
    const l = this.live;
    const axis = l?.target.kind === 'edge' ? ({ ArrowRight: 'x', ArrowLeft: 'y', ArrowUp: 'z' } as const)[e.key as 'ArrowRight'] : undefined;
    if (l && l.target.kind === 'edge' && axis) {
      const way = wayNamed(l.target, axis);
      if (way) { l.locked = true; this.turn(l, l.target, way); if (l.typed) this.show(l.d); else this.track(...this.spot); }
      return true;
    }
    if (l && /^Arrow(Up|Right|Down|Left)$/.test(e.key)) {
      const out = e.key === 'ArrowUp' || e.key === 'ArrowRight';
      const size = Math.abs(l.d) || niceStep(l.perPx * 40);
      l.sticky = true;
      l.typed = true;
      this.show(out ? size : -size);
      this.words();
      return true;
    }
    if (e.key === 'Enter' && l) { void this.commit(); return true; }
    return false;
  }

  chip(id: string): void {
    this.mode = id as Mode;
    const l = this.live;
    if (l) {
      this.trial.stop();
      this.host.layer.exact(null);
      this.host.vp.setProxyBody(null);
      l.shape.group.visible = !this.shaping;
      this.show(l.d);
    }
    this.words();
  }

  cancel(): boolean {
    if (!this.live) return false;
    this.drop();
    this.words();
    this.done?.(0);
    return true;
  }
}
