import { describe, expect, it } from 'vitest';
import { isLengthKey, lengthOf, placeOf, placeWords, sidesOf, typedLabel } from '../../src/p16/lengths';
import { numberCtl } from '../../src/p16/kit';

const FOOT = 304.8, INCH = 25.4;

describe('lengths typed for a building', () => {
  it.each([
    ["20'6\"", 20 * FOOT + 6 * INCH], ["20' 6\"", 20 * FOOT + 6 * INCH], ["20'-6 1/2\"", 20 * FOOT + 6.5 * INCH], ["20'6", 20 * FOOT + 6 * INCH], ["20'", 20 * FOOT], ['8 1/2"', 8.5 * INCH],
    ['20’6”', 20 * FOOT + 6 * INCH], ["20'6''", 20 * FOOT + 6 * INCH], ['20 ft 6 in', 20 * FOOT + 6 * INCH], ['6.25 m', 6250], ['6,25m', 6250], ['6250', 6250], ['6250 mm', 6250],
  ])('reads %s', (text, mm) => { expect(lengthOf(text)).toBeCloseTo(mm, 6); });

  it('does not guess at what cannot be read', () => {
    for (const x of ['', "20'x", "20'6/", 'abc', '1.2.3']) expect(lengthOf(x)).toBeNull();
  });

  it('takes every key of a length once a digit is there, and none before', () => {
    let typed = '';
    for (const k of "20' 6 1/2\"") { expect(isLengthKey(k, typed)).toBe(true); typed += k; }
    for (const k of ["'", '"', 'm', ' ', '-', '/']) expect(isLengthKey(k, '')).toBe(false);
  });

  it('says in millimetres what feet and inches come to', () => {
    expect(typedLabel("20'6\"")).toContain('= 6248.4 mm');
    expect(typedLabel('5000')).toBe('5000 mm · Enter to place');
  });

  it('tells a comma between two sides from one before decimals', () => {
    for (const [text, sides] of [['7300,5100', [7300, 5100]], ['7 m,4 m', [7000, 4000]], ['7,2 m,4,1 m', [7200, 4100]], ["20',13'", [6096, 3962.4]], ['7300,5100 mm', [7300, 5100]]] as const) expect(sidesOf(text)).toEqual(sides);
    expect(sidesOf('7,2 m')).toBeNull();
    expect(typedLabel('7,2 m', true)).toContain('= 7200 mm');
  });

  it('shows a typed place as X and Y, so that nobody takes it for a length with a comma', () => {
    expect(['4250,5', '@-300,0', '4250,'].map(placeWords)).toEqual(['X 4250 · Y 5', '@ X -300 · Y 0', '4250,']);
  });

  it('takes other signs between two sizes, and a place by length and angle', () => {
    for (const text of ['6000;4000', '6000x4000', '6 m × 4 m', '6,0 m x 4,0 m']) expect(sidesOf(text)).toEqual([6000, 4000]);
    expect(typedLabel('6000x4000', true)).toContain('6000 x 4000 mm');
    expect(sidesOf('6000x')).toBeNull();
    expect(placeOf('@5000<90')).toEqual({ x: 0, y: 5000, by: true });
    expect(placeOf('4250,5;3000')).toEqual({ x: 4250.5, y: 3000, by: false });
    expect(['@5000<', '5000<90', '@<90'].map(placeOf)).toEqual([null, null, null]);
    for (const k of [';', 'x', '<']) expect([isLengthKey(k, '6'), isLengthKey(k, '')]).toEqual([true, false]);
  });

  it('reads feet and inches in a field for millimetres or metres and shows the number it took', () => {
    const type = (label: string, text: string): [number | null, string, number | null] => {
      let told: number | null = null;
      const c = numberCtl(label, 1, () => { told = c.get(); });
      (c.input as HTMLInputElement).value = text;
      c.input.dispatchEvent(new Event('change'));
      return [c.get(), (c.input as HTMLInputElement).value, told];
    };
    expect(type('Height (mm)', "10'")).toEqual([3048, '3048', 3048]);
    expect(type('Station (m)', "10'")).toEqual([3.048, '3.048', 3.048]);
    expect(type('Level (mm)', '-1500')).toEqual([-1500, '-1500', -1500]);
    expect(type('Rows', "10'")[0]).toBeNull();
  });
});
