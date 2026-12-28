import { onShellMounted, type ShellHosts } from '../../../app';
import { AREAS, bim } from '../../../p16/store';
import { tools } from '../../../p16/tools';
import { api, type CommandLineState, type CommandMeta } from '../../../io/api';
import { commands, type Command } from '../../commands';
import { docStore } from '../../doc-store';
import { el, patchList, q, setClass, setHidden, setHtml, setText, setTitle } from '../../dom';
import { language, message, onLanguage, onMessages, promptText, t } from '../../i18n';
import { icon } from '../../icons';
import { buildMenus, ENGINE_COMMANDS } from '../../menu-spec';
import { loadPrefs, updatePrefs } from '../../prefs';
import { toast } from '../../toast';
import { toolIcon } from '../../tool-icons';
import { findTool } from '../find-tool';
import { Finder, START, whereNow } from './finder';
import { aboutCommand, aboutTool, NAMED_BY_MENU, needs, PLAIN, STEP } from './tool-texts';
import { nextStep, placeOf, REGIONS, type GuidedMode, type Region } from './words';

const FOUND = 6;
const REST = 140;
const RING_TIME = 5000;
const SHOWN_TIME = 15000;
const SAID = 400;
const LANE = 1180;
const HOVER = '[data-tool], [data-item], [data-cmd]';

interface Row { id: string; label: string; place: string }
/** What an agent says. With a tool it stays until that tool ran and ended, without one until it is closed. */
interface Note { text: string; title: string; id?: string; ran?: boolean }
export interface GuideAsk { what?: string; words?: string; command?: string; part?: string; text?: string }

