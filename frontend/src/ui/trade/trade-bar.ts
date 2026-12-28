import { useTool } from '../../p16/review-kit';
import { allMarks } from '../../p16/review-marks';
import { saveSet } from '../../p16/review-out';
import { isRemoval } from '../../p16/review-remove';
import { reviewView } from '../../p16/review-view';
import { bimStage } from '../../p16/stage';
import { bim, type Json } from '../../p16/store';
import { openLetter } from '../../p16/takeoff-bid';
import { openPrices } from '../../p16/takeoff-prices';
import { tools } from '../../p16/tools';
import { docUrl, req } from '../../u8/net';
import { commands, type Command } from '../commands';
import { el, q, setClass, setHidden, setText, setTitle } from '../dom';
import { pickPath } from '../file-dialogs';
import { onLanguage, t } from '../i18n';
import { icon } from '../icons';
import { PopupMenu } from '../menu';
import { toast } from '../toast';
import { toolIcon } from '../tool-icons';
import { fitTools } from '../tool-sets';
import { ScalePop } from './pops';
import { addPapers, bringSurface, bringSurvey, inProject, pickPapers } from './trades';

interface Group { name: string; tools: string[] }

const inArea = (...areas: string[]) => (): boolean => inProject() && areas.includes(bim.area);
const sheet = (): boolean => inArea('review', 'takeoff')() && !!bim.reviewPage() && bim.reviewSet()?.here !== false;
const reveal = (id: string): void => { document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: `panel:reveal:${id}` } })); };

const pop = new ScalePop();

const paperTool = (id: string, tool: string, label: string, ic: string): Command => ({ id, label, icon: ic, group: 'Review', enabled: sheet, checked: () => bim.rtool === tool, run: () => { if (tool.startsWith('mark:')) void useTool(tool); else bim.setTool(tool); } });

function turn(by: number): void {
  const n = ((bim.reviewSet()?.pages ?? []) as Json[]).length;
  bim.setPage(bim.rset, Math.min(n, Math.max(1, bim.rpage + by)));
}

const canTurn = (by: number) => (): boolean => sheet() && bim.rpage + by >= 1 && bim.rpage + by <= ((bim.reviewSet()?.pages ?? []) as Json[]).length;

async function save(kind: 'pdf' | 'takeoff'): Promise<void> {
  if (kind === 'pdf') { await saveSet(false); return; }
  const folder = /^.*[\\/]/.exec(String(bim.reviewSet()?.path ?? ''))?.[0] ?? '';
  const path = await pickPath('save', 'Export Takeoff', `${folder}takeoff.xlsx`, [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }], 'Export');
  if (!path) return;
  try {
    const r = await req<Json>('POST', docUrl(bim.docId, 'review/takeoff/export'), { path });
    toast(`${r.path} · ${r.items} ${t('items')}`);
  } catch (e) { toast(e instanceof Error ? e.message : String(e), 'error'); }
}

/** What the steel panel shows until somebody chooses, for a project that has no steel type of its own. */
const STEEL_START = { profile: 'HEA200', grade: 'S355' };

function member(kind: 'column' | 'beam'): void {
  const types = (bim.building?.types ?? []) as Json[];
  const chosen = (tools.options.types ?? {}) as Record<string, string>;
  const steel = types.find((x) => x.kind === kind && /^steel/i.test(String(x.material ?? x.name)));
  if (!chosen[kind] && steel) tools.options.types = { ...chosen, [kind]: String(steel.id) };
  else if (!chosen[kind] && !tools.options.profile) Object.assign(tools.options, STEEL_START);
  tools.set(kind);
}

const drawing = (id: string, tool: string, label: string, ic: string, run = (): void => tools.set(tool)): Command =>
  ({ id, label, icon: ic, group: 'Steel', enabled: inArea('steel'), checked: () => !!tools.tool && tools.tool === tool, run });

