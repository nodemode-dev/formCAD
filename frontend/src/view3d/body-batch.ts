import * as THREE from 'three';
import { LineSegments2 } from 'three/examples/jsm/lines/LineSegments2.js';
import { LineSegmentsGeometry } from 'three/examples/jsm/lines/LineSegmentsGeometry.js';
import type { BodyView } from './body-view';
import { DEFAULT_BODY_COLOR, EDGES_VISIBLE, FACE_VISIBLE, type ModeKit } from './kit';
import type { BodyData, DisplayMode } from './types';

export const BATCH_MODES: ReadonlySet<DisplayMode> = new Set<DisplayMode>(['shaded', 'shadedEdges', 'hiddenLine', 'wireframe']);

const CHUNK_BODIES = 64;
const CHUNK_TRIS = 60000;
const CELLS = 5;
const EDGE_PX = 5;
const ROUGH_PX = 120;
const ROUGH_EDGE_PX = 18;

interface Rough { faces: THREE.Mesh; lines: THREE.LineSegments }
interface Chunk { key: string; color: number; members: BodyView[]; faces: THREE.Mesh; lines: LineSegments2; hasLines: boolean; tris: number; size: number; center: THREE.Vector3; radius: number; rough: Rough | null }

const ids = new WeakMap<BodyData, number>();
let nextId = 1;
const idOf = (d: BodyData): number => { let n = ids.get(d); if (!n) { n = nextId++; ids.set(d, n); } return n; };

const spread = (v: number): number => {
  let x = v & 1023;
  x = (x | (x << 16)) & 0x030000ff;
  x = (x | (x << 8)) & 0x0300f00f;
  x = (x | (x << 4)) & 0x030c30c3;
  return (x | (x << 2)) & 0x09249249;
};

const diameter = (v: BodyView): number => Math.hypot(v.max[0] - v.min[0], v.max[1] - v.min[1], v.max[2] - v.min[2]);

export function thinOut(data: BodyData, min: readonly number[], size: number): { faces: number[]; edges: number[] } {
  const step = Math.max(size, 1e-9) / CELLS;
  const p = data.positions;
  const cell = (x: number, y: number, z: number): string => `${Math.round((x - min[0]) / step)},${Math.round((y - min[1]) / step)},${Math.round((z - min[2]) / step)}`;
  const seat = new Map<string, number>();
  const home = new Int32Array(p.length / 3);
  for (let i = 0; i < home.length; i++) {
    const k = cell(p[i * 3], p[i * 3 + 1], p[i * 3 + 2]);
    const had = seat.get(k);
    if (had === undefined) { seat.set(k, i); home[i] = i; } else home[i] = had;
  }
  const faces: number[] = [];
  const seen = new Set<string>();
  const ix = data.indices;
  for (let t = 0; t < ix.length; t += 3) {
    const a = home[ix[t]], b = home[ix[t + 1]], c = home[ix[t + 2]];
    if (a === b || b === c || a === c) continue;
    const key = [a, b, c].sort((m, n) => m - n).join();
    if (seen.has(key)) continue;
    seen.add(key);
    faces.push(a, b, c);
  }
  const e = data.edges.positions;
  const point = new Map<string, [number, number, number]>();
  const snap = (o: number): [string, [number, number, number]] => {
    const k = cell(e[o], e[o + 1], e[o + 2]);
    let at = point.get(k);
    if (!at) { at = [e[o], e[o + 1], e[o + 2]]; point.set(k, at); }
    return [k, at];
  };
  const edges: number[] = [];
  const drawn = new Set<string>();
  for (let s = 0; s < e.length; s += 6) {
    const [ka, a] = snap(s), [kb, b] = snap(s + 3);
    if (ka === kb) continue;
    const key = ka < kb ? `${ka}|${kb}` : `${kb}|${ka}`;
    if (drawn.has(key)) continue;
    drawn.add(key);
    edges.push(...a, ...b);
  }
  return { faces, edges };
}

export class BodyBatch {
  readonly group = new THREE.Group();
  tris = 0;
  private chunks: Chunk[] = [];
  private mode: DisplayMode = 'shadedEdges';
  private readonly eye = new THREE.Vector3();

  constructor(private readonly kit: ModeKit) {}

