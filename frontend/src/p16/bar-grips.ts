import * as THREE from 'three';
import { t } from '../ui/i18n';
import { docUrl, req } from '../u8/net';
import type { Palette } from '../view3d/kit';
import type { Projector, ViewLayer } from '../view3d/layer';
import type { InkColors } from '../view3d/overlay';
import type { Vec3 } from '../view3d/types';
import type { Viewport3D } from '../view3d/viewport';
import { bimStage } from './stage';
import { bim, NATIVE, type Json } from './store';
import { fill } from './structure-words';

export interface BarSet { id: string; host: string; mark: string; along: Vec3; spread: Vec3; rows: number; bars: number; spacing: number; diameter: number; grips: Record<string, Vec3>; lines: Vec3[][] }

const REACH = 11;
const STEP = 5;
const add = (a: Vec3, b: Vec3): Vec3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const sub = (a: Vec3, b: Vec3): Vec3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a: Vec3, b: Vec3): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const times = (a: Vec3, k: number): Vec3 => [a[0] * k, a[1] * k, a[2] * k];
const size = (a: Vec3): number => Math.hypot(...a);
const cross = (a: Vec3, b: Vec3): Vec3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];

class BarGrips implements ViewLayer {
  readonly group = new THREE.Group();
  set: BarSet | null = null;
  private held: { grip: string; at: Vec3; from: number[]; by: Vec3 } | null = null;
  private seq = 0;
  private key = '';
  private hover = '';
  private vp: Viewport3D | null = null;
  private readonly subs = new Set<(said: string, bad: boolean) => void>();

