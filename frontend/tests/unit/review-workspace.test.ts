import { describe, expect, it } from 'vitest';
import { alignShifts, boxOf, caught, filterMarks, keepOn, pasteShift, read, sortMarks, windowed, wrapWords, type Box } from '../../src/p16/review-math';
import { lengthOf, scaleOf } from '../../src/p16/review-type';

const moved = (boxes: Box[], by: number[][]): Box[] => boxes.map((b, i) => [b[0] + by[i][0], b[1] + by[i][1], b[2] + by[i][0], b[3] + by[i][1]]);

describe('lining markups up', () => {
  const boxes: Box[] = [[10, 10, 30, 20], [50, 40, 60, 70], [100, 5, 140, 15]];
  it('puts edges and centres on one line', () => {
    expect(moved(boxes, alignShifts(boxes, 'left')).map((b) => b[0])).toEqual([10, 10, 10]);
    expect(moved(boxes, alignShifts(boxes, 'right')).map((b) => b[2])).toEqual([140, 140, 140]);
    expect(moved(boxes, alignShifts(boxes, 'bottom')).map((b) => b[3])).toEqual([70, 70, 70]);
    expect(new Set(moved(boxes, alignShifts(boxes, 'middle')).map((b) => (b[1] + b[3]) / 2)).size).toBe(1);
  });
  it('spreads with equal gaps and leaves the outer two where they are', () => {
    const [a, b, c] = moved(boxes, alignShifts(boxes, 'spread-x'));
    expect(a[0]).toBe(10);
    expect(c[2]).toBe(140);
    expect(b[0] - a[2]).toBeCloseTo(c[0] - b[2], 9);
  });
});

describe('moving and pasting stays on the sheet', () => {
  it('stops at the edge', () => { expect(keepOn([10, 10, 40, 30], [-50, 500], [420, 297])).toEqual([-10, 267]); });
  it('pastes at the same place on another sheet, a step aside on the same one, and centred on the pointer', () => {
    const b: Box = [100, 50, 120, 60];
    expect(pasteShift(b, [420, 297], null, false, 0)).toEqual([0, 0]);
    expect(pasteShift(b, [420, 297], null, true, 2)).toEqual([10, 10]);
    expect(pasteShift(b, [420, 297], [200, 200], false, 0)).toEqual([90, 145]);
    expect(pasteShift([700, 50, 800, 90], [420, 297], null, false, 0)).toEqual([-380, 0]);
  });
});

describe('selecting with a frame', () => {
  const line = { kind: 'line', pts: [[0, 0], [100, 100]] }, cloud = { kind: 'cloud', pts: [[100, 100], [20, 20]] };
  it('a frame drawn to the right takes only what lies inside', () => {
    expect(caught(line, [10, 10, 60, 60], false)).toBe(false);
    expect(caught(cloud, [10, 10, 110, 110], false)).toBe(true);
  });
  it('a frame drawn to the left takes what it touches, not what only shares its bounds', () => {
    expect(caught(line, [40, 40, 60, 60], true)).toBe(true);
    expect(caught(line, [60, 0, 100, 40], true)).toBe(false);
    expect(caught(cloud, [40, 40, 60, 60], true)).toBe(false);
    expect(caught(cloud, [90, 40, 120, 60], true)).toBe(true);
  });
});

describe('readings while drawing', () => {
  it('gives length, perimeter, area and angle at the scale of the sheet', () => {
    const r = read([[0, 0], [100, 0], [100, 50], [0, 50]], 100);
    expect(r.length).toBeCloseTo(25000);
    expect(r.perimeter).toBeCloseTo(30000);
    expect(r.area).toBeCloseTo(50);
    expect(read([[10, 0], [0, 0], [0, 10]], 1).angle).toBeCloseTo(90);
    expect(read([[10, 0], [0, 0], [-10, 10]], 1).angle).toBeCloseTo(135);
  });
});

describe('what a person types', () => {
  it('reads lengths in metric and in feet and inches', () => {
    expect([lengthOf('5200'), lengthOf('5.2 m'), lengthOf('5,2m'), lengthOf('520 cm')]).toEqual([5200, 5200, 5200, 5200]);
    expect(lengthOf("16'-5\"")).toBeCloseTo(197 * 25.4);
    expect(lengthOf('5 1/2"')).toBeCloseTo(139.7);
    expect(lengthOf('1/4"')).toBeCloseTo(6.35);
    expect(lengthOf("16'")).toBeCloseTo(4876.8);
    expect([lengthOf(''), lengthOf('wall'), lengthOf('0'), lengthOf('-5')]).toEqual([null, null, null, null]);
  });
  it('reads scales', () => {
    expect([scaleOf('1:50'), scaleOf('100'), scaleOf('1/20'), scaleOf('no')]).toEqual([50, 100, 20, null]);
    expect(scaleOf('1/4"=1\'')).toBeCloseTo(48);
  });
});

describe('the markup list', () => {
  const rows = [
    { id: 'K2', set: 'R1', page: 10, kind: 'cloud', text: 'Fire door', status: 'Completed', author: 'Ann', when: '2026-01-03T10:00:00+01:00' },
    { id: 'K10', set: 'R1', page: 9, kind: 'text', text: 'beam', status: 'Open', author: 'Bo', when: '2026-01-02T10:00:00+01:00', replies: [{ text: 'Raise it 50 mm' }] },
    { id: 'K1', set: 'R2', page: 1, kind: 'arrow', text: '', author: 'Ann', when: '2026-01-01T23:00:00-05:00' },
  ];
  const ids = (list: Array<Record<string, any>>): string[] => list.map((m) => m.id);
  it('sorts by sheet order, number, status and date', () => {
    expect(ids(sortMarks(rows, 'page', false, (s) => (s === 'R1' ? 0 : 1)))).toEqual(['K10', 'K2', 'K1']);
    expect(ids(sortMarks(rows, 'id', false))).toEqual(['K1', 'K2', 'K10']);
    expect(ids(sortMarks(rows, 'status', true))[0]).toBe('K2');
    expect(ids(sortMarks(rows, 'when', false))).toEqual(['K1', 'K10', 'K2']);
  });
  it('filters by words in the text and the replies, and by status with Open as the usual one', () => {
    expect(ids(filterMarks(rows, { words: '50 raise' }))).toEqual(['K10']);
    expect(ids(filterMarks(rows, { status: 'Open' }))).toEqual(['K10', 'K1']);
    expect(ids(filterMarks(rows, { set: 'R1', page: 10 }))).toEqual(['K2']);
  });
  it('draws only the rows in view', () => { expect(windowed(5000, 26, 26000, 260, 4)).toEqual([996, 1014]); });
});

it('wraps words in a text box and keeps typed lines', () => {
  expect(wrapWords('one two three\nfour', 5 * 0.52 * 8, 5)).toEqual(['one two', 'three', 'four']);
  expect(boxOf([[3, 9], [1, 2]])).toEqual([1, 2, 3, 9]);
});
