import type { Command, Commands } from './commands';
import { docStore } from './doc-store';
import { el, q, setClass, setHidden, setText, setTitle } from './dom';
import { onLanguage, t } from './i18n';
import { icon } from './icons';
import { PopupMenu, trimSeparators } from './menu';
import { TOOL_MENUS } from './menu-spec';
import { toolIcon, toolLabel } from './tool-icons';
import { fitTools, groupItems, shownTools, TOOL_SETS, type ToolGroup } from './tool-sets';

interface Group { spec: ToolGroup; root: HTMLElement; head: HTMLButtonElement; name: HTMLElement; tools: Array<{ cmd: Command; node: HTMLButtonElement; label: HTMLElement }>; widths: number[]; headWidth: number }
interface ToolSet { id: string; root: HTMLElement; groups: Group[]; measured: string; fitted: string; missing: string[] }

const GROUP_GAP = 17;
const plain = (text: string): string => text.replace(/\.\.\.$/, '');

export class ToolBar {
  private readonly sets = new Map<string, ToolSet>();
  private readonly menu: PopupMenu;
  private shown: ToolSet | null = null;
  private openHead: HTMLButtonElement | null = null;
  private closedAt = 0;
  private lit: HTMLButtonElement | null = null;
  private live = '';
  private raf = 0;
  private words = 0;

  constructor(private readonly host: HTMLElement, private readonly commands: Commands, private readonly workspace: () => string) {
    this.menu = new PopupMenu(commands, null, true);
    this.menu.onClose = () => {
      this.openHead?.setAttribute('aria-expanded', 'false');
      this.openHead = null;
      this.closedAt = performance.now();
    };
    host.addEventListener('mousedown', (e) => e.preventDefault());
    host.addEventListener('keydown', (e) => this.keys(e));
    host.addEventListener('wheel', (e) => { const r = this.shown?.root; if (r?.classList.contains('is-long') && !e.deltaX) r.scrollLeft += e.deltaY; }, { passive: true });
    host.addEventListener('pointerenter', () => this.queue());
    host.addEventListener('focusin', (e) => { this.queue(); this.stop(e.target as HTMLElement); });
    for (const name of ['formcad:command-state', 'formcad:cmdline-applied']) {
      document.addEventListener(name, (e) => {
        const st = (e as CustomEvent<{ state?: { active?: boolean; command?: string } }>).detail?.state;
        this.live = st?.active && st.command ? `x:${st.command.toLowerCase()}` : '';
        this.queue();
      });
    }
    for (const name of ['formcad:selection', 'formcad:set-selection', 'formcad:view3d', 'formcad:direct','formcad:prefs-changed']) document.addEventListener(name, () => this.queue());
    docStore.onChange(() => { this.show(); this.queue(); });
    onLanguage(() => { this.words++; this.label(); this.fit(); });
    new ResizeObserver(() => this.fit()).observe(host);
    void document.fonts?.ready.then(() => { this.words++; this.fit(); });
    this.show();
  }

  show(): void {
    const id = this.setId();
    const had = this.sets.get(id);
    if (had?.missing.some((cmd) => this.commands.get(cmd))) this.drop(had);
    if (this.shown?.id === id) return;
    const set = this.sets.get(id) ?? this.build(id);
    if (this.shown) setHidden(this.shown.root, true);
    setHidden(set.root, false);
    this.shown = set;
    if (this.openHead) this.menu.close();
    this.label();
    this.fit();
    this.state();
  }

  /** The first bar is built at the start, before every module has added its commands. */
  private drop(set: ToolSet): void {
    set.root.remove();
    this.sets.delete(set.id);
    if (this.shown === set) this.shown = null;
  }

  refit(): void { this.fit(); }

  toolFor(cmd: string): HTMLElement | null {
    for (const g of this.shown?.groups ?? []) {
      const hit = g.tools.find((x) => x.cmd.id === cmd);
      if (hit) return hit.node.hidden ? g.head : hit.node;
    }
    return null;
  }

  private setId(): string {
    const space = docStore.current()?.space ?? '';
    if (space.startsWith('sketch:')) return 'sketch';
    const w = this.workspace();
    return w in TOOL_SETS ? w : 'drafting';
  }

  private build(id: string): ToolSet {
    const root = el('<div class="cv-ts" role="toolbar" hidden></div>');
    const set: ToolSet = { id, root, groups: [], measured: '', fitted: '', missing: [] };
    for (const spec of TOOL_SETS[id] ?? []) {
      const box = el(`<div class="cv-ts-group" role="group"><div class="cv-ts-tools"></div><button class="cv-ts-head" type="button" tabindex="-1" aria-haspopup="menu" aria-expanded="false"><span class="cv-ts-name"></span>${icon('chevronDown', 10)}</button></div>`);
      const head = q<HTMLButtonElement>(box, '.cv-ts-head');
      const group: Group = { spec, root: box, head, name: q(box, '.cv-ts-name'), tools: [], widths: [], headWidth: 0 };
      const row = q(box, '.cv-ts-tools');
      for (const cmdId of shownTools(spec, TOOL_MENUS)) {
        const cmd = this.commands.get(cmdId);
        if (!cmd) { set.missing.push(cmdId); continue; }
        const node = el<HTMLButtonElement>(`<button class="cv-ts-tool" type="button" tabindex="-1">${icon(toolIcon(this.commands, cmdId), 20)}<span class="cv-ts-label"></span></button>`);
        node.dataset.tool = cmdId;
        node.addEventListener('click', () => { this.commands.run(cmdId); this.queue(); });
        row.append(node);
        group.tools.push({ cmd, node, label: q(node, '.cv-ts-label') });
      }
      head.addEventListener('click', () => this.open(group));
      set.groups.push(group);
      root.append(box);
    }
    this.host.append(root);
    this.sets.set(id, set);
    const first = set.groups[0]?.tools[0]?.node;
    if (first) first.tabIndex = 0;
    return set;
  }

