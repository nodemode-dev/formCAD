import * as THREE from 'three';
import { tokenHex } from '../canvas/ink';
import { MEDIA } from '../canvas/media';
import { buffer, docUrl, req } from '../u8/net';
import type { Projector, ViewLayer } from '../view3d/layer';
import type { InkColors } from '../view3d/overlay';
import type { Palette } from '../view3d/kit';
import type { Guide } from './infer';
import { modelReading, type Progress } from './model-reading';
import type { Vec3 } from '../view3d/types';
import type { Viewport3D } from '../view3d/viewport';
import { bim, NATIVE, type Json, type Pick } from './store';

const MAGIC = 0x4d494246;
const EMPTY_SITE: { min: Vec3; max: Vec3 } = { min: [-6000, -5000, 0], max: [6000, 5000, 3000] };
const TINT_FALLBACK: Record<string, typeof MEDIA.bimSelect> = { '--bim-select': MEDIA.bimSelect, '--bim-added': MEDIA.bimAdded, '--bim-changed': MEDIA.bimChanged, '--bim-clash': MEDIA.bimClash };

const BAR = 'IfcReinforcingBar';
const GLASS = 0.25;
const NEAR = [[0, 0], [-4, 0], [4, 0], [0, -4], [0, 4]] as const;

interface Element { id: number; guid: string; cls: string }

interface Part {
  mesh: THREE.Mesh;
  key: string;
  t0: Uint32Array;
  tn: Uint32Array;
  base: Float32Array;
  idx: Uint32Array;
  elements: Element[];
  min: Vec3;
  max: Vec3;
  v0?: Uint32Array;
  boxes?: Float32Array;
}

function decode(buf: ArrayBuffer): { pos: Float32Array; idx: Uint32Array; t0: Uint32Array; tn: Uint32Array; col: Float32Array } {
  const head = new Uint32Array(buf, 0, 10);
  if (head[0] !== MAGIC || head[1] !== 1) throw new Error('The model mesh has the wrong header.');
  const [nv, nt, ne] = [head[2], head[3], head[4]];
  return {
    pos: new Float32Array(buf.slice(head[5], head[5] + nv * 12)),
    idx: new Uint32Array(buf.slice(head[6], head[6] + nt * 12)),
    t0: new Uint32Array(buf.slice(head[7], head[7] + ne * 4)),
    tn: new Uint32Array(buf.slice(head[8], head[8] + ne * 4)),
    col: new Float32Array(buf.slice(head[9], head[9] + ne * 16)),
  };
}

const CHANGES = 0x43494246;
const SAME = 1;
const CUT_FROM = 200;

type Row = [string, string, number, number, number, number, number, Array<[number, number, number, number]>?];
interface Changes { key: string; same: boolean; rows: Row[]; ids: Uint32Array; source: Int32Array; pos: Float32Array; tris: Uint32Array }

function decodeChanges(buf: ArrayBuffer): Changes {
  const [magic, version, flags, n, nv, nt, len] = new Uint32Array(buf, 0, 8);
  if (magic !== CHANGES || version !== 1) throw new Error('The model mesh has the wrong header.');
  const info = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 32, len))) as { key: string; rows?: Row[] };
  let at = 32 + len;
  const next = (count: number): number => { const from = at; at += count * 4; return from; };
  return { key: info.key, same: (flags & SAME) !== 0, rows: info.rows ?? [], ids: new Uint32Array(buf, next(n), n), source: new Int32Array(buf, next(n), n), pos: new Float32Array(buf, next(nv * 3), nv * 3), tris: new Uint32Array(buf, next(nt * 3), nt * 3) };
}

