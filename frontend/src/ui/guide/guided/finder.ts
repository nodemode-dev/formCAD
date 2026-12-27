import { bim } from '../../../p16/store';
import type { CommandMeta } from '../../../io/api';
import { askTools, learnTools, placeOfTool, USUAL, wanted, type Index, type Where } from '../../ask';
import { commands } from '../../commands';
import { docStore } from '../../doc-store';
import { language, t } from '../../i18n';
import { ENGINE_COMMANDS } from '../../menu-spec';
import { WORDS, wordScore } from '../../search-words';

const NOT_A_TOOL = /^(recent-|guide-|agent-|p16-export-ifc$)/;
const AREA: Readonly<Record<string, Where>> = { review: 'review', takeoff: 'takeoff', site: 'site', steel: 'steel' };

/** The kind of work that is open, which decides the tools that come first. */
export function whereNow(): Where {
  if (bim.isBim()) return AREA[bim.area] ?? 'building';
  const kind = docStore.current()?.kind;
  if (kind === 'assembly') return 'assembly';
  return kind === 'part' && !(docStore.current()?.space ?? '').startsWith('sketch:') || commands.get('v3-toggle')?.checked?.() ? 'part' : 'drawing';
}

export interface Names { nameOf: (id: string) => string; metaOf: (id: string) => CommandMeta | undefined; aboutOf: (id: string) => string }

/** Finds tools by their name, by a command, or by a wish in whole sentences. */
export class Finder {
  private index: Index | null = null;
  private known = '';

  constructor(private readonly names: Names) {}

  forget(): void { this.known = ''; }

  private learnt(where: Where): Index {
    const key = `${where} ${language()} ${commands.all().length}`;
    if (this.index && key === this.known) return this.index;
    this.known = key;
    this.index = learnTools(commands.all().filter((c) => !NOT_A_TOOL.test(c.id) && this.names.nameOf(c.id)).map((c) => {
      const m = this.names.metaOf(c.id);
      return { id: c.id, label: this.names.nameOf(c.id), more: `${WORDS[c.id] ?? ''} ${m ? `${m.name} ${m.aliases.join(' ')}` : ''}`, about: this.names.aboutOf(c.id), place: placeOfTool(c.id, c.group ?? '', where) };
    }), language() === 'en');
    return this.index;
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

  find(words: string, most: number): string[] {
    const typed = words.trim();
    if (!typed) return [];
    const where = whereNow(), ix = this.learnt(where), short = typed.split(/\s+/).length <= 2;
    const asked = askTools(ix, typed, most, USUAL[where]), all = short ? [...this.named(typed, where), ...asked] : asked;
    const out: string[] = [], seen = new Set<string>();
    for (const id of all) {
      const name = this.names.nameOf(id);
      if (out.length === most) break;
      if (!seen.has(name)) { seen.add(name); out.push(id); }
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
