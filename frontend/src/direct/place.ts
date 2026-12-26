import * as THREE from 'three';
import { MEDIA } from '../canvas/media';
import type { Vec3 } from '../view3d/types';
import { bim } from '../p16/store';
import { hex, lineParam, worldPerPixel } from '../u8/geo';
import { bodiesOf, direct, ownerOf, type Args } from './api';
import { brush } from './brush';
import { flatFace } from './infer3d';
import type { DirectTools, Tool } from './manager';
import { unitName } from './push';
import { length as parse } from './units';
import { add, clean, cross, dist, dot, fmt, mul, planeAt, STORED, sub, unit } from './vec';

export function bodiesUnder(vp: DirectTools['vp'], px: number, py: number): { handles: number[]; at: Vec3 } | null {
  const seen = vp.look(px, py);
  const body = seen.face?.body.data.id ?? seen.edge?.body.data.id;
  if (body === undefined) return null;
  const sel = vp.sel.bodies.includes(body) ? vp.sel.bodies : [];
  const own = ownerOf(body);
  return { handles: sel.length ? [...sel] : own ? bodiesOf(own) : [body], at: seen.snap && seen.snap.body === body ? seen.snap.p : seen.edge?.point ?? seen.face?.point ?? [0, 0, 0] };
}

export class MoveTool implements Tool {
  readonly id = 'move';
  private grab: { handles: number[]; from: Vec3; to: Vec3; x0: number; y0: number; moved: boolean; sticky: boolean } | null = null;
  private copy = false;
  private last: { handles: number[]; by: Vec3 } | null = null;

  constructor(private readonly host: DirectTools) {}

  start(): void { this.words(); }
  stop(): void { this.drop(); this.last = null; }

  private words(): void {
    this.host.strip.say(this.grab ? 'Corners, edges and axes attract the point you hold. Type a distance to finish.' : this.last ? 'Type x5 for five copies in a row, or /5 to share the distance.' : 'Drag a body by any point of it. Ctrl leaves a copy behind.');
    this.host.strip.value('Distance', this.grab ? fmt(dist(this.grab.from, this.grab.to)) : '', unitName());
    this.host.strip.set([{ id: 'copy', label: 'Copy', title: 'Leave the original where it is (Ctrl)', on: this.copy }]);
  }

  hover(px: number, py: number): boolean {
    if (this.grab) { if (this.grab.sticky) this.track(px, py); return true; }
    const got = bodiesUnder(this.host.vp, px, py);
    this.host.vp.light([], [], got?.handles ?? []);
    this.host.vp.canvas.style.cursor = got ? 'grab' : '';
    return true;
  }

  press(px: number, py: number): boolean {
    if (this.grab) return true;
    const got = bodiesUnder(this.host.vp, px, py);
    if (!got) return false;
    this.last = null;
    this.grab = { handles: got.handles, from: got.at, to: got.at, x0: px, y0: py, moved: false, sticky: false };
    this.host.vp.ignore = new Set(got.handles);
    this.host.vp.canvas.style.cursor = 'grabbing';
    this.words();
    return true;
  }

  drag(px: number, py: number): void {
    const g = this.grab;
    if (!g) return;
    if (!g.moved && Math.hypot(px - g.x0, py - g.y0) < 4) return;
    g.moved = true;
    this.track(px, py);
  }

  private track(px: number, py: number): void {
    const g = this.grab;
    if (!g) return;
    const vp = this.host.vp;
    const seen = vp.look(px, py);
    const level = planeAt(g.from, [0, 0, 1]);
    const f = this.host.infer.solve(px, py, seen.snap || seen.face ? null : level, g.from);
    if (!f) return;
    this.host.layer.found = f;
    this.pose(f.p);
  }

  private pose(p: Vec3): void {
    const g = this.grab;
    if (!g) return;
    g.to = p;
    const d = sub(p, g.from);
    const m = new THREE.Matrix4().makeTranslation(...d);
    if (this.copy) {
      this.host.vp.setPoses(null);
      this.ghosts(m);
    } else { this.ghosts(null); this.host.vp.setPoses(new Map(g.handles.map((h) => [h, m]))); }
    this.host.layer.tag = `${fmt(dist(p, g.from))} ${unitName()}`;
    this.host.layer.tagAt = p;
    this.host.strip.value('Distance', fmt(dist(p, g.from)), unitName());
    this.host.vp.invalidate();
  }

