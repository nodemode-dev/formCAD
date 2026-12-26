import * as THREE from 'three';
import type { BodyView } from '../view3d/body-view';
import type { Vec3 } from '../view3d/types';
import type { Viewport3D } from '../view3d/viewport';
import { direct, type Args } from './api';
import { flatFace } from './infer3d';
import type { DirectLayer } from './layer';
import { add, clean, dist, dot, len, mul, STORED, sub, unit } from './vec';

/** An edge, a corner or a line drawn across a face, held to be moved on its own. */
export interface EdgeTarget {
  kind: 'edge';
  what: 'edge' | 'corner' | 'line';
  body: number;
  face: number;
  edge: number | null;
  point: Vec3;
  dir: Vec3;
  ways: Vec3[];
  ends: Vec3[];
  held: Args;
  spent: Args;
}

const WORLD: Vec3[] = [[0, 0, 1], [1, 0, 0], [0, 1, 0]];
const NEAR_EDGE = 5;
const NEAR_CORNER = 6;

const flat = new WeakMap<object, boolean>();

function allFlat(vp: Viewport3D, v: BodyView): boolean {
  let ok = flat.get(v.data);
  if (ok === undefined) {
    ok = v.faceIds.length <= 400 && v.edgeIds.every((e) => v.segmentsOf(e)?.[1] === 1) && v.faceIds.every((f) => !!flatFace(vp, v.data.id, f));
    flat.set(v.data, ok);
  }
  return ok;
}

function across(line: Vec3, first: Vec3[]): Vec3[] {
  const out: Vec3[] = [];
  for (const w of [...first, ...WORLD]) if (Math.abs(dot(w, line)) < 0.99 && !out.some((o) => Math.abs(dot(o, w)) > 0.999)) out.push(w);
  return out;
}

export function edgeTarget(vp: Viewport3D, layer: DirectLayer, px: number, py: number): EdgeTarget | null {
  const seen = vp.look(px, py);
  const drawn = layer.curveAt(px, py, NEAR_EDGE);
  if (drawn !== null && seen.face) {
    for (const d of direct.state?.drawings ?? []) {
      const c = d.face ? d.curves.find((x) => x.handle === drawn) : undefined;
      if (!c || c.kind !== 'line' || c.points.length !== 2) continue;
      const [a, b] = c.points;
      const way = unit(sub(b, a)), at = seen.face.point;
      const p = add(a, mul(way, Math.max(0, Math.min(dist(a, b), dot(sub(at, a), way)))));
      const body = seen.face.body.data.id;
      if (!allFlat(vp, seen.face.body)) return null;
      return { kind: 'edge', what: 'line', body, face: seen.face.face, edge: null, point: p, dir: d.normal, ways: across(way, [d.normal]), ends: [a, b], held: { body, line: [a, b] }, spent: { sketch: d.id, drawn } };
    }
  }
  const s = seen.snap;
  const v = s ? vp.bodyViews.get(s.body) : seen.edge?.body;
  if (!v || !allFlat(vp, v)) return null;
  const body = v.data.id;
  if (s && s.kind === 'vertex' && Math.hypot(s.sx - px, s.sy - py) <= NEAR_CORNER) {
    const p = clean(s.p, STORED);
    return { kind: 'edge', what: 'corner', body, face: 0, edge: null, point: p, dir: WORLD[0], ways: WORLD, ends: [p], held: { body, corners: [p] }, spent: {} };
  }
  const e = seen.edge;
  if (!e || e.distance > NEAR_EDGE) return null;
  const r = e.body.segmentsOf(e.edge);
  if (!r) return null;
  const q = e.body.data.edges.positions, o = r[0] * 6;
  const a: Vec3 = [q[o], q[o + 1], q[o + 2]], b: Vec3 = [q[o + 3], q[o + 4], q[o + 5]];
  const ways = across(unit(sub(b, a)), []);
  return { kind: 'edge', what: 'edge', body: e.body.data.id, face: 0, edge: e.edge, point: e.point, dir: ways[0], ways, ends: [a, b], held: { body: e.body.data.id, edges: [e.edge] }, spent: {} };
}

/** The way that lies closest to how the pointer moves on the screen. */
export function wayFor(vp: Viewport3D, t: EdgeTarget, dx: number, dy: number): Vec3 {
  const from = vp.project(t.point);
  if (!from || t.what === 'line') return t.ways[0];
  const step = Math.max(1, ...t.point.map(Math.abs)) * 1e-2;
  let best = t.ways[0], most = -1;
  t.ways.forEach((w, i) => {
    const to = vp.project(add(t.point, mul(w, step)));
    if (!to) return;
    const x = to.x - from.x, y = to.y - from.y, size = Math.hypot(x, y);
    if (size < 1e-6) return;
    const fit = Math.abs(x * dx + y * dy) / (size * (Math.hypot(dx, dy) || 1)) - i * 0.02;
    if (fit > most) { most = fit; best = w; }
  });
  return best;
}

export const wayNamed = (t: EdgeTarget, axis: 'x' | 'y' | 'z'): Vec3 | null => t.ways.find((w) => len(sub(w, axis === 'x' ? WORLD[1] : axis === 'y' ? WORLD[2] : WORLD[0])) < 1e-6) ?? null;

export class NoShape {
  readonly group = new THREE.Group();
  set(_d: number): void { return; }
  dispose(): void { return; }
}
