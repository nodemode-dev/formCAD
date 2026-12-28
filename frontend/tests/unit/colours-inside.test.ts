import { describe, expect, it } from 'vitest';
import { Emitter } from '../../src/canvas/build';

const base = { h: 'A', layer: '0', color: [0, 255, 0], color7: false, lw: 0, lt: null, tr: 0, order: 1, bounds: [0, 0, 10, 4] };

const colours = (it_: unknown): string[] => {
  const seen: number[] = [];
  const line = { vertex: (_x: number, _y: number, c: number, f: number) => { seen.push(c * 10 + f); }, pair: () => undefined };
  const data = { line, tri: { vertex: line.vertex }, quad: { quad: () => undefined }, split: () => undefined };
  const ctx = { ox: 0, oy: 0, wpp: 1, tol: 0.1, lwOn: false, lwK: 1, trOn: false, fillOn: true, dashOn: false, ltScale: 1 };
  new Emitter(ctx as never).emit(it_ as never, data as never);
  return [...new Set(seen)].map(String);
};

describe('colours inside one object', () => {
  const at = (y: number, more: object): object => ({ type: 'line', p1: [0, y], p2: [10, y], ...more });
  it('draws each part of a block in its own colour and the rest in that of the object', () => {
    const parts = [at(0, { color: [255, 0, 0] }), at(1, { color: [0, 0, 255] }), at(2, { color7: true, color: [255, 255, 255] }), at(3, {})];
    const block = { ...base, kind: 'insert', geom: { type: 'compound', parts } };
    expect(colours(block)).toHaveLength(4);
  });

  it('draws what follows the coloured ground of a text after it, so that it covers the lines below', () => {
    let splits = 0;
    const none = { vertex: () => undefined, pair: () => undefined };
    const data = { line: none, tri: none, quad: { quad: () => undefined }, split: () => { splits++; } };
    const ctx = { ox: 0, oy: 0, wpp: 1, tol: 0.1, lwOn: false, lwK: 1, trOn: false, fillOn: false, dashOn: false, ltScale: 1 };
    const ground = { t: 'fill', rings: [[0, 0, 10, 0, 10, 4, 0, 4]], c: [255, 128, 0], back: true };
    new Emitter(ctx as never).emit({ ...base, kind: 'mtext', geom: null, prims: [ground, { t: 'pl', pts: [0, 1, 10, 1] }] } as never, data as never);
    expect(splits).toBe(2);
  });

  it('draws the lines of a text or a dimension in their own colours', () => {
    const prims = [{ t: 'pl', pts: [0, 0, 10, 0], c: [255, 0, 0] }, { t: 'pl', pts: [0, 1, 10, 1] }, { t: 'fill', rings: [[0, 2, 10, 2, 10, 4, 0, 4]], c: [0, 0, 255] }];
    expect(colours({ ...base, kind: 'dimension', geom: null, prims })).toHaveLength(3);
  });
});