  private ghosts(m: THREE.Matrix4 | null): void {
    const w = this.host.layer.work;
    if (!m) { w.clear(); return; }
    if (!w.children.length) for (const h of this.grab?.handles ?? []) {
      const v = this.host.vp.bodyViews.get(h);
      if (!v) continue;
      const mesh = new THREE.Mesh(v.geometry, v.mesh.material);
      mesh.matrixAutoUpdate = false;
      w.add(mesh);
    }
    for (const c of w.children) { c.matrix.copy(m); c.matrixWorldNeedsUpdate = true; }
  }

  release(px: number, py: number): void {
    const g = this.grab;
    if (!g) return;
    if (g.sticky || g.moved) { this.track(px, py); void this.commit(); return; }
    g.sticky = true;
  }

  click(): boolean { return true; }

  private async commit(): Promise<void> {
    const g = this.grab;
    if (!g) return;
    const by = sub(g.to, g.from);
    if (dist(g.to, g.from) > 1e-9) {
      const made = await this.host.guard(() => direct.shift(g.handles, { type: 'move', vector: by }, this.copy));
      if (made && this.copy) this.last = { handles: made.handles ?? g.handles, by };
    }
    this.drop();
    this.words();
  }

  private drop(): void {
    this.grab = null;
    this.host.vp.ignore = new Set();
    this.host.vp.setPoses(null);
    this.ghosts(null);
    this.host.infer.reset();
    this.host.layer.clear();
    this.host.vp.light([]);
  }

  value(text: string): void {
    const many = /^\s*(?:x\s*(\d+)|(\d+)\s*x|\/\s*(\d+)|(\d+)\s*\/)\s*$/i.exec(text);
    if (many && this.last) {
      const n = Number(many[1] ?? many[2] ?? many[3] ?? many[4]);
      const { handles, by } = this.last;
      const step = many[1] ?? many[2] ? by : mul(by, -1 / n);
      if (n > 1) void this.host.run('patternrect', { handles, count: n, step }).then(() => { this.last = null; this.words(); });
      return;
    }
    const v = parse(text);
    const g = this.grab;
    if (v === null || !g) return;
    const d = dist(g.to, g.from) > 1e-9 ? unit(sub(g.to, g.from)) : [1, 0, 0] as Vec3;
    this.pose(add(g.from, mul(d, v)));
    void this.commit();
  }

  key(e: KeyboardEvent): boolean {
    if (e.key === 'Control' && !e.repeat) { this.chip('copy'); return true; }
    if (e.key === 'Shift' && this.grab) { if (!e.repeat) { this.host.infer.hold(true); window.addEventListener('keyup', () => this.host.infer.hold(false), { once: true }); } return true; }
    const lock = ({ ArrowRight: 'x', ArrowLeft: 'y', ArrowUp: 'z' } as const)[e.key as 'ArrowRight'];
    if (lock && this.grab) { this.host.infer.lockTo(lock); return true; }
    if ((e.key === 'x' || e.key === '/') && this.last) { this.host.strip.take(e.key); return true; }
    return false;
  }

  chip(_id: string): void { this.copy = !this.copy; if (this.grab) this.pose(this.grab.to); this.words(); }

  cancel(): boolean { if (!this.grab) return false; this.drop(); this.words(); return true; }
}

export class TapeTool implements Tool {
  readonly id = 'tape';
  private from: Vec3 | null = null;
  private to: Vec3 | null = null;
  private pressAt: [number, number] | null = null;
  private keep = true;
  private kept: { a: Vec3; b: Vec3 } | null = null;
  private edge: { a: Vec3; b: Vec3 } | null = null;

  constructor(private readonly host: DirectTools) {}

  start(): void { this.host.vp.canvas.style.cursor = 'crosshair'; this.words(); }
  stop(): void { this.host.infer.reset(); }

