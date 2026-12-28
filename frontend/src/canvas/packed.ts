import { ccwSweep } from './tess';
import type { DisplayItem, DisplayPayload, Geom, Grip, LineType, Prim, Pt, Rect, Rgb } from './types';

/** The scene of a large drawing as numbers: see `backend/app/display/wire.py` for the layout. An object is a small
 * view on the columns and makes its geometry, grips and bounds only when someone asks. */

export const SCENE_MEDIA = 'application/x-formcad-scene';

const PLAIN = 16;

interface Head { layer: string; color: Rgb; color7: boolean; lw: number; lt: LineType | null; tr: number; plot: boolean }

type PackedPrim = { t: 'pl' | 'tri'; n: number; k?: number; closed?: boolean };

const NONE: Prim[] = [];

export abstract class Flat implements DisplayItem {
  constructor(readonly d: Float64Array, readonly o: number, readonly head: Head) {}

  abstract readonly kind: string;
  abstract readonly geom: Geom;
  abstract readonly grips: Grip[];
  abstract readonly bounds: Rect;

  get h(): number { return this.d[this.o]; }

  get order(): number { return this.d[this.o + 1]; }

  get layer(): string { return this.head.layer; }

  get color(): Rgb { return this.head.color; }

  get color7(): boolean { return this.head.color7; }

  get lw(): number { return this.head.lw; }

  get lt(): LineType | null { return this.head.lt; }

  get tr(): number { return this.head.tr; }

  get plot(): boolean { return this.head.plot; }

  get prims(): Prim[] { return NONE; }

  toJSON(): DisplayItem {
    return { h: this.h, kind: this.kind, layer: this.layer, color: this.color, color7: this.color7, lw: this.lw, lt: this.lt, tr: this.tr, plot: this.plot, order: this.order, geom: this.geom, prims: [], grips: this.grips, bounds: this.bounds };
  }
}

export class FlatLine extends Flat {
  get kind(): string { return 'line'; }

  get geom(): Geom {
    const { d, o } = this;
    return { type: 'line', p1: [d[o + 2], d[o + 3]], p2: [d[o + 4], d[o + 5]] };
  }

  get grips(): Grip[] {
    const { d, o } = this;
    return [
      { id: 'start', p: [d[o + 2], d[o + 3]], kind: 'end' },
      { id: 'mid', p: [(d[o + 2] + d[o + 4]) / 2, (d[o + 3] + d[o + 5]) / 2], kind: 'mid' },
      { id: 'end', p: [d[o + 4], d[o + 5]], kind: 'end' },
    ];
  }

  get bounds(): Rect {
    const { d, o } = this;
    return [Math.min(d[o + 2], d[o + 4]), Math.min(d[o + 3], d[o + 5]), Math.max(d[o + 2], d[o + 4]), Math.max(d[o + 3], d[o + 5])];
  }
}

const polar = (x: number, y: number, r: number, a: number): Pt => [x + r * Math.cos(a), y + r * Math.sin(a)];

class FlatCircle extends Flat {
  get kind(): string { return 'circle'; }

  get geom(): Geom {
    const { d, o } = this;
    return { type: 'circle', c: [d[o + 2], d[o + 3]], r: d[o + 4] };
  }

  get grips(): Grip[] {
    const { d, o } = this;
    const out: Grip[] = [{ id: 'center', p: [d[o + 2], d[o + 3]], kind: 'center' }];
    for (let k = 0; k < 4; k++) out.push({ id: `q${k}`, p: polar(d[o + 2], d[o + 3], d[o + 4], (k * Math.PI) / 2), kind: 'quadrant' });
    return out;
  }

  get bounds(): Rect {
    const { d, o } = this;
    const r = d[o + 4];
    return [d[o + 2] - r, d[o + 3] - r, d[o + 2] + r, d[o + 3] + r];
  }
}

class FlatArc extends Flat {
  get kind(): string { return 'arc'; }

  get geom(): Geom {
    const { d, o } = this;
    return { type: 'arc', c: [d[o + 2], d[o + 3]], r: d[o + 4], a0: d[o + 5], a1: d[o + 6] };
  }

  get grips(): Grip[] {
    const { d, o } = this;
    const at = (a: number): Pt => polar(d[o + 2], d[o + 3], d[o + 4], a);
    return [
      { id: 'start', p: at(d[o + 5]), kind: 'end' },
      { id: 'mid', p: at(d[o + 5] + ccwSweep(d[o + 5], d[o + 6]) / 2), kind: 'mid' },
      { id: 'end', p: at(d[o + 6]), kind: 'end' },
      { id: 'center', p: [d[o + 2], d[o + 3]], kind: 'center' },
    ];
  }