  attach(vp: Viewport3D): void {
    if (this.vp) return;
    this.vp = vp;
    vp.host.addEventListener('pointerdown', (e) => this.down(e), true);
    vp.host.addEventListener('pointermove', (e) => this.move(e), true);
    vp.host.addEventListener('pointerup', (e) => this.up(e), true);
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && this.held) { e.stopPropagation(); this.held = null; vp.invalidate(); } }, true);
    bim.onPick(() => void this.load());
    bim.onChange(() => void this.load());
    vp.addLayer(this);
    void this.load();
  }

  watch(fn: (said: string, bad: boolean) => void): void { this.subs.add(fn); }
  private tell(said = '', bad = false): void { for (const f of this.subs) f(said, bad); }

  async load(): Promise<void> {
    const p = bim.pick;
    const id = p?.model === NATIVE && p.cls === 'IfcReinforcingBar' && !bim.more.length && bim.area === 'steel' ? p.guid : '';
    const key = id ? `${bim.docId}|${id}|${bim.building?.rev ?? ''}` : '';
    if (key === this.key) return;
    this.key = key;
    const my = ++this.seq;
    const got = id ? await req<BarSet>('GET', docUrl(bim.docId, `building/steel/rebar/sets/${encodeURIComponent(id)}`)).catch(() => null) : null;
    if (my !== this.seq) return;
    if (!got && !this.set) return;
    this.set = got;
    this.held = null;
    this.vp?.invalidate();
    this.tell();
  }

  dispose(): void { this.set = null; }

  private local(p: Vec3): Vec3 { return sub(p, (bim.sum?.origin ?? [0, 0, 0]) as Vec3); }

  private rel(e: MouseEvent): [number, number] {
    const r = (this.vp as Viewport3D).canvas.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  }

  private near(px: number, py: number): string {
    if (!this.set || !this.vp || !bimStage.isOpen()) return '';
    let best = '', bd = REACH;
    for (const [k, g] of Object.entries(this.set.grips)) {
      const s = this.vp.project(this.local(g));
      const d = s ? Math.hypot(s.x - px, s.y - py) : Infinity;
      if (d < bd) { bd = d; best = k; }
    }
    return best;
  }

  private along(axis: Vec3, at: Vec3, px: number, py: number): number {
    const { origin, direction } = (this.vp as Viewport3D).rayAt(px, py);
    const w = sub(origin, at), ad = dot(axis, direction), k = 1 - ad * ad;
    return k < 1e-4 ? 0 : (dot(w, axis) - dot(w, direction) * ad) / k;
  }

  private spot(grip: string, at: Vec3, px: number, py: number): number[] {
    const s = this.set as BarSet;
    const one = grip === 'first' || grip === 'last' || (grip === 'move' && !s.grips.head);
    if (one) return [0, this.along(s.spread, at, px, py)];
    if (grip !== 'move') return [this.along(s.along, at, px, py), 0];
    if (!size(s.spread)) return [this.along(s.along, at, px, py), 0];
    const { origin, direction } = (this.vp as Viewport3D).rayAt(px, py);
    const n = cross(s.along, s.spread), f = dot(direction, n);
    if (Math.abs(f) < 0.05) return [this.along(s.along, at, px, py), this.along(s.spread, at, px, py)];
    const q = sub(add(origin, times(direction, dot(sub(at, origin), n) / f)), at);
    return [dot(q, s.along), dot(q, s.spread)];
  }

  private down(e: PointerEvent): void {
    if (e.button !== 0 || !this.vp || e.target !== this.vp.canvas) return;
    const [x, y] = this.rel(e);
    const grip = this.near(x, y);
    if (!grip || !this.set) return;
    e.stopPropagation();
    e.preventDefault();
    const at = this.local(this.set.grips[grip]);
    this.held = { grip, at, from: this.spot(grip, at, x, y), by: [0, 0, 0] };
    this.vp.canvas.setPointerCapture(e.pointerId);
    this.vp.invalidate();
  }

  private move(e: PointerEvent): void {
    if (!this.vp || !this.set) return;
    const [x, y] = this.rel(e);
    if (!this.held) {
      const h = this.near(x, y);
      if (h === this.hover) return;
      this.hover = h;
      this.vp.canvas.style.cursor = h ? 'grab' : '';
      this.vp.invalidate();
      return;
    }
    e.stopPropagation();
    const now = this.spot(this.held.grip, this.held.at, x, y);
    const [a, b] = now.map((v, i) => Math.round((v - (this.held as { from: number[] }).from[i]) / STEP) * STEP);
    this.held.by = add(times(this.set.along, a), times(this.set.spread, b));
    this.vp.invalidate();
  }

  private up(e: PointerEvent): void {
    const h = this.held;
    if (!h || !this.vp || !this.set) return;
    e.stopPropagation();
    if (this.vp.canvas.hasPointerCapture(e.pointerId)) this.vp.canvas.releasePointerCapture(e.pointerId);
    this.held = null;
    this.vp.invalidate();
    if (size(h.by) < 1) return;
    void this.send(this.set.id, h.grip, h.by);
  }

  private async send(id: string, grip: string, by: Vec3): Promise<void> {
    const r = await bim.build<Json>('POST', `steel/rebar/sets/${encodeURIComponent(id)}/drag`, { grip, by });
    if (!r) return;
    const x = r.result as Json;
    this.tell(x.stopped ? fill('Stopped at the cover after {d} mm', { d: Math.round(size(x.moved as Vec3)) }) : fill('{n} bars in the set', { n: x.bars }));
  }

  draw(g: CanvasRenderingContext2D, project: Projector, ink: InkColors, pal: Palette): void {
    const s = this.set;
    if (!s || !bimStage.isOpen()) return;
    const hex = (c: THREE.Color): string => `#${c.getHexString()}`;
    const h = this.held;
    g.save();
    g.strokeStyle = hex(pal.accent);
    g.lineWidth = 1.5;
    if (h) {
      g.setLineDash([6, 4]);
      const mid = this.local(s.grips.move);
      s.lines.forEach((line, i) => {
        const near = (p: Vec3): boolean => dot(sub(this.local(p), mid), s.along) < 0;
        const moves = (p: Vec3): boolean => h.grip === 'move' || (h.grip === 'first' && i === 0) || (h.grip === 'last' && i === s.lines.length - 1) || (h.grip === 'head' && near(p)) || (h.grip === 'tail' && !near(p));
        g.beginPath();
        line.forEach((p, k) => { const q = project(moves(p) ? add(this.local(p), h.by) : this.local(p)); if (q) { if (k) g.lineTo(q.x, q.y); else g.moveTo(q.x, q.y); } });
        g.stroke();
      });
      g.setLineDash([]);
    }
    for (const [k, p] of Object.entries(s.grips)) {
      const q = project(add(this.local(p), h?.grip === k ? h.by : [0, 0, 0]));
      if (!q) continue;
      const on = h?.grip === k || this.hover === k;
      g.fillStyle = on ? hex(pal.accent) : ink.tipBg;
      g.beginPath();
      if (k === 'move') g.arc(q.x, q.y, 6, 0, Math.PI * 2); else g.rect(q.x - 5, q.y - 5, 10, 10);
      g.fill();
      g.stroke();
      if (!on) continue;
      const words: Record<string, string> = { move: 'Move the set', first: 'First row', last: 'Last row', head: 'Start of the bars', tail: 'End of the bars' };
      const label = h ? `${Math.round(size(h.by))} mm` : t(words[k]);
      g.font = '11px -apple-system, "Segoe UI", Inter, system-ui, sans-serif';
      g.textBaseline = 'middle';
      const w = Math.ceil(g.measureText(label).width) + 12;
      g.fillStyle = ink.tipBg;
      g.fillRect(q.x + 12, q.y + 10, w, 20);
      g.fillStyle = ink.tipText;
      g.fillText(label, q.x + 18, q.y + 20);
    }
    g.restore();
  }
}

export const barGrips = new BarGrips();
