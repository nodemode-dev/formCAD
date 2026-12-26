import { afterEach, describe, expect, it, vi } from 'vitest';
import { BatchData } from '../../src/canvas/batch';
import { Emitter, type BuildCtx } from '../../src/canvas/build';
import { FlatLine, unpackScene } from '../../src/canvas/packed';
import type { DisplayItem } from '../../src/canvas/types';
import { drawingCanvas, seeded, show } from './support';

const HEAD = { layer: 'Walls', color: [255, 0, 0], color7: false, lw: 0.25, lt: null, tr: 0, plot: true };
const DASHED = { ...HEAD, layer: 'Hidden', color: [255, 255, 255], color7: true, lt: { name: 'DASHED', pattern: [2, -1], scale: 1 } };

interface Cols { line?: number[]; circle?: number[]; arc?: number[]; poly?: number[]; items?: unknown[]; pool?: number[]; styles?: Partial<Record<'line' | 'circle' | 'arc' | 'poly', number[]>> }

/** Writes the layout that `wire.py` describes, without the app's own code. */
function scene(c: Cols): ArrayBuffer {
  const kinds = ['line', 'circle', 'arc', 'poly'] as const;
  const cols = Object.fromEntries(kinds.map((k) => [k, [(c.styles?.[k] ?? []).length, (c[k] ?? []).length]]));
  const text = JSON.stringify({ items: c.items ?? [], heads: [HEAD, DASHED], pack: { heads: 2, pool: (c.pool ?? []).length, cols }, rev: 4, full: true, space: 'model', removed: [], layers: {}, extents: [0, 0, 9, 9] });
  let head = new TextEncoder().encode(text);
  const pad = (8 - ((8 + head.length) % 8)) % 8;
  head = new Uint8Array([...head, ...new Array<number>(pad).fill(32)]);
  const floats = Float64Array.from([...kinds.flatMap((k) => c[k] ?? []), ...(c.pool ?? [])]);
  const styles = Uint32Array.from(kinds.flatMap((k) => c.styles?.[k] ?? []));
  const out = new Uint8Array(8 + head.length + floats.byteLength + styles.byteLength);
  out.set(new TextEncoder().encode('FCS1'));
  new DataView(out.buffer).setUint32(4, head.length, true);
  out.set(head, 8);
  out.set(new Uint8Array(floats.buffer), 8 + head.length);
  out.set(new Uint8Array(styles.buffer), 8 + head.length + floats.byteLength);
  return out.buffer;
}

const CTX: BuildCtx = { ox: 0, oy: 0, tol: 0.1, wpp: 0.1, lwOn: false, lwK: 3.78, fillOn: true, trOn: true, dashOn: true, ltScale: 1 };

const drawn = (it: DisplayItem, ctx = CTX): Uint32Array => {
  const data = new BatchData();
  new Emitter(ctx).emit(it, data);
  return new Uint32Array(data.line.view().slice().buffer);
};

afterEach(() => { vi.restoreAllMocks(); document.body.innerHTML = ''; });

