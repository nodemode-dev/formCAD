import { bim } from '../../../p16/store';
import type { CommandMeta } from '../../../io/api';
import { askTools, learnTools, placeOfTool, USUAL, wanted, type Index, type Where } from '../../ask';
import { inEnglish, loadTongue, type Tongue } from '../../ask-tongues';
import { commands } from '../../commands';
import { docStore } from '../../doc-store';
import { language, t } from '../../i18n';
import { LANG_CODES, LANG_PARENT } from '../../i18n/langs';
import { ENGINE_COMMANDS } from '../../menu-spec';
import { WORDS, wordScore } from '../../search-words';
import { TOOL_SETS } from '../../tool-sets';

const NOT_A_TOOL = /^(recent-|guide-|agent-|p16-export-ifc$)/;
const AREA: Readonly<Record<string, Where>> = { review: 'review', takeoff: 'takeoff', site: 'site', steel: 'steel' };
const BAR: Readonly<Partial<Record<Where, string>>> = { drawing: 'drafting', part: 'part', assembly: 'assembly', building: 'bim' };

/** The language of the browser as the window names it: somebody may leave the window in English and still ask in their own words. */
const tongueOf = (said: string): string => LANG_CODES.find((c) => c.toLowerCase() === said.toLowerCase()) ?? LANG_CODES.find((c) => c.split('-')[0] === said.split('-')[0].toLowerCase()) ?? '';

/** The kind of work that is open, which decides the tools that come first. */
export function whereNow(): Where {
  if (bim.isBim()) return AREA[bim.area] ?? 'building';
  const kind = docStore.current()?.kind;
  if (kind === 'assembly') return 'assembly';
  return kind === 'part' && !(docStore.current()?.space ?? '').startsWith('sketch:') || commands.get('v3-toggle')?.checked?.() ? 'part' : 'drawing';
}

export interface Names { nameOf: (id: string) => string; metaOf: (id: string) => CommandMeta | undefined; aboutOf: (id: string) => string; englishOf: (id: string) => { label: string; about: string }; learnt: () => void }

/** Finds tools by their name, by a command, or by a wish in whole sentences. */
export class Finder {
  private index: Index | null = null;
  private known = '';
  private english: { key: string; ix: Index } | null = null;
  private tongue: { code: string; words: Tongue | null } | null = null;

  constructor(private readonly names: Names) {}

  forget(): void { this.known = ''; this.english = null; }

  private learnt(where: Where): Index {
    const key = `${where} ${language()} ${commands.all().length}`;
    if (this.index && key === this.known) return this.index;
    this.known = key;
    this.index = this.indexOf(where, (id) => ({ label: this.names.nameOf(id), about: this.names.aboutOf(id) }), language() === 'en');
    return this.index;
  }

  private indexOf(where: Where, said: (id: string) => { label: string; about: string }, english: boolean): Index {
    return learnTools(commands.all().filter((c) => !NOT_A_TOOL.test(c.id) && this.names.nameOf(c.id)).map((c) => {
      const m = this.names.metaOf(c.id);
      return { id: c.id, ...said(c.id), more: `${WORDS[c.id] ?? ''} ${m ? `${m.name} ${m.aliases.join(' ')}` : ''}`, place: placeOfTool(c.id, c.group ?? '', where) };
    }), english);
  }

  /** A wish in another language is read word for word in English too, where the ways to say things are known. Those tools and the ones its own words name take turns. */
  private spoken(typed: string, where: Where, most: number, own: string[]): string[] {
    const code = language() === 'en' ? tongueOf(navigator.language) : language();
    if (!code || code === 'en' || language() === 'en' && own.length > 1) return own;
    if (this.tongue?.code !== code) {
      const tongue = this.tongue = { code, words: null as Tongue | null };
      void loadTongue(code, LANG_PARENT[code]).then((w) => { tongue.words = w; if (w) this.names.learnt(); }).catch(() => undefined);
    }
    const said = this.tongue.words ? inEnglish(this.tongue.words, typed) : '';
    if (!said) return own;
    const key = `${where} ${commands.all().length}`;
    if (this.english?.key !== key) this.english = { key, ix: this.indexOf(where, (id) => this.names.englishOf(id), true) };
    const found = askTools(this.english.ix, said, most, USUAL[where]);
    if (own.length && !/\s/.test(typed)) return [...own, ...found];
    return found.flatMap((id, i) => (i && own[i - 1] ? [own[i - 1], id] : [id])).concat(own);
  }