  build(all: readonly BodyView[], skip: ReadonlySet<number>): void {
    const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
    for (const v of all) for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], v.min[k]); hi[k] = Math.max(hi[k], v.max[k]); }
    const span = Math.max(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2], 1e-9);
    const code = (v: BodyView): number => [0, 1, 2].reduce((sum, k) => sum + spread(Math.floor((((v.min[k] + v.max[k]) / 2 - lo[k]) / span) * 1023)) * 2 ** k, 0);
    const rows = all.filter((v) => v.data.positions.length).map((v) => ({ v, color: v.data.color || DEFAULT_BODY_COLOR, code: code(v) }));
    rows.sort((a, b) => a.color - b.color || a.code - b.code || a.v.data.id - b.v.data.id);
    const lists: Array<{ color: number; members: BodyView[]; count: number; tris: number }> = [];
    for (const r of rows) {
      const n = r.v.data.indices.length / 3;
      let last = lists[lists.length - 1];
      if (!last || last.color !== r.color || last.count >= CHUNK_BODIES || last.tris + n > CHUNK_TRIS) { last = { color: r.color, members: [], count: 0, tris: 0 }; lists.push(last); }
      last.count++;
      last.tris += n;
      if (!skip.has(r.v.data.id)) last.members.push(r.v);
    }
    const old = new Map(this.chunks.map((c) => [c.key, c]));
    this.chunks = [];
    this.tris = 0;
    for (const l of lists) {
      if (!l.members.length) continue;
      const key = `${l.color}:${l.members.map((v) => idOf(v.data)).join()}`;
      const c = old.get(key) ?? this.make(key, l.color, l.members);
      old.delete(key);
      this.chunks.push(c);
      this.tris += c.tris;
    }
    for (const c of old.values()) this.drop(c);
    this.apply(this.mode);
  }

  private make(key: string, color: number, members: BodyView[]): Chunk {
    let np = 0, ni = 0, ne = 0;
    for (const { data } of members) { np += data.positions.length; ni += data.indices.length; ne += data.edges.positions.length; }
    const pos = new Float32Array(np), nor = new Float32Array(np), idx = new Uint32Array(ni), edge = new Float32Array(ne);
    let a = 0, b = 0, e = 0, size = 0;
    for (const v of members) {
      const d = v.data, base = a / 3;
      pos.set(d.positions, a);
      nor.set(d.normals, a);
      for (let i = 0; i < d.indices.length; i++) idx[b + i] = d.indices[i] + base;
      edge.set(d.edges.positions, e);
      a += d.positions.length;
      b += d.indices.length;
      e += d.edges.positions.length;
      size = Math.max(size, diameter(v));
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    g.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
    g.setIndex(new THREE.BufferAttribute(idx, 1));
    g.computeBoundingSphere();
    const lg = new LineSegmentsGeometry();
    if (ne) lg.setPositions(edge);
    const faces = new THREE.Mesh(g), lines = new LineSegments2(lg);
    for (const o of [faces, lines]) { o.matrixAutoUpdate = false; this.group.add(o); }
    const ball = g.boundingSphere as THREE.Sphere;
    return { key, color, members, faces, lines, hasLines: ne > 0, tris: ni / 3, size, center: ball.center.clone(), radius: ball.radius, rough: null };
  }

  private roughOf(c: Chunk): Rough {
    if (c.rough) return c.rough;
    const pos: number[] = [], nor: number[] = [], edge: number[] = [];
    for (const v of c.members) {
      const cut = thinOut(v.data, v.min, diameter(v));
      const p = v.data.positions, n = v.data.normals;
      for (const i of cut.faces) { pos.push(p[i * 3], p[i * 3 + 1], p[i * 3 + 2]); nor.push(n[i * 3], n[i * 3 + 1], n[i * 3 + 2]); }
      for (const x of cut.edges) edge.push(x);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(pos), 3));
    g.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(nor), 3));
    const lg = new THREE.BufferGeometry();
    lg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(edge), 3));
    const faces = new THREE.Mesh(g), lines = new THREE.LineSegments(lg);
    for (const o of [faces, lines]) { o.matrixAutoUpdate = false; o.visible = false; this.group.add(o); }
    c.rough = { faces, lines };
    this.dress(c);
    return c.rough;
  }

  private dress(c: Chunk): void {
    const mat = this.kit.face(this.mode, c.color);
    if (mat) c.faces.material = mat;
    c.lines.material = this.kit.edge(this.mode);
    c.lines.renderOrder = 1;
    if (!c.rough) return;
    if (mat) c.rough.faces.material = mat;
    c.rough.lines.material = this.kit.thin(this.mode);
    c.rough.lines.renderOrder = 1;
  }

  apply(mode: DisplayMode): void {
    this.mode = mode;
    if (BATCH_MODES.has(mode)) for (const c of this.chunks) this.dress(c);
  }

  pick(hit: (v: BodyView) => boolean): Array<[BodyView, boolean]> {
    const out: Array<[BodyView, boolean]> = [];
    for (const c of this.chunks) for (const v of c.members) if (hit(v)) out.push([v, c.lines.visible]);
    return out;
  }

  frame(cam: THREE.PerspectiveCamera | THREE.OrthographicCamera, height: number, hurry: boolean): void {
    if (!this.group.visible) return;
    const faces = FACE_VISIBLE[this.mode], lines = EDGES_VISIBLE[this.mode];
    this.eye.setFromMatrixPosition(cam.matrixWorld);
    const flat = cam instanceof THREE.OrthographicCamera;
    const unit = flat ? (height * cam.zoom) / (cam.top - cam.bottom) : height / (2 * Math.tan(THREE.MathUtils.degToRad(cam.fov) / 2));
    const until = performance.now() + 12;
    for (const c of this.chunks) {
      const px = (c.size * unit) / (flat ? 1 : Math.max(this.eye.distanceTo(c.center) - c.radius, cam.near));
      const wantRough = hurry && px < ROUGH_PX && (c.rough !== null || performance.now() < until);
      const rough = wantRough ? this.roughOf(c) : null;
      c.faces.visible = faces && !rough;
      c.lines.visible = lines && c.hasLines && !rough && px >= EDGE_PX;
      if (!c.rough) continue;
      c.rough.faces.visible = faces && !!rough;
      c.rough.lines.visible = lines && !!rough && px >= ROUGH_EDGE_PX;
    }
  }

  private drop(c: Chunk): void {
    this.group.remove(c.faces, c.lines);
    c.faces.geometry.dispose();
    c.lines.geometry.dispose();
    if (!c.rough) return;
    this.group.remove(c.rough.faces, c.rough.lines);
    c.rough.faces.geometry.dispose();
    c.rough.lines.geometry.dispose();
  }

  clear(): void {
    for (const c of this.chunks) this.drop(c);
    this.chunks = [];
    this.tris = 0;
  }
}
