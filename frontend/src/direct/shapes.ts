import * as THREE from 'three';
import type { BodyView } from '../view3d/body-view';
import type { Palette } from '../view3d/kit';
import type { Vec3 } from '../view3d/types';
import type { Area } from './api';
import { add, cross, dot, len, mul, planeAt, sub, unit, uv, type Plane } from './vec';

export interface Patch { plane: Plane; flat: Float32Array; index: Uint32Array; rim: Uint32Array }

const near = (x: number): number => Math.round(x * 1e4) / 1e4;

function rimOf(index: Uint32Array, key: (i: number) => string): Uint32Array {
  const seen = new Map<string, [number, number, number]>();
  for (let i = 0; i < index.length; i += 3) {
    for (let k = 0; k < 3; k++) {
      const a = index[i + k], b = index[i + ((k + 1) % 3)];
      const ka = key(a), kb = key(b);
      const id = ka < kb ? `${ka}|${kb}` : `${kb}|${ka}`;
      const had = seen.get(id);
      if (had) had[2]++; else seen.set(id, [a, b, 1]);
    }
  }
  const out: number[] = [];
  for (const [a, b, n] of seen.values()) if (n === 1) out.push(a, b);
  return new Uint32Array(out);
}

export function patchOfFace(v: BodyView, face: number, normal: Vec3): Patch {
  const plane = planeAt(v.faceCentroid(face), normal);
  const flat: number[] = [];
  const index: number[] = [];
  const map = new Map<number, number>();
  for (const tri of v.trianglesOf(face)) {
    for (let k = 0; k < 3; k++) {
      const i = v.data.indices[tri * 3 + k];
      let j = map.get(i);
      if (j === undefined) {
        j = flat.length / 2;
        map.set(i, j);
        flat.push(...uv([v.data.positions[i * 3], v.data.positions[i * 3 + 1], v.data.positions[i * 3 + 2]], plane));
      }
      index.push(j);
    }
  }
  const f = new Float32Array(flat), ix = new Uint32Array(index);
  return { plane, flat: f, index: ix, rim: rimOf(ix, (i) => `${near(f[i * 2])},${near(f[i * 2 + 1])}`) };
}

export function patchOfRing(ring: Vec3[], holes: Vec3[][], normal: Vec3): Patch {
  const plane = planeAt(ring[0], normal);
  const flat = (r: Vec3[]): THREE.Vector2[] => {
    const p = r.map((q) => { const [u, w] = uv(q, plane); return new THREE.Vector2(u, w); });
    if (p.length > 2 && p[0].distanceTo(p[p.length - 1]) < 1e-9) p.pop();
    return p;
  };
  const outer = flat(ring), inner = holes.map(flat);
  if (THREE.ShapeUtils.isClockWise(outer)) outer.reverse();
  for (const h of inner) if (!THREE.ShapeUtils.isClockWise(h)) h.reverse();
  const faces = THREE.ShapeUtils.triangulateShape(outer, inner);
  const all = [...outer, ...inner.flat()];
  const f = new Float32Array(all.length * 2);
  all.forEach((p, i) => { f[i * 2] = p.x; f[i * 2 + 1] = p.y; });
  const rim: number[] = [];
  let base = 0;
  for (const loop of [outer, ...inner]) {
    for (let i = 0; i < loop.length; i++) rim.push(base + i, base + ((i + 1) % loop.length));
    base += loop.length;
  }
  return { plane, flat: f, index: new Uint32Array(faces.flat()), rim: new Uint32Array(rim) };
}

export const patchOfArea = (a: Area, normal: Vec3): Patch => patchOfRing(a.ring, a.holes, normal);

export class Lift {
  readonly group = new THREE.Group();
  private readonly solid: THREE.Mesh;
  private readonly lines: THREE.LineSegments;
  private readonly mat: THREE.MeshStandardMaterial;
  private readonly ink: THREE.LineBasicMaterial;
  private readonly frame = new THREE.Matrix4();
  private readonly cut: THREE.Color;
  private readonly put: THREE.Color;