describe('a scene that travels as numbers', () => {
  it('gives every object its geometry, grips, box and look', () => {
    const p = unpackScene(scene({
      line: [16, 1024, 1, 2, 5, -2], circle: [17, 2048, 10, 10, 2.5], arc: [18, 3072, 0, 0, 1, 0, Math.PI, -1, 0, 1, 1],
      poly: [19, 4096, 3, 1, 3, 0, -5, 10, 10, 0, 0, 1, 10, 0, 0, 10, 10, 0, 20, 5120, 0, 0, 2, 0, 0, 4, 4, 0, 0, 0, 4, 4, 0],
      styles: { line: [0], circle: [1], arc: [0], poly: [1, 0] },
    }));
    expect([p.rev, p.full, p.space, p.extents]).toEqual([4, true, 'model', [0, 0, 9, 9]]);
    const [line, circle, arc, poly, open] = p.items;
    expect(JSON.parse(JSON.stringify(line))).toEqual({
      h: 16, kind: 'line', ...HEAD, order: 1024, geom: { type: 'line', p1: [1, 2], p2: [5, -2] }, prims: [], bounds: [1, -2, 5, 2],
      grips: [{ id: 'start', p: [1, 2], kind: 'end' }, { id: 'mid', p: [3, 0], kind: 'mid' }, { id: 'end', p: [5, -2], kind: 'end' }],
    });
    expect([circle.h, circle.kind, circle.layer, circle.color7, circle.bounds]).toEqual([17, 'circle', 'Hidden', true, [7.5, 7.5, 12.5, 12.5]]);
    expect(circle.grips?.map((g) => [g.id, Math.round(g.p[0] * 1e9) / 1e9, Math.round(g.p[1] * 1e9) / 1e9])).toEqual([['center', 10, 10], ['q0', 12.5, 10], ['q1', 10, 12.5], ['q2', 7.5, 10], ['q3', 10, 7.5]]);
    const top = arc.grips?.find((g) => g.id === 'mid')?.p ?? [9, 9];
    expect(Math.hypot(top[0], top[1] - 1)).toBeLessThan(1e-12);
    expect(poly.geom).toEqual({ type: 'poly', verts: [[0, 0, 1, 0, 0], [10, 0, 0, 0, 0], [10, 10, 0, 0, 0]], closed: true, elev: 3 });
    expect(poly.grips?.map((g) => [g.id, ...g.p])).toEqual([['v0', 0, 0], ['m0', 5, -5], ['v1', 10, 0], ['m1', 10, 5], ['v2', 10, 10], ['m2', 5, 5]]);
    expect(open.grips?.map((g) => g.id)).toEqual(['v0', 'm0', 'v1']);
    expect(open.bounds).toEqual([0, 0, 4, 4]);
  });

  it('puts long runs of numbers back into their shapes, repeated ones too', () => {
    const long = Array.from({ length: 24 }, (_, i) => i / 3);
    const item = { h: 30, kind: 'text', ...HEAD, order: 1, geom: null, grips: [], bounds: [0, 0, 8, 8] };
    const p = unpackScene(scene({
      items: [{ ...item, prims: [{ t: 'tri', n: 24 }, { t: 'fill', rings: [[0, 0, 1, 0, 1, 1]] }] }, { ...item, h: 31, prims: [{ t: 'pl', n: 4, closed: true, k: 2 }] }],
      pool: [...long, 1, 2, 3, 4, 5, 6, 7, 8],
    }));
    const [a, b] = p.items;
    expect(Array.from((a.prims?.[0] as { pts: number[] }).pts)).toEqual(long);
    expect(a.prims?.[1]).toEqual({ t: 'fill', rings: [[0, 0, 1, 0, 1, 1]] });
    expect(b.prims).toEqual([{ t: 'pl', closed: true, pts: [1, 2, 3, 4] }, { t: 'pl', closed: true, pts: [5, 6, 7, 8] }]);
  });

  it('draws a line to the same vertices as the object it stands for, plain, dashed and with its weight', () => {
    const rnd = seeded(3);
    for (let i = 0; i < 40; i++) {
      const nums = [i + 1, 1, rnd() * 900, rnd() * 900, rnd() * 900, rnd() * 900];
      const [flat] = unpackScene(scene({ line: nums, styles: { line: [i % 2] } })).items;
      expect(flat).toBeInstanceOf(FlatLine);
      const plain = JSON.parse(JSON.stringify(flat)) as DisplayItem;
      const ctx = { ...CTX, ox: 450, oy: 450, lwOn: i % 3 === 0 };
      expect(drawn(flat, ctx)).toEqual(drawn(plain, ctx));
    }
  });

  it('is picked, boxed and replaced by an edit like any other scene', async () => {
    const n = 3000;
    const line: number[] = [];
    for (let i = 0; i < n; i++) line.push(i + 1, (i + 1) * 1024, (i % 60) * 10, Math.floor(i / 60) * 10, (i % 60) * 10 + 8, Math.floor(i / 60) * 10);
    const c = await drawingCanvas(800, 600);
    const p = unpackScene(scene({ line, styles: { line: new Array<number>(n).fill(0) } }));
    c.store.apply({ ...p, layers: { Walls: { on: true } } });
    c.setView(300, 250, 600);
    const [px, py] = c.screenFromWorld(304, 250);
    expect(c.pickAt(px, py)[0].handle).toBe(25 * 60 + 30 + 1);
    expect(c.boxQuery([-1, -1, 19, 11], false).sort((a, b) => Number(a) - Number(b))).toEqual([1, 2, 61, 62]);
    c.store.apply({ rev: 5, full: false, removed: [2], items: [{ h: 1, kind: 'line', ...HEAD, order: 1024, geom: { type: 'line', p1: [500, 700], p2: [600, 700] }, bounds: [500, 700, 600, 700] }], layers: { Walls: { on: true } } });
    expect(c.boxQuery([-1, -1, 19, 11], false).sort((a, b) => Number(a) - Number(b))).toEqual([61, 62]);
    expect(c.boxQuery([499, 699, 601, 701], false)).toEqual([1]);
    show(c, [], {});
    expect(c.boxQuery([-1, -1, 999, 999], true)).toEqual([]);
  });
});