function panelTab(panel: string, at: string): void {
  reveal(panel);
  document.querySelector<HTMLElement>(`.cv-group[data-panel="${panel}"] ${at}`)?.click();
}

const steelTab = (id: string, tab: string, label: string, ic: string): Command => ({ id, label, icon: ic, group: 'Steel', enabled: inArea('steel'), run: () => panelTab('bimsteel', `[role="tab"][data-tab="${tab}"]`) });
const siteTab = (id: string, n: number, label: string, ic: string): Command => ({ id, label, icon: ic, group: 'Civil', enabled: inArea('site'), run: () => panelTab('bimsite', `.site-tabs > :nth-child(${n})`) });

commands.add(
  { id: 'tr-add', label: 'Add a PDF...', icon: 'newFile', group: 'Review', enabled: inArea('review', 'takeoff'), run: () => { void pickPapers().then((p) => { if (p) void addPapers([p]); }); } },
  { id: 'tr-prev', label: 'Previous Sheet', icon: 'chevronLeft', group: 'Review', enabled: canTurn(-1), run: () => turn(-1) },
  { id: 'tr-next', label: 'Next Sheet', icon: 'chevronRight', group: 'Review', enabled: canTurn(1), run: () => turn(1) },
  { id: 'tr-whole', label: 'Whole Sheet', icon: 'fitView', group: 'Review', enabled: sheet, run: () => reviewView.zoom.fit() },
  { id: 'tr-goto', label: 'Go to Sheet...', icon: 'chevronRight', group: 'Review', enabled: sheet, run: () => reviewView.box.querySelector<HTMLInputElement>('.rvw-go')?.focus() },
  { id: 'tr-zoom-in', label: 'Zoom In', icon: 'zoomIn', group: 'Review', enabled: sheet, run: () => reviewView.zoom.by(1.4) },
  { id: 'tr-zoom-out', label: 'Zoom Out', icon: 'zoomOut', group: 'Review', enabled: sheet, run: () => reviewView.zoom.by(1 / 1.4) },
  paperTool('tr-cloud', 'mark:cloud', 'Cloud', 'revcloud'),
  paperTool('tr-arrow', 'mark:arrow', 'Arrow', 'leader'),
  paperTool('tr-text', 'mark:text', 'Text', 'text'),
  paperTool('tr-callout', 'mark:callout', 'Callout', 'mleader'),
  paperTool('tr-highlight', 'mark:highlight', 'Highlight', 'hatch'),
  paperTool('tr-box', 'mark:rect', 'Box', 'rectangle'),
  paperTool('tr-ink', 'mark:ink', 'Ink', 'spline'),
  paperTool('tr-stamp', 'mark:stamp', 'Stamp', 'standards'),
  paperTool('tr-dimension', 'mark:dimension', 'Dimension', 'dimAligned'),
  paperTool('tr-area', 'mark:area', 'Area', 'boundary'),
  paperTool('tr-volume', 'mark:volume', 'Volume', 'cube'),
  { ...paperTool('tr-redact', 'redact', 'Remove for good', 'wipeout'),
    run: () => { reveal('bimreview'); bim.setTool('redact'); window.setTimeout(() => document.querySelector('.rvw-removal')?.scrollIntoView({ block: 'nearest' }), 400); },
    step: () => (allMarks().some((m) => m.set === bim.rset && isRemoval(m)) ? 'Use Remove the marked places in the Review panel to take them out for good.' : '') },
  { id: 'tr-scale', label: 'Set Scale...', icon: 'scale', group: 'Review', enabled: sheet, checked: () => bim.rtool === 'known' || bim.rtool === 'calibrate', run: () => pop.open() },
  paperTool('tr-length', 'length', 'Length', 'measure'),
  paperTool('tr-surface', 'area', 'Area', 'boundary'),
  paperTool('tr-count', 'count', 'Count', 'gcPoint'),
  paperTool('tr-hole', 'hole', 'Cut Out', 'dxPush'),
  paperTool('tr-symbols', 'symbol', 'Find Symbols', 'search'),
  { id: 'tr-save-pdf', label: 'Save Marked PDF...', icon: 'exportFile', group: 'Review', enabled: sheet, run: () => { void save('pdf'); } },
  { id: 'tr-export-takeoff', label: 'Export Takeoff...', icon: 'exportFile', group: 'Review', enabled: () => inArea('review', 'takeoff')() && ((bim.review?.takeoff?.items ?? []) as Json[]).length > 0, run: () => { void save('takeoff'); } },
  { id: 'tr-prices', label: 'Price List...', icon: 'checklist', group: 'Review', enabled: inArea('takeoff'), run: () => openPrices() },
  { id: 'tr-letter', label: 'Bid Letter...', icon: 'newFile', group: 'Review', enabled: inArea('takeoff'), run: () => openLetter() },
  { id: 'tr-to-takeoff', label: 'Takeoff', icon: 'measure', group: 'Review', enabled: inProject, run: () => { void bimStage.setArea('takeoff'); } },
  { id: 'tr-to-review', label: 'Markup', icon: 'revcloud', group: 'Review', enabled: inProject, run: () => { void bimStage.setArea('review'); } },
  { id: 'tr-survey', label: 'Survey Points...', icon: 'gcPoint', group: 'Civil', enabled: inArea('site'), run: () => { void bringSurvey(surveyUnit.get()); } },
  { id: 'tr-landxml', label: 'LandXML...', icon: 'surface', group: 'Civil', enabled: inArea('site'), run: () => { void bringSurface(); } },
  siteTab('tr-ground', 1, 'Ground', 'csNetwork'), siteTab('tr-roads', 2, 'Roads', 'gcCurve'), siteTab('tr-land', 3, 'Land', 'boundary'),
  siteTab('tr-water', 4, 'Water', 'pipe'), siteTab('tr-map', 5, 'Map', 'pfPlace'), siteTab('tr-plans', 6, 'Sheets', 'sheet'),
  drawing('tr-gridline', 'gridline', 'Grid Line', 'grid'),
  drawing('tr-column', 'column', 'Column', 'bmColumn', () => member('column')),
  drawing('tr-beam', 'beam', 'Beam', 'line', () => member('beam')),
  drawing('tr-slab', 'slab', 'Slab', 'bmSlab'),
  { id: 'tr-levels', label: 'Grid and Levels', icon: 'sliders', group: 'Steel', enabled: inArea('steel'), run: () => reveal('bimbuild') },
  steelTab('tr-members', 'members', 'Members', 'bmColumn'), steelTab('tr-joints', 'joints', 'Connections', 'joint'), steelTab('tr-bars', 'bars', 'Bars', 'array'),
  steelTab('tr-shop', 'shop', 'Shop and Site', 'fab'), steelTab('tr-analysis', 'analysis', 'Analysis', 'simulate'),
);

