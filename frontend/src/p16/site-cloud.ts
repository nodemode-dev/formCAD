import * as THREE from 'three';
import { tokenHex } from '../canvas/ink';
import { MEDIA } from '../canvas/media';
import { buffer, docUrl, req } from '../u8/net';
import type { Viewport3D } from '../view3d/viewport';
import { bim, type Json } from './store';

const BUDGET = 3_000_000;
const COARSE = 1.5;
const LOADS = 6;

interface Node { key: string; level: number; box: THREE.Box3; start: number; count: number; kids: Node[]; pts: THREE.Points | null; loading: boolean; seen: number }
interface Cloud { id: string; group: THREE.Group; root: Node | null; spacing: number; z: [number, number]; nodes: Node[]; total: number }

export class SiteClouds {
  readonly group = new THREE.Group();
  private readonly list = new Map<string, Cloud>();
  private readonly material = new THREE.PointsMaterial({ size: 2, sizeAttenuation: false, vertexColors: true });
  private view = '';
  private timer = 0;
  private busy = 0;
  private tick = 0;
  shown = 0;
  fitNext = false;

  constructor(private readonly vp: Viewport3D) {}

  sync(rows: Json[]): void {
    const at = ((bim.sum?.origin ?? []) as number[]).join(',');
    const want = new Set(rows.filter((c) => c.lod && !c.missing).map((c) => `${bim.docId} ${at}:${c.id}`));
    for (const [k, c] of this.list) if (!want.has(k)) { this.drop(c); this.list.delete(k); this.view = ''; }
    for (const k of want) if (!this.list.has(k)) void this.open(k);
  }

  private async open(key: string): Promise<void> {
    const id = key.slice(key.indexOf(':') + 1);
    const c: Cloud = { id, group: new THREE.Group(), root: null, spacing: 1, z: [0, 1], nodes: [], total: 0 };
    this.list.set(key, c);
    this.group.add(c.group);
    try {
      const d = await req<Json>('GET', docUrl(bim.docId, `site/clouds/${encodeURIComponent(id)}/lod`));
      const size = Number(d.size), min = d.min as [number, number, number];
      c.group.position.set(min[0], min[1], min[2]);
      c.spacing = Number(d.spacing);
      c.z = d.z as [number, number];
      c.total = Number(d.count);
      const by = new Map<string, Node>();
      for (const [lv, x, y, z, start, count] of d.nodes as number[][]) {
        const s = size / 2 ** lv;
        const lo = new THREE.Vector3(min[0] + x * s, min[1] + y * s, min[2] + z * s);
        const n: Node = { key: `${lv}/${x}/${y}/${z}`, level: lv, box: new THREE.Box3(lo, lo.clone().addScalar(s)), start, count, kids: [], pts: null, loading: false, seen: 0 };
        by.set(n.key, n);
        c.nodes.push(n);
        if (!lv) { c.root = n; continue; }
        let p: Node | undefined, up = 1;
        while (!p && up <= lv) { p = by.get(`${lv - up}/${x >> up}/${y >> up}/${z >> up}`); up++; }
        p?.kids.push(n);
      }
      this.view = '';
      if (this.fitNext) { this.fitNext = false; this.vp.fitLayers(); }
      this.vp.updateBounds();
      this.vp.invalidate();
    } catch { this.list.delete(key); this.group.remove(c.group); }
  }

  bounds(): THREE.Box3 | null {
    let b: THREE.Box3 | null = null;
    const o = (bim.sum?.origin ?? [0, 0, 0]) as number[];
    for (const c of this.list.values()) {
      if (!c.root) continue;
      const r = ((bim.site?.clouds ?? []) as Json[]).find((x) => x.id === c.id)?.bbox as number[][] | undefined;
      const k = r ? new THREE.Box3(new THREE.Vector3(r[0][0] - o[0], r[0][1] - o[1], r[0][2] - o[2]), new THREE.Vector3(r[1][0] - o[0], r[1][1] - o[1], r[1][2] - o[2])) : c.root.box;
      b = b ? b.union(k) : k.clone();
    }
    return b;
  }

  frame(): void {
    if (!this.list.size) return;
    const cam = this.vp.camera;
    const key = `${cam.matrixWorld.elements.map((v) => v.toFixed(3)).join()}|${cam.projectionMatrix.elements.map((v) => v.toPrecision(6)).join()}|${this.vp.size.h}`;
    if (key === this.view || this.timer) return;
    this.timer = window.setTimeout(() => { this.timer = 0; this.view = key; this.choose(); }, 90);
  }

