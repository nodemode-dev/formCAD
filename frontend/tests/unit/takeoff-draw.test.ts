import { afterEach, describe, expect, it } from 'vitest';
import { bim } from '../../src/p16/store';
import { scalesHere, soFar, straight } from '../../src/p16/takeoff-draw';
import { openingsText, readOpenings } from '../../src/p16/takeoff-more';

const sheet = (page: object, units = 'metric'): void => {
  bim.review = { sets: [{ id: 'R1', pages: [{ n: 1, w: 420, h: 297, ...page }] }], takeoff: { items: [], units } };
  bim.rset = 'R1'; bim.rpage = 1;
};
const ROOM = [[10, 10], [110, 10], [110, 60], [10, 60]];

afterEach(() => { bim.review = null; bim.rset = ''; });

describe('what is read while a shape is drawn', () => {
  it('uses the scale of the sheet, of a region, or one each way', () => {
    sheet({ scale: 100, calibrated: 'typed', regions: [{ box: [200, 0, 400, 200], scale: 20 }] });
    expect(soFar('area', ROOM, scalesHere(ROOM))).toBe('50.00 m²');
    const detail = ROOM.map(([x, y]) => [x + 200, y]);
    expect(soFar('area', detail, scalesHere(detail))).toBe('2.00 m²');
    sheet({ scale: 100, calibrated: 'print', scale_xy: { x: 100, y: 120, base: 100, said: 'print' } });
    expect(soFar('area', ROOM, scalesHere(ROOM))).toBe('60.00 m²');
    expect(soFar('length', [[0, 0], [30, 40]], scalesHere([[0, 0]]))).toBe(`${Math.hypot(3, 4.8).toFixed(2)} m`);
  });

  it('says nothing without a scale and speaks feet in a project in feet', () => {
    sheet({});
    expect(soFar('area', ROOM, scalesHere(ROOM))).toBe('');
    sheet({ scale: 48, calibrated: 'x' }, 'imperial');
    expect(soFar('length', [[0, 0], [25.4, 0]], scalesHere([[0, 0]]))).toBe('4.00 ft');
  });

  it('keeps a straight line to the nearest eighth of a turn', () => {
    expect(straight([10, 10], [60, 13])[1]).toBeCloseTo(10, 9);
    const [x, y] = straight([0, 0], [40, 44]);
    expect(x).toBeCloseTo(42, 9);
    expect(y).toBeCloseTo(42, 9);
  });
});

describe('openings typed as text', () => {
  it('reads sizes, units and numbers, and writes them back', () => {
    expect(readOpenings('900x2100x2, 1.2m x 1.2m; 3\'0" x 7\'0"')).toEqual([{ w: '900', h: '2100', n: 2 }, { w: '1.2m', h: '1.2m', n: 1 }, { w: '3\'0"', h: '7\'0"', n: 1 }]);
    expect(readOpenings('')).toEqual([]);
    expect(readOpenings('a door')).toBeNull();
    expect(openingsText([{ w: 900, h: 2100, n: 2 }, { w: 1200, h: 1200, n: 1 }])).toBe('900x2100x2, 1200x1200');
  });
});