export class ModelLayer implements ViewLayer {
  readonly group = new THREE.Group();
  readonly parts = new Map<string, Part>();
  private box: { min: Vec3; max: Vec3 } | null = null;
  private chosen: Pick[] = [];
  private pickColour = new THREE.Color();
  private loading = new Set<string>();
  private readonly points = new Map<string, THREE.Points>();
  private white = false;
  private again = new Map<string, Json>();
  private tints: Map<string, string> | null = null;
  private down: { x: number; y: number; t: number } | null = null;
  private readonly ray = new THREE.Raycaster();
  clickHook: ((px: number, py: number) => boolean) | null = null;
  moveHook: ((px: number, py: number) => void) | null = null;
  private guideSet: Guide[] = [];
  private cursor: { p: Vec3; label: string; snap: string } | null = null;
  private touched: Array<[Vec3, Vec3]> | null = null;
  private cut: { mesh: THREE.Mesh; geo: THREE.BufferGeometry; of: THREE.Mesh } | null = null;
  private bars: { mesh: THREE.Mesh; rows: number[]; from: number[] } | null = null;
  private barsOn = false;
  private seen = '';
  private hadPoints = false;
  private readonly preview = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ depthTest: false }));

  constructor(private readonly vp: Viewport3D) {
    this.group.visible = false;
    this.preview.renderOrder = 10;
    this.preview.frustumCulled = false;
    this.group.add(this.preview);
    this.palette();
    vp.canvas.addEventListener('pointerdown', (e) => { if (this.group.visible && e.button === 0) this.down = { x: e.clientX, y: e.clientY, t: performance.now() }; });
    vp.canvas.addEventListener('pointermove', (e) => {
      if (!this.group.visible || !this.moveHook) return;
      const r = vp.canvas.getBoundingClientRect();
      this.moveHook(e.clientX - r.left, e.clientY - r.top);
    });
    vp.canvas.addEventListener('pointerup', (e) => {
      const d = this.down;
      this.down = null;
      if (!d || !this.group.visible || Math.hypot(e.clientX - d.x, e.clientY - d.y) > 4 || performance.now() - d.t > 700) return;
      const r = vp.canvas.getBoundingClientRect();
      const px = e.clientX - r.left, py = e.clientY - r.top;
      if (this.clickHook && this.clickHook(px, py)) return;
      bim.clicked(this.pickAt(px, py), e.shiftKey || e.ctrlKey || e.metaKey);
    });
  }

  bounds(): { min: Vec3; max: Vec3 } | null { return this.group.visible ? this.box ?? EMPTY_SITE : null; }

  palette(): void { this.pickColour.setHex(tokenHex('--bim-select', MEDIA.bimSelect, document.body)); }

  setShown(on: boolean): void { if (this.group.visible !== on) { this.group.visible = on; this.vp.invalidate(); } }

  setWhite(on: boolean): void {
    if (this.white === on) return;
    this.white = on;
    this.applyWhite();
    this.vp.invalidate();
  }

  private applyWhite(): void {
    const c = new THREE.Color().setHex(tokenHex('--concept-white', MEDIA.conceptWhite, document.body));
    for (const [id, p] of this.parts) {
      const mat = p.mesh.material as THREE.MeshLambertMaterial;
      const on = this.white && id !== 'C';
      if (mat.vertexColors === !on && (!on || mat.color.equals(c))) continue;
      mat.vertexColors = !on;
      mat.color.copy(on ? c : new THREE.Color(1, 1, 1));
      mat.needsUpdate = true;
    }
  }

  async clouds(list: Json[], shown: boolean): Promise<void> {
    const want = new Set(list.map((c) => String(c.id)));
    for (const [id, p] of this.points) {
      if (!want.has(id)) { this.group.remove(p); p.geometry.dispose(); (p.material as THREE.Material).dispose(); this.points.delete(id); }
    }
    for (const c of list) {
      const id = String(c.id);
      if (this.points.has(id) || this.loading.has(`P:${id}`)) continue;
      this.loading.add(`P:${id}`);
      try {
        const buf = await buffer(docUrl(bim.docId, `site/clouds/${encodeURIComponent(id)}/points`));
        if (!buf || !want.has(id)) continue;
        const raw = new Float32Array(buf);
        const n = raw.length / 4;
        const pos = new Float32Array(n * 3), col = new Float32Array(n * 3);
        const lo = new THREE.Color().setHex(tokenHex('--site-low', MEDIA.siteLow, document.body)), hi = new THREE.Color().setHex(tokenHex('--site-high', MEDIA.siteHigh, document.body));
        for (let i = 0; i < n; i++) {
          pos[i * 3] = raw[i * 4]; pos[i * 3 + 1] = raw[i * 4 + 1]; pos[i * 3 + 2] = raw[i * 4 + 2];
          const t = raw[i * 4 + 3];
          col[i * 3] = lo.r + (hi.r - lo.r) * t; col[i * 3 + 1] = lo.g + (hi.g - lo.g) * t; col[i * 3 + 2] = lo.b + (hi.b - lo.b) * t;
        }
        const geo = new THREE.BufferGeometry();
        geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
        geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
        geo.computeBoundingBox();
        const pts = new THREE.Points(geo, new THREE.PointsMaterial({ size: 2, sizeAttenuation: false, vertexColors: true }));
        pts.userData.cloud = id;
        this.points.set(id, pts);
        this.group.add(pts);
      } finally {
        this.loading.delete(`P:${id}`);
      }
    }
    for (const p of this.points.values()) p.visible = shown;
    if (this.points.size || this.hadPoints) this.vp.invalidate();
    this.hadPoints = this.points.size > 0;
  }

  only(hit: ((min: Vec3, max: Vec3) => boolean) | null): void {
    const part = this.parts.get(NATIVE);
    if (!hit) {
      if (!this.cut) return;
      this.group.remove(this.cut.mesh);
      this.cut.geo.dispose();
      this.cut.of.visible = true;
      this.cut = null;
      return;
    }
    if (!this.group.visible || !part?.v0 || !part.mesh.visible || part.elements.length < CUT_FROM) return;
    const b = this.boxes(part, part.v0);
    const min: Vec3 = [0, 0, 0], max: Vec3 = [0, 0, 0];
    const keep: number[] = [];
    let count = 0;
    for (let i = 0; i < part.elements.length; i++) {
      for (let k = 0; k < 3; k++) { min[k] = b[i * 6 + k]; max[k] = b[i * 6 + 3 + k]; }
      if (hit(min, max)) { keep.push(i); count += part.tn[i] * 3; }
    }
    const idx = new Uint32Array(count);
    let at = 0;
    for (const i of keep) { idx.set(part.idx.subarray(part.t0[i] * 3, (part.t0[i] + part.tn[i]) * 3), at); at += part.tn[i] * 3; }
    const whole = part.mesh.geometry, geo = new THREE.BufferGeometry();
    geo.setAttribute('position', whole.getAttribute('position'));
    geo.setAttribute('color', whole.getAttribute('color'));
    geo.setIndex(new THREE.BufferAttribute(idx, 1));
    geo.boundingSphere = whole.boundingSphere;
    const mesh = new THREE.Mesh(geo, part.mesh.material);
    mesh.layers.mask = part.mesh.layers.mask;
    this.group.add(mesh);
    part.mesh.visible = false;
    this.cut = { mesh, geo, of: part.mesh };
  }

  private boxes(part: Part, v0: Uint32Array): Float32Array {
    if (!part.boxes) {
      part.boxes = new Float32Array(part.elements.length * 6);
      for (let i = 0; i < part.elements.length; i++) this.boxOf(part, v0, i);
    }
    return part.boxes;
  }

  private boxOf(part: Part, v0: Uint32Array, i: number): [Vec3, Vec3] {
    const p = part.mesh.geometry.getAttribute('position').array as Float32Array;
    const min: Vec3 = [Infinity, Infinity, Infinity], max: Vec3 = [-Infinity, -Infinity, -Infinity];
    for (let v = v0[i] * 3; v < v0[i + 1] * 3; v += 3) for (let k = 0; k < 3; k++) { min[k] = Math.min(min[k], p[v + k]); max[k] = Math.max(max[k], p[v + k]); }
    part.boxes?.set([...min, ...max], i * 6);
    return [min, max];
  }

  async hurry(): Promise<void> {
    if (!this.group.visible || !this.parts.has(NATIVE)) return;
    this.touched = null;
    try {
      if (!await this.load({ id: NATIVE }, false)) return;
    } catch {
      return;
    }
    const was = JSON.stringify(this.box);
    this.measure();
    this.vp.updateBounds();
    const spots = this.touched as Array<[Vec3, Vec3]> | null;
    if (spots && JSON.stringify(this.box) === was) for (const [min, max] of spots) this.vp.invalidateBox(min, max);
    else this.vp.invalidate();
    await new Promise<void>((done) => { window.setTimeout(done, 700); requestAnimationFrame(() => requestAnimationFrame(() => done())); });
  }

  async sync(models: Json[], force = false): Promise<void> {
    const want = new Set(models.map((m) => String(m.id)));
    modelReading.only(new Set(models.map((m) => bim.url(`models/${encodeURIComponent(String(m.id))}`))));
    for (const [id, p] of this.parts) {
      if (!want.has(id)) { this.group.remove(p.mesh); p.mesh.geometry.dispose(); (p.mesh.material as THREE.Material).dispose(); this.parts.delete(id); }
    }
    const fresh = (await Promise.all(models.map((m) => this.load(m, force)))).some((x) => x);
    for (const m of models) {
      const p = this.parts.get(String(m.id));
      if (!p) continue;
      p.mesh.visible = m.visible !== false;
      this.fade(p, this.bars && String(m.id) === NATIVE ? GLASS : Number(m.opacity ?? 1));
      if (this.bars && String(m.id) === NATIVE) this.bars.mesh.visible = p.mesh.visible;
    }
    if (this.bars && !this.parts.has(NATIVE)) this.liftBars();
    this.measure();
    const seen = models.map((m) => { const id = String(m.id); return `${id}:${this.parts.has(id)}:${m.visible !== false}:${m.opacity ?? 1}`; }).join('|');
    if (seen !== this.seen || fresh || force) { this.seen = seen; this.vp.invalidate(); }
  }

  private fade(p: Part, op: number): void {
    const mat = p.mesh.material as THREE.MeshLambertMaterial, transparent = op < 0.999;
    if (mat.opacity !== op || mat.transparent !== transparent) { mat.opacity = op; mat.transparent = transparent; mat.depthWrite = !transparent; mat.needsUpdate = true; }
  }

  showBars(on: boolean): void {
    if (this.barsOn === on) return;
    this.barsOn = on;
    this.liftBars();
    this.vp.invalidate();
  }

  private liftBars(): void {
    const part = this.parts.get(NATIVE), was = this.bars;
    if (was) { this.group.remove(was.mesh); was.mesh.geometry.dispose(); (was.mesh.material as THREE.Material).dispose(); this.bars = null; }
    const rows = this.barsOn && part ? part.elements.flatMap((e, i) => (e.cls === BAR && part.tn[i] ? [i] : [])) : [];
    if (!part || !rows.length) { if (part && was) this.fade(part, 1); return; }
    const from = [0];
    for (const i of rows) from.push(from[from.length - 1] + part.tn[i]);
    const idx = new Uint32Array(from[rows.length] * 3);
    rows.forEach((i, k) => idx.set(part.idx.subarray(part.t0[i] * 3, (part.t0[i] + part.tn[i]) * 3), from[k] * 3));
    const geo = new THREE.BufferGeometry(), whole = part.mesh.geometry;
    geo.setAttribute('position', whole.getAttribute('position'));
    geo.setAttribute('color', whole.getAttribute('color'));
    geo.setIndex(new THREE.BufferAttribute(idx, 1));
    geo.boundingSphere = whole.boundingSphere;
    const mesh = new THREE.Mesh(geo, new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true, side: THREE.DoubleSide }));
    mesh.layers.mask = part.mesh.layers.mask;
    mesh.visible = part.mesh.visible;
    this.group.add(mesh);
    this.bars = { mesh, rows, from };
    this.fade(part, GLASS);
  }

  private barAt(px: number, py: number): Pick | null {
    const b = this.bars, part = this.parts.get(NATIVE);
    if (!b || !part || !b.mesh.visible) return null;
    for (const [dx, dy] of NEAR) {
      const { origin, direction } = this.vp.rayAt(px + dx, py + dy);
      this.ray.set(new THREE.Vector3(...origin), new THREE.Vector3(...direction));
      const f = this.ray.intersectObject(b.mesh, false)[0]?.faceIndex;
      if (f === undefined || f === null) continue;
      const e = part.elements[b.rows[b.from.findIndex((x) => x > f) - 1]];
      if (e) return { model: NATIVE, id: e.id, guid: e.guid, cls: e.cls };
    }
    return null;
  }

  pickOf(guid: string): Pick | null {
    const e = this.parts.get(NATIVE)?.elements.find((x) => x.guid === guid);
    return e ? { model: NATIVE, id: e.id, guid, cls: e.cls } : null;
  }

  private async load(m: Json, force: boolean): Promise<boolean> {
    const id = String(m.id);
    const cur = this.parts.get(id);
    if (m.exists === false) return false;
    if (this.loading.has(id)) { this.again.set(id, m); return false; }
    this.loading.add(id);
    try {
      const q = bim.meshQuery(id);
      if (id === NATIVE) return await this.loadBuilding(q, force);
      const url = bim.url(`models/${encodeURIComponent(id)}`), steps = `${q}${q ? '&' : '?'}steps=true`;
      const els = await req<Json>('GET', `${url}/elements${steps}`);
      const key = String(els.key ?? '');
      const reload = async (): Promise<void> => { if (this.parts.has(id) && url.startsWith(bim.url()) && await this.load(m, false)) { this.measure(); this.vp.updateBounds(); this.vp.invalidate(); } };
      window.setTimeout(() => { if (url.startsWith(bim.url())) modelReading.heard(url, String(m.name ?? id), (els.reading ?? null) as Progress | null, reload); }, 0);
      if (cur && !force && cur.key === key) return false;
      const buf = await buffer(`${url}/mesh${steps}`);
      if (!buf) return false;
      const d = decode(buf);
      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.BufferAttribute(d.pos, 3));
      geo.setIndex(new THREE.BufferAttribute(d.idx, 1));
      const base = new Float32Array((d.pos.length / 3) * 3);
      const fallback = this.plain();
      for (let e = 0; e < d.t0.length; e++) {
        const c = d.col.subarray(e * 4, e * 4 + 3);
        const r = c[0] || fallback.r, g = c[1] || fallback.g, b = c[2] || fallback.b;
        for (let t = d.t0[e]; t < d.t0[e] + d.tn[e]; t++) for (let k = 0; k < 3; k++) { const v = d.idx[t * 3 + k]; base[v * 3] = r; base[v * 3 + 1] = g; base[v * 3 + 2] = b; }
      }
      geo.setAttribute('color', new THREE.BufferAttribute(base.slice(), 3));
      geo.computeBoundingBox();
      const bb = geo.boundingBox ?? new THREE.Box3();
      const mesh = cur?.mesh ?? new THREE.Mesh(geo, new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true, side: THREE.DoubleSide }));
      if (cur) { cur.mesh.geometry.dispose(); cur.mesh.geometry = geo; } else this.group.add(mesh);
      mesh.userData.model = id;
      const elements = ((els.elements ?? []) as Json[]).map((x) => ({ id: Number(x.id), guid: String(x.guid), cls: String(x.class) }));
      this.parts.set(id, { mesh, key, t0: d.t0, tn: d.tn, base, idx: d.idx, elements, min: [bb.min.x, bb.min.y, bb.min.z], max: [bb.max.x, bb.max.y, bb.max.z] });
      this.repaint(id);
      return true;
    } finally {
      this.loading.delete(id);
      const next = this.again.get(id);
      if (next) {
        this.again.delete(id);
        void this.load(next, false).then((fresh) => { if (fresh) { this.measure(); this.vp.invalidate(); } });
      }
    }
  }

  private repaint(id: string): void {
    this.vp.shade.dirty();
    if (this.white) this.applyWhite();
    if (this.tints?.size) this.paintTint(id);
    for (const x of this.chosen) if (x.model === id) { if (id === NATIVE) x.id = this.pickOf(x.guid)?.id ?? x.id; this.paintSelection(x, true); }
    if (id === NATIVE && this.barsOn) this.liftBars();
  }

  private async loadBuilding(query: string, force: boolean): Promise<boolean> {
    const cur = this.parts.get(NATIVE);
    const have = force ? '' : cur?.key ?? '';
    const ask = async (key: string): Promise<Changes | null> => {
      const buf = await buffer(bim.url(`building/changes${query}&have=${encodeURIComponent(key)}`));
      return buf && decodeChanges(buf);
    };
    let c = await ask(have);
    if (c && have && this.parts.get(NATIVE) !== cur) c = await ask('');
    if (!c || c.same) return false;
    const now = this.parts.get(NATIVE);
    if (!now || !this.patch(now, c)) this.splice(now, c);
    this.repaint(NATIVE);
    return true;
  }

  private patch(part: Part, c: Changes): boolean {
    const v0 = part.v0;
    if (!v0 || part.elements.length !== c.source.length) return false;
    let r = 0;
    for (let i = 0; i < c.source.length; i++) {
      if (c.source[i] === i) continue;
      const row = c.source[i] < 0 ? c.rows[r++] : null;
      if (!row || row[0] !== part.elements[i].guid || row[2] !== v0[i + 1] - v0[i] || row[3] !== part.tn[i]) return false;
    }
    const geo = part.mesh.geometry;
    const pos = geo.getAttribute('position') as THREE.BufferAttribute, idx = geo.getIndex() as THREE.BufferAttribute;
    const none = this.plain();
    const spots: Array<[Vec3, Vec3]> = [];
    let v = 0, t = 0, coloured = false;
    r = 0;
    for (let i = 0; i < c.source.length; i++) {
      part.elements[i].id = c.ids[i];
      if (c.source[i] === i) continue;
      const row = c.rows[r++];
      part.elements[i].cls = row[1];
      spots.push(this.boxOf(part, v0, i));
      (pos.array as Float32Array).set(c.pos.subarray(v * 3, (v + row[2]) * 3), v0[i] * 3);
      pos.addUpdateRange(v0[i] * 3, row[2] * 3);
      for (let k = 0; k < row[3] * 3; k++) part.idx[part.t0[i] * 3 + k] = c.tris[t * 3 + k] + v0[i];
      idx.addUpdateRange(part.t0[i] * 3, row[3] * 3);
      coloured = this.fill(part.base, v0[i], row, none) || coloured;
      spots.push(this.boxOf(part, v0, i));
      v += row[2];
      t += row[3];
    }
    pos.needsUpdate = true;
    idx.needsUpdate = true;
    if (coloured) { const col = geo.getAttribute('color') as THREE.BufferAttribute; (col.array as Float32Array).set(part.base); col.needsUpdate = true; }
    this.close(part, geo);
    this.touched = spots;
    part.key = c.key;
    return true;
  }

  private splice(old: Part | undefined, c: Changes): void {
    const n = c.source.length;
    const from = old?.v0 ? old : undefined, was = from?.v0 ?? new Uint32Array(1);
    const v0 = new Uint32Array(n + 1), t0 = new Uint32Array(n), tn = new Uint32Array(n);
    let nt = 0;
    for (let i = 0, r = 0; i < n; i++) {
      const s = c.source[i];
      const row = s < 0 ? c.rows[r++] : null;
      v0[i + 1] = v0[i] + (row ? row[2] : was[s + 1] - was[s]);
      tn[i] = row ? row[3] : from?.tn[s] ?? 0;
      t0[i] = nt;
      nt += tn[i];
    }
    const pos = new Float32Array(v0[n] * 3), base = new Float32Array(v0[n] * 3), idx = new Uint32Array(nt * 3);
    const elements: Element[] = [];
    const none = this.plain();
    const had =from?.mesh.geometry.getAttribute('position').array as Float32Array | undefined;
    for (let i = 0, r = 0, v = 0, t = 0; i < n; i++) {
      const s = c.source[i];
      if (s >= 0 && from && had) {
        pos.set(had.subarray(was[s] * 3, was[s + 1] * 3), v0[i] * 3);
        base.set(from.base.subarray(was[s] * 3, was[s + 1] * 3), v0[i] * 3);
        const shift = v0[i] - was[s];
        for (let k = 0; k < tn[i] * 3; k++) idx[t0[i] * 3 + k] = from.idx[from.t0[s] * 3 + k] + shift;
        elements.push({ ...from.elements[s], id: c.ids[i] });
        continue;
      }
      const row = c.rows[r++];
      pos.set(c.pos.subarray(v * 3, (v + row[2]) * 3), v0[i] * 3);
      for (let k = 0; k < row[3] * 3; k++) idx[t0[i] * 3 + k] = c.tris[t * 3 + k] + v0[i];
      this.fill(base, v0[i], row, none);
      elements.push({ id: c.ids[i], guid: row[0], cls: row[1] });
      v += row[2];
      t += row[3];
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('color', new THREE.BufferAttribute(base.slice(), 3));
    geo.setIndex(new THREE.BufferAttribute(idx, 1));
    const mesh = old?.mesh ?? new THREE.Mesh(geo, new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true, side: THREE.DoubleSide }));
    if (old) { mesh.geometry.dispose(); mesh.geometry = geo; } else this.group.add(mesh);
    mesh.userData.model = NATIVE;
    const part: Part = { mesh, key: c.key, t0, tn, v0, base, idx, elements, min: [0, 0, 0], max: [0, 0, 0] };
    this.close(part, geo);
    this.parts.set(NATIVE, part);
  }

  private plain(): THREE.Color { return new THREE.Color().setHex(tokenHex('--bim-element', MEDIA.bimElement, document.body)); }

  private fill(base: Float32Array, at: number, row: Row, none: THREE.Color): boolean {
    if (row[7]) {
      let v = at;
      for (const [n, r, g, b] of row[7]) for (const end = Math.min(v + n, at + row[2]); v < end; v++) base.set([r, g, b], v * 3);
      return true;
    }
    const c = [Math.fround(row[4] || none.r), Math.fround(row[5] || none.g), Math.fround(row[6] || none.b)];
    if (row[2] && base[at * 3] === c[0] && base[at * 3 + 1] === c[1] && base[at * 3 + 2] === c[2]) return false;
    for (let v = at; v < at + row[2]; v++) base.set(c, v * 3);
    return true;
  }

  private close(part: Part, geo: THREE.BufferGeometry): void {
    geo.computeBoundingBox();
    geo.computeBoundingSphere();
    const bb = geo.boundingBox ?? new THREE.Box3();
    part.min = [bb.min.x, bb.min.y, bb.min.z];
    part.max = [bb.max.x, bb.max.y, bb.max.z];
  }

  private measure(): void {
    let min: Vec3 | null = null, max: Vec3 | null = null;
    for (const p of this.parts.values()) {
      if (!p.mesh.visible || !p.elements.length) continue;
      min = min ? [Math.min(min[0], p.min[0]), Math.min(min[1], p.min[1]), Math.min(min[2], p.min[2])] : [...p.min];
      max = max ? [Math.max(max[0], p.max[0]), Math.max(max[1], p.max[1]), Math.max(max[2], p.max[2])] : [...p.max];
    }
    this.box = min && max ? { min, max } : null;
  }

  groundAt(px: number, py: number, z: number): Vec3 | null {
    const { origin, direction } = this.vp.rayAt(px, py);
    if (Math.abs(direction[2]) < 1e-9) return null;
    const t = (z - origin[2]) / direction[2];
    if (t < 0) return null;
    return [origin[0] + direction[0] * t, origin[1] + direction[1] * t, z];
  }

  setPreview(points: Vec3[]): void {
    const flat = new Float32Array(points.flatMap((p) => [p[0], p[1], p[2] + 5]));
    const g = this.preview.geometry;
    g.setAttribute('position', new THREE.BufferAttribute(flat, 3));
    g.setDrawRange(0, points.length);
    (this.preview.material as THREE.LineBasicMaterial).color.copy(this.pickColour);
    this.preview.visible = points.length > 1;
    this.vp.invalidate();
  }

  setGuides(guides: Guide[], cursor: { p: Vec3; label: string; snap: string } | null): void {
    this.guideSet = guides;
    this.cursor = cursor;
    this.vp.invalidate();
  }

  draw(g: CanvasRenderingContext2D, project: Projector, ink: InkColors, pal: Palette): void {
    if (!this.group.visible || (!this.guideSet.length && !this.cursor)) return;
    const hex = (c: THREE.Color): string => `#${c.getHexString()}`;
    const colour: Record<string, string> = { x: hex(pal.axisX), y: hex(pal.axisY), parallel: hex(pal.accent), perpendicular: hex(pal.accent), extension: hex(pal.snap), track: hex(pal.snap), snap: hex(pal.edgeSoft), ghost: hex(pal.snap) };
    g.save();
    g.lineWidth = 1.5;
    for (const s of this.guideSet) {
      const a = project([s.a[0], s.a[1], s.a[2] + 5]), b = project([s.b[0], s.b[1], s.b[2] + 5]);
      if (!a || !b) continue;
      g.setLineDash(s.kind === 'x' || s.kind === 'y' ? [] : [6, 4]);
      g.strokeStyle = colour[s.kind] ?? colour.snap;
      g.beginPath();
      g.moveTo(a.x, a.y);
      g.lineTo(b.x, b.y);
      g.stroke();
    }
    g.setLineDash([]);
    const c = this.cursor;
    const q = c ? project([c.p[0], c.p[1], c.p[2] + 5]) : null;
    if (c && q) {
      if (c.snap) {
        g.strokeStyle = colour.ghost;
        g.lineWidth = 2;
        g.strokeRect(q.x - 5, q.y - 5, 10, 10);
      }
      if (c.label) {
        g.font = '11px -apple-system, "Segoe UI", Inter, system-ui, sans-serif';
        g.textBaseline = 'middle';
        const w = Math.ceil(g.measureText(c.label).width) + 12;
        g.fillStyle = ink.tipBg;
        g.strokeStyle = ink.tipLine;
        g.lineWidth = 1;
        g.fillRect(q.x + 14, q.y + 14, w, 20);
        g.strokeRect(q.x + 14.5, q.y + 14.5, w - 1, 19);
        g.fillStyle = ink.tipText;
        g.fillText(c.label, q.x + 20, q.y + 24);
      }
    }
    g.restore();
  }

  pickAt(px: number, py: number): Pick | null {
    const bar = bim.wanting ? null : this.barAt(px, py);
    if (bar) return bar;
    const { origin, direction } = this.vp.rayAt(px, py);
    this.ray.set(new THREE.Vector3(...origin), new THREE.Vector3(...direction));
    const hits = this.ray.intersectObjects([...this.parts.values()].filter((p) => p.mesh.visible).map((p) => p.mesh), false);
    const hit = hits[0];
    if (!hit || hit.faceIndex === undefined || hit.faceIndex === null) return null;
    const part = this.parts.get(String(hit.object.userData.model));
    if (!part) return null;
    const f = hit.faceIndex;
    let lo = 0, hi = part.t0.length - 1;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (part.t0[mid] <= f) lo = mid; else hi = mid - 1; }
    const el = part.elements[lo];
    return el ? { model: String(hit.object.userData.model), id: el.id, guid: el.guid, cls: el.cls } : null;
  }

  screenOf(p: Vec3): { x: number; y: number } | null {
    return this.vp.project(p);
  }

  surfaceAt(px: number, py: number): { point: Vec3; corners: Vec3[] } | null {
    const { origin, direction } = this.vp.rayAt(px, py);
    this.ray.set(new THREE.Vector3(...origin), new THREE.Vector3(...direction));
    const hit = this.ray.intersectObjects([...this.parts.values()].filter((p) => p.mesh.visible).map((p) => p.mesh), false)[0];
    if (!hit || !hit.face) return null;
    const pos = (hit.object as THREE.Mesh).geometry.getAttribute('position');
    const corner = (i: number): Vec3 => {
      const v = new THREE.Vector3(pos.getX(i), pos.getY(i), pos.getZ(i)).applyMatrix4(hit.object.matrixWorld);
      return [v.x, v.y, v.z];
    };
    return { point: [hit.point.x, hit.point.y, hit.point.z], corners: [corner(hit.face.a), corner(hit.face.b), corner(hit.face.c)] };
  }

  select(p: Pick | null, more: Pick[] = []): void {
    for (const x of this.chosen) this.paintSelection(x, false);
    this.chosen = p ? [p, ...more] : [];
    for (const x of this.chosen) this.paintSelection(x, true);
    this.vp.invalidate();
  }

  tint(map: Map<string, string> | null): void {
    const before = this.tints;
    if (!map?.size && !before?.size) return;
    this.tints = map;
    for (const id of this.parts.keys()) this.paintTint(id);
    for (const x of this.chosen) this.paintSelection(x, true);
    this.vp.invalidate();
  }

  private paintTint(id: string): void {
    const part = this.parts.get(id);
    if (!part) return;
    const col = part.mesh.geometry.getAttribute('color') as THREE.BufferAttribute;
    const arr = col.array as Float32Array;
    arr.set(part.base);
    const want = this.tints;
    if (want && want.size) {
      const cache = new Map<string, THREE.Color>();
      part.elements.forEach((x, e) => {
        const token = want.get(x.guid);
        if (!token) return;
        let c = cache.get(token);
        if (!c) { c = new THREE.Color().setHex(tokenHex(token, TINT_FALLBACK[token] ?? MEDIA.bimSelect, document.body)); cache.set(token, c); }
        for (let t = part.t0[e]; t < part.t0[e] + part.tn[e]; t++) for (let k = 0; k < 3; k++) { const v = part.idx[t * 3 + k]; arr[v * 3] = c.r; arr[v * 3 + 1] = c.g; arr[v * 3 + 2] = c.b; }
      });
    }
    col.needsUpdate = true;
  }

  private paintSelection(p: Pick, on: boolean): void {
    const part = this.parts.get(p.model);
    if (!part) return;
    const e = part.elements.findIndex((x) => (p.model === NATIVE ? x.guid === p.guid : x.id === p.id));
    if (e < 0) return;
    const col = part.mesh.geometry.getAttribute('color') as THREE.BufferAttribute;
    const arr = col.array as Float32Array;
    for (let t = part.t0[e]; t < part.t0[e] + part.tn[e]; t++) {
      for (let k = 0; k < 3; k++) {
        const v = part.idx[t * 3 + k];
        if (on) { arr[v * 3] = this.pickColour.r; arr[v * 3 + 1] = this.pickColour.g; arr[v * 3 + 2] = this.pickColour.b; }
        else { arr[v * 3] = part.base[v * 3]; arr[v * 3 + 1] = part.base[v * 3 + 1]; arr[v * 3 + 2] = part.base[v * 3 + 2]; }
      }
    }
    col.needsUpdate = true;
    if (!on && this.tints?.has(part.elements[e].guid)) this.paintTint(p.model);
  }

  focus(p: Pick): void {
    const part = this.parts.get(p.model);
    if (!part) return;
    const e = part.elements.findIndex((x) => x.id === p.id);
    if (e < 0) return;
    const pos = part.mesh.geometry.getAttribute('position') as THREE.BufferAttribute;
    const min: Vec3 = [Infinity, Infinity, Infinity], max: Vec3 = [-Infinity, -Infinity, -Infinity];
    for (let t = part.t0[e]; t < part.t0[e] + part.tn[e]; t++) for (let k = 0; k < 3; k++) {
      const v = part.idx[t * 3 + k];
      const xyz = [pos.getX(v), pos.getY(v), pos.getZ(v)];
      for (let a = 0; a < 3; a++) { min[a] = Math.min(min[a], xyz[a]); max[a] = Math.max(max[a], xyz[a]); }
    }
    if (Number.isFinite(min[0])) this.vp.rig.fitBox(min, max, true);
  }

  dispose(): void {
    for (const p of this.parts.values()) { p.mesh.geometry.dispose(); (p.mesh.material as THREE.Material).dispose(); }
    this.parts.clear();
    for (const p of this.points.values()) { p.geometry.dispose(); (p.material as THREE.Material).dispose(); }
    this.points.clear();
  }
}
