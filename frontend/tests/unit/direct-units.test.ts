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

  it.each<[string, number[] | null]>([
    ['4in x 2-1/2in', [101.6, 63.5]],
    ['2-1/2in x 4in', [63.5, 101.6]],
    ['3-1/4" x 2-1/2"', [82.55, 63.5]],
    ['4in 3in', [101.6, 76.2]],
    ['4 in 3 in', [101.6, 76.2]],
    ["2' 3'", [609.6, 914.4]],
    ["2' 6\" 3' 4\"", [762, 1016]],
    ["5'-6 1/2\" × 2'", [1689.1, 609.6]],
    ['1m 20cm', [1200]],
    ['2 1/2in 4in', [63.5, 101.6]],
    ['12,5 30', [12.5, 30]],
    ['40,25', [40, 25]],
    ['100 x abc', null],
    ['40x', null],
    ['40 x 30 x 20', null],
    ['40 25 30', null],
    ['4in 3', null],
    ['4 x 3in', null],
  ])('%s is read as it is meant or refused', (text, sizes) => {
    const got = two(text);
    if (!sizes) { expect(got).toBeNull(); return; }
    expect(got).toHaveLength(sizes.length);
    sizes.forEach((v, i) => expect(got?.[i]).toBeCloseTo(v, 9));
  });

  it('refuses a pull distance made of two of the same unit and reads whole and fraction with a hyphen', () => {
    expect(measure('4in 3in', 1)).toBeNull();
    expect(measure('1in 2ft', 1)).toBeNull();
    expect(measure('-2-1/2in', 1)).toBeCloseTo(-63.5, 9);
    expect(measure('2 - 1/2"', 25.4)).toBeCloseTo(2.5, 9);
    expect(measure('1-1/0in', 1)).toBeNull();
  });
});