const bare = (s: string): string => s.replace(/\.\.\.$/, '');
/** The command of a button. The bars of a building and of a sheet name their tools without the prefix. */
const idOf = (node: HTMLElement): string => {
  const id = node.dataset.tool ?? node.dataset.item ?? node.dataset.cmd ?? '', mark = id.startsWith('mark:') ? id.slice(5) : '';
  return [id, `p16-draw-${id}`, `tr-${mark === 'rect' ? 'box' : mark}`].find((x) => !!commands.get(x)) ?? '';
};
const onScreen = (n: Element | null): n is HTMLElement => {
  if (!(n instanceof HTMLElement) || getComputedStyle(n).visibility === 'hidden') return false;
  const r = n.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && r.right > 0 && r.bottom > 0 && r.left < window.innerWidth && r.top < window.innerHeight;
};
/** Whether the pointer can reach it: no dialog or page lies over it. */
const reachable = (n: Element): boolean => {
  if (!n.isConnected || !onScreen(n)) return false;
  const r = n.getBoundingClientRect(), top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  return !top || top === n || n.contains(top) || top.contains(n);
};
/** The area of a building project that a panel belongs to. */
const PANEL_AREA: Readonly<Record<string, string>> = { bimbuild: 'model', bimtypes: 'model', bimpick: 'model', bimplanning: 'model', bimsheets: 'sheets', bimdata: 'data', bimcoord: 'coordinate', bimissues: 'coordinate', bimreview: 'review', bimtakeoff: 'takeoff', bimsteel: 'steel', bimsite: 'site', bimconcept: 'concept', bimsystems: 'systems', bimelectrical: 'systems', bimperform: 'perform' };
const AREA_OF: Readonly<Record<string, string>> = { Review: 'review', Civil: 'site', Steel: 'steel' };
const areaOf = (id: string): string => {
  if (!bim.isBim()) return '';
  if (id.startsWith('dock-panel-')) return PANEL_AREA[id.slice(11)] ?? '';
  if (!id.startsWith('tr-')) return id.startsWith('p16-draw-') ? 'model' : '';
  return /^tr-(prices|letter|export-takeoff|length|surface|count|hole|symbols)$/.test(id) ? 'takeoff' : AREA_OF[commands.get(id)?.group ?? ''] ?? '';
};
/** The button of a tool in a panel or a bar of its area, by the words on it. */
const SPOTS: Readonly<Record<string, string>> = {
  'tr-length': 'panel:bimtakeoff#Length', 'tr-surface': 'panel:bimtakeoff#Area', 'tr-count': 'panel:bimtakeoff#Count', 'tr-hole': 'panel:bimtakeoff#Cut a hole out of the area', 'tr-scale': 'panel:bimtakeoff#Set the scale',
  'tr-column': 'panel:bimsteel#Add member', 'tr-beam': 'panel:bimsteel#Add member', 'tr-members': 'panel:bimsteel#Members', 'tr-joints': 'panel:bimsteel#Connections', 'tr-bars': 'panel:bimsteel#Bars', 'tr-shop': 'panel:bimsteel#Shop and site', 'tr-analysis': 'panel:bimsteel#Analysis',
  'tr-survey': 'panel:bimsite#Import survey points...', 'tr-ground': 'panel:bimsite#Ground', 'tr-roads': 'panel:bimsite#Roads', 'tr-land': 'panel:bimsite#Land', 'tr-water': 'panel:bimsite#Water', 'tr-map': 'panel:bimsite#Map', 'tr-plans': 'panel:bimsite#Sheets',
  'tr-goto': 'bar:Go to sheet number', 'tr-prev': 'bar:Previous sheet', 'tr-next': 'bar:Next sheet', 'tr-whole': 'bar:Whole sheet', 'tr-zoom-in': 'bar:Zoom in', 'tr-zoom-out': 'bar:Zoom out', 'tr-save-pdf': 'bar:Save a PDF with the markups as...',
};
function spot(id: string): HTMLElement | null {
  const at = SPOTS[id] ?? '';
  if (at.startsWith('bar:')) return Array.from(document.querySelectorAll<HTMLElement>('.rvw-bar [aria-label]')).find((n) => n.getAttribute('aria-label') === t(at.slice(4)) && onScreen(n)) ?? null;
  const area = PANEL_AREA[/^panel:(\w+)/.exec(at)?.[1] ?? ''];
  return area && area === bim.area ? findTool(at) : null;
}
/** Where a tool of a building stands that no menu holds: its button, the open panel, else the tab of its area. */
function inBuilding(id: string): HTMLElement | null {
  const button = bim.isBim() ? spot(id) : null;
  if (button) return button;
  const panel = /^dock-panel-(.+)$/.exec(id)?.[1], tool = /^p16-draw-(.+)$/.exec(id)?.[1], tab = areaOf(id) ? [`.bim-tab[data-area="${areaOf(id)}"]:not(.bim-tool)`] : [];
  for (const at of [...(panel ? [`.cv-group[data-panel="${panel}"]`] : tool ? [`.bim-tool[data-tool="${tool}"]`, '.bim-modelbar [data-a="all"]'] : []), ...tab]) {
    const n = document.querySelector(at);
    if (onScreen(n)) return n;
  }
  return null;
}