  private edgeAt(px: number, py: number): { a: Vec3; b: Vec3 } | null {
    const e = this.host.vp.look(px, py).edge;
    const r = e?.body.segmentsOf(e.edge);
    if (!e || !r || r[1] !== 1) return null;
    const p = e.body.data.edges.positions, o = r[0] * 6;
    return { a: clean([p[o], p[o + 1], p[o + 2]], STORED), b: clean([p[o + 3], p[o + 4], p[o + 5]], STORED) };
  }

  private beside(b: Vec3): { a: Vec3; b: Vec3 } | null {
    const e = this.edge;
    if (!e || !this.from || dist(e.a, e.b) < 1e-9) return null;
    const d = unit(sub(e.b, e.a)), way = sub(b, this.from);
    const off = sub(way, mul(d, dot(way, d)));
    return dist(off, [0, 0, 0]) > 1e-9 ? { a: add(e.a, off), b: add(e.b, off) } : null;
  }

  private words(): void {
    this.host.strip.say(this.from ? this.edge ? 'Move away from the edge for a guide beside it, and click or type the distance.' : 'Click the second point, or type a length for a guide.' : 'Click two points to measure between them, or an edge for a guide beside it.');
    const r = this.from && this.to ? dist(this.from, this.to) : this.kept ? dist(this.kept.a, this.kept.b) : null;
    this.host.strip.value('Length', r === null ? '' : fmt(r), unitName());
    this.host.strip.set([{ id: 'keep', label: 'Leave a guide', on: this.keep }, { id: 'clear', label: 'Clear guides', on: false }]);
  }

  hover(px: number, py: number): boolean {
    const f = this.host.infer.solve(px, py, null, this.edge ? null : this.from);
    this.host.layer.found = f;
    if (this.from && f) {
      this.to = f.p;
      const line = this.keep ? this.beside(f.p) : null;
      this.host.layer.extraGuides = [{ a: this.from, b: f.p, kind: 'from' }, ...(line ? [{ ...line, kind: 'parallel' as const }] : [])];
      const d = sub(f.p, this.from);
      this.host.layer.tag = `${fmt(dist(f.p, this.from))} ${unitName()} (${d.map((v) => fmt(Math.abs(v))).join(', ')})`;
      this.host.layer.tagAt = f.p;
      this.host.strip.value('Length', fmt(dist(f.p, this.from)), unitName());
    }
    this.host.vp.invalidate();
    return true;
  }

  press(px: number, py: number): boolean {
    const f = this.host.infer.solve(px, py, null, this.edge ? null : this.from);
    if (!f) return false;
    this.pressAt = [px, py];
    if (this.from) { void this.finish(f.p); this.pressAt = null; } else { this.edge = f.mark === 'edge' || f.mark === 'mid' ? this.edgeAt(px, py) : null; this.from = f.p; this.kept = null; this.words(); }
    return true;
  }

  drag(px: number, py: number): void { this.hover(px, py); }

  release(px: number, py: number): void {
    const p = this.pressAt;
    this.pressAt = null;
    if (p && this.from && this.to && Math.hypot(px - p[0], py - p[1]) > 5) void this.finish(this.to);
  }

  click(): boolean { return true; }

  private async finish(b: Vec3): Promise<void> {
    const a = this.from;
    if (!a || dist(a, b) < 1e-9) return;
    const line = this.beside(b) ?? { a, b };
    this.from = this.to = this.edge = null;
    this.kept = { a, b };
    this.host.infer.reset();
    this.host.layer.extraGuides = [{ a, b, kind: 'from' }];
    if (this.keep) await this.host.run('guideline3d', { from: line.a, to: line.b });
    this.words();
  }

  value(text: string): void {
    const v = parse(text);
    if (v === null || !this.from) return;
    const e = this.edge && this.to ? this.beside(this.to) : null;
    if (this.edge && !e) return;
    const d = e && this.edge ? unit(sub(e.a, this.edge.a)) : this.to && dist(this.to, this.from) > 1e-9 ? unit(sub(this.to, this.from)) : [1, 0, 0] as Vec3;
    void this.finish(add(this.from, mul(d, v)));
  }

