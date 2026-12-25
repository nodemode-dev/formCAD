import * as THREE from 'three';
import type { Vec3 } from '../view3d/types';
import { hex, planeHit, worldPerPixel } from '../u8/geo';
import { direct } from './api';
import { flatFace } from './infer3d';
import type { DirectTools, Tool } from './manager';
import { bodiesUnder } from './place';
import { add, cross, dist, dot, fmt, len, mul, parse, planeAt, sub, unit } from './vec';

interface Turn { handles: number[]; at: Vec3; axis: Vec3; from: Vec3 | null; degrees: number; typed: boolean }

const CATCH = 15;

export class RotateTool implements Tool {
  readonly id = 'rotate';
  private now: Turn | null = null;
  private hot: Vec3 | null = null;
  private locked: Vec3 | null = null;
  private copy = false;
  private last: { handles: number[]; at: Vec3; axis: Vec3; degrees: number } | null = null;

  constructor(private readonly host: DirectTools) {}

  start(): void { this.words(); }
  stop(): void { this.drop(); this.last = null; }

  private words(): void {
    const n = this.now;
    this.host.strip.say(!n ? (this.last ? 'Type x5 for five copies in a row, or /5 to share the angle.' : 'Click the point of a body to turn about. Arrows choose the axis, Ctrl leaves a copy behind.') : n.from ? 'Click the new direction, or type the angle.' : 'Click the direction to turn from, or type the angle.');
    this.host.strip.value('Angle', n?.from || n?.typed ? fmt(n.degrees) : '', '°');
    this.host.strip.set([{ id: 'copy', label: 'Copy', title: 'Leave the original where it is (Ctrl)', on: this.copy }]);
  }

  private axisAt(px: number, py: number): Vec3 {
    if (this.locked) return this.locked;
    const f = this.host.vp.look(px, py).face;
    return (f && flatFace(this.host.vp, f.body.data.id, f.face)) || [0, 0, 1];
  }

  private spot(px: number, py: number): Vec3 | null {
    const n = this.now as Turn;
    const f = this.host.infer.solve(px, py, { ...planeAt(n.at, n.axis) }, null);
    this.host.layer.found = f;
    const p = f?.p ?? planeHit(this.host.vp.rayAt(px, py), n.at, n.axis);
    if (!p) return null;
    const d = sub(p, n.at);
    const flat = sub(d, mul(n.axis, dot(d, n.axis)));
    return len(flat) > worldPerPixel(this.host.vp, n.at) * 6 ? unit(flat) : null;
  }

  private dial(at: Vec3, axis: Vec3): void {
    this.host.layer.painter = (g, project, _ink, pal) => {
      const pl = planeAt(at, axis);
      const r = worldPerPixel(this.host.vp, at) * 56;
      const way = Math.abs(axis[0]) > 0.999 ? pal.axisX : Math.abs(axis[1]) > 0.999 ? pal.axisY : Math.abs(axis[2]) > 0.999 ? pal.axisZ : pal.accent;
      const point = (k: number, s: number): { x: number; y: number } | null => project(add(at, add(mul(pl.x, r * s * Math.cos(k)), mul(pl.y, r * s * Math.sin(k)))));
      g.strokeStyle = hex(way);
      g.lineWidth = 1.6;
      g.beginPath();
      for (let i = 0; i <= 64; i++) { const q = point((i * Math.PI) / 32, 1); if (q) { if (i) g.lineTo(q.x, q.y); else g.moveTo(q.x, q.y); } }
      for (let i = 0; i < 24; i++) { const a = point((i * Math.PI) / 12, i % 6 ? 0.92 : 0.82), b = point((i * Math.PI) / 12, 1); if (a && b) { g.moveTo(a.x, a.y); g.lineTo(b.x, b.y); } }
      g.stroke();
    };
  }

  hover(px: number, py: number): boolean {
    const n = this.now;
    if (!n) {
      const got = bodiesUnder(this.host.vp, px, py);
      this.hot = got?.at ?? null;
      this.host.vp.light([], [], got?.handles ?? []);
      this.host.vp.canvas.style.cursor = got ? 'crosshair' : '';
      if (got) this.dial(got.at, this.axisAt(px, py)); else this.host.layer.painter = null;
      this.host.vp.invalidate();
      return true;
    }
    if (n.typed) return true;
    const to = this.spot(px, py);
    if (to && n.from) this.pose(this.between(n.from, to, n.axis));
    this.host.layer.extraGuides = [...(n.from ? [n.from] : []), ...(to ? [to] : [])].map((d) => ({ a: n.at, b: add(n.at, mul(d, worldPerPixel(this.host.vp, n.at) * 90)), kind: 'from' as const }));
    this.host.vp.invalidate();
    return true;
  }