/** A card beside the drawing that stays while a person works: what a tool does, what comes next, and where things are. */
class Guided {
  private readonly root = el<HTMLElement>(
    '<section class="cv-guided" role="complementary" hidden>' +
    `<header class="cv-guide-head"><span class="cv-guided-mark" aria-hidden="true">${icon('bulbOn', 14)}</span><span class="cv-guide-name"></span><span class="cv-guide-count"></span><button class="cv-icon-btn cv-guided-fold" type="button" aria-expanded="true">${icon('chevronDown', 14)}</button><button class="cv-icon-btn cv-guided-off" type="button">${icon('close', 14)}</button></header>` +
    `<div class="cv-guided-body"><label class="cv-guided-search">${icon('search', 14)}<input class="cv-input" type="search" spellcheck="false" autocomplete="off"></label>` +
    '<div class="cv-guided-now" aria-live="polite"><p class="cv-guided-from"></p><h2 class="cv-guided-title"></h2><p class="cv-guided-text"></p><p class="cv-guided-hint"></p><div class="cv-guided-list" role="group"></div></div>' +
    '<dl class="cv-guided-facts"><dt></dt><dd class="cv-guided-type"></dd><dt></dt><dd class="cv-guided-place"></dd><dt></dt><dd class="cv-guided-keys"></dd></dl>' +
    '<footer class="cv-guide-foot"><button class="cv-btn cv-btn-ghost cv-guided-left" type="button"></button><button class="cv-btn cv-guided-right" type="button"></button></footer></div></section>');
  private readonly ring = el<HTMLElement>('<div class="cv-guided-ring" aria-hidden="true" hidden></div>');
  private readonly input = q<HTMLInputElement>(this.root, 'input');
  private mode: GuidedMode = 'off';
  private started = false;
  private meta = new Map<string, CommandMeta>();
  private asked = false;
  private state: CommandLineState | null = null;
  private doc = docStore.activeId;
  private readonly states = new Map<string, CommandLineState>();
  private readonly finder = new Finder({ nameOf: (id) => this.nameOf(id), metaOf: (id) => this.metaOf(id), aboutOf: (id) => this.about(id, commands.get(id)), englishOf: (id) => this.english(id), learnt: () => this.paint() });
  private ran = '';
  private raf = 0;
  private tool = '';
  /** In a narrow window the card lies over the drawing, so it starts as its title line there. */
  private folded = window.innerWidth < LANE;
  private round: Region[] = [];
  private at = -1;
  private rest = 0;
  private note: Note | null = null;
  private ringTimer = 0;
  private ringWatch = 0;
  private ringed: HTMLElement | null = null;