  private open(group: Group): void {
    if (performance.now() - this.closedAt < 250 && !this.menu.isOpen && group.head.dataset.was === '1') { group.head.dataset.was = ''; return; }
    for (const g of this.shown?.groups ?? []) g.head.dataset.was = g === group ? '1' : '';
    this.menu.setItems(trimSeparators(groupItems(group.spec, TOOL_MENUS)));
    this.menu.relabel();
    const r = group.root.getBoundingClientRect();
    group.head.focus({ preventScroll: true });
    this.menu.openAt(Math.round(r.left), Math.round(r.bottom + 2));
    group.head.setAttribute('aria-expanded', 'true');
    this.openHead = group.head;
  }

  private stops(): HTMLButtonElement[] {
    return (this.shown?.groups ?? []).flatMap((g) => [...g.tools.map((x) => x.node), g.head]).filter((n) => !n.hidden);
  }

  private stop(node: HTMLElement): void {
    const stops = this.stops();
    if (!stops.includes(node as HTMLButtonElement)) return;
    for (const s of stops) { const want = s === node ? 0 : -1; if (s.tabIndex !== want) s.tabIndex = want; }
  }

  private keys(e: KeyboardEvent): void {
    const stops = this.stops();
    const at = stops.indexOf(document.activeElement as HTMLButtonElement);
    if (at < 0 || e.ctrlKey || e.metaKey || e.altKey) return;
    const rtl = document.documentElement.dir === 'rtl' ? -1 : 1;
    const step = e.key === 'ArrowRight' ? rtl : e.key === 'ArrowLeft' ? -rtl : 0;
    const to = step ? (at + step + stops.length) % stops.length : e.key === 'Home' ? 0 : e.key === 'End' ? stops.length - 1 : -1;
    if (to < 0) {
      if (e.key === 'ArrowDown' && stops[at].classList.contains('cv-ts-head')) { e.preventDefault(); stops[at].click(); }
      return;
    }
    e.preventDefault();
    e.stopPropagation();
    stops[to].focus();
  }

  private label(): void {
    const set = this.shown;
    if (!set) return;
    const name = t('Tools');
    const full = set.id === 'drafting' || set.id === 'sketch';
    if (set.root.getAttribute('aria-label') !== name) set.root.setAttribute('aria-label', name);
    for (const g of set.groups) {
      const title = t(g.spec.name);
      setText(g.name, title);
      if (g.root.getAttribute('aria-label') !== title) g.root.setAttribute('aria-label', title);
      setTitle(g.head, `${title}: ${t('all commands in this group')}`);
      const spoken = `${title}, ${t('all commands in this group')}`;
      if (g.head.getAttribute('aria-label') !== spoken) g.head.setAttribute('aria-label', spoken);
      for (const x of g.tools) {
        const label = plain(t(full ? toolLabel(this.commands, x.cmd.id) : this.commands.label(x.cmd)));
        setText(x.label, label);
        const key = this.commands.keyLabel(x.cmd);
        setTitle(x.node, key ? `${label} (${key})` : label);
      }
    }
  }

  private fit(): void {
    const set = this.shown;
    const room = this.host.clientWidth;
    if (!set || room < 2) return;
    const stamp = `${this.words}|${getComputedStyle(this.host).getPropertyValue('--cv-tools-h')}`;
    if (set.measured !== stamp) {
      set.measured = stamp;
      set.fitted = '';
      for (const g of set.groups) for (const x of g.tools) setHidden(x.node, false);
      for (const g of set.groups) {
        g.widths = g.tools.map((x) => x.node.getBoundingClientRect().width);
        g.headWidth = g.head.getBoundingClientRect().width;
      }
    }
    const counts = fitTools(set.groups.map((g) => g.widths), set.groups.map((g) => g.headWidth), room - 8, GROUP_GAP);
    const key = counts.join(',');
    if (key === set.fitted) return;
    set.fitted = key;
    set.groups.forEach((g, i) => g.tools.forEach((x, n) => setHidden(x.node, n >= counts[i])));
    setClass(set.root, 'is-long', set.root.scrollWidth > set.root.clientWidth + 1);
    const stops = this.stops();
    if (stops.length && !stops.some((s) => s.tabIndex === 0)) stops[0].tabIndex = 0;
  }

  private queue(): void {
    if (this.raf) return;
    this.raf = requestAnimationFrame(() => { this.raf = 0; this.state(); });
  }

  private state(): void {
    let lit: HTMLButtonElement | null = null;
    for (const g of this.shown?.groups ?? []) {
      for (const x of g.tools) {
        const off = !this.commands.enabled(x.cmd);
        if ((x.node.getAttribute('aria-disabled') === 'true') !== off) x.node.setAttribute('aria-disabled', String(off));
        if (x.cmd.checked) {
          const on = !off && this.commands.checked(x.cmd);
          setClass(x.node, 'is-on', on);
          if (x.node.getAttribute('aria-pressed') !== String(on)) x.node.setAttribute('aria-pressed', String(on));
        }
        if (this.live && x.cmd.id === this.live) lit = x.node;
      }
    }
    if (lit === this.lit) return;
    setClass(this.lit, 'is-active', false);
    setClass(lit, 'is-active', true);
    this.lit = lit;
  }
}
