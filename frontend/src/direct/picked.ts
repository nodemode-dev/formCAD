import * as THREE from 'three';
import { docStore } from '../ui/doc-store';
import { el, q, setClass, setText } from '../ui/dom';
import { onLanguage, t } from '../ui/i18n';
import { docUrl, req } from '../u8/net';
import type { BodyView } from '../view3d/body-view';
import type { Palette } from '../view3d/kit';
import type { Projector, ViewLayer } from '../view3d/layer';
import type { InkColors } from '../view3d/overlay';
import type { BodyData, Vec3 } from '../view3d/types';
import type { Viewport3D } from '../view3d/viewport';
import { hex } from '../u8/geo';
import { direct } from './api';
import { flatFace } from './infer3d';
import type { DirectTools } from './manager';
import { PushTool, unitName } from './push';
import { amount } from './units';
import { add, dist, dot, fmt, mul, sub } from './vec';

interface Topology { faces: Array<{ pid: number; area: number; radius?: number }>; edges: Array<{ pid: number; length: number }> }
interface Known { volume: number | null; topology: Topology | null }

const ARM = 66;
const REACH = 11;

export function faceLike(vp: Viewport3D, body: number, at: Vec3, dir: Vec3): number | null {
  const v = vp.bodyViews.get(body);
  if (!v) return null;
  let best: number | null = null, near = Infinity;
  for (const f of v.faceIds) {
    const n = flatFace(vp, body, f);
    if (!n || dot(n, dir) < 0.9999) continue;
    const c = v.faceCentroid(f);
    if (Math.abs(dot(sub(c, at), dir)) > 1e-4 * Math.max(1, ...at.map(Math.abs))) continue;
    const d = dist(c, at);
    if (d < near) { near = d; best = f; }
  }
  return best;
}

/** What is picked: its size and volume are always in view, and a picked face has one arrow and takes a typed distance. */
export class Picked implements ViewLayer {
  readonly group = new THREE.Group();
  private readonly read: HTMLElement;
  private readonly text: HTMLElement;
  private readonly known = new WeakMap<BodyData, Known>();
  private about: { bodies: number[]; face: number | null; edge: number | null } = { bodies: [], face: null, edge: null };
  private hot = false;

  constructor(private readonly vp: Viewport3D, private readonly tools: DirectTools) {
    this.read = el('<output class="dx-read" aria-live="off"><span></span></output>');
    this.text = q(this.read, 'span');
    vp.host.appendChild(this.read);
    vp.host.addEventListener('pointerdown', (e) => this.down(e), true);
    vp.host.addEventListener('pointermove', (e) => this.move(e), true);
    vp.onTyped = (key) => this.typed(key);
    vp.selected.add(() => this.follow());
    tools.made = (out) => {
      const made = [...new Set([...(out.handle ? [out.handle] : []), ...(out.handles ?? [])])].filter((h) => vp.bodyViews.has(h));
      if (made.length) this.about = { bodies: made, face: null, edge: null };
      this.paint();
    };
    onLanguage(() => this.paint());
    let last = docStore.activeId;
    docStore.onChange(() => { if (docStore.activeId !== last) { last = docStore.activeId; this.about = { bodies: [], face: null, edge: null }; this.paint(); } });
  }

  private follow(): void {
    const s = this.vp.sel;
    const bodies = [...new Set([...s.bodies, ...s.faces.map((f) => f.body), ...s.edges.map((e) => e.body)])];
    if (bodies.length) this.about = { bodies, face: s.faces.length === 1 && bodies.length === 1 ? s.faces[0].face : null, edge: s.edges.length === 1 && bodies.length === 1 ? s.edges[0].edge : null };
    else if (this.tools.tool) this.about = { ...this.about, face: null, edge: null };
    else this.about = { bodies: [], face: null, edge: null };
    this.paint();
  }

  private fact(b: BodyData): Known {
    let k = this.known.get(b);
    if (k) return k;
    k = { volume: null, topology: null };
    this.known.set(b, k);
    const kept = k, id = docStore.activeId ?? '';
    void req<{ volume?: number }>('GET', docUrl(id, `solids/${b.id}/massprops`)).then((r) => { kept.volume = r.volume ?? null; this.paint(); }).catch(() => undefined);
    return k;
  }

  private topology(b: BodyData, k: Known): Topology | null {
    if (!k.topology) {
      k.topology = { faces: [], edges: [] };
      void req<Topology>('GET', docUrl(docStore.activeId ?? '', `direct/topology/${b.id}`)).then((r) => { k.topology = r; this.paint(); }).catch(() => undefined);
    }
    return k.topology;
  }

