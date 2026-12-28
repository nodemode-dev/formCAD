import * as THREE from 'three';
import { tokenHex, tokenHexCss } from '../canvas/ink';
import { MEDIA } from '../canvas/media';
import { el, q, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { aciHex } from '../ui/panels/pref-rows';
import { buffer, docUrl, req } from '../u8/net';
import type { Projector, ViewLayer } from '../view3d/layer';
import type { InkColors } from '../view3d/overlay';
import type { Vec3 } from '../view3d/types';
import type { Viewport3D } from '../view3d/viewport';
import { SiteClouds } from './site-cloud';
import { bimStage } from './stage';
import { bim, type Json } from './store';
import { tools } from './tools';

export type PickKind = 'point' | 'line' | 'area';
export interface PickAsk { kind: PickKind; hint: string; most?: number; start?: number[][]; done(points: number[][]): void }
interface Corner { x: number; y: number; radius: number; spiral: number; p: Vec3 }
interface Handle { id: string; name: string; corners: Corner[] }
interface Label { c: string; id: string; p: Vec3; t: string; s?: [Vec3, Vec3] }
interface Mark { c: string; id: string; m: string; p: Vec3; color?: number; t?: string; out?: boolean }

const CLASS: Record<string, readonly [string, typeof MEDIA.siteAlign]> = {
  alignment: ['--site-align', MEDIA.siteAlign], offset: ['--site-offset', MEDIA.siteOffset], parcel: ['--site-parcel', MEDIA.siteParcel], course: ['--site-parcel', MEDIA.siteParcel], parking: ['--site-parking', MEDIA.siteParking],
  accessible: ['--site-access', MEDIA.siteAccess], island: ['--site-island', MEDIA.siteIsland], water: ['--site-water', MEDIA.siteWater], drain: ['--site-drain', MEDIA.siteDrain], survey: ['--site-parking', MEDIA.siteParking], map: ['--site-map', MEDIA.siteMap],
};
const RANK: Record<string, number> = { parcel: 0, alignment: 2, course: 3, contour: 4 };
const PLACES: ReadonlyArray<readonly [number, number]> = [[0, 0], [0, -1], [0, 1], [-1, 0], [1, 0]];
const STACK: typeof PLACES = [[0, 0], [0, 1], [0, -1], [0, 2], [0, -2], [0, 3]];
const FONT = '11px -apple-system, "Segoe UI", Inter, system-ui, sans-serif';

function arcs(c: Array<{ x: number; y: number; radius: number }>): Array<[number, number]> {
  const out: Array<[number, number]> = [[c[0].x, c[0].y]];
  for (let i = 1; i < c.length - 1; i++) {
    const a = c[i - 1], b = c[i], d = c[i + 1];
    const ux = b.x - a.x, uy = b.y - a.y, vx = d.x - b.x, vy = d.y - b.y;
    const lu = Math.hypot(ux, uy) || 1, lv = Math.hypot(vx, vy) || 1;
    const turn = Math.atan2(ux * vy - uy * vx, ux * vx + uy * vy);
    const T = Math.min(b.radius * Math.tan(Math.abs(turn) / 2), lu, lv);
    if (!(b.radius > 0) || !(T > 0)) { out.push([b.x, b.y]); continue; }
    const p: [number, number] = [b.x - (ux / lu) * T, b.y - (uy / lu) * T];
    const s = Math.sign(turn), R = T / Math.tan(Math.abs(turn) / 2);
    const cx = p[0] - (uy / lu) * R * s, cy = p[1] + (ux / lu) * R * s;
    const a0 = Math.atan2(p[1] - cy, p[0] - cx);
    for (let k = 0; k <= 16; k++) { const w = a0 + (turn * k) / 16; out.push([cx + R * Math.cos(w), cy + R * Math.sin(w)]); }
  }
  const e = c[c.length - 1];
  out.push([e.x, e.y]);
  return out;
}

export class SiteView implements ViewLayer {
  readonly group = new THREE.Group();
  readonly clouds: SiteClouds;
  private readonly lines = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ vertexColors: true }));
  private readonly minor = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial());
  private readonly major = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial());
  private data: Json | null = null;
  private stamp = '';
  private seq = 0;
  private labels: Label[] = [];
  private marks: Mark[] = [];
  private handles: Handle[] = [];
  private snaps: Vec3[] = [];
  private paths: number[][] = [];
  private box: { min: Vec3; max: Vec3 } | null = null;
  private ask: PickAsk | null = null;
  private pts: Vec3[] = [];
  private hover: { p: Vec3; snap: boolean } | null = null;
  private last = 0;
  private thin = 1;
  private drag: { h: Handle; i: number; moved: boolean } | null = null;
  private hot: { h: Handle; i: number } | null = null;
  private readonly bar: HTMLElement;
  editing = false;
  fitNext = false;
  private readonly subs = new Set<() => void>();

  constructor(private readonly vp: Viewport3D, stage: HTMLElement) {
    this.group.visible = false;
    this.clouds = new SiteClouds(vp);
    for (const l of [this.lines, this.minor, this.major]) {
      l.frustumCulled = false;
      const near = l === this.lines ? '0.0012' : '0.0006';
      (l.material as THREE.LineBasicMaterial).onBeforeCompile = (s) => { s.vertexShader = s.vertexShader.replace('#include <project_vertex>', `#include <project_vertex>\n\tgl_Position.z -= ${near} * gl_Position.w;`); };
      (l.material as THREE.LineBasicMaterial).customProgramCacheKey = () => `site-line-${near}`;
      this.group.add(l);
    }
    this.group.add(this.clouds.group);
    this.bar = el('<div class="site-hint is-off" role="status"><span class="site-hint-text"></span><button class="bim-btn" type="button" data-a="undo"></button><button class="bim-btn" type="button" data-a="finish"></button><button class="bim-btn" type="button" data-a="cancel"></button></div>');
    setText(q(this.bar, '[data-a="undo"]'), t('Back one point'));
    setText(q(this.bar, '[data-a="finish"]'), t('Finish'));
    setText(q(this.bar, '[data-a="cancel"]'), t('Cancel'));
    this.bar.addEventListener('click', (e) => {
      const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a;
      if (a === 'finish') this.finish(); else if (a === 'cancel') this.cancel(); else if (a === 'undo') { this.pts.pop(); this.paint(); }
    });
    stage.appendChild(this.bar);
    const host = vp.canvas.parentElement ?? vp.canvas;
    host.addEventListener('pointerdown', (e) => this.grab(e), true);
    host.addEventListener('pointermove', (e) => this.pull(e), true);
    host.addEventListener('pointerup', (e) => { void this.drop(e); }, true);
    vp.canvas.addEventListener('dblclick', (e) => { if (this.ask && this.ask.kind !== 'point') { e.stopPropagation(); this.finish(); } }, true);
    document.addEventListener('keydown', (e) => this.key(e), true);
    this.palette();
    bimStage.synced.add(() => { void this.sync(); });
    bim.onChange(() => { void this.sync(); });
  }

  onChange(fn: () => void): void { this.subs.add(fn); }

  bounds(): { min: Vec3; max: Vec3 } | null {
    if (!this.group.visible) return null;
    const c = this.clouds.bounds(), b = this.box;
    if (!c) return b;
    if (!b) return { min: [c.min.x, c.min.y, c.min.z], max: [c.max.x, c.max.y, c.max.z] };
    return { min: [Math.min(b.min[0], c.min.x), Math.min(b.min[1], c.min.y), Math.min(b.min[2], c.min.z)], max: [Math.max(b.max[0], c.max.x), Math.max(b.max[1], c.max.y), Math.max(b.max[2], c.max.z)] };
  }

  palette(): void {
    const hex = (n: string, f: typeof MEDIA.siteAlign): number => tokenHex(n, f, document.body);
    (this.minor.material as THREE.LineBasicMaterial).color.setHex(hex('--site-contour', MEDIA.siteContour));
    (this.major.material as THREE.LineBasicMaterial).color.setHex(hex('--site-contour-major', MEDIA.siteContourMajor));
    if (this.data) this.fill();
  }

  frame(): void {
    if (!this.group.visible) return;
    if (!bimStage.isOpen()) { this.group.visible = false; this.cancel(); return; }
    this.clouds.frame();
  }

  private origin(): Vec3 { return ((bim.sum?.origin ?? [0, 0, 0]) as Vec3); }

  async sync(): Promise<void> {
    const on = bimStage.isOpen() && bim.isBim() && bim.model('S')?.visible !== false && ['site', 'concept', 'coordinate', 'model'].includes(bim.area);
    if (this.group.visible !== on) { this.group.visible = on; this.vp.invalidate(); }
    if (bim.area !== 'site' && this.ask) this.cancel();
    if (!on || !bim.site) return;
    this.clouds.sync((bim.site.clouds ?? []) as Json[]);
    const stamp = `${bim.docId}|${bim.site.stamp}|${(bim.sum?.origin ?? []).join(',')}`;
    if (stamp === this.stamp) return;
    this.stamp = stamp;
    const seq = ++this.seq;
    try {
      const [d, c] = await Promise.all([req<Json>('GET', docUrl(bim.docId, 'site/lines')), buffer(docUrl(bim.docId, 'site/contours.bin'))]);
      if (seq !== this.seq) return;
      this.data = d;
      this.fill();
      this.contours(c);
      this.vp.updateBounds();
      if (this.fitNext) { this.fitNext = false; this.vp.fitLayers(); }
      for (const f of this.subs) f();
      this.vp.invalidate();
    } catch { this.stamp = ''; }
  }

  private fill(): void {
    const d = this.data;
    if (!d) return;
    const rows = (d.lines ?? []) as Array<{ c: string; id: string; pts: number[]; color?: number; out?: boolean }>;
    let n = 0;
    for (const r of rows) n += Math.max(0, r.pts.length / 3 - 1) * 2;
    const pos = new Float32Array(n * 3), col = new Float32Array(n * 3);
    const cache = new Map<string, THREE.Color>();
    const colour = (c: string, aci?: number): THREE.Color => {
      const k = aci ? `a${aci}` : c;
      let v = cache.get(k);
      if (!v) { v = new THREE.Color(); if (aci) v.set(aciHex(aci)); else { const [name, f] = CLASS[c] ?? CLASS.map; v.setHex(tokenHex(name, f, document.body)); } cache.set(k, v); }
      return v;
    };
    let at = 0;
    const lo: Vec3 = [Infinity, Infinity, Infinity], hi: Vec3 = [-Infinity, -Infinity, -Infinity];
    this.snaps = [];
    this.paths = rows.filter((r) => r.c === 'alignment' && r.pts.length > 6).map((r) => r.pts);
    for (const r of rows) {
      const k = colour(r.c, r.color);
      const m = r.pts.length / 3;
      if (!r.out) for (let i = 0; i < m; i++) for (let a = 0; a < 3; a++) { const v = r.pts[i * 3 + a]; if (v < lo[a]) lo[a] = v; if (v > hi[a]) hi[a] = v; }
      if (r.c === 'parcel' || r.c === 'parking' || r.c === 'survey') for (let i = 0; i < m && this.snaps.length < 6000; i++) this.snaps.push([r.pts[i * 3], r.pts[i * 3 + 1], r.pts[i * 3 + 2]]);
      for (let i = 0; i < m - 1; i++) {
        for (let e = 0; e < 2; e++) {
          for (let a = 0; a < 3; a++) pos[at * 3 + a] = r.pts[(i + e) * 3 + a];
          col[at * 3] = k.r; col[at * 3 + 1] = k.g; col[at * 3 + 2] = k.b;
          at++;
        }
      }
    }
    this.labels = ((d.labels ?? []) as Label[]).map((l, i) => ({ l, i })).sort((p, q2) => (RANK[p.l.c] ?? 1) - (RANK[q2.l.c] ?? 1) || p.i - q2.i).map((v) => v.l);
    this.marks = (d.marks ?? []) as Mark[];
    if (!this.drag) this.handles = (d.handles ?? []) as Handle[];
    for (const m of this.marks) if (!m.out) for (let a = 0; a < 3; a++) { if (m.p[a] < lo[a]) lo[a] = m.p[a]; if (m.p[a] > hi[a]) hi[a] = m.p[a]; }
    const g = this.lines.geometry;
    g.dispose();
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
    this.lines.geometry = geo;
    this.box = Number.isFinite(lo[0]) ? { min: lo, max: hi } : null;
    this.vp.invalidate();
  }

  private contours(buf: ArrayBuffer | null): void {
    const put = (l: THREE.LineSegments, a: Float32Array): void => {
      l.geometry.dispose();
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(a, 3));
      l.geometry = g;
      l.visible = a.length > 0;
    };
    if (!buf || buf.byteLength < 8) { put(this.minor, new Float32Array(0)); put(this.major, new Float32Array(0)); return; }
    const [a, b] = new Uint32Array(buf, 0, 2);
    put(this.minor, new Float32Array(buf.slice(8, 8 + a * 24)));
    put(this.major, new Float32Array(buf.slice(8 + a * 24, 8 + (a + b) * 24)));
  }

  start(ask: PickAsk): void {
    if (tools.tool) tools.cancel();
    this.ask = ask;
    const o = this.origin();
    this.pts = (ask.start ?? []).map((p): Vec3 => [p[0] - o[0], p[1] - o[1], (p[2] ?? 0) - o[2]]);
    this.hover = null;
    const layer = bimStage.layer;
    if (layer) { layer.clickHook = (x, y) => this.click(x, y); layer.moveHook = (x, y) => this.move(x, y); }
    setText(q(this.bar, '.site-hint-text'), ask.hint);
    setClass(q(this.bar, '[data-a="finish"]'), 'is-off', ask.kind === 'point');
    setClass(q(this.bar, '[data-a="undo"]'), 'is-off', ask.kind === 'point');
    setClass(this.bar, 'is-off', false);
    this.vp.canvas.focus({ preventScroll: true });
    this.paint();
  }

  busy(): boolean { return !!this.ask; }

  private stop(): void {
    this.ask = null;
    this.pts = [];
    this.hover = null;
    const layer = bimStage.layer;
    if (layer) { layer.clickHook = null; layer.moveHook = null; layer.setPreview([]); }
    setClass(this.bar, 'is-off', true);
    this.vp.invalidate();
  }

  cancel(): void { if (this.ask) this.stop(); }

  finish(): void {
    const a = this.ask;
    if (!a) return;
    const least = a.kind === 'area' ? 3 : a.kind === 'line' ? 2 : 1;
    const p = this.pts.filter((v, i) => i === 0 || Math.hypot(v[0] - this.pts[i - 1][0], v[1] - this.pts[i - 1][1]) > 1);
    if (p.length < least) { setText(q(this.bar, '.site-hint-text'), least === 3 ? t('An area needs three points or more.') : t('A line needs two points or more.')); return; }
    const o = this.origin();
    this.stop();
    a.done(p.map((v) => [Math.round((v[0] + o[0]) * 10) / 10, Math.round((v[1] + o[1]) * 10) / 10, Math.round((v[2] + o[2]) * 10) / 10]));
  }

  private find(px: number, py: number): { p: Vec3; snap: boolean } | null {
    let best: Vec3 | null = null, near = 11;
    const test = (p: Vec3): void => { const s = this.vp.project(p); if (s) { const d = Math.hypot(s.x - px, s.y - py); if (d < near) { near = d; best = p; } } };
    for (const p of this.pts) test(p);
    for (const h of this.handles) for (const c of h.corners) test(c.p);
    for (const p of this.snaps) test(p);
    if (this.marks.length <= 6000) for (const m of this.marks) test(m.p);
    if (!best) {
      let on: Vec3 | null = null;
      near = 9;
      for (const r of this.paths) {
        let a = this.vp.project([r[0], r[1], r[2]]);
        for (let i = 3; i + 2 < r.length; i += 3) {
          const b = this.vp.project([r[i], r[i + 1], r[i + 2]]);
          if (a && b && Math.min(a.x, b.x) - 9 < px && Math.max(a.x, b.x) + 9 > px && Math.min(a.y, b.y) - 9 < py && Math.max(a.y, b.y) + 9 > py) {
            const dx = b.x - a.x, dy = b.y - a.y;
            const k = Math.min(1, Math.max(0, ((px - a.x) * dx + (py - a.y) * dy) / (dx * dx + dy * dy || 1)));
            const d = Math.hypot(a.x + dx * k - px, a.y + dy * k - py);
            if (d < near) { near = d; on = [r[i - 3] + (r[i] - r[i - 3]) * k, r[i - 2] + (r[i + 1] - r[i - 2]) * k, r[i - 1] + (r[i + 2] - r[i - 1]) * k]; }
          }
          a = b;
        }
      }
      if (on) return { p: on, snap: true };
    }
    if (best) return { p: best, snap: true };
    const s = bimStage.layer?.surfaceAt(px, py);
    if (s) return { p: s.point, snap: false };
    const z = this.pts.length ? this.pts[this.pts.length - 1][2] : this.box ? this.box.min[2] : 0;
    const g = bimStage.layer?.groundAt(px, py, z);
    return g ? { p: g, snap: false } : null;
  }

  private move(px: number, py: number): void {
    const now = performance.now();
    if (now - this.last < 40) return;
    this.last = now;
    this.hover = this.find(px, py);
    this.paint();
  }

  private click(px: number, py: number): boolean {
    const a = this.ask;
    if (!a) return false;
    const f = this.find(px, py);
    if (!f) return true;
    if (a.kind === 'area' && this.pts.length >= 3 && f.p === this.pts[0]) { this.finish(); return true; }
    this.pts.push(f.p);
    if (a.kind === 'point' || (a.most && this.pts.length >= a.most)) this.finish(); else this.paint();
    return true;
  }

  private paint(): void {
    const p = this.hover ? [...this.pts, this.hover.p] : [...this.pts];
    if (this.ask?.kind === 'area' && p.length > 2) p.push(p[0]);
    bimStage.layer?.setPreview(p);
    this.vp.invalidate();
  }

  private key(e: KeyboardEvent): void {
    if (!this.ask || (e.target as HTMLElement)?.closest?.('input, textarea, select')) return;
    if (e.key === 'Enter') this.finish();
    else if (e.key === 'Escape') this.cancel();
    else if (e.key === 'Backspace') { this.pts.pop(); this.paint(); }
    else return;
    e.preventDefault();
    e.stopPropagation();
  }

  private local(e: PointerEvent): [number, number] { const r = this.vp.canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }

  private at(px: number, py: number): { h: Handle; i: number } | null {
    if (!this.editing || !this.group.visible || bim.area !== 'site' || this.ask) return null;
    for (const h of this.handles) for (let i = 0; i < h.corners.length; i++) { const s = this.vp.project(h.corners[i].p); if (s && Math.hypot(s.x - px, s.y - py) < 10) return { h, i }; }
    return null;
  }

  private grab(e: PointerEvent): void {
    if (e.button !== 0 || e.target !== this.vp.canvas) return;
    const hit = this.at(...this.local(e));
    if (!hit) return;
    e.stopPropagation();
    e.preventDefault();
    this.drag = { ...hit, moved: false };
    this.vp.canvas.setPointerCapture(e.pointerId);
  }

  private pull(e: PointerEvent): void {
    const [px, py] = this.local(e);
    if (!this.drag) {
      const hot = e.target === this.vp.canvas ? this.at(px, py) : null;
      if ((hot?.h !== this.hot?.h) || (hot?.i !== this.hot?.i)) { this.hot = hot; this.vp.canvas.style.cursor = hot ? 'move' : ''; this.vp.invalidate(); }
      return;
    }
    e.stopPropagation();
    const now = performance.now();
    if (now - this.last < 24) return;
    this.last = now;
    const c = this.drag.h.corners[this.drag.i];
    const s = bimStage.layer?.surfaceAt(px, py)?.point ?? bimStage.layer?.groundAt(px, py, c.p[2]);
    if (!s) return;
    const o = this.origin();
    c.p = [s[0], s[1], s[2] + 60];
    c.x = s[0] + o[0];
    c.y = s[1] + o[1];
    this.drag.moved = true;
    const z = c.p[2];
    bimStage.layer?.setPreview(arcs(this.drag.h.corners).map(([x, y]): Vec3 => [x - o[0], y - o[1], z]));
    this.vp.invalidate();
  }

  private async drop(e: PointerEvent): Promise<void> {
    const d = this.drag;
    if (!d) return;
    e.stopPropagation();
    this.drag = null;
    if (!d.moved) return;
    const r = await bim.siteCall<Json>('POST', 'do/alignment_save', { id: d.h.id, corners: d.h.corners.map((c) => ({ x: c.x, y: c.y, radius: c.radius, spiral: c.spiral })) });
    bimStage.layer?.setPreview([]);
    if (!r) { this.stamp = ''; void this.sync(); }
  }

  private stride(g: CanvasRenderingContext2D, project: Projector, id: string): number {
    const row = this.labels.filter((l) => l.c === 'alignment' && l.id === id).map((l) => ({ s: project(l.p), w: g.measureText(l.t).width }));
    let need = 1;
    for (let i = 1; i < row.length; i++) {
      const a = row[i - 1].s, b = row[i].s;
      if (!a || !b) continue;
      const dx = Math.abs(a.x - b.x), dy = Math.abs(a.y - b.y);
      need = Math.max(need, Math.min((row[i].w + 14) / Math.max(dx, 0.01), 18 / Math.max(dy, 0.01)));
    }
    return [1, 2, 5, 10, 20, 50, 100].find((v) => v >= need - 0.05) ?? 200;
  }

  private place(g: CanvasRenderingContext2D, ink: InkColors, grid: Set<number>, s: { x: number; y: number }, said: string, places: typeof PLACES, must: boolean): void {
    const tw = g.measureText(said).width, half = 6, step = 15;
    const cells = (x: number, y: number): [number, number, number, number] => [Math.floor((x - tw / 2 - 4) / 12) + 40, Math.floor((x + tw / 2 + 4) / 12) + 40, Math.floor((y - half) / 3) + 30, Math.floor((y + half) / 3) + 30];
    const free = (x: number, y: number): boolean => { const [a, b, y0, y1] = cells(x, y); for (let v = y0; v <= y1; v++) for (let u = a; u <= b; u++) if (grid.has(v * 4096 + u)) return false; return true; };
    const at = places.find(([dx, dy]) => free(s.x + dx * (tw / 2 + 6), s.y + dy * step)) ?? (must ? places[0] : null);
    if (!at) return;
    const x = s.x + at[0] * (tw / 2 + 6), y = s.y + at[1] * step;
    const [a, b, y0, y1] = cells(x, y);
    for (let v = y0; v <= y1; v++) for (let u = a; u <= b; u++) grid.add(v * 4096 + u);
    g.lineWidth = 3;
    g.strokeStyle = ink.tipBg;
    g.fillStyle = ink.tipText;
    g.strokeText(said, x - tw / 2, y);
    g.fillText(said, x - tw / 2, y);
  }

  draw(g: CanvasRenderingContext2D, project: Projector, ink: InkColors): void {
    if (!this.group.visible) return;
    const css = (n: string, f: typeof MEDIA.siteAlign): string => tokenHexCss(n, f, document.body);
    g.save();
    g.font = FONT;
    g.textBaseline = 'middle';
    g.lineJoin = 'round';
    g.lineWidth = 1.2;
    const { w, h } = this.vp.size;
    const seen = new Map<string, string>();
    const colour = (m: Mark): string => { const k = m.color ? `a${m.color}` : m.c; let v = seen.get(k); if (!v) { const [n, f] = CLASS[m.c] ?? CLASS.map; v = m.color === 7 ? ink.tipText : m.color ? aciHex(m.color) : css(n, f); seen.set(k, v); } return v; };
    const text = this.marks.length < 250, dense = this.marks.length > 600;
    const told: Array<{ s: { x: number; y: number }; t: string }> = [];
    let shown = 0;
    const gap = this.thin;
    for (let i = 0; i < this.marks.length; i++) {
      const m = this.marks[i];
      if (dense && m.c === 'survey' && i % gap) continue;
      const s = project(m.p);
      if (!s || s.x < -8 || s.y < -8 || s.x > w + 8 || s.y > h + 8) continue;
      shown++;
      if (dense && (m.m === 'cross' || m.m === 'dot')) { g.fillStyle = colour(m); g.fillRect(s.x - 0.75, s.y - 0.75, 1.5, 1.5); continue; }
      g.strokeStyle = colour(m);
      g.beginPath();
      if (m.m === 'circle') g.arc(s.x, s.y, 4, 0, Math.PI * 2);
      else if (m.m === 'square') g.rect(s.x - 4, s.y - 4, 8, 8);
      else if (m.m === 'triangle') { g.moveTo(s.x, s.y - 5); g.lineTo(s.x + 5, s.y + 4); g.lineTo(s.x - 5, s.y + 4); g.closePath(); }
      else if (m.m === 'tree') { g.arc(s.x, s.y, 5, 0, Math.PI * 2); g.moveTo(s.x - 2, s.y); g.lineTo(s.x + 2, s.y); g.moveTo(s.x, s.y - 2); g.lineTo(s.x, s.y + 2); }
      else if (m.m === 'dot') g.arc(s.x, s.y, 1.2, 0, Math.PI * 2);
      else { g.moveTo(s.x - 3, s.y - 3); g.lineTo(s.x + 3, s.y + 3); g.moveTo(s.x + 3, s.y - 3); g.lineTo(s.x - 3, s.y + 3); }
      g.stroke();
      if (text && m.t) told.push({ s, t: m.t });
    }
    const want = 2 ** Math.max(0, Math.ceil(Math.log2(Math.max(1, (shown * gap) / 3000))));
    if (want > gap || want * 2 < gap || (want === 1 && gap === 2)) { this.thin = want; this.vp.invalidate(); }
    const grid = new Set<number>();
    let lots: Array<{ s: { x: number; y: number }; t: string[] }> = [];
    const settle = (): void => {
      for (const v of lots) this.place(g, ink, grid, v.s, v.t[0], STACK, true);
      for (const v of lots) if (v.t[1]) this.place(g, ink, grid, v.s, v.t[1], STACK, false);
      lots = [];
    };
    let road = '', nth = 0, every = 1;
    for (const l of this.labels) {
      if (l.c === 'alignment') {
        if (l.id !== road) { road = l.id; nth = 0; every = this.stride(g, project, l.id); }
        if (nth++ % every) continue;
      }
      const s = project(l.p);
      if (!s || s.x < 0 || s.y < 0 || s.x > w || s.y > h) continue;
      if (l.s) {
        const p = project(l.s[0]), r = project(l.s[1]);
        if (!p || !r || Math.hypot(p.x - r.x, p.y - r.y) < g.measureText(l.t).width * 0.9) continue;
      }
      if (l.c === 'parcel') lots.push({ s, t: l.t.split('  ') });
      else { settle(); this.place(g, ink, grid, l.c === 'alignment' && this.editing ? { x: s.x + g.measureText(l.t).width / 2 + 9, y: s.y } : s, l.t, l.c === 'alignment' || l.c === 'contour' ? STACK.slice(0, 1) : l.c === 'course' ? STACK.slice(0, 3) : PLACES, false); }
    }
    settle();
    for (const v of told) this.place(g, ink, grid, { x: v.s.x + g.measureText(v.t).width / 2 + 8, y: v.s.y }, v.t, STACK.slice(0, 3), false);
    if (this.editing && bim.area === 'site') {
      const [n, f] = CLASS.alignment;
      for (const k of this.handles) k.corners.forEach((c, i) => {
        const s = project(c.p);
        if (!s) return;
        const hot = this.hot?.h === k && this.hot.i === i;
        g.lineWidth = 2;
        g.strokeStyle = css(n, f);
        g.fillStyle = hot || (this.drag?.h === k && this.drag.i === i) ? css(n, f) : ink.tipBg;
        g.fillRect(s.x - 5, s.y - 5, 10, 10);
        g.strokeRect(s.x - 5, s.y - 5, 10, 10);
      });
    }
    if (this.ask && this.hover) {
      const s = project(this.hover.p);
      if (s) { g.strokeStyle = css('--bim-select', MEDIA.bimSelect); g.lineWidth = 2; if (this.hover.snap) g.strokeRect(s.x - 5, s.y - 5, 10, 10); else { g.beginPath(); g.arc(s.x, s.y, 4, 0, Math.PI * 2); g.stroke(); } }
    }
    g.restore();
  }

  dispose(): void {
    for (const l of [this.lines, this.minor, this.major]) { l.geometry.dispose(); (l.material as THREE.Material).dispose(); }
    this.clouds.dispose();
  }
}

let view: SiteView | null = null;
export const siteView = (): SiteView | null => view;
export function attachSiteView(vp: Viewport3D): void {
  if (view || !bimStage.stage) return;
  view = new SiteView(vp, bimStage.stage);
  vp.addLayer(view);
}
