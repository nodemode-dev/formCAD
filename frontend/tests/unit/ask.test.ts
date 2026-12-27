import { describe, expect, it } from 'vitest';
import { askTools, learnTools, placeOfTool, USUAL, wanted, type Index, type Where } from '../../src/ui/ask';
import { PHRASES } from '../../src/ui/ask-phrases';
import wishes from './ask-wishes.json';

const SOLID = /^x:(box|cylinder|sphere|cone|torus|hole|shell|helix|solid|patternrect|mirrorbody|massprop|printcheck)/;
const indexes = new Map<Where, Index>();
const toolsOf = (where: Where): Index => {
  let ix = indexes.get(where);
  if (!ix) indexes.set(where, ix = learnTools(Object.keys(PHRASES).map((id) => ({ id, label: id.replace(/^(x:|pt-|p16-draw-|tr-|dx-)/, '').replace(/[-:]/g, ' '), more: '', about: '', place: placeOfTool(id, SOLID.test(id) ? 'Part' : '', where) }))));
  return ix;
};
const three = (where: Where, wish: string): string[] => askTools(toolsOf(where), wish, 3, USUAL[where]);

describe('A wish in whole sentences', () => {
  it('finds a right tool among the first three', () => {
    const missed = wishes.filter((w) => !three(w.where as Where, w.wish).some((id) => w.right.includes(id)));
    expect(missed.map((w) => w.wish)).toEqual([]);
  });

  it('looks up every step of a longer wish', () => {
    const found = askTools(toolsOf('drawing'), 'draw a circle, then write the size next to it and print it', 6);
    expect(found).toContain('x:circle');
    expect(found).toContain('x:plot');
  });

  it('gives no tool twice and no more than were asked for', () => {
    for (const w of wishes) {
      const found = askTools(toolsOf(w.where as Where), w.wish, 5, USUAL[w.where as Where]);
      expect(found.length).toBeLessThanOrEqual(5);
      expect(new Set(found).size).toBe(found.length);
    }
  });

  it('keeps the tools of the open kind of work in front', () => {
    expect(three('building', 'a window')[0]).toBe('p16-draw-window');
    expect(three('part', 'make a hole')).toContain('pt-hole');
    expect(three('takeoff', 'count the windows')).toContain('tr-count');
  });

  it('has nothing to say to words without a meaning', () => {
    expect(wanted('can you please do it for me')).toEqual([]);
    expect(askTools(toolsOf('drawing'), '', 3)).toEqual([]);
  });

  it('compares the beginnings of words in other languages', () => {
    const ix = learnTools([{ id: 'a', label: 'Kreis', more: '', about: 'Zeichnet einen Kreis.', place: 1 }, { id: 'b', label: 'Abrunden', more: '', about: 'Rundet eine Ecke zwischen zwei Linien ab.', place: 1 }], false);
    expect(askTools(ix, 'ich brauche Kreise', 1)).toEqual(['a']);
    expect(askTools(ix, 'bitte diese Ecke abrunden', 1)).toEqual(['b']);
  });
});
