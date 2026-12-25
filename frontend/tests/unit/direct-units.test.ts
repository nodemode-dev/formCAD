import { describe, expect, it, vi } from 'vitest';

vi.mock('../../src/direct/api', () => ({ direct: { state: { mm: 1 } } }));
import { measure, two } from '../../src/direct/units';

describe('typed lengths in the 3D tools', () => {
  it.each<[string, number, number | null]>([
    ['12.5', 1, 12.5],
    ['12,5', 1, 12.5],
    ['-8', 1, -8],
    ['2m', 1, 2000],
    ['1.5 cm', 1000, 0.015],
    ['25.4mm', 25.4, 1],
    ["5'6\"", 25.4, 66],
    ["5' 6 1/2", 25.4, 66.5],
    ["3'", 304.8, 3],
    ['3/8"', 1, 9.525],
    ['1 1/2 in', 25.4, 1.5],
    ['1m 20cm', 1, 1200],
    ['', 1, null],
    ['-', 1, null],
    ['2 apples', 1, null],
    ['3 4', 1, null],
  ])('%s in a drawing of %d mm per unit', (text, mm, value) => {
    const got = measure(text, mm);
    if (value === null) expect(got).toBeNull();
    else expect(got).toBeCloseTo(value, 10);
  });

  it('reads two sizes with or without units', () => {
    expect(two('40x25')).toEqual([40, 25]);
    expect(two('2m x 30cm')).toEqual([2000, 300]);
    expect(two('40 25')).toEqual([40, 25]);
    expect(two('12')).toEqual([12]);
  });
});