  private paint(): void {
    const lo: Vec3 = [Infinity, Infinity, Infinity], hi: Vec3 = [-Infinity, -Infinity, -Infinity];
    const rows = this.about.bodies.map((b) => this.vp.bodyViews.get(b)).filter((v) => !!v);
    const parts: string[] = [];
    let volume: number | null = 0;
    for (const v of rows) {
      for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], v.min[k]); hi[k] = Math.max(hi[k], v.max[k]); }
      const f = this.fact(v.data);
      volume = volume === null || f.volume === null ? null : volume + f.volume;
    }
    const mm = direct.state?.mm ?? 1, u = unitName();
    if (rows.length) {
      const top = this.about.face !== null || this.about.edge !== null ? this.topology(rows[0].data, this.fact(rows[0].data)) : null;
      const face = top?.faces.find((f) => f.pid === this.about.face), edge = top?.edges.find((e) => e.pid === this.about.edge);
      if (face) parts.push(`${t('Face')} ${amount(face.area, 2, mm)}`);
      if (edge) parts.push(`${t('Edge')} ${fmt(edge.length)} ${u}`.trim());
      parts.push(`${[0, 1, 2].map((k) => fmt(hi[k] - lo[k])).join(' x ')} ${u}`.trim());
      if (volume !== null && volume > 0) parts.push(amount(volume, 3, mm));
    }
    if (parts.length) setText(this.text, parts.join(' · '));
    setClass(this.read, 'is-on', parts.length > 0);
  }

  sceneChanged(): void {
    if (this.about.face !== null && !this.vp.sel.faces.length) this.about.face = null;
    if (this.about.edge !== null && !this.vp.sel.edges.length) this.about.edge = null;
    this.paint();
  }

  private arrow(): { body: number; face: number; at: Vec3; dir: Vec3 } | null {
    const vp = this.vp, s = vp.sel;
    if (this.tools.tool || this.tools.busy || vp.onPick || vp.onHit || vp.commandRuns || vp.previewing || s.faces.length !== 1 || s.bodies.length || s.edges.length) return null;
    if (vp.host.querySelector('.u8-gb-bar.is-live') || docStore.current()?.kind === 'assembly') return null;
    const { body, face } = s.faces[0];
    const v = vp.bodyViews.get(body), n = flatFace(vp, body, face);
    return v && n ? { body, face, at: middle(vp, body, face, n), dir: n } : null;
  }

  private ends(a: { at: Vec3; dir: Vec3 }): { p: { x: number; y: number }; q: { x: number; y: number } } | null {
    const p = this.vp.project(a.at);
    if (!p) return null;
    const step = Math.max(...a.at.map(Math.abs), 1) * 1e-3;
    const o = this.vp.project(add(a.at, mul(a.dir, step)));
    if (!o) return null;
    const dx = o.x - p.x, dy = o.y - p.y, size = Math.hypot(dx, dy);
    const ray = this.vp.rayAt(p.x, p.y).direction;
    const side = Math.sqrt(Math.max(0, 1 - (dot(ray, a.dir) / (Math.hypot(...ray) || 1)) ** 2));
    const long = size > 1e-6 ? Math.max(28, ARM * side) : 28;
    return { p, q: size > 1e-6 ? { x: p.x + (dx / size) * long, y: p.y + (dy / size) * long } : { x: p.x, y: p.y - long } };
  }

  private over(e: PointerEvent): ReturnType<Picked['arrow']> {
    if (e.target !== this.vp.canvas) return null;
    const a = this.arrow(), s = a && this.ends(a);
    if (!a || !s) return null;
    const r = this.vp.canvas.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    const dx = s.q.x - s.p.x, dy = s.q.y - s.p.y, k = Math.max(0, Math.min(1.15, ((x - s.p.x) * dx + (y - s.p.y) * dy) / (dx * dx + dy * dy || 1)));
    return Math.hypot(x - s.p.x - dx * k, y - s.p.y - dy * k) <= REACH ? a : null;
  }

  private move(e: PointerEvent): void {
    if (e.buttons) return;
    const on = !!this.over(e);
    if (on === this.hot) return;
    this.hot = on;
    this.vp.canvas.style.cursor = on ? 'grab' : '';
    this.vp.invalidate();
  }

  private down(e: PointerEvent): void {
    if (e.button !== 0 || e.altKey) return;
    const a = this.over(e);
    if (!a) return;
    this.start(a);
    this.tools.grab(e);
  }

  private typed(key: string): boolean {
    const a = this.arrow();
    if (!a) return false;
    this.start(a);
    this.tools.strip.take(key);
    return true;
  }

  private start(a: { body: number; face: number; at: Vec3; dir: Vec3 }): void {
    this.hot = false;
    const tool = this.tools.lend('push');
    if (!(tool instanceof PushTool)) return;
    tool.hold(a.body, a.face, a.at, a.dir, (d) => {
      if (this.tools.tool !== tool) return;
      this.tools.set(null);
      const at = add(a.at, mul(a.dir, d));
      const face = faceLike(this.vp, a.body, at, a.dir);
      if (face !== null) this.vp.setSelection({ bodies: [], faces: [{ body: a.body, face }], edges: [] }, true);
      this.vp.canvas.focus({ preventScroll: true });
    });
  }

  draw(g: CanvasRenderingContext2D, _project: Projector, ink: InkColors, pal: Palette): void {
    const a = this.arrow(), s = a && this.ends(a);
    if (!s) return;
    const ang = Math.atan2(s.q.y - s.p.y, s.q.x - s.p.x);
    g.save();
    g.lineCap = 'round';
    for (const [colour, more] of [[ink.tipBg, 3], [hex(pal.accent), 0]] as const) {
      g.strokeStyle = g.fillStyle = colour;
      g.lineWidth = (this.hot ? 4 : 3) + more;
      g.beginPath(); g.moveTo(s.p.x, s.p.y); g.lineTo(s.q.x, s.q.y); g.stroke();
      const r = 12 + more;
      g.beginPath();
      g.moveTo(s.q.x + Math.cos(ang) * r, s.q.y + Math.sin(ang) * r);
      g.lineTo(s.q.x + Math.cos(ang + 2.5) * (9 + more), s.q.y + Math.sin(ang + 2.5) * (9 + more));
      g.lineTo(s.q.x + Math.cos(ang - 2.5) * (9 + more), s.q.y + Math.sin(ang - 2.5) * (9 + more));
      g.closePath(); g.fill();
    }
    g.restore();
  }

  dispose(): void { this.read.remove(); }
}

