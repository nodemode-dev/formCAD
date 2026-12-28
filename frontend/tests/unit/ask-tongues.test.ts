import { describe, expect, it } from 'vitest';
import { askTools, learnTools, placeOfTool, USUAL, type Where } from '../../src/ui/ask';
import { PHRASES } from '../../src/ui/ask-phrases';
import { inEnglish, learnTongue, loadTongue } from '../../src/ui/ask-tongues';
import { LANG_CODES, LANG_PARENT } from '../../src/ui/i18n/langs';
import wishes from './ask-wishes-other.json';

const SOLID = /^x:(box|cylinder|sphere|cone|torus|hole|shell|helix|solid|patternrect|mirrorbody|massprop|printcheck)/;
const toolsOf = (where: Where) => learnTools(Object.keys(PHRASES).map((id) => ({ id, label: id.replace(/^(x:|pt-|p16-draw-|tr-|dx-)/, '').replace(/[-:]/g, ' '), more: '', about: '', place: placeOfTool(id, SOLID.test(id) ? 'Part' : '', where) })));

describe('A wish in another language', () => {
  it('has words in every language of the window', async () => {
    for (const code of LANG_CODES) if (code !== 'en') expect((await loadTongue(code, LANG_PARENT[code]))?.forms.size, code).toBeGreaterThan(80);
  });

  it('finds a right tool among the first three', async () => {
    const missed: string[] = [];
    for (const w of wishes) {
      const words = await loadTongue(w.lang), said = words ? inEnglish(words, w.wish) : '';
      const found = askTools(toolsOf(w.where as Where), said, 3, USUAL[w.where as Where]);
      if (!found.some((id) => w.right.includes(id))) missed.push(`${w.lang}: ${w.wish} (${said})`);
    }
    expect(missed).toEqual([]);
  });

  it('reads endings, joined words and text without spaces, and keeps the numbers', () => {
    const de = learnTongue('wall=wand,wände\ndoor=tür\nhow many=wie viele');
    expect(inEnglish(de, 'Wie viele Türen hat die Südwand, 40 mm?')).toBe('how many door wall 40');
    expect(inEnglish(learnTongue('line=線\ndelete=消し'), 'この線を消したい')).toBe('line delete');
    expect(inEnglish(de, 'Guten Morgen')).toBe('');
  });
});
