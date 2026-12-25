import { beforeEach, describe, expect, it } from 'vitest';
import { markNode, SheetInk } from '../../src/p16/review-draw';
import { picks } from '../../src/p16/review-marks';
import { bim, type Json } from '../../src/p16/store';

const mark = (id: string, more: Json = {}): Json => ({ id, set: 'R1', page: 1, kind: 'rect', pts: [[10, 10], [50, 30]], colour: 'red', text: '', author: 'Ann', when: '2026-01-01T10:00:00', status: 'Open', replies: [], ...more });
const layer = (): SVGGElement => document.createElementNS('http://www.w3.org/2000/svg', 'g');
const show = (marks: Json[]): void => { bim.review = { marks, takeoff: { items: [] } }; };

describe('markups on a sheet', () => {
  beforeEach(() => { bim.rsel = null; });

  it('keeps the nodes of unchanged markups and their order when one changes or goes', () => {
    const host = layer(), ink = new SheetInk(host);
    show([mark('K1'), mark('K2'), mark('K3'), mark('K4', { page: 2 })]);
    ink.paint('R1', 1);
    const [a, b, c] = [...host.children];
    expect(host.children.length).toBe(3);
    show([mark('K1'), mark('K2', { colour: 'blue' }), mark('K3')]);
    expect(ink.paint('R1', 1).fresh.length).toBe(1);
    expect(host.children[0]).toBe(a);
    expect(host.children[1]).not.toBe(b);
    expect(host.children[2]).toBe(c);
    expect(ink.paint('R1', 1).changed).toBe(false);
    show([mark('K3'), mark('K1')]);
    ink.paint('R1', 1);
    expect([...host.children]).toEqual([c, a]);
  });

  it('draws line, fill, own colour and separate pen strokes', () => {
    const box = markNode(mark('K1', { colour: '#1a73e8', width: 1.4, fill: 'yellow' }));
    expect(box.style.getPropertyValue('--rv-ink')).toBe('#1a73e8');
    expect(box.style.getPropertyValue('--rv-w')).toBe('1.4px');
    expect(box.classList.contains('has-fill')).toBe(true);
    const pen = markNode(mark('K2', { kind: 'ink', pts: [[0, 0], [1, 1], [5, 5], [6, 6]], cuts: [2] }));
    expect(pen.querySelector('path')?.getAttribute('d')?.match(/M/g)?.length).toBe(2);
  });

  it('shows the count of real replies, not of status changes', () => {
    const n = markNode(mark('K1', { replies: [{ text: 'Status set to Accepted.', status: 'Accepted' }, { text: 'Yes' }, { text: 'No' }] }));
    expect(n.querySelector('.rv-said')?.textContent).toBe('2');
  });

  it('a cloud bulges outwards whichever way round its corners were given', () => {
    const turn = (pts: number[][]): string | undefined => markNode(mark('K1', { kind: 'cloud', pts })).querySelector('path')?.getAttribute('d')?.split(' ')[8];
    expect(turn([[0, 0], [60, 0], [60, 40]])).not.toBe(turn([[60, 40], [60, 0], [0, 0]]));
  });
});

describe('picking', () => {
  it('takes the whole group on that sheet, and a removed markup out', () => {
    show([mark('K1', { group: 'g' }), mark('K2', { group: 'g' }), mark('K3', { group: 'g', page: 2 }), mark('K4')]);
    picks.set(['K1']);
    expect(picks.ids().sort()).toEqual(['K1', 'K2']);
    picks.toggle('K4');
    expect(picks.ids().sort()).toEqual(['K1', 'K2', 'K4']);
    picks.toggle('K2');
    expect(picks.ids()).toEqual(['K4']);
    show([mark('K1')]);
    expect(picks.ids()).toEqual([]);
  });
});
