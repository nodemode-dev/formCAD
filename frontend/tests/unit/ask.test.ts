import { describe, expect, it } from 'vitest';
import { askTools, learnTools, placeOfTool, USUAL, wanted, type Index, type Where } from '../../src/ui/ask';
import { PHRASES } from '../../src/ui/ask-phrases';
import wishes from './ask-wishes.json';

const SOLID = /^x:(box|cylinder|sphere|cone|torus|hole|shell|helix|solid|patternrect|mirrorbody|massprop|printcheck)/;
const indexes = new Map<Where, Index>();
const toolsOf = (where: Where): Index => {
  let ix = indexes.get(where);
  if (!ix) indexes.set(where, ix = learnTools(Object.keys(PHRASES).map((id) => ({ id, label: id.replace(/^(x:|pt-|p16-draw-|tr-|dx-)/, '').replace(/[-:]/g, ' '), more: '', about: '', place: placeOfTool(id, SOLID.test(id) ? 'Part' : id.startsWith('tr-') ? 'Review' : '', where) }))));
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

  it('reads a word with a wrong letter, but leaves short words that no tool knows alone', () => {
    expect(three('drawing', 'drwa a cricle')).toContain('x:circle');
    expect(three('drawing', 'a rectangel')).toContain('x:rectang');
    expect(three('drawing', 'an elipse')).toContain('x:ellipse');
    expect(three('building', 'a wndow')).toContain('p16-draw-window');
    expect(three('drawing', 'a dimensoin')).toContain('x:dimlinear');
    expect(three('drawing', 'mesurement of this side').some((id) => /dim|dist|measure/.test(id))).toBe(true);
    expect(three('drawing', 'delet a line')[0]).toBe('x:erase');
    expect(three('part', 'a slit for a coin')).not.toContain('x:join');
  });

  it('leads to the tool that takes text out of a PDF, not only covers it', () => {
    for (const wish of ['black out the phone number', 'remove the salary for good', 'hide a name before I send it', 'nobody should be able to read the address']) expect(three('review', wish)[0], wish).toBe('tr-redact');
    expect(three('review', 'remove this mark')).not.toContain('tr-redact');
  });

  it('reads sizes that stand for each other as a scale, and page numbers as a page', () => {
    expect(three('takeoff', '1 cm on this sheet is really 1 metre')).toContain('tr-scale');
    expect(three('review', 'get straight to number 17')).toContain('tr-goto');
    expect(three('review', 'zoom in closer')[0]).toBe('tr-zoom-in');
    expect(three('takeoff', 'how many cubic metres of concrete')).toContain('tr-volume');
  });

  it('understands what somebody does not want any more', () => {
    expect(three('drawing', 'I no longer want the small circle')).toContain('x:erase');
    expect(three('building', 'put a door in the inner wall')[0]).toBe('p16-draw-door');
    expect(three('drawing', 'write the length of one side')[0]).toMatch(/dim/);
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