  constructor(p: Patch, pal: Palette, colour: number, private readonly through: boolean) {
    const n = p.flat.length / 2;
    const pos = new Float32Array(n * 6);
    for (let i = 0; i < n; i++) {
      pos.set([p.flat[i * 2], p.flat[i * 2 + 1], 1], i * 3);
      pos.set([p.flat[i * 2], p.flat[i * 2 + 1], 0], (n + i) * 3);
    }
    const idx: number[] = [...p.index];
    for (let i = 0; i < p.rim.length; i += 2) { const a = p.rim[i], b = p.rim[i + 1]; idx.push(a, n + a, b, b, n + a, n + b); }
    const flatGeo = new THREE.BufferGeometry();
    flatGeo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    flatGeo.setIndex(idx);
    const geo = flatGeo.toNonIndexed();
    flatGeo.dispose();
    geo.computeVertexNormals();
    const edges: number[] = [];
    const corner = new Map<number, number[]>();
    for (let i = 0; i < p.rim.length; i += 2) {
      const a = p.rim[i], b = p.rim[i + 1];
      edges.push(p.flat[a * 2], p.flat[a * 2 + 1], 1, p.flat[b * 2], p.flat[b * 2 + 1], 1);
      for (const [c, o] of [[a, b], [b, a]]) corner.set(c, [...(corner.get(c) ?? []), Math.atan2(p.flat[o * 2 + 1] - p.flat[c * 2 + 1], p.flat[o * 2] - p.flat[c * 2])]);
    }
    for (const [c, ang] of corner) if (ang.length < 2 || Math.abs(Math.abs(((ang[0] - ang[1] + 3 * Math.PI) % (2 * Math.PI)) - Math.PI) - Math.PI) > 0.3) edges.push(p.flat[c * 2], p.flat[c * 2 + 1], 0, p.flat[c * 2], p.flat[c * 2 + 1], 1);
    const eg = new THREE.BufferGeometry();
    eg.setAttribute('position', new THREE.Float32BufferAttribute(edges, 3));
    this.put = new THREE.Color(colour);
    this.cut = pal.accent.clone();
    this.mat = new THREE.MeshStandardMaterial({ color: colour, roughness: 0.52, metalness: 0.06, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
    this.ink = new THREE.LineBasicMaterial({ color: pal.accent });
    this.solid = new THREE.Mesh(geo, this.mat);
    this.lines = new THREE.LineSegments(eg, this.ink);
    this.solid.userData.noShade = true;
    this.group.add(this.solid, this.lines);
    this.group.matrixAutoUpdate = false;
    const { x, y, n: z, origin: o } = p.plane;
    this.frame.set(x[0], y[0], z[0], o[0], x[1], y[1], z[1], o[1], x[2], y[2], z[2], o[2], 0, 0, 0, 1);
    this.set(0);
  }

  set(d: number): void {
    const safe = Math.abs(d) < 1e-9 ? 1e-9 : d;
    this.group.matrix.copy(this.frame).multiply(new THREE.Matrix4().makeScale(1, 1, safe));
    this.group.matrixWorldNeedsUpdate = true;
    const inside = this.through && d < 0;
    if (this.mat.transparent !== inside) {
      this.mat.transparent = inside;
      this.mat.opacity = inside ? 0.38 : 1;
      this.mat.depthTest = !inside;
      this.mat.depthWrite = !inside;
      this.ink.depthTest = !inside;
      this.mat.needsUpdate = true;
      this.ink.needsUpdate = true;
      this.group.renderOrder = inside ? 6 : 0;
      this.solid.renderOrder = inside ? 6 : 0;
      this.lines.renderOrder = inside ? 7 : 1;
    }
    this.mat.color.copy(inside ? this.cut : this.put);
  }

  dispose(): void {
    this.solid.geometry.dispose();
    this.lines.geometry.dispose();
    this.mat.dispose();
    this.ink.dispose();
  }
}

export class Ring {
  readonly group = new THREE.Group();
  private readonly base: Float32Array;
  private readonly dirs: Float32Array;
  private readonly geo = new THREE.BufferGeometry();
  private readonly mat: THREE.MeshStandardMaterial;

  constructor(v: BodyView, face: number, axis: Vec3, centre: Vec3, pal: Palette) {
    const g = v.facePatch([face]);
    const src = g.getAttribute('position') as THREE.BufferAttribute;
    const ix = g.getIndex() as THREE.BufferAttribute;
    const pos: number[] = [], dirs: number[] = [];
    for (let i = 0; i < ix.count; i++) {
      const k = ix.getX(i);
      const p: Vec3 = [src.getX(k), src.getY(k), src.getZ(k)];
      const w = sub(p, centre);
      const r = unit(sub(w, mul(axis, dot(w, axis))));
      pos.push(...p);
      dirs.push(...r);
    }
    this.base = new Float32Array(pos);
    this.dirs = new Float32Array(dirs);
    this.geo.setAttribute('position', new THREE.BufferAttribute(this.base.slice(), 3));
    this.geo.setAttribute('normal', new THREE.BufferAttribute(this.dirs.slice(), 3));
    this.mat = new THREE.MeshStandardMaterial({ color: pal.accent, transparent: true, opacity: 0.55, side: THREE.DoubleSide, depthTest: false });
    const m = new THREE.Mesh(this.geo, this.mat);
    m.renderOrder = 6;
    m.userData.noShade = true;
    this.group.add(m);
  }

  set(d: number): void {
    const a = this.geo.getAttribute('position') as THREE.BufferAttribute;
    const arr = a.array as Float32Array;
    for (let i = 0; i < arr.length; i++) arr[i] = this.base[i] + this.dirs[i] * d;
    a.needsUpdate = true;
  }

  dispose(): void { this.geo.dispose(); this.mat.dispose(); }
}

export interface Corner { a: Vec3; b: Vec3; t1: Vec3; t2: Vec3; convex: boolean }

export function cornerOf(a: Vec3, b: Vec3, n1: Vec3, n2: Vec3, c1: Vec3, c2: Vec3): Corner | null {
  const e = unit(sub(b, a));
  const into = (n: Vec3, c: Vec3): Vec3 => { let d = unit(cross(n, e)); if (dot(d, sub(c, a)) < 0) d = mul(d, -1); return d; };
  const t1 = into(n1, c1), t2 = into(n2, c2);
  if (len(cross(t1, t2)) < 1e-3) return null;
  return { a, b, t1, t2, convex: dot(t1, n2) < 0 };
}

export class RoundStrip {
  readonly group = new THREE.Group();
  private readonly geo = new THREE.BufferGeometry();
  private readonly lines = new THREE.BufferGeometry();
  private readonly mat: THREE.MeshStandardMaterial;
  private readonly ink: THREE.LineBasicMaterial;
  private static readonly STEPS = 10;

  constructor(private readonly corners: Corner[], pal: Palette) {
    const n = RoundStrip.STEPS;
    this.geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(corners.length * (n + 1) * 2 * 3), 3));
    const idx: number[] = [];
    corners.forEach((_c, k) => { const o = k * (n + 1) * 2; for (let i = 0; i < n; i++) idx.push(o + i * 2, o + i * 2 + 1, o + i * 2 + 2, o + i * 2 + 2, o + i * 2 + 1, o + i * 2 + 3); });
    this.geo.setIndex(idx);
    this.lines.setAttribute('position', new THREE.BufferAttribute(new Float32Array(corners.length * 4 * 3), 3));
    this.mat = new THREE.MeshStandardMaterial({ color: pal.accent, transparent: true, opacity: 0.6, side: THREE.DoubleSide, depthTest: false });
    this.ink = new THREE.LineBasicMaterial({ color: pal.accent, depthTest: false });
    const m = new THREE.Mesh(this.geo, this.mat), l = new THREE.LineSegments(this.lines, this.ink);
    m.renderOrder = 6;
    l.renderOrder = 7;
    m.frustumCulled = l.frustumCulled = false;
    m.userData.noShade = true;
    this.group.add(m, l);
  }

