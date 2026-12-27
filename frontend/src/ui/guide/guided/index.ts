import { onShellMounted } from '../../../app';
import { api, type CommandLineState, type CommandMeta } from '../../../io/api';
import { commands, type Command } from '../../commands';
import { docStore } from '../../doc-store';
import { el, patchList, q, setClass, setHidden, setHtml, setText, setTitle } from '../../dom';
import { message, onLanguage, onMessages, promptText, t } from '../../i18n';
import { icon } from '../../icons';
import { buildMenus, ENGINE_COMMANDS } from '../../menu-spec';
import { loadPrefs, updatePrefs } from '../../prefs';
import { WORDS, wordScore } from '../../search-words';
import { toast } from '../../toast';
import { toolIcon } from '../../tool-icons';
import { findTool } from '../find-tool';
import { nextStep, placeOf, REGIONS, type GuidedMode, type Region } from './words';

const FOUND = 5;
const REST = 140;
const RING_TIME = 5000;
const SHOWN_TIME = 15000;
const SAID = 400;
const HOVER = '[data-tool], [data-item], [data-cmd]';

interface Row { id: string; label: string; place: string }
interface Note { text: string; title: string }
export interface GuideAsk { what?: string; words?: string; command?: string; part?: string; text?: string }

const bare = (s: string): string => s.replace(/\.\.\.$/, '');
const onScreen = (n: Element | null): n is HTMLElement => { if (!(n instanceof HTMLElement)) return false; const r = n.getBoundingClientRect(); return r.width > 0 && r.height > 0; };

/** A small card that stays while a person works: what a tool does, what comes next, and where things are. */
class Guided {
  private readonly root = el<HTMLElement>(
    '<section class="cv-guided" role="complementary" hidden>' +
    `<header class="cv-guide-head"><span class="cv-guided-mark" aria-hidden="true">${icon('bulbOn', 14)}</span><span class="cv-guide-name"></span><span class="cv-guide-count"></span><button class="cv-icon-btn cv-guided-fold" type="button" aria-expanded="true">${icon('chevronDown', 14)}</button><button class="cv-icon-btn cv-guided-off" type="button">${icon('close', 14)}</button></header>` +
    `<div class="cv-guided-body"><label class="cv-guided-search">${icon('search', 14)}<input class="cv-input" type="search" spellcheck="false" autocomplete="off"></label>` +
    '<div class="cv-guided-now" aria-live="polite"><h2 class="cv-guided-title"></h2><p class="cv-guided-text"></p><p class="cv-guided-hint"></p><div class="cv-guided-list" role="list"></div></div>' +
    '<dl class="cv-guided-facts"><dt></dt><dd class="cv-guided-type"></dd><dt></dt><dd class="cv-guided-place"></dd><dt></dt><dd class="cv-guided-keys"></dd></dl>' +
    '<footer class="cv-guide-foot"><button class="cv-btn cv-btn-ghost cv-guided-left" type="button"></button><button class="cv-btn cv-guided-right" type="button"></button></footer></div></section>');
  private readonly ring = el<HTMLElement>('<div class="cv-guided-ring" aria-hidden="true" hidden></div>');
  private readonly input = q<HTMLInputElement>(this.root, 'input');
  private mode: GuidedMode = 'off';
  private meta = new Map<string, CommandMeta>();
  private asked = false;
  private state: CommandLineState | null = null;
  private tool = '';
  private folded = false;
  private round: Region[] = [];
  private at = -1;
  private rest = 0;
  private note: Note | null = null;
  private ringTimer = 0;
  private ringed: HTMLElement | null = null;