  constructor(private readonly hosts: ShellHosts) {
    hosts.main.append(this.root);
    document.body.append(this.ring);
    this.click('.cv-guided-fold', () => { this.folded = !this.folded; this.paint(); });
    this.click('.cv-guided-off', () => { const said = !!this.note; this.note = null; this.at = -1; this.unring(); if (said || this.mode === 'off') { this.tool = ''; this.paint(); return; } updatePrefs({ guided: 'off' }); toast(t('Guided is off. The Help menu and Preferences turn it on again.')); });
    this.click('.cv-guided-left', () => { if (this.at >= 0) this.walk(this.at - 1); else if (this.subject()) this.point(this.subject()); else this.start(); });
    this.click('.cv-guided-right', () => { if (this.at >= 0) this.walk(this.at + 1); else this.use(this.subject()); });
    q(this.root, '.cv-guided-list').addEventListener('click', (e) => {
      const row = (e.target as Element).closest<HTMLElement>('[data-found]');
      if (!row) return;
      this.choose(row.dataset.found ?? '');
      // A row chosen with Enter goes away, so the keyboard goes on at the button that starts the tool.
      if (!e.detail) q<HTMLElement>(this.root, '.cv-guided-right').focus();
    });
    q(this.root, '.cv-guided-list').addEventListener('keydown', (e) => {
      const step = e.key === 'ArrowDown' ? 1 : e.key === 'ArrowUp' ? -1 : 0, rows = Array.from(this.root.querySelectorAll<HTMLElement>('[data-found]')), at = rows.indexOf(document.activeElement as HTMLElement);
      if (!step || at < 0) return;
      e.preventDefault();
      e.stopPropagation();
      (at + step < 0 ? this.input : rows[Math.min(rows.length - 1, at + step)]).focus();
    });
    this.input.addEventListener('input', () => { this.at = -1; this.unring(); this.paint(); });
    this.input.addEventListener('keydown', (e) => {
      e.stopPropagation();
      const rows = this.rows();
      if (e.key === 'Enter' && this.input.value.trim() && rows[0]) this.choose(rows[0].id);
      else if (e.key === 'ArrowDown') { e.preventDefault(); this.root.querySelector<HTMLElement>('[data-found]')?.focus(); }
      else if (e.key === 'Escape') { this.input.value = ''; this.input.blur(); this.rested(); }
    });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && this.tool && !this.state?.active) this.rested(); });
    document.addEventListener('pointerover', (e) => this.over(e.target), { passive: true });
    document.addEventListener('focusin', (e) => this.over(e.target));
    for (const name of ['formcad:command-state', 'formcad:cmdline-applied']) {
      document.addEventListener(name, (e) => {
        const d = (e as CustomEvent<{ doc?: string; state?: CommandLineState }>).detail;
        if (!d?.state) return;
        const doc = d.doc ?? docStore.activeId;
        if (doc) this.states.set(doc, d.state);
        if (doc !== docStore.activeId) return;
        if (d.state.active && (!this.state?.active || d.state.command !== this.state.command)) { window.clearTimeout(this.rest); if (!this.note) this.tool = ''; }
        this.state = d.state;
        this.follows();
        if (this.mode !== 'off' || this.note) this.paint();
      });
    }
    document.addEventListener('formcad:tool-says', () => this.later());
    tools.onChange(() => this.later());
    bim.onChange(() => this.later());
    window.addEventListener('resize', () => this.placeRing());
    docStore.onChange(() => {
      if (docStore.activeId !== this.doc) { this.doc = docStore.activeId; this.state = this.states.get(this.doc ?? '') ?? null; this.unring(); if (!this.note) this.tool = ''; }
      if (!docStore.current()) this.at = -1;
      this.paint();
    });
    document.addEventListener('formcad:prefs-changed', () => this.follow());
    new MutationObserver(() => this.paint()).observe(hosts.root, { attributes: true, attributeFilter: ['data-workspace'] });
    onLanguage(() => this.paint());
    onMessages(() => { this.finder.forget(); this.paint(); });
    this.follow();
    this.started = true;
  }

  /** The round through the window. The card shows for it also when Guided is off, and goes with it. */
  start(): void {
    this.note = null;
    this.folded = false;
    this.input.value = '';
    this.round = REGIONS.filter((r) => onScreen(document.querySelector(r.at)));
    this.walk(0);
  }

  /** The words of an agent go when the tool they are about has run and ended. */
  private follows(): void {
    const n = this.note;
    if (!n?.id) return;
    const now = this.state?.active ? (this.state.command ?? '').toLowerCase() : '';
    if (now ? now === this.metaOf(n.id)?.name.toLowerCase() || `x:${now}` === n.id : this.running()?.id === n.id) n.ran = true;
    else if (n.ran) { this.note = null; this.tool = ''; this.unring(); }
  }

  /** A tool of the view was chosen, went on or ended: the card says once what it wants now. */
  private later(): void {
    if (this.mode === 'off' && !this.note || this.raf) return;
    this.raf = requestAnimationFrame(() => {
      this.raf = 0;
      const now = this.running()?.id ?? '';
      if (now !== this.ran) { this.ran = now; if (now) { window.clearTimeout(this.rest); if (!this.note) this.tool = ''; } }
      this.follows();
      this.paint();
    });
  }

  /** Back to what to start with. */
  private rested(): void { if (!this.note) this.tool = ''; this.unring(); this.paint(); }

  /** Starts the tool the card is about. When that is not possible yet, it says why. */
  private use(id: string): void {
    const c = commands.get(id);
    if (!c) return;
    if (!commands.enabled(c)) { toast(t(commands.why(c) || needs(id))); this.point(id); return; }
    this.unring();
    this.input.value = '';
    commands.run(id);
  }

  private click(sel: string, fn: () => void): void { q(this.root, sel).addEventListener('click', fn); }

  private follow(): void {
    const mode = loadPrefs().guided;
    if (mode === this.mode) return;
    if (this.started) this.folded = false;
    this.mode = mode;
    this.at = -1;
    this.unring();
    if (mode !== 'off') void this.learn();
    this.paint();
  }

  private async learn(): Promise<void> {
    if (this.asked) return;
    this.asked = true;
    try { this.meta = new Map((await api.commands()).commands.map((c) => [c.name.toLowerCase(), c])); this.finder.forget(); this.paint(); } catch { this.asked = false; }
  }

  /** What an agent may do for a person here: find, point, explain and lead round. It changes no setting and starts no command. */
  async ask(e: GuideAsk): Promise<Record<string, unknown>> {
    if (!this.asked) await this.learn();
    const what = e.what ?? 'find', text = (e.text ?? '').trim().slice(0, SAID);
    if (what === 'find') return { found: this.find(e.words ?? '', 8).map((id) => this.told(id)) };
    if (what === 'clear') { this.note = null; this.at = -1; this.tool = ''; this.unring(); this.paint(); return { cleared: true }; }
    if (!docStore.current() || onScreen(document.querySelector('.cv-home'))) throw new Error('The window shows the start page. Open or start a document first.');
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
    this.note = { text: text || this.about(id, commands.get(id)), title: this.nameOf(id), id };
    this.point(id, SHOWN_TIME);
    this.paint();
    const at = this.ringed && reachable(this.ringed) ? this.ringed : null;
    if (!at) this.unring();
    return { shown: this.told(id), on_screen: !!at, ...(at ? { framed: (at.getAttribute('aria-label') ?? at.textContent ?? '').trim().slice(0, 60) } : {}) };
  }

  private told(id: string): Record<string, unknown> {
    const c = commands.get(id);
    return { command: id, name: this.nameOf(id), does: this.about(id, c), menu: this.place(id), type: this.typed(id), keys: c ? commands.keyLabel(c) : '', possible_now: !!c && commands.enabled(c) };
  }

  private over(target: EventTarget | null): void {
    if (this.mode === 'off' || this.note || this.at >= 0 || !(target instanceof Element)) return;
    const node = target.closest<HTMLElement>(HOVER);
    window.clearTimeout(this.rest);
    if (!node) {
      if ((this.state?.active || this.ran) && this.tool && !target.closest('.cv-guided')) this.rest = window.setTimeout(() => { this.tool = ''; this.paint(); }, REST);
      return;
    }
    if (node.closest('.cv-guided, .cv-guide, .cv-home')) return;
    const id = idOf(node);
    if (!id || id === this.tool || this.input.value.trim()) return;
    this.rest = window.setTimeout(() => { if (this.note) return; this.tool = id; this.paint(); }, REST);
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
    const button = findTool(id) ?? inBuilding(id);
    if (button && !reachable(button)) button.scrollIntoView({ block: 'center', inline: 'nearest' });
    const top = placeOf(this.menus(), id)[0];
    const menu = top ? Array.from(document.querySelectorAll<HTMLElement>('.cv-menubar button')).find((b) => (b.textContent ?? '').trim() === t(top)) ?? null : null;
    const node = onScreen(button) ? button : onScreen(menu) ? menu : null;
    this.setRing(node, time);
  }

  private setRing(node: HTMLElement | null, time: number): void {
    window.clearTimeout(this.ringTimer);
    this.ringed = node;
    setHidden(this.ring, !node);
    this.placeRing();
    if (node && time) this.ringTimer = window.setTimeout(() => this.unring(), time);
    window.clearInterval(this.ringWatch);
    if (node) this.ringWatch = window.setInterval(() => { if (this.at >= 0 || reachable(node)) this.placeRing(); else this.unring(); }, 200);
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

  /** The tool that runs in the view: one of the building, of direct modelling or of a sheet. */
  private running(): Command | undefined { return commands.all().find((c) => (c.step || STEP[c.id]) && c.checked?.() && (c.enabled?.() ?? true)); }

  /** What the card is about: the tool a person looked at last, else the one that runs. */
  private subject(): string {
    if (this.tool) return this.tool;
    const name = this.state?.active ? (this.state.command ?? '').toLowerCase() : '';
    return name ? (commands.get(`x:${name}`) ? `x:${name}` : '') : this.running()?.id ?? '';
  }

  private nameOf(id: string): string { const c = commands.get(id); return c ? bare(t(commands.label(c))) : ''; }

  private metaOf(id: string): CommandMeta | undefined { const e = ENGINE_COMMANDS.get(id); return e && this.meta.get(e.name); }

  private english(id: string): { label: string; about: string } {
    const c = commands.get(id);
    return { label: c ? bare(commands.label(c)) : '', about: PLAIN[id] ?? this.metaOf(id)?.description ?? c?.description ?? aboutTool(id) };
  }

  private about(id: string, c: Command | undefined): string {
    const m = this.metaOf(id);
    if (PLAIN[id] && this.mode !== 'expert') return t(PLAIN[id]);
    const said = m?.description ? message(m.description) : '';
    if (said && language() !== 'en' && said === m?.description) return t(aboutCommand(id)) || said;
    return said || t(c?.description || aboutTool(id));
  }

  private place(id: string): string {
    const menu = placeOf(this.menus(), id), area = areaOf(id);
    return menu.length || !area ? menu.map((x) => t(x)).join(' > ') : t(AREAS.find(([x]) => x === area)?.[1] ?? '');
  }

  private rows(): Row[] {
    const words = this.input.value.trim();
    if (!words) {
      if (this.subject() || this.state?.active) return [];
      return START[whereNow()].filter((id) => this.nameOf(id)).map((id) => this.row(id));
    }
    return this.find(words, FOUND).map((id) => this.row(id));
  }

  /** The name with the menu it belongs to, where the name alone does not say it. */
  private titleOf(id: string): string {
    const name = this.nameOf(id), menu = placeOf(this.menus(), id).at(-1) ?? '';
    return NAMED_BY_MENU.has(menu) && t(menu) !== name ? `${t(menu)}: ${name}` : name;
  }

  private row(id: string): Row { return { id, label: this.titleOf(id), place: this.mode === 'expert' ? this.typed(id) || this.place(id) : this.about(id, commands.get(id)) }; }

  private find(words: string, most: number): string[] { return this.finder.find(words, most); }

  private typed(id: string): string {
    const m = this.metaOf(id);
    return m ? [m.name, ...m.aliases.slice(0, 2)].map((x) => x.toUpperCase()).join(', ') : '';
  }

  private paint(): void {
    const words = this.input.value.trim(), note = words ? null : this.note;
    const on = (this.mode !== 'off' || !!this.note || this.at >= 0) && !!docStore.current();
    setHidden(this.root, !on);
    setClass(this.hosts.root, 'has-guided', on && this.mode !== 'off');
    setClass(this.hosts.root, 'is-guided-folded', this.folded);
    if (!on) { if (this.ringed) this.unring(); return; }
    const region = this.at >= 0 ? this.round[this.at] : null;
    const id = region || words ? '' : this.subject(), c = commands.get(id);
    const live = !region && !words && !!this.state?.active && (note ? !!note.ran : !this.tool);
    const busy = !region && !words && !live ? this.running() : undefined, step = busy && busy.id === id ? busy.step?.() || STEP[busy.id] || '' : '';
    const kind = docStore.current()?.kind ?? '';
    setClass(this.root, 'is-folded', this.folded);
    setClass(this.root, 'is-expert', this.mode === 'expert');
    setClass(this.root, 'is-busy', live || !!busy);
    this.root.setAttribute('aria-label', t('Guided'));
    setText(q(this.root, '.cv-guide-name'), t('Guided'));
    setText(q(this.root, '.cv-guide-count'), region ? `${this.at + 1} / ${this.round.length}` : '');
    const ask = t('What do you want to do?');
    if (this.input.placeholder !== ask) { this.input.placeholder = ask; this.input.setAttribute('aria-label', ask); }
    const rows = region || note ? [] : this.rows();
    const title = note ? note.title : region ? t(region.title) : words ? '' : c ? this.titleOf(id) : live ? (this.state?.command ?? '').toUpperCase() : '';
    const wants = live ? promptText(this.state?.prompt ?? '') : '', next = live ? t(nextStep(this.state?.kind)) : '', stop = t('Esc stops the command.');
    const lost = live && kind === 'part' && whereNow() === 'part' && ENGINE_COMMANDS.get(`x:${(this.state?.command ?? '').toLowerCase()}`)?.group === 'Draw';
    const text = note ? note.text : region ? t(region.text) : words ? (rows.length ? '' : t('Nothing found. Try another word.'))
      : live ? wants : step ? t(step) : c ? this.about(id, c) : t('Point at a tool to see what it does, or start with one of these.');
    const hint = note ? (live ? `${wants} ${next}` : note.ran && step ? t(step) : '')
      : lost ? t('This draws flat and does not show in 3D. Press Esc and choose Start Sketch first, or use the tools that draw on the model.')
      : live && this.mode === 'new' ? `${next} ${stop}` : step && this.mode === 'new' ? stop
      : c && !live && (!busy || busy.id !== id) && this.mode === 'new' && !commands.enabled(c) ? t(commands.why(c) || needs(id)) : '';
    setText(q(this.root, '.cv-guided-from'), note ? t('An agent shows you this.') : '');
    setText(q(this.root, '.cv-guided-title'), title);
    setText(q(this.root, '.cv-guided-text'), text);
    setText(q(this.root, '.cv-guided-hint'), hint);
    patchList(q(this.root, '.cv-guided-list'), rows, {
      key: (r) => r.id,
      create: () => el('<button class="cv-guided-row" type="button"><span class="cv-guided-icon" aria-hidden="true"></span><b></b><small></small></button>'),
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
    setText(left, region ? t('Back') : t(id ? 'Show me where' : 'Show me around'));
    left.style.visibility = region && this.at === 0 ? 'hidden' : '';
    setText(right, region ? t(this.at === this.round.length - 1 ? 'Done' : 'Next') : t('Use it'));
    right.style.visibility = region || id && !live && (!busy || busy.id !== id) ? '' : 'hidden';
    const fold = q(this.root, '.cv-guided-fold');
    fold.setAttribute('aria-expanded', String(!this.folded));
    for (const [node, say] of [[fold, this.folded ? 'Show' : 'Hide'], [q(this.root, '.cv-guided-off'), this.note ? 'Close' : 'Turn Guided off']] as const) {
      setTitle(node, t(say));
      if (node.getAttribute('aria-label') !== t(say)) node.setAttribute('aria-label', t(say));
    }
  }
}

let guided: Guided | null = null;

export const askGuided = async (e: GuideAsk): Promise<Record<string, unknown>> => { if (!guided) throw new Error('The window is still starting.'); return guided.ask(e); };

onShellMounted((ctx) => {
  const g = guided = new Guided(ctx.hosts);
  const pick = (id: string, label: string, mode: GuidedMode): Command => ({ id, label, icon: 'bulbOn', group: 'Help', checked: () => loadPrefs().guided === mode, run: () => { updatePrefs({ guided: mode }); if (mode !== 'off' && !docStore.current()) toast(t('Guided opens with your next drawing.')); } });
  commands.add(
    pick('guided-new', 'Guided: New to CAD', 'new'), pick('guided-expert', 'Guided: I Know CAD', 'expert'), pick('guided-off', 'Guided: Off', 'off'),
    { id: 'guided-round', label: 'Show me around', icon: 'bulbOn', group: 'Help', enabled: () => !!docStore.current(), run: () => g.start() });
});