  /** One or two words may be the name of a tool or of a command: such a tool comes before those that only fit the sense. */
  private named(typed: string, where: Where): string[] {
    const low = typed.toLowerCase(), hits: Array<[string, number]> = [];
    for (const c of commands.all()) {
      const label = this.names.nameOf(c.id);
      if (!label || NOT_A_TOOL.test(c.id)) continue;
      const m = this.names.metaOf(c.id), option = !!ENGINE_COMMANDS.get(c.id)?.option, other = WORDS[c.id] ?? '';
      const exact = m && !option && [m.name, ...m.aliases].some((n) => n.toLowerCase() === low), word = wordScore(typed, label, `${t(c.group ?? '')} ${other}`);
      const score = exact ? 1000 : word !== null && word >= 700 ? word : 0;
      if (score) hits.push([c.id, score * placeOfTool(c.id, c.group ?? '', where) * (commands.enabled(c) ? 1 : 0.8)]);
    }
    return hits.filter(([, v]) => v >= 400).sort((a, b) => b[1] - a[1]).map(([id]) => id);
  }

  /** Of several tools with one name, the one on the tool bar of the open kind of work. */
  private own(where: Where): Map<string, string> {
    const bar = (TOOL_SETS[BAR[where] ?? ''] ?? []).flatMap((g) => g.first);
    return new Map(bar.filter((id) => commands.get(id)).map((id) => [this.names.nameOf(id), id]));
  }

  find(words: string, most: number): string[] {
    const typed = words.trim();
    if (!typed) return [];
    const where = whereNow(), ix = this.learnt(where), short = typed.split(/\s+/).length <= 2;
    const asked = this.spoken(typed, where, most, askTools(ix, typed, most, USUAL[where])), all = short ? [...this.named(typed, where), ...asked] : asked;
    const own = this.own(where), out: string[] = [], seen = new Set<string>();
    for (const id of all) {
      const name = this.names.nameOf(id);
      if (out.length === most) break;
      if (!seen.has(name)) { seen.add(name); out.push(own.get(name) ?? id); }
    }
    return out;
  }

  /** Whether the words say anything a tool could be found by. */
  says(words: string): boolean { return wanted(words).length > 0; }
}

/** What a person new to it does first in each kind of work. */
export const START: Readonly<Record<Where, readonly string[]>> = {
  drawing: ['x:line', 'x:rectang', 'x:circle', 'x:mtext', 'x:dimlinear', 'x:trim'],
  part: ['dx-rect', 'dx-push', 'pt-fillet', 'pt-hole', 'pt-shell', 'pt-mass'],
  assembly: ['u8-asm-insert', 'u8-asm-matedrag', 'u8-check-panel', 'u8-bom-panel'],
  building: ['p16-draw-wallbox', 'p16-draw-door', 'p16-draw-window', 'p16-draw-roof', 'p16-draw-room', 'dock-panel-bimsheets'],
  review: ['tr-text', 'tr-cloud', 'tr-arrow', 'tr-scale', 'tr-dimension', 'tr-save-pdf'],
  takeoff: ['tr-scale', 'tr-length', 'tr-surface', 'tr-count', 'tr-prices', 'tr-export-takeoff'],
  site: ['tr-survey', 'tr-ground', 'tr-roads', 'tr-land', 'tr-water'],
  steel: ['tr-gridline', 'tr-column', 'tr-beam', 'tr-joints', 'tr-shop'],
};
