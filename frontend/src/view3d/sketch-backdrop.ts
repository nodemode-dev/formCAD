import * as THREE from 'three';
import { onThemeChange } from '../canvas/ink';
import { drawingCanvas } from '../canvas/mount';
import { RTree } from '../canvas/spatial';
import type { CanvasApi, DisplayItem, Geom, Pt, Rect } from '../canvas/types';
import { docUrl, req } from '../u8/net';
import { docStore } from '../ui/doc-store';
import { el, setText, setTitle } from '../ui/dom';
import { onLanguage, t } from '../ui/i18n';
import { onView3d, view3d } from './mount';
import type { CameraSpec, Vec3 } from './types';
import type { Viewport3D } from './viewport';

type Shape = { t: 'line' | 'poly'; p: Pt[] } | { t: 'circle'; c: Pt; r: number } | { t: 'arc'; c: Pt; r: number; a0: number; a1: number };
type Curve = Shape & { at: Vec3[]; on: boolean };
interface Backdrop { held: boolean; id: string; sketch: string; face: boolean; origin: Vec3; x: Vec3; y: Vec3; normal: Vec3; curves: Curve[]; outline: Shape[] }

const FADE = 0.5;
const PATIENCE = 1500;
const SLOW_MS = 12;
const REST_MS = 90;
const EVERYWHERE: Rect = [-1e15, -1e15, 1e15, 1e15];
const along = (a: Vec3, b: Vec3): number => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