const UNIT_KEY = 'formCAD.surveyUnit';
export const surveyUnit = {
  get: (): string => { try { return localStorage.getItem(UNIT_KEY) ?? 'Metres'; } catch { return 'Metres'; } },
  set: (v: string): void => { try { localStorage.setItem(UNIT_KEY, v); } catch { return; } },
};

const VIEW: Group = { name: 'View', tools: ['zoom-fit', 'v3-home', 'v3-section'] };
const OUTPUT: Group = { name: 'Output', tools: ['x:export', 'x:plot'] };

const BARS: Readonly<Record<string, readonly Group[]>> = {
  review: [
    { name: 'Drawings', tools: ['tr-add', 'tr-prev', 'tr-next', 'tr-whole'] },
    { name: 'Markup', tools: ['tr-cloud', 'tr-arrow', 'tr-text', 'tr-callout', 'tr-highlight', 'tr-box', 'tr-ink', 'tr-stamp'] },
    { name: 'Measure', tools: ['tr-scale', 'tr-dimension', 'tr-area'] },
    { name: 'Finish', tools: ['tr-save-pdf', 'tr-to-takeoff'] },
  ],
  takeoff: [
    { name: 'Drawings', tools: ['tr-add', 'tr-prev', 'tr-next', 'tr-whole'] },
    { name: 'Scale', tools: ['tr-scale'] },
    { name: 'Measure', tools: ['tr-length', 'tr-surface', 'tr-hole', 'tr-count', 'tr-symbols'] },
    { name: 'Finish', tools: ['tr-export-takeoff', 'tr-prices', 'tr-letter', 'tr-to-review'] },
  ],
  site: [
    { name: 'Bring In', tools: ['tr-survey', 'tr-landxml'] },
    { name: 'Work On', tools: ['tr-ground', 'tr-roads', 'tr-land', 'tr-water', 'tr-map', 'tr-plans'] },
    VIEW, OUTPUT,
  ],
  steel: [
    { name: 'Draw', tools: ['tr-gridline', 'tr-column', 'tr-beam', 'tr-slab'] },
    { name: 'Steel and Rebar', tools: ['tr-members', 'tr-joints', 'tr-bars', 'tr-shop', 'tr-analysis', 'tr-levels'] },
    VIEW, OUTPUT,
  ],
};