  constructor(stage: HTMLElement) {
    stage.append(this.root);
    document.body.append(this.ring);
    this.click('.cv-guided-fold', () => { this.folded = !this.folded; this.paint(); });
    this.click('.cv-guided-off', () => { this.note = null; this.at = -1; this.unring(); if (this.mode === 'off') { this.tool = ''; this.paint(); return; } updatePrefs({ guided: 'off' }); toast(t('Guided is off. The Help menu and Preferences turn it on again.')); });
    this.click('.cv-guided-left', () => { if (this.at >= 0) this.walk(this.at - 1); else this.start(); });
    this.click('.cv-guided-right', () => { if (this.at >= 0) this.walk(this.at + 1); else this.point(this.subject()); });
    q(this.root, '.cv-guided-list').addEventListener('click', (e) => {
      const row = (e.target as Element).closest<HTMLElement>('[data-found]');
      if (row) this.choose(row.dataset.found ?? '');
    });
    this.input.addEventListener('input', () => { this.at = -1; this.note = null; this.unring(); this.paint(); });
    this.input.addEventListener('keydown', (e) => {
      e.stopPropagation();
      const rows = this.rows();
      if (e.key === 'Enter' && this.input.value.trim() && rows[0]) this.choose(rows[0].id);
      else if (e.key === 'ArrowDown') { e.preventDefault(); this.root.querySelector<HTMLElement>('[data-found]')?.focus(); }
      else if (e.key === 'Escape') { this.input.value = ''; this.input.blur(); this.paint(); }
    });
    document.addEventListener('pointerover', (e) => this.over(e.target), { passive: true });
    document.addEventListener('focusin', (e) => this.over(e.target));
    for (const name of ['formcad:command-state', 'formcad:cmdline-applied']) {
      document.addEventListener(name, (e) => {
        const d = (e as CustomEvent<{ doc?: string; state?: CommandLineState }>).detail;
        if (!d?.state || d.doc && d.doc !== docStore.activeId) return;
        if (d.state.active && (!this.state?.active || d.state.command !== this.state.command)) { window.clearTimeout(this.rest); this.tool = ''; }
        this.state = d.state;
        if (this.mode !== 'off' || this.note) this.paint();
      });
    }
    window.addEventListener('resize', () => this.placeRing());
    docStore.onChange(() => { if (!docStore.current()) { this.state = null; this.at = -1; this.unring(); } this.paint(); });
    document.addEventListener('formcad:prefs-changed', () => this.follow());
    new MutationObserver(() => this.paint()).observe(document.querySelector('.cv-app') ?? stage, { attributes: true, attributeFilter: ['data-workspace'] });
    onLanguage(() => this.paint());
    onMessages(() => this.paint());
    this.follow();
  }

  /** The round through the window. The card shows for it also when Guided is off, and goes with it. */
  start(): void {
    this.note = null;
    this.folded = false;
    this.input.value = '';
    this.round = REGIONS.filter((r) => onScreen(document.querySelector(r.at)));
    this.walk(0);
  }

  private click(sel: string, fn: () => void): void { q(this.root, sel).addEventListener('click', fn); }

  private follow(): void {
    const mode = loadPrefs().guided;
    if (mode === this.mode) return;
    this.mode = mode;
    this.at = -1;
    this.unring();
    if (mode !== 'off') void this.learn();
    this.paint();
  }

  private async learn(): Promise<void> {
    if (this.asked) return;
    this.asked = true;
    try { this.meta = new Map((await api.commands()).commands.map((c) => [c.name.toLowerCase(), c])); this.paint(); } catch { this.asked = false; }
  }