  get bounds(): Rect {
    const { d, o } = this;
    return [d[o + 7], d[o + 8], d[o + 9], d[o + 10]];
  }
}

/** The middle of a segment with a bulge lies on its arc, `bulge` half chords beside the chord. */
const middle = (x0: number, y0: number, x1: number, y1: number, bulge: number): Pt => [(x0 + x1) / 2 + ((y1 - y0) / 2) * bulge, (y0 + y1) / 2 - ((x1 - x0) / 2) * bulge];

class FlatPoly extends Flat {
  get kind(): string { return 'lwpolyline'; }

  get geom(): Geom {
    const { d, o } = this;
    const verts: number[][] = [];
    for (let i = 0, k = o + 9; i < d[o + 4]; i++, k += 3) verts.push([d[k], d[k + 1], d[k + 2], 0, 0]);
    return { type: 'poly', verts, closed: d[o + 3] !== 0, elev: d[o + 2] };
  }

  get grips(): Grip[] {
    const { d, o } = this;
    const n = d[o + 4];
    const out: Grip[] = [];
    for (let i = 0; i < n; i++) {
      const a = o + 9 + 3 * i;
      out.push({ id: `v${i}`, p: [d[a], d[a + 1]], kind: 'vertex' });
      if (i === n - 1 && d[o + 3] === 0) break;
      const b = o + 9 + 3 * ((i + 1) % n);
      out.push({ id: `m${i}`, p: middle(d[a], d[a + 1], d[b], d[b + 1], d[a + 2]), kind: 'segmid' });
    }
    return out;
  }

  get bounds(): Rect {
    const { d, o } = this;
    return [d[o + 5], d[o + 6], d[o + 7], d[o + 8]];
  }
}

interface Header extends Omit<DisplayPayload, 'items'> {
  items: Array<Omit<DisplayItem, 'prims'> & { prims?: Array<Prim | PackedPrim> }>;
  heads: Head[];
  pack: { heads: number; pool: number; cols: Record<'line' | 'circle' | 'arc' | 'poly', [number, number]> };
}

function whole(prims: Array<Prim | PackedPrim>, pool: Float64Array, from: number): { prims: Prim[]; at: number } {
  const out: Prim[] = [];
  let at = from;
  for (const q of prims) {
    if (!('n' in q)) { out.push(q); continue; }
    const { n, k = 1, ...rest } = q;
    for (let i = 0; i < k; i++, at += n) {
      const nums = pool.subarray(at, at + n);
      out.push({ ...rest, pts: n <= PLAIN ? Array.from(nums) : nums } as Prim);
    }
  }
  return { prims: out, at };
}

export function unpackScene(buf: ArrayBuffer): DisplayPayload {
  const mark = new Uint8Array(buf, 0, 4);
  if (String.fromCharCode(...mark) !== 'FCS1') throw new Error('The drawing could not be read from the engine.');
  const size = new DataView(buf).getUint32(4, true);
  const { heads, pack, items: listed, ...rest } = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, size))) as Header;
  let at = 8 + size;
  const floats = (n: number): Float64Array => {
    const got = new Float64Array(buf, at, n);
    at += 8 * n;
    return got;
  };
  const cols = { line: floats(pack.cols.line[1]), circle: floats(pack.cols.circle[1]), arc: floats(pack.cols.arc[1]), poly: floats(pack.cols.poly[1]) };
  const pool = floats(pack.pool);
  const styles = (n: number): Uint32Array => {
    const got = new Uint32Array(buf, at, n);
    at += 4 * n;
    return got;
  };
  const items: DisplayItem[] = [];
  let s = styles(pack.cols.line[0]);
  for (let i = 0; i < s.length; i++) items.push(new FlatLine(cols.line, i * 6, heads[s[i]]));
  s = styles(pack.cols.circle[0]);
  for (let i = 0; i < s.length; i++) items.push(new FlatCircle(cols.circle, i * 5, heads[s[i]]));
  s = styles(pack.cols.arc[0]);
  for (let i = 0; i < s.length; i++) items.push(new FlatArc(cols.arc, i * 11, heads[s[i]]));
  s = styles(pack.cols.poly[0]);
  for (let i = 0, o = 0; i < s.length; i++) {
    items.push(new FlatPoly(cols.poly, o, heads[s[i]]));
    o += 9 + 3 * cols.poly[o + 4];
  }
  let used = 0;
  for (const it of listed) {
    if (it.prims?.length) {
      const got = whole(it.prims, pool, used);
      it.prims = got.prims;
      used = got.at;
    }
    items.push(it as DisplayItem);
  }
  return { ...rest, items };
}