  key(e: KeyboardEvent): boolean {
    const lock = ({ ArrowRight: 'x', ArrowLeft: 'y', ArrowUp: 'z' } as const)[e.key as 'ArrowRight'];
    if (lock && this.from) { this.host.infer.lockTo(lock); return true; }
    return false;
  }

  chip(id: string): void {
    if (id === 'keep') this.keep = !this.keep;
    else if (direct.state?.guides.length) void this.host.run('guideline3d', { clear: true });
    this.words();
  }

  cancel(): boolean {
    if (!this.from) return false;
    this.from = this.to = this.edge = null;
    this.host.infer.reset();
    this.host.layer.clear();
    this.words();
    return true;
  }
}

interface Handle { axis: number; high: boolean }

export class BoxTool implements Tool {
  readonly id = 'sectionbox';
  private box: { min: Vec3; max: Vec3 } | null = null;
  private boxId: string | undefined;
  private hot: Handle | null = null;
  private held: { h: Handle; start: number; was: number } | null = null;

  constructor(private readonly host: DirectTools) {}

  start(): void {
    const on = direct.state?.boxes.find((b) => b.on);
    const vp = this.host.vp;
    if (on) { this.box = { min: [...on.min], max: [...on.max] }; this.boxId = on.id; }
    else {
      const b = vp.bounds();
      const pad = Math.max(...[0, 1, 2].map((k) => b.max[k] - b.min[k])) * 0.02;
      this.box = { min: b.min.map((v) => v - pad) as Vec3, max: b.max.map((v) => v + pad) as Vec3 };
    }
    vp.setClipBox(this.box);
    this.host.layer.painter = (g, project, _ink, pal) => {
      const b = this.box;
      if (!b) return;
      const c = [0, 1, 2, 3, 4, 5, 6, 7].map((i) => project([i & 1 ? b.max[0] : b.min[0], i & 2 ? b.max[1] : b.min[1], i & 4 ? b.max[2] : b.min[2]]));
      g.strokeStyle = hex(pal.accent);
      g.lineWidth = 1.2;
      for (const [i, j] of [[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]]) { const p = c[i], q = c[j]; if (p && q) { g.beginPath(); g.moveTo(p.x, p.y); g.lineTo(q.x, q.y); g.stroke(); } }
      for (const h of this.handles()) {
        const p = project(this.at(h));
        if (!p) continue;
        const on = this.same(h, this.held?.h ?? this.hot);
        g.beginPath(); g.arc(p.x, p.y, on ? 8 : 6, 0, Math.PI * 2);
        g.fillStyle = hex(on ? pal.accent : pal.bg); g.fill(); g.stroke();
      }
    };
    this.words();
    vp.invalidate();
  }

  stop(): void { const on = direct.state?.boxes.find((b) => b.on); this.host.vp.setClipBox(on ? { min: on.min, max: on.max } : null); }

  private words(): void {
    this.host.strip.say('Drag the round handles to open the model up.');
    this.host.strip.value(null);
    this.host.strip.set([{ id: 'off', label: 'Show everything', on: false }]);
  }

  private handles(): Handle[] { return [0, 1, 2].flatMap((axis) => [{ axis, high: false }, { axis, high: true }]); }
  private same(a: Handle, b: Handle | null): boolean { return !!b && a.axis === b.axis && a.high === b.high; }

  private at(h: Handle): Vec3 {
    const b = this.box as { min: Vec3; max: Vec3 };
    const p = mul(add(b.min, b.max), 0.5);
    p[h.axis] = h.high ? b.max[h.axis] : b.min[h.axis];
    return p;
  }

  private near(px: number, py: number): Handle | null {
    let best: Handle | null = null, d = 14;
    for (const h of this.handles()) { const q = this.host.vp.project(this.at(h)); const g = q ? Math.hypot(q.x - px, q.y - py) : 99; if (g < d) { d = g; best = h; } }
    return best;
  }