  /** What an agent may do for a person here: find, point, explain and lead round. It changes no setting and starts no command. */
  async ask(e: GuideAsk): Promise<Record<string, unknown>> {
    if (!this.asked) await this.learn();
    const what = e.what ?? 'find', text = (e.text ?? '').trim().slice(0, SAID);
    if (what === 'find') return { found: this.find(e.words ?? '', 8).map((id) => this.told(id)) };
    if (what === 'clear') { this.note = null; this.at = -1; this.tool = ''; this.unring(); this.paint(); return { cleared: true }; }
    if (!docStore.current()) throw new Error('The window shows the start page. Open or start a document first.');
    this.folded = false;
    this.input.value = '';
    if (what === 'round') { this.start(); return { round: this.round.map((x) => x.title) }; }
    this.at = -1;
    if (what === 'say') { if (!text) throw new Error('say needs text.'); this.tool = ''; this.unring(); this.note = { text, title: '' }; this.paint(); return { said: text }; }
    if (what !== 'show') throw new Error('what is one of find, show, say, round, clear.');
    if (e.part) {
      const part = REGIONS.find((x) => x.title.toLowerCase() === e.part?.toLowerCase()), node = part ? document.querySelector<HTMLElement>(part.at) : null;
      if (!part || !onScreen(node)) throw new Error(`part is one of ${REGIONS.filter((x) => onScreen(document.querySelector(x.at))).map((x) => x.title).join(', ')}.`);
      this.tool = '';
      this.note = { text: text || t(part.text), title: t(part.title) };
      this.setRing(node, SHOWN_TIME);
      this.paint();
      return { shown: part.title, on_screen: true };
    }
    const name = (e.command ?? '').trim(), low = name.toLowerCase();
    const id = [name, `x:${low}`, low].find((x) => !!commands.get(x)) ?? this.find(e.words || name, 1)[0];
    if (!id) throw new Error('Nothing in the window fits these words. Try find with other words.');
    this.tool = id;
    this.note = { text: text || this.about(id, commands.get(id)), title: this.nameOf(id) };
    this.point(id, SHOWN_TIME);
    this.paint();
    return { shown: this.told(id), on_screen: !!this.ringed };
  }

  private told(id: string): Record<string, unknown> {
    const c = commands.get(id);
    return { command: id, name: this.nameOf(id), does: this.about(id, c), menu: this.place(id), type: this.typed(id), keys: c ? commands.keyLabel(c) : '', possible_now: !!c && commands.enabled(c) };
  }

  private over(target: EventTarget | null): void {
    if (this.mode === 'off' || this.at >= 0 || !(target instanceof Element)) return;
    const node = target.closest<HTMLElement>(HOVER);
    window.clearTimeout(this.rest);
    if (!node) {
      if (this.state?.active && this.tool && !target.closest('.cv-guided')) this.rest = window.setTimeout(() => { this.tool = ''; this.paint(); }, REST);
      return;
    }
    if (node.closest('.cv-guided, .cv-guide, .cv-home')) return;
    const id = node.dataset.tool ?? node.dataset.item ?? node.dataset.cmd ?? '';
    if (!commands.get(id) || id === this.tool) return;
    this.rest = window.setTimeout(() => { this.note = null; this.tool = id; this.input.value = ''; this.paint(); }, REST);
  }

  private walk(to: number): void {
    if (to < 0 || to >= this.round.length) { this.at = -1; this.unring(); this.paint(); return; }
    this.at = to;
    this.setRing(document.querySelector<HTMLElement>(this.round[to].at), 0);
    this.paint();
  }

  private choose(id: string): void {
    this.note = null;
    this.tool = id;
    this.input.value = '';
    this.paint();
    this.point(id);
  }

  /** Marks the button of a command; when no button is in sight, the menu that holds it. */
  private point(id: string, time = RING_TIME): void {
    if (!id) return;
    const button = findTool(id);
    const top = placeOf(this.menus(), id)[0];
    const menu = top ? Array.from(document.querySelectorAll<HTMLElement>('.cv-menubar button')).find((b) => (b.textContent ?? '').trim() === t(top)) ?? null : null;
    const node = onScreen(button) ? button : onScreen(menu) ? menu : null;
    node?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    this.setRing(node, time);
  }

  private setRing(node: HTMLElement | null, time: number): void {
    window.clearTimeout(this.ringTimer);
    this.ringed = node;
    setHidden(this.ring, !node);
    this.placeRing();
    if (node && time) this.ringTimer = window.setTimeout(() => this.unring(), time);
  }

  private unring(): void { this.setRing(null, 0); }

  private placeRing(): void {
    if (!this.ringed) return;
    const r = this.ringed.getBoundingClientRect(), st = this.ring.style;
    st.transform = `translate(${Math.round(r.left)}px, ${Math.round(r.top)}px)`;
    st.width = `${Math.round(r.width)}px`;
    st.height = `${Math.round(r.height)}px`;
  }