function boundsOf(s: Shape): Rect {
  if (s.t === 'circle' || s.t === 'arc') return [s.c[0] - s.r, s.c[1] - s.r, s.c[0] + s.r, s.c[1] + s.r];
  const xs = s.p.map((p) => p[0]), ys = s.p.map((p) => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

function geomOf(s: Shape): Geom {
  if (s.t === 'circle') return { type: 'circle', c: s.c, r: s.r };
  if (s.t === 'arc') return { type: 'arc', c: s.c, r: s.r, a0: s.a0, a1: s.a1 };
  if (s.t === 'line') return { type: 'line', p1: s.p[0], p2: s.p[1] };
  const n = s.p.length;
  return { type: 'spline', degree: 1, knots: [0, ...s.p.map((_p, i) => i), n - 1], ctrl: s.p, weights: null, fit: null, closed: false };
}

function union(list: Rect[]): Rect | null {
  const out: Rect = [Infinity, Infinity, -Infinity, -Infinity];
  for (const b of list) if (b.every((v) => Math.abs(v) < 1e14)) { out[0] = Math.min(out[0], b[0]); out[1] = Math.min(out[1], b[1]); out[2] = Math.max(out[2], b[2]); out[3] = Math.max(out[3], b[3]); }
  return out[2] >= out[0] ? out : null;
}

export class SketchBackdrop {
  now: Backdrop | null = null;
  frames = 0;
  private readonly layer = document.createElement('canvas');
  private readonly ctx: CanvasRenderingContext2D | null;
  private readonly cam = new THREE.OrthographicCamera();
  private items: DisplayItem[] = [];
  private seen: Array<boolean | undefined> = [];
  private tree: RTree | null = null;
  private solid: Float32Array | null = null;
  private vp: Viewport3D | null = null;
  private before: { doc: string; camera: CameraSpec } | null = null;
  private box: Rect | null = null;
  private seq = 0;
  private raf = 0;
  private fitting = false;
  private rest = 0;
  private cost = 0;
  private kept: { cx: number; cy: number; scale: number; w: number; h: number } | null = null;
  private readonly still = document.createElement('canvas');
  private readonly around: (rect: Rect) => DisplayItem[];
  private readonly turn: HTMLButtonElement;

  constructor(private readonly canvas: CanvasApi, host: HTMLElement) {
    this.layer.className = 'cv-canvas-layer cv-canvas-part';
    this.layer.setAttribute('aria-hidden', 'true');
    this.ctx = this.layer.getContext('2d');
    host.querySelector('.cv-canvas-bg')?.after(this.layer);
    this.around = canvas.itemsIn.bind(canvas);
    canvas.itemsIn = (rect) => (this.now ? [...this.around(rect), ...this.near(rect)] : this.around(rect));
    const extents = canvas.zoomExtents.bind(canvas);
    canvas.zoomExtents = () => { if (this.now) this.fit(); else extents(); };
    const go = canvas.setSpace.bind(canvas);
    canvas.setSpace = (space) => {
      const mine = ++this.seq;
      if (!space.startsWith('sketch:')) { this.close(); go(space); return; }
      const patience = new Promise<void>((r) => { window.setTimeout(r, PATIENCE); });
      const ready = this.open(mine);
      void Promise.race([ready, patience]).then(() => { if (mine === this.seq) { this.fitting = true; go(space); if (this.now) this.fit(); } });
      void ready.then(() => { if (mine === this.seq && this.now) this.fit(); });
    };
    canvas.on('view', () => this.schedule());
    canvas.on('display', () => { if (this.now && this.fitting) { this.fitting = false; queueMicrotask(() => this.fit()); } });
    onThemeChange(() => { this.kept = null; this.schedule(); });
    docStore.onChange(() => {
      if (this.now && !(docStore.current()?.space ?? docStore.current()?.tab ?? '').startsWith('sketch:')) { this.seq++; this.close(); }
    });
    this.turn = el<HTMLButtonElement>(`<button class="cv-btn dx-turn" type="button"></button>`);
    this.turn.addEventListener('click', () => view3d()?.toggle());
    const stage = host.closest('.cv-stage');
    const place = (): void => { stage?.querySelector('.pt-sketchbar .pt-sk-done')?.before(this.turn); };
    place();
    if (!this.turn.isConnected) requestAnimationFrame(place);
    if (stage) new MutationObserver(() => this.words()).observe(stage, { attributes: true, attributeFilter: ['class'] });
    onLanguage(() => this.words());
    this.words();
  }

  private words(): void {
    const on = !!view3d()?.on;
    setText(this.turn, t(on ? 'Square view' : 'Orbit'));
    setTitle(this.turn, t(on ? 'Look straight at the sketch again' : 'Look at the part in 3D while the sketch stays open'));
  }

  private async open(mine: number): Promise<void> {
    const id = docStore.activeId;
    const c = view3d();
    if (!id || !c) return;
    try {
      const got = await req<Backdrop>('GET', docUrl(id, 'direct/backdrop'));
      if (mine !== this.seq || id !== docStore.activeId) return;
      const vp = await c.behind(got.held ? got.id : null);
      if (mine !== this.seq || id !== docStore.activeId) return;
      this.vp = vp;
      if (vp && this.before?.doc !== id) this.before = { doc: id, camera: vp.getCamera() };
      this.take(got);
    } catch {
      if (mine === this.seq) this.now = null;
    }
  }

  private take(got: Backdrop): void {
    this.now = got;
    this.items = got.curves.map((c, i) => ({ h: null, kind: 'part-edge', layer: '0', color: [0, 0, 0], lw: 0, lt: null, tr: 0, order: -1 - i, geom: geomOf(c), prims: [], grips: [], bounds: boundsOf(c) }));
    this.seen = [];
    this.solid = null;
    this.kept = null;
    this.tree = this.items.length ? RTree.build(this.items.map((it) => it.bounds)) : null;
    const face = union(got.outline.map(boundsOf));
    this.box = face ?? union(this.items.map((it) => it.bounds));
    this.schedule();
  }

  private close(): void {
    if (!this.now) return;
    const c = view3d();
    if (this.now.held) c?.holdAt(null);
    if (this.vp && this.before?.doc === docStore.activeId) this.vp.setCamera(this.before.camera, false);
    this.before = null;
    this.now = null;
    this.items = [];
    this.tree = null;
    this.solid = null;
    this.kept = null;
    window.clearTimeout(this.rest);
    this.ctx?.clearRect(0, 0, this.layer.width, this.layer.height);
  }

  private fit(): void {
    const box = union([...(this.box ? [this.box] : []), ...this.around(EVERYWHERE).map((it) => it.bounds)]);
    const v = this.canvas.view;
    if (!box) return;
    const w = box[2] - box[0], h = box[3] - box[1];
    const height = Math.max(h, (w * v.heightPx) / Math.max(v.width, 1)) * 1.45;
    if (height > 0) this.canvas.setView((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, height);
  }

  private near(rect: Rect): DisplayItem[] {
    const out: DisplayItem[] = [];
    this.tree?.query(rect[0], rect[1], rect[2], rect[3], (i) => { if (this.shows(i)) out.push(this.items[i]); });
    return out;
  }

  private shows(i: number): boolean {
    return (this.seen[i] ??= (this.now as Backdrop).curves[i].at.some((p) => !this.covered(p)));
  }

  private covered([u, v, z]: Vec3): boolean {
    this.solid ??= this.flatten();
    const s = this.solid;
    const b = this.box;
    const slack = Math.max(1e-9, b ? 1e-3 * Math.hypot(b[2] - b[0], b[3] - b[1]) : 0);
    for (let i = 0; i < s.length; i += 9) {
      const ax = s[i] - u, ay = s[i + 1] - v, bx = s[i + 3] - u, by = s[i + 4] - v, cx = s[i + 6] - u, cy = s[i + 7] - v;
      if ((ax > 0 && bx > 0 && cx > 0) || (ax < 0 && bx < 0 && cx < 0) || (ay > 0 && by > 0 && cy > 0) || (ay < 0 && by < 0 && cy < 0)) continue;
      const ka = bx * cy - by * cx, kb = cx * ay - cy * ax, kc = ax * by - ay * bx, all = ka + kb + kc;
      if (Math.abs(all) < 1e-12 * slack) continue;
      const a = ka / all, m = kb / all, c = kc / all;
      if (a > 1e-3 && m > 1e-3 && c > 1e-3 && a * s[i + 2] + m * s[i + 5] + c * s[i + 8] > z + slack) return true;
    }
    return false;
  }

  private flatten(): Float32Array {
    const { origin: o, x, y, normal: n } = this.now as Backdrop;
    const views = [...(this.vp?.bodyViews.values() ?? [])];
    const out = new Float32Array(views.reduce((s, v) => s + v.data.indices.length * 3, 0));
    let k = 0;
    for (const v of views) for (const i of v.data.indices) {
      const q: Vec3 = [v.data.positions[i * 3] - o[0], v.data.positions[i * 3 + 1] - o[1], v.data.positions[i * 3 + 2] - o[2]];
      out[k++] = along(q, x);
      out[k++] = along(q, y);
      out[k++] = along(q, n);
    }
    return out;
  }

  schedule(): void {
    if (this.raf || !this.now) return;
    this.raf = requestAnimationFrame(() => { this.raf = 0; this.paint(); });
  }

  private aim(vp: Viewport3D): void {
    const { origin: o, x, y, normal: n } = this.now as Backdrop;
    const v = this.canvas.view;
    const b = vp.bounds();
    const reach = Math.hypot(b.max[0] - b.min[0], b.max[1] - b.min[1], b.max[2] - b.min[2]) + Math.hypot(b.min[0] - o[0], b.min[1] - o[1], b.min[2] - o[2]) + v.height;
    const c = this.cam;
    c.position.set(...[0, 1, 2].map((k) => o[k] + x[k] * v.cx + y[k] * v.cy + n[k] * reach) as Vec3);
    c.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(new THREE.Vector3(...x), new THREE.Vector3(...y), new THREE.Vector3(...n)));
    c.top = v.height / 2;
    c.bottom = -c.top;
    c.right = c.top * (v.width / v.heightPx);
    c.left = -c.right;
    c.near = 0;
    c.far = reach * 2;
    c.updateProjectionMatrix();
  }

  private paint(): void {
    const g = this.ctx, d = this.now;
    if (!g || !d) return;
    const v = this.canvas.view, dpr = window.devicePixelRatio || 1;
    const w = Math.max(1, Math.round(v.width * dpr)), h = Math.max(1, Math.round(v.heightPx * dpr));
    if (this.layer.width !== w || this.layer.height !== h) { this.layer.width = w; this.layer.height = h; }
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, w, h);
    const vp = this.vp;
    if (vp?.hasBodies && !view3d()?.on) {
      g.globalAlpha = FADE;
      this.lay(g, vp, w, h, dpr);
      g.globalAlpha = 1;
    }
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.strokeStyle = getComputedStyle(this.layer).color;
    g.lineWidth = 1.5;
    this.trace(g, d.outline);
    if (!vp) { g.lineWidth = 1; g.globalAlpha = FADE; this.trace(g, d.curves); g.globalAlpha = 1; }
    this.frames++;
  }

  private lay(g: CanvasRenderingContext2D, vp: Viewport3D, w: number, h: number, dpr: number): void {
    const v = this.canvas.view, k = this.kept;
    window.clearTimeout(this.rest);
    if (k && this.cost > SLOW_MS && k.w === w && k.h === h && (k.cx !== v.cx || k.cy !== v.cy || k.scale !== v.scale)) {
      const f = v.scale / k.scale;
      g.drawImage(this.still, w / 2 + (k.cx - v.cx) * v.scale * dpr - (w / 2) * f, h / 2 - (k.cy - v.cy) * v.scale * dpr - (h / 2) * f, w * f, h * f);
      this.rest = window.setTimeout(() => { this.kept = null; this.schedule(); }, REST_MS);
      return;
    }
    const t0 = performance.now();
    this.aim(vp);
    if (this.still.width !== w || this.still.height !== h) { this.still.width = w; this.still.height = h; }
    const s = this.still.getContext('2d');
    if (!s) return;
    s.clearRect(0, 0, w, h);
    s.drawImage(vp.bodiesFrom(this.cam), 0, 0, w, h);
    g.drawImage(this.still, 0, 0);
    this.kept = { cx: v.cx, cy: v.cy, scale: v.scale, w, h };
    this.cost = performance.now() - t0;
  }

  private trace(g: CanvasRenderingContext2D, list: Shape[]): void {
    const at = (p: Pt): Pt => this.canvas.screenFromWorld(p[0], p[1]);
    const k = this.canvas.view.scale;
    g.beginPath();
    for (const s of list) {
      if ('p' in s) s.p.forEach((p, i) => { const q = at(p); if (i) g.lineTo(q[0], q[1]); else g.moveTo(q[0], q[1]); });
      else {
        const c = at(s.c), a0 = s.t === 'arc' ? s.a0 : 0, a1 = s.t === 'arc' ? s.a1 : Math.PI * 2;
        g.moveTo(c[0] + s.r * k * Math.cos(a0), c[1] - s.r * k * Math.sin(a0));
        g.arc(c[0], c[1], s.r * k, -a0, -a1, true);
      }
    }
    g.stroke();
  }
}

onView3d((c) => {
  const canvas = drawingCanvas();
  const host = document.querySelector<HTMLElement>('.cv-canvas-host');
  if (!canvas || !host) return;
  const made = new SketchBackdrop(canvas, host);
  document.addEventListener('formcad:view3d', () => made.schedule());
  if (import.meta.env.DEV) Object.assign(c, { sketchBackdrop: made });
});