  private dir(h: Handle): Vec3 { const v: Vec3 = [0, 0, 0]; v[h.axis] = 1; return v; }

  hover(px: number, py: number): boolean {
    const h = this.near(px, py);
    if (!(h === this.hot || (h && this.same(h, this.hot)))) { this.hot = h; this.host.vp.canvas.style.cursor = h ? 'grab' : ''; this.host.vp.invalidate(); }
    return true;
  }

  press(px: number, py: number): boolean {
    const h = this.near(px, py);
    if (!h || !this.box) return false;
    this.held = { h, start: lineParam(this.host.vp.rayAt(px, py), this.at(h), this.dir(h)) ?? 0, was: (h.high ? this.box.max : this.box.min)[h.axis] };
    return true;
  }

  drag(px: number, py: number): void {
    const l = this.held, b = this.box;
    if (!l || !b) return;
    const origin = this.at(l.h);
    origin[l.h.axis] = l.was;
    const k = lineParam(this.host.vp.rayAt(px, py), origin, this.dir(l.h));
    if (k === null) return;
    const v = l.was + k - l.start;
    const gap = (b.max[l.h.axis] - b.min[l.h.axis]) * 0.01 + 1e-6;
    if (l.h.high) b.max[l.h.axis] = Math.max(b.min[l.h.axis] + gap, v); else b.min[l.h.axis] = Math.min(b.max[l.h.axis] - gap, v);
    this.host.vp.setClipBox({ min: [...b.min], max: [...b.max] });
  }

  release(): void {
    const b = this.box;
    this.held = null;
    if (b) void this.host.run('sectionbox', { min: b.min, max: b.max, ...(this.boxId ? { id: this.boxId } : {}) }).then((r) => { if (r?.id) this.boxId = r.id; });
  }

  click(): boolean { return true; }

  chip(): void { void this.host.run('sectionbox', { show: '' }).then(() => this.host.set(null)); }
}

export class PaintTool implements Tool {
  readonly id = 'paint';
  private whole = false;
  private off: () => void = () => undefined;

  constructor(private readonly host: DirectTools) {}

  start(): void { this.off = brush.onChange(() => this.words()); void brush.load(); this.words(); }
  stop(): void { this.off(); brush.picking = false; brush.emit(); }

  words(): void {
    const p = brush.last?.doc === direct.doc ? brush.last?.picture : null;
    this.host.strip.say(brush.picking ? 'Click the face whose look you want.' : p ? 'Click a face, Shift for the whole body.' : 'Click a face to paint it, Shift for the whole body. Colours, materials and pictures are in the Outliner.');
    this.host.strip.value(p ? 'Picture width' : null, p ? fmt(p.size[0]) : '', unitName());
    this.host.strip.set([
      { id: 'whole', label: 'Whole body', on: this.whole },
      { id: 'pick', label: 'Pick up', title: 'Take the look of a face', on: brush.picking },
      { id: 'none', label: 'Take off', title: 'Take colour, material and picture off', on: !brush.picking && brush.now.kind === 'none' },
      ...(p ? [{ id: 'turn', label: 'Turn 90', title: 'Turn the picture a quarter', on: false }] : []),
    ]);
  }

  hover(px: number, py: number): boolean {
    const f = this.host.vp.look(px, py).face;
    const all = this.whole && !brush.picking;
    this.host.vp.light(f && !all ? [{ body: f.body.data.id, face: f.face }] : [], [], f && all ? [f.body.data.id] : []);
    return true;
  }

  press(px: number, py: number, e: PointerEvent): boolean {
    const f = this.host.vp.look(px, py).face;
    if (!f) return false;
    const at = { body: f.body.data.id, faces: [f.face] };
    if (brush.picking) { void this.pick(at); return true; }
    const args = this.whole || e.shiftKey ? { handles: [f.body.data.id], whole: true } : at;
    void this.host.run('paintface', { ...args, ...brush.args() }).then((made) => brush.applied(args, made));
    return true;
  }