  private menus(): ReturnType<typeof buildMenus> { return buildMenus(() => 0); }

  /** What the card is about: the tool a person looked at last, else the command that runs. */
  private subject(): string {
    if (this.tool) return this.tool;
    const name = this.state?.active ? (this.state.command ?? '').toLowerCase() : '';
    return name && commands.get(`x:${name}`) ? `x:${name}` : '';
  }

  private nameOf(id: string): string { const c = commands.get(id); return c ? bare(t(commands.label(c))) : ''; }

  private metaOf(id: string): CommandMeta | undefined { const e = ENGINE_COMMANDS.get(id); return e && this.meta.get(e.name); }

  private about(id: string, c: Command | undefined): string {
    const m = this.metaOf(id);
    return m?.description ? message(m.description) : c?.description ? t(c.description) : '';
  }

  private place(id: string): string { return placeOf(this.menus(), id).map((x) => t(x)).join(' > '); }

  private rows(): Row[] {
    const words = this.input.value.trim();
    if (!words) {
      if (this.subject() || this.state?.active) return [];
      const seen: string[] = [];
      for (const g of document.querySelectorAll<HTMLElement>('.cv-ts:not([hidden]) .cv-ts-group')) {
        const first = g.querySelector<HTMLElement>('[data-tool]')?.dataset.tool;
        if (first && !seen.includes(first)) seen.push(first);
      }
      return seen.slice(0, FOUND).map((id) => ({ id, label: this.nameOf(id), place: this.mode === 'expert' ? this.typed(id) : '' }));
    }
    return this.find(words, FOUND).map((id) => ({ id, label: this.nameOf(id), place: this.place(id) }));
  }

  /** The commands that fit plain words, the best first; one for each name. */
  private find(words: string, most: number): string[] {
    if (!words.trim()) return [];
    const hits: Array<{ id: string; score: number }> = [];
    for (const c of commands.all()) {
      const m = this.metaOf(c.id), label = this.nameOf(c.id);
      if (!label) continue;
      const score = wordScore(words, label, `${t(c.group ?? '')} ${WORDS[c.id] ?? ''} ${m ? `${m.name} ${m.aliases.join(' ')}` : ''}`);
      if (score !== null) hits.push({ id: c.id, score: score + (m && [m.name, ...m.aliases].some((n) => n.toLowerCase() === words.toLowerCase()) ? 1000 : 0) - (commands.enabled(c) ? 0 : 45) });
    }
    hits.sort((a, b) => b.score - a.score);
    const names = new Set<string>(), out: string[] = [];
    for (const { id } of hits) {
      if (out.length === most) break;
      const name = this.nameOf(id);
      if (!names.has(name)) { names.add(name); out.push(id); }
    }
    return out;
  }

  private typed(id: string): string {
    const m = this.metaOf(id);
    return m ? [m.name, ...m.aliases.slice(0, 2)].map((x) => x.toUpperCase()).join(', ') : '';
  }

