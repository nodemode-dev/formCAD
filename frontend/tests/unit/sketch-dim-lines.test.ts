import { describe, expect, it } from 'vitest';
import { pathOf } from '../../src/ui/param/dim-lines';

describe('dimension lines of a sketch', () => {
  it('run through the label and square to what they measure', () => {
    const p = pathOf([100, 200], [300, 200], [1, 0], [200, 240]);
    expect(p.line).toEqual([[100, 240], [300, 240]]);
    expect(p.extensions).toEqual([[[100, 203], [100, 245]], [[300, 203], [300, 245]]]);
    expect(p.arrows.map((a) => a[1])).toEqual([[-1, 0], [1, 0]]);
  });

  it('measure the level part between points at different heights', () => {
    const p = pathOf([10, 50], [70, 90], [1, 0], [40, 20]);
    expect(p.line[0][0]).toBeCloseTo(10);
    expect(p.line[1][0]).toBeCloseTo(70);
    expect(p.line.map((q) => q[1])).toEqual([20, 20]);
  });

  it('need no extension lines when the label stands on the line itself', () => {
    expect(pathOf([0, 0], [50, 0], [1, 0], [25, 0]).extensions).toEqual([]);
  });
});