  private async pick(at: Args): Promise<void> {
    const got = await this.host.run('paintface', { ...at, pick: true });
    if (!got) return;
    if (got.look) brush.take({ kind: 'look', look: got.look as Args });
    else if (typeof got.colour === 'string' && got.colour !== 'none') brush.take({ kind: 'colour', colour: got.colour });
    else brush.take({ kind: 'none' });
    brush.applied(at, got);
  }

  click(): boolean { return true; }

  value(text: string): void {
    const v = parse(text), p = brush.last?.picture;
    if (v && v > 0 && p) void brush.adjust({ size: [v, (v * p.size[1]) / p.size[0]] });
  }

  chip(id: string): void {
    if (id === 'whole') this.whole = !this.whole;
    else if (id === 'pick') brush.picking = !brush.picking;
    else if (id === 'turn') { void brush.adjust({ turn: ((brush.last?.picture?.turn ?? 0) + 90) % 360 }); return; }
    else if (brush.now.kind === 'none') brush.take({ kind: 'colour', colour: MEDIA.paints[4] });
    else brush.take({ kind: 'none' });
    brush.emit();
  }
}

export class EraseTool implements Tool {
  readonly id = 'erase';
  private hot: { line: number } | { body: number[] } | null = null;

  constructor(private readonly host: DirectTools) {}

  start(): void { this.host.strip.say('Click a drawn line or a body to erase it.'); this.host.strip.value(null); this.host.strip.set([]); }

  private find(px: number, py: number): { line: number } | { body: number[] } | null {
    const line = this.host.layer.curveAt(px, py, 8);
    if (line !== null) return { line };
    const f = this.host.vp.look(px, py).face;
    if (!f) return null;
    const own = ownerOf(f.body.data.id);
    return { body: own ? bodiesOf(own) : [f.body.data.id] };
  }

  hover(px: number, py: number): boolean {
    this.hot = this.find(px, py);
    this.host.vp.light([], [], this.hot && 'body' in this.hot ? this.hot.body : []);
    const line = this.hot && 'line' in this.hot ? this.hot.line : null;
    const c = line === null ? null : direct.state?.drawings.flatMap((d) => d.curves).find((x) => x.handle === line);
    this.host.layer.chain = c?.points ?? [];
    this.host.vp.canvas.style.cursor = this.hot ? 'pointer' : '';
    this.host.vp.invalidate();
    return true;
  }

  press(px: number, py: number): boolean {
    const got = this.find(px, py);
    if (!got) return false;
    this.host.layer.chain = [];
    this.host.vp.light([]);
    void ('line' in got ? this.host.run('faceerase', { handles: [got.line] }) : this.host.run('bodydelete', { handles: got.body }));
    return true;
  }

  click(): boolean { return true; }
}

export class FigureTool implements Tool {
  readonly id = 'figure';
  static kind = 'tree';
  private degrees = 0;

  constructor(private readonly host: DirectTools) {}

  start(): void { this.words(); }
  stop(): void { this.host.infer.reset(); }

  private words(): void {
    this.host.strip.say('Click where it stands. It stays on the pointer for more.');
    this.host.strip.value('Turn', fmt(this.degrees), '°');
    this.host.strip.set([{ id: 'turn', label: 'Turn 90°', on: false }]);
  }

  hover(px: number, py: number): boolean {
    const f = this.host.infer.solve(px, py, this.host.vp.look(px, py).face ? null : planeAt([0, 0, 0], [0, 0, 1]), null);
    this.host.layer.found = f;
    const r = f ? worldPerPixel(this.host.vp, f.p) * 16 : 0;
    this.host.layer.chain = f ? Array.from({ length: 24 }, (_x, i) => add(f.p, [r * Math.cos((i * Math.PI) / 12), r * Math.sin((i * Math.PI) / 12), 0])) : [];
    this.host.layer.chainClosed = true;
    this.host.vp.invalidate();
    return true;
  }

  press(px: number, py: number): boolean {
    this.hover(px, py);
    const p = this.host.layer.found?.p;
    if (p) void bim.conceptCall('POST', 'entourage', { kind: FigureTool.kind, at: p, rotation: this.degrees });
    return true;
  }