  set(size: number, round: boolean): void {
    const n = RoundStrip.STEPS;
    const p = this.geo.getAttribute('position') as THREE.BufferAttribute, q = this.lines.getAttribute('position') as THREE.BufferAttribute;
    this.corners.forEach((c, k) => {
      const half = Math.acos(Math.max(-1, Math.min(1, dot(c.t1, c.t2)))) / 2;
      const back = round ? size / Math.tan(half) : size;
      const mid = unit(add(c.t1, c.t2));
      const o = k * (n + 1) * 2;
      for (let i = 0; i <= n; i++) {
        let d: Vec3;
        if (!round) d = add(mul(c.t1, back * (1 - i / n)), mul(c.t2, (back * i) / n));
        else {
          const centre = mul(mid, size / Math.sin(half));
          const from = sub(mul(c.t1, back), centre), to = sub(mul(c.t2, back), centre);
          const w = Math.PI - 2 * half;
          const s = Math.sin(w) || 1;
          d = add(centre, add(mul(from, Math.sin(w * (1 - i / n)) / s), mul(to, Math.sin((w * i) / n) / s)));
        }
        p.setXYZ(o + i * 2, c.a[0] + d[0], c.a[1] + d[1], c.a[2] + d[2]);
        p.setXYZ(o + i * 2 + 1, c.b[0] + d[0], c.b[1] + d[1], c.b[2] + d[2]);
      }
      [mul(c.t1, back), mul(c.t2, back)].forEach((d, i) => {
        q.setXYZ(k * 4 + i * 2, c.a[0] + d[0], c.a[1] + d[1], c.a[2] + d[2]);
        q.setXYZ(k * 4 + i * 2 + 1, c.b[0] + d[0], c.b[1] + d[1], c.b[2] + d[2]);
      });
    });
    p.needsUpdate = true;
    q.needsUpdate = true;
    this.geo.computeVertexNormals();
  }

  dispose(): void { this.geo.dispose(); this.lines.dispose(); this.mat.dispose(); this.ink.dispose(); }
}