  private paint(): void {
    const note = this.note;
    const on = (this.mode !== 'off' || !!note || this.at >= 0) && !!docStore.current();
    setHidden(this.root, !on);
    if (!on) { if (this.ringed) this.unring(); return; }
    const region = this.at >= 0 ? this.round[this.at] : null;
    const words = this.input.value.trim(), id = region || words ? '' : this.subject(), c = commands.get(id);
    const live = !region && !words && !note && !!this.state?.active && !this.tool;
    const kind = docStore.current()?.kind ?? '';
    setClass(this.root, 'is-folded', this.folded);
    setClass(this.root, 'is-expert', this.mode === 'expert');
    setClass(this.root, 'is-aside', kind === 'part' || kind === 'assembly');
    this.root.setAttribute('aria-label', t('Guided'));
    setText(q(this.root, '.cv-guide-name'), t('Guided'));
    setText(q(this.root, '.cv-guide-count'), region ? `${this.at + 1} / ${this.round.length}` : '');
    const ask = t('What do you want to do?');
    if (this.input.placeholder !== ask) { this.input.placeholder = ask; this.input.setAttribute('aria-label', ask); }
    const rows = region || note ? [] : this.rows();
    const title = note ? note.title : region ? t(region.title) : words ? '' : c ? this.nameOf(id) : live ? (this.state?.command ?? '').toUpperCase() : '';
    const wants = live ? promptText(this.state?.prompt ?? '') : '';
    const text = note ? note.text : region ? t(region.text) : words ? (rows.length ? '' : t('Nothing found. Try another word.'))
      : live ? wants : c ? this.about(id, c) : t('Point at a tool to see what it does, or start with one of these.');
    setText(q(this.root, '.cv-guided-title'), title);
    setText(q(this.root, '.cv-guided-text'), text);
    setText(q(this.root, '.cv-guided-hint'), note ? t('An agent shows you this.') : live && this.mode === 'new' ? `${t(nextStep(this.state?.kind))} ${t('Esc stops the command.')}` : '');
    patchList(q(this.root, '.cv-guided-list'), rows, {
      key: (r) => r.id,
      create: () => el('<button class="cv-guided-row" type="button" role="listitem"><span class="cv-guided-icon" aria-hidden="true"></span><b></b><small></small></button>'),
      update: (n, r: Row) => {
        n.dataset.found = r.id;
        const ic = toolIcon(commands, r.id);
        setHtml(q(n, '.cv-guided-icon'), icon(ic, 16), ic);
        setText(q(n, 'b'), r.label);
        setText(q(n, 'small'), r.place);
        setTitle(n, r.place);
      },
    });
    const heads = this.root.querySelectorAll<HTMLElement>('.cv-guided-facts dt');
    const facts = [['Type', '.cv-guided-type', id ? this.typed(id) : ''], ['Menu', '.cv-guided-place', id ? this.place(id) : ''], ['Keys', '.cv-guided-keys', c ? commands.keyLabel(c) : '']] as const;
    facts.forEach(([name, at, fact], i) => { setText(heads[i], fact ? t(name) : ''); setText(q(this.root, at), fact); });
    const left = q<HTMLButtonElement>(this.root, '.cv-guided-left'), right = q<HTMLButtonElement>(this.root, '.cv-guided-right');
    setText(left, region ? t('Back') : t('Show me around'));
    left.style.visibility = region && this.at === 0 ? 'hidden' : '';
    setText(right, region ? t(this.at === this.round.length - 1 ? 'Done' : 'Next') : t('Show me where'));
    right.style.visibility = region || id ? '' : 'hidden';
    const fold = q(this.root, '.cv-guided-fold');
    fold.setAttribute('aria-expanded', String(!this.folded));
    for (const [node, say] of [[fold, this.folded ? 'Show' : 'Hide'], [q(this.root, '.cv-guided-off'), 'Turn Guided off']] as const) {
      setTitle(node, t(say));
      if (node.getAttribute('aria-label') !== t(say)) node.setAttribute('aria-label', t(say));
    }
  }
}

let guided: Guided | null = null;

export const askGuided = async (e: GuideAsk): Promise<Record<string, unknown>> => { if (!guided) throw new Error('The window is still starting.'); return guided.ask(e); };

onShellMounted((ctx) => {
  const g = guided = new Guided(ctx.hosts.stage);
  const pick = (id: string, label: string, mode: GuidedMode): Command => ({ id, label, icon: 'bulbOn', group: 'Help', checked: () => loadPrefs().guided === mode, run: () => { updatePrefs({ guided: mode }); if (mode !== 'off' && !docStore.current()) toast(t('Guided opens with your next drawing.')); } });
  commands.add(
    pick('guided-new', 'Guided: New to CAD', 'new'), pick('guided-expert', 'Guided: I Know CAD', 'expert'), pick('guided-off', 'Guided: Off', 'off'),
    { id: 'guided-round', label: 'Show me around', icon: 'bulbOn', group: 'Help', enabled: () => !!docStore.current(), run: () => g.start() });
});