const plain = (s: string): string => s.replace(/\.\.\.$/, '');

interface BarTool { cmd: Command; node: HTMLButtonElement }
interface BarGroup { name: string; root: HTMLElement; head: HTMLButtonElement; nodes: BarTool[]; widths: number[]; headWidth: number }
interface BarSet { root: HTMLElement; nodes: BarTool[]; groups: BarGroup[]; measured: string }

const GROUP_GAP = 17;

export class TradeBar {
  private readonly sets = new Map<string, BarSet>();
  private readonly menu = new PopupMenu(commands, null, true);
  private openHead: HTMLButtonElement | null = null;
  private closedHead: HTMLButtonElement | null = null;
  private closedAt = 0;
  private words = 0;
  private shown = '';
  private raf = 0;

  constructor(private readonly host: HTMLElement, private readonly root: HTMLElement) {
    this.menu.onClose = () => {
      this.openHead?.setAttribute('aria-expanded', 'false');
      this.closedHead = this.openHead;
      this.openHead = null;
      this.closedAt = performance.now();
    };
    void document.fonts?.ready.then(() => { this.words++; this.fit(); });
    bim.onChange(() => this.queue());
    tools.onChange(() => this.queue());
    new MutationObserver(() => this.paint()).observe(root, { attributes: true, attributeFilter: ['data-workspace'] });
    new ResizeObserver(() => this.fit()).observe(host);
    onLanguage(() => { this.words++; for (const s of this.sets.values()) this.label(s); this.fit(); });
    this.paint();
  }

  sync(): void { this.paint(); }

  private queue(): void {
    if (this.area() !== this.shown) { this.paint(); return; }
    if (!this.raf) this.raf = requestAnimationFrame(() => { this.raf = 0; this.state(); });
  }

  private area(): string {
    return this.root.dataset.workspace === 'bim' && bim.isBim() && bim.area in BARS ? bim.area : '';
  }

  private paint(): void {
    const next = this.area();
    if (next !== this.shown) {
      const old = this.sets.get(this.shown);
      if (old) setHidden(old.root, true);
      this.shown = next;
      if (next) setHidden((this.sets.get(next) ?? this.build(next)).root, false);
      setClass(this.host, 'has-trade', !!next);
      pop.close();
      if (this.openHead) this.menu.close();
      this.fit();
    }
    this.state();
  }