  click(): boolean { return true; }
  value(text: string): void { const v = parse(text); if (v !== null) { this.degrees = v; this.words(); } }
  chip(_id: string): void { this.degrees = (this.degrees + 90) % 360; this.words(); }
}

export class PlaceTool implements Tool {
  readonly id = 'place';
  static component = '';
  private degrees = 0;

  constructor(private readonly host: DirectTools) {}

  start(): void { this.words(); }
  stop(): void { this.host.infer.reset(); }

  private words(): void {
    const c = direct.state?.library.find((x) => x.id === PlaceTool.component);
    this.host.strip.say(c?.opening ? 'Click the wall where the foot of the component goes. It cuts its own opening.' : c ? 'Click where the component stands. It stays on the pointer for more copies.' : 'Choose a component in the Outliner first.');
    this.host.strip.value('Turn', fmt(this.degrees), '°');
    this.host.strip.set([{ id: 'turn', label: 'Turn 90°', on: false }]);
  }

  private wall: Vec3 | null = null;

  private spot(px: number, py: number): Vec3 | null {
    const face = this.host.vp.look(px, py).face;
    const f = this.host.infer.solve(px, py, face ? null : planeAt([0, 0, 0], [0, 0, 1]), null);
    this.host.layer.found = f;
    this.wall = face && this.opening() ? flatFace(this.host.vp, face.body.data.id, face.face) : null;
    return f?.p ?? null;
  }

  private opening(): [number, number] | null { return direct.state?.library.find((x) => x.id === PlaceTool.component)?.opening ?? null; }

  private outline(): Vec3[] {
    const size = this.opening();
    if (size && this.wall) {
      const n = this.wall, ref: Vec3 = Math.abs(n[2]) < 0.99 ? [0, 0, 1] : [0, 1, 0];
      const up = unit(sub(ref, mul(n, dot(ref, n)))), side = cross(up, n);
      const a = (this.degrees * Math.PI) / 180;
      return [[-0.5, 0], [0.5, 0], [0.5, 1], [-0.5, 1]].map(([u, v]) => { const x = u * size[0], y = v * size[1]; return add(mul(side, x * Math.cos(a) - y * Math.sin(a)), mul(up, x * Math.sin(a) + y * Math.cos(a))); });
    }
    let found: number[] = [];
    let origin: Vec3 | null = null;
    const look = (rows: import('./api').Node[]): void => {
      for (const r of rows) {
        if (!found.length && r.definition === PlaceTool.component && r.kids) found = bodiesOf(r);
        if (r.kids) look(r.kids);
      }
    };
    look(direct.state?.items ?? []);
    const lo: Vec3 = [Infinity, Infinity, Infinity], hi: Vec3 = [-Infinity, -Infinity, -Infinity];
    for (const h of found) { const v = this.host.vp.bodyViews.get(h); if (v) for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], v.min[k]); hi[k] = Math.max(hi[k], v.max[k]); } }
    if (!Number.isFinite(lo[0])) return [];
    origin = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]];
    const a = (this.degrees * Math.PI) / 180;
    return [[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]]].map(([x, y]) => { const u = x - (origin as Vec3)[0], w = y - (origin as Vec3)[1]; return [u * Math.cos(a) - w * Math.sin(a), u * Math.sin(a) + w * Math.cos(a), 0] as Vec3; });
  }

  hover(px: number, py: number): boolean {
    const p = this.spot(px, py);
    this.host.layer.chain = p ? this.outline().map((c) => add(c, p)) : [];
    this.host.layer.chainClosed = true;
    this.host.vp.invalidate();
    return true;
  }

  press(px: number, py: number): boolean {
    const p = this.spot(px, py);
    if (!p || !PlaceTool.component) return false;
    void this.host.run('compplace', { component: PlaceTool.component, at: p, degrees: this.degrees, ...(this.wall ? { normal: this.wall } : {}) });
    return true;
  }

  click(): boolean { return true; }
  value(text: string): void { const v = parse(text); if (v !== null) { this.degrees = v; this.words(); } }
  chip(): void { this.degrees = (this.degrees + 90) % 360; this.words(); }
}