  private choose(): void {
    const cam = this.vp.camera, h = this.vp.size.h;
    cam.updateMatrixWorld();
    const frustum = new THREE.Frustum().setFromProjectionMatrix(new THREE.Matrix4().multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse));
    const eye = cam.position, near = new THREE.Vector3();
    const persp = (cam as THREE.PerspectiveCamera).isPerspectiveCamera;
    const f = persp ? h / 2 / Math.tan(THREE.MathUtils.degToRad((cam as THREE.PerspectiveCamera).fov) / 2) : 0;
    const oc = cam as THREE.OrthographicCamera;
    const flat = persp ? 0 : (h * oc.zoom) / Math.max(oc.top - oc.bottom, 1e-9);
    const gap = (c: Cloud, n: Node): number => {
      const s = c.spacing / 2 ** n.level;
      return persp ? (s * f) / Math.max(n.box.clampPoint(eye, near).distanceTo(eye), 1) : s * flat;
    };
    const queue: Array<{ c: Cloud; n: Node; g: number }> = [];
    const push = (c: Cloud, n: Node): void => { if (frustum.intersectsBox(n.box)) queue.push({ c, n, g: gap(c, n) }); };
    for (const c of this.list.values()) if (c.root) push(c, c.root);
    this.tick++;
    let sum = 0;
    const load: Array<{ c: Cloud; n: Node }> = [];
    while (queue.length) {
      let b = 0;
      for (let i = 1; i < queue.length; i++) if (queue[i].g > queue[b].g) b = i;
      const { c, n, g } = queue[b];
      queue[b] = queue[queue.length - 1];
      queue.pop();
      if (sum + n.count > BUDGET) break;
      sum += n.count;
      n.seen = this.tick;
      if (!n.pts) load.push({ c, n });
      if (g > COARSE) for (const k of n.kids) push(c, k);
    }
    this.shown = 0;
    let kept = 0;
    for (const c of this.list.values()) for (const n of c.nodes) {
      if (!n.pts) continue;
      const on = n.seen === this.tick;
      n.pts.visible = on;
      if (on) this.shown += n.count; else kept += n.count;
    }
    if (kept > BUDGET) for (const c of this.list.values()) for (const n of c.nodes) if (n.pts && n.seen < this.tick - 4) this.free(c, n);
    this.vp.invalidate();
    this.queue = load;
    this.next();
  }

  private queue: Array<{ c: Cloud; n: Node }> = [];

  private next(): void {
    while (this.busy < LOADS && this.queue.length) {
      const j = this.queue.shift();
      if (!j || j.n.pts || j.n.loading) continue;
      void this.load(j.c, j.n);
    }
  }

  private async load(c: Cloud, n: Node): Promise<void> {
    n.loading = true;
    this.busy++;
    try {
      const buf = await buffer(docUrl(bim.docId, `site/clouds/${encodeURIComponent(c.id)}/part?start=${n.start}&count=${n.count}`));
      if (!buf || ![...this.list.values()].includes(c)) return;
      const pos = new Float32Array(buf);
      const col = new Uint8Array(pos.length);
      const a = new THREE.Color().setHex(tokenHex('--site-low', MEDIA.siteLow, document.body)), b = new THREE.Color().setHex(tokenHex('--site-high', MEDIA.siteHigh, document.body));
      const z0 = c.z[0] - c.group.position.z, dz = Math.max(c.z[1] - c.z[0], 1e-6);
      for (let i = 0; i < pos.length; i += 3) {
        const k = Math.min(Math.max((pos[i + 2] - z0) / dz, 0), 1);
        col[i] = 255 * (a.r + (b.r - a.r) * k); col[i + 1] = 255 * (a.g + (b.g - a.g) * k); col[i + 2] = 255 * (a.b + (b.b - a.b) * k);
      }
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
      g.setAttribute('color', new THREE.BufferAttribute(col, 3, true));
      n.pts = new THREE.Points(g, this.material);
      n.pts.frustumCulled = false;
      n.pts.visible = n.seen === this.tick;
      if (n.pts.visible) this.shown += n.count;
      c.group.add(n.pts);
      this.vp.invalidate();
    } catch { this.view = ''; } finally {
      n.loading = false;
      this.busy--;
      this.next();
    }
  }

  private free(c: Cloud, n: Node): void {
    if (!n.pts) return;
    c.group.remove(n.pts);
    n.pts.geometry.dispose();
    n.pts = null;
  }

  private drop(c: Cloud): void {
    for (const n of c.nodes) this.free(c, n);
    this.group.remove(c.group);
  }

  dispose(): void {
    for (const c of this.list.values()) this.drop(c);
    this.list.clear();
    this.material.dispose();
  }
}