  private build(area: string): BarSet {
    const root = el('<div class="cv-ts tr-ts" role="toolbar" hidden></div>');
    const set: BarSet = { root, nodes: [], groups: [], measured: '' };
    for (const g of BARS[area]) {
      const box = el(`<div class="cv-ts-group" role="group"><div class="cv-ts-tools"></div><button class="cv-ts-head" type="button" aria-haspopup="menu" aria-expanded="false"><span class="cv-ts-name"></span>${icon('chevronDown', 10)}</button></div>`);
      const group: BarGroup = { name: g.name, root: box, head: q<HTMLButtonElement>(box, '.cv-ts-head'), nodes: [], widths: [], headWidth: 0 };
      group.head.addEventListener('click', () => this.open(group));
      set.groups.push(group);
      const row = q(box, '.cv-ts-tools');
      for (const id of g.tools) {
        const cmd = commands.get(id);
        if (!cmd) continue;
        const node = el<HTMLButtonElement>(`<button class="cv-ts-tool" type="button">${icon(toolIcon(commands, id), 20)}<span class="cv-ts-label"></span></button>`);
        node.dataset.tool = id;
        node.addEventListener('click', () => { commands.run(id); this.queue(); });
        row.append(node);
        set.nodes.push({ cmd, node });
        group.nodes.push({ cmd, node });
      }
      root.append(box);
    }
    root.addEventListener('wheel', (e) => { if (root.classList.contains('is-long') && !e.deltaX) root.scrollLeft += e.deltaY; }, { passive: true });
    this.label(set);
    this.host.append(root);
    this.sets.set(area, set);
    return set;
  }

  private label(set: BarSet): void {
    set.root.setAttribute('aria-label', t('Tools'));
    for (const g of set.groups) {
      const name = t(g.name), spoken = `${name}, ${t('all commands in this group')}`;
      setText(q(g.head, '.cv-ts-name'), name);
      g.root.setAttribute('aria-label', name);
      g.head.setAttribute('aria-label', spoken);
      setTitle(g.head, spoken);
    }
    for (const { cmd, node } of set.nodes) {
      const text = plain(t(commands.label(cmd)));
      setText(q(node, '.cv-ts-label'), text);
      setTitle(node, text);
    }
  }

  /** Tools that do not fit go into the menu under the name of their group, which holds all of them. */
  private fit(): void {
    const set = this.sets.get(this.shown), room = this.host.clientWidth;
    if (!set || room < 2) return;
    const stamp = `${this.words}|${getComputedStyle(this.host).getPropertyValue('--cv-tools-h')}`;
    if (set.measured !== stamp) {
      set.measured = stamp;
      for (const g of set.groups) for (const x of g.nodes) setHidden(x.node, false);
      for (const g of set.groups) { g.widths = g.nodes.map((x) => x.node.getBoundingClientRect().width); g.headWidth = g.head.getBoundingClientRect().width; }
    }
    const counts = fitTools(set.groups.map((g) => g.widths), set.groups.map((g) => g.headWidth), room - 8, GROUP_GAP);
    set.groups.forEach((g, i) => g.nodes.forEach((x, n) => setHidden(x.node, n >= counts[i])));
    setClass(set.root, 'is-long', set.root.scrollWidth > set.root.clientWidth + 1);
  }

  private open(g: BarGroup): void {
    if (this.openHead === g.head || performance.now() - this.closedAt < 250 && this.closedHead === g.head) { this.menu.close(); this.closedHead = null; return; }
    this.menu.setItems(g.nodes.map((x) => x.cmd.id));
    this.menu.relabel();
    const r = g.root.getBoundingClientRect();
    g.head.focus({ preventScroll: true });
    this.menu.openAt(Math.round(r.left), Math.round(r.bottom + 2));
    g.head.setAttribute('aria-expanded', 'true');
    this.openHead = g.head;
  }

  private state(): void {
    for (const { cmd, node } of this.sets.get(this.shown)?.nodes ?? []) {
      const off = !commands.enabled(cmd);
      if ((node.getAttribute('aria-disabled') === 'true') !== off) node.setAttribute('aria-disabled', String(off));
      if (!cmd.checked) continue;
      const on = !off && commands.checked(cmd);
      setClass(node, 'is-on', on);
      if (node.getAttribute('aria-pressed') !== String(on)) node.setAttribute('aria-pressed', String(on));
    }
  }
}