function middle(vp: Viewport3D, body: number, face: number, n: Vec3): Vec3 {
  const v = vp.bodyViews.get(body);
  if (!v) return [0, 0, 0];
  const p = v.data.positions, ix = v.data.indices, rows = v.trianglesOf(face);
  let area = 0, big = -1, pick = rows[0];
  const c: Vec3 = [0, 0, 0];
  const mids = new Map<number, Vec3>();
  for (const tri of rows) {
    const [a, b, d] = [0, 1, 2].map((k): Vec3 => { const i = ix[tri * 3 + k] * 3; return [p[i], p[i + 1], p[i + 2]]; });
    const u = sub(b, a), w = sub(d, a);
    const s = Math.hypot(u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]);
    const m = mul(add(add(a, b), d), 1 / 3);
    mids.set(tri, m);
    area += s;
    for (let k = 0; k < 3; k++) c[k] += m[k] * s;
    if (s > big) { big = s; pick = tri; }
  }
  const mid = area ? mul(c, 1 / area) : v.faceCentroid(face);
  return onFace(v, face, mid, n) ? mid : mids.get(pick) ?? mid;
}

/** Whether a point in the plane of a flat face lies on the face and not over an opening in it. */
export function onFace(v: BodyView, face: number, at: Vec3, n: Vec3): boolean {
  const p = v.data.positions, ix = v.data.indices;
  return v.trianglesOf(face).some((tri) => holds([0, 1, 2].map((k): Vec3 => { const i = ix[tri * 3 + k] * 3; return [p[i], p[i + 1], p[i + 2]]; }), at, n));
}

function holds(t3: Vec3[], q3: Vec3, n: Vec3): boolean {
  let plus = false, minus = false;
  for (let k = 0; k < 3; k++) {
    const a = t3[k], u = sub(t3[(k + 1) % 3], a), w = sub(q3, a);
    const s = (u[1] * w[2] - u[2] * w[1]) * n[0] + (u[2] * w[0] - u[0] * w[2]) * n[1] + (u[0] * w[1] - u[1] * w[0]) * n[2];
    if (s > 1e-9) plus = true; else if (s < -1e-9) minus = true;
  }
  return !(plus && minus);
}