  private between(a: Vec3, b: Vec3, axis: Vec3): number {
    const deg = (Math.atan2(dot(cross(a, b), axis), dot(a, b)) * 180) / Math.PI;
    const near = Math.round(deg / CATCH) * CATCH;
    return Math.abs(deg - near) < 2 ? near : Math.round(deg * 10) / 10;
  }

  press(px: number, py: number): boolean {
    const n = this.now;
    if (n) {
      const to = this.spot(px, py);
      if (!to) return true;
      if (!n.from) { n.from = to; this.words(); } else { this.pose(this.between(n.from, to, n.axis)); void this.commit(); }
      return true;
    }
    const got = bodiesUnder(this.host.vp, px, py);
    if (!got) return false;
    this.last = null;
    this.now = { handles: got.handles, at: got.at, axis: this.axisAt(px, py), from: null, degrees: 0, typed: false };
    this.host.vp.ignore = new Set(got.handles);
    this.dial(got.at, this.now.axis);
    this.words();
    return true;
  }

  drag(px: number, py: number): void { this.hover(px, py); }
  click(): boolean { return true; }

  private pose(degrees: number): void {
    const n = this.now as Turn;
    n.degrees = degrees;
    const m = new THREE.Matrix4().makeTranslation(...n.at)
      .multiply(new THREE.Matrix4().makeRotationAxis(new THREE.Vector3(...n.axis), (degrees * Math.PI) / 180))
      .multiply(new THREE.Matrix4().makeTranslation(...mul(n.at, -1)));
    this.host.vp.setPoses(new Map(n.handles.map((h) => [h, m])));
    this.host.layer.tag = `${fmt(degrees)}°`;
    this.host.layer.tagAt = n.at;
    this.host.strip.value('Angle', fmt(degrees), '°');
    this.host.vp.invalidate();
  }

  private async commit(): Promise<void> {
    const n = this.now;
    if (!n) return;
    if (Math.abs(n.degrees) > 1e-9) {
      const made = await this.host.guard(() => direct.shift(n.handles, { type: 'rotate', origin: n.at, axis: n.axis, degrees: n.degrees }, this.copy));
      if (made && this.copy) this.last = { handles: made.handles ?? n.handles, at: n.at, axis: n.axis, degrees: n.degrees };
    }
    this.drop();
    this.words();
  }

  private drop(): void {
    this.now = null;
    this.locked = null;
    this.host.vp.ignore = new Set();
    this.host.vp.setPoses(null);
    this.host.infer.reset();
    this.host.layer.clear();
    this.host.vp.light([]);
  }

  typing(text: string): void {
    const v = parse(text);
    const n = this.now;
    if (!n) return;
    n.typed = true;
    if (v !== null) this.pose(v);
  }

  value(text: string): void {
    const many = /^\s*(?:x\s*(\d+)|(\d+)\s*x|\/\s*(\d+)|(\d+)\s*\/)\s*$/i.exec(text);
    if (many && this.last) {
      const { handles, at, axis, degrees } = this.last;
      const count = Number(many[1] ?? many[2] ?? many[3] ?? many[4]);
      const step = many[1] ?? many[2] ? degrees : -degrees / count;
      if (count > 1) void this.host.run('patterncirc', { handles, count, center: at, axis, step }).then(() => { this.last = null; this.words(); });
      return;
    }
    const v = parse(text);
    const n = this.now;
    if (!n) return;
    if (v === null) { n.typed = false; return; }
    this.pose(v);
    void this.commit();
  }

  key(e: KeyboardEvent): boolean {
    if (e.key === 'Control' && !e.repeat) { this.chip(); return true; }
    const axis = ({ ArrowRight: [1, 0, 0], ArrowLeft: [0, 1, 0], ArrowUp: [0, 0, 1] } as Record<string, Vec3>)[e.key];
    if (axis) {
      const same = this.locked && dist(this.locked, axis) < 1e-9;
      this.locked = same ? null : axis;
      const n = this.now;
      if (n && !n.typed) { n.axis = axis; n.from = null; this.host.vp.setPoses(null); this.dial(n.at, axis); this.words(); }
      else if (this.hot && !n) this.dial(this.hot, axis);
      this.host.vp.invalidate();
      return true;
    }
    if ((e.key === 'x' || e.key === '/') && this.last) { this.host.strip.take(e.key); return true; }
    return false;
  }

  chip(): void { this.copy = !this.copy; this.words(); }

  cancel(): boolean { if (!this.now) return false; this.drop(); this.words(); return true; }
}
