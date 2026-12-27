import { commands } from './commands';
import { DOCK_HEIGHTS, dockGroups, dockSet } from './dock-sets';
import { el, q, setClass, setHidden, setStyleVar, setText, store, stored } from './dom';
import { icon } from './icons';
import { onLanguage, t } from './i18n';
import { PopupMenu } from './menu';

export interface DockPanel {
  id: string;
  label: string;
  icon: string;
  order?: number;
  grow?: boolean;
  home?: boolean;
  /** Built at the start because it draws in the view before it is seen itself. */
  eager?: boolean;
  build: (body: HTMLElement) => { show?: () => void } | void;
}

export interface DockDeps {
  width: () => number;
  preview: (px: number) => void;
  commit: (px: number) => void;
}

interface Group {
  panel: DockPanel;
  root: HTMLElement;
  head: HTMLButtonElement;
  body: HTMLElement;
  api: { show?: () => void } | void;
  strip: HTMLButtonElement;
  built?: boolean;
}

export const DOCK_MIN = 240;
export const DOCK_MAX = 560;
const STATE_KEY = 'formCAD.dockGroups';
const COLLAPSE_KEY = 'formCAD.dockCollapsed';
const ORDER_KEY = 'formCAD.dockOrder';
const HEIGHT_KEY = 'formCAD.dockHeights';
const SPACE_KEY = 'formCAD.dockSpaces';
const UNRANKED = 10000;
const GROUP_MIN = 96;
const DRAG_START = 6;

function loadOrder(): string[] {
  try {
    const v: unknown = JSON.parse(stored(ORDER_KEY) ?? '[]');
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

function loadHeights(): Record<string, number> {
  try {
    const v: unknown = JSON.parse(stored(HEIGHT_KEY) ?? '{}');
    if (!v || typeof v !== 'object') return {};
    const out: Record<string, number> = {};
    for (const [k, px] of Object.entries(v as Record<string, unknown>)) if (typeof px === 'number' && Number.isFinite(px) && px >= GROUP_MIN) out[k] = Math.round(px);
    return out;
  } catch {
    return {};
  }
}

const pending: DockPanel[] = [];
let live: Dock | null = null;

export function registerDockPanel(panel: DockPanel): void {
  if (live) live.add(panel);
  else if (!pending.some((p) => p.id === panel.id)) pending.push(panel);
}

function loadState(): Record<string, boolean> {
  try {
    const v: unknown = JSON.parse(stored(STATE_KEY) ?? '{}');
    if (!v || typeof v !== 'object') return {};
    const out: Record<string, boolean> = {};
    for (const [k, folded] of Object.entries(v as Record<string, unknown>)) if (typeof folded === 'boolean') out[k] = folded;
    return out;
  } catch {
    return {};
  }
}

interface Arrangement { order?: string[]; folded?: Record<string, boolean>; heights?: Record<string, number>; panels?: Record<string, boolean> }

function loadSpaces(): Record<string, Arrangement> {
  try {
    const v: unknown = JSON.parse(stored(SPACE_KEY) ?? '{}');
    if (!v || typeof v !== 'object' || Array.isArray(v)) return {};
    const out: Record<string, Arrangement> = {};
    for (const [space, raw] of Object.entries(v as Record<string, Arrangement | null>)) {
      if (!raw || typeof raw !== 'object') continue;
      const kept = <T>(from: unknown, ok: (x: unknown) => boolean): Record<string, T> => Object.fromEntries(Object.entries((from ?? {}) as Record<string, unknown>).filter(([, x]) => ok(x))) as Record<string, T>;
      out[space] = {
        ...(Array.isArray(raw.order) ? { order: raw.order.filter((x) => typeof x === 'string') } : {}),
        folded: kept<boolean>(raw.folded, (x) => typeof x === 'boolean'),
        heights: kept<number>(raw.heights, (x) => typeof x === 'number' && Number.isFinite(x) && (x === 0 || x >= GROUP_MIN)),
        panels: kept<boolean>(raw.panels, (x) => typeof x === 'boolean'),
      };
    }
    return out;
  } catch {
    return {};
  }
}

let workspace = '';
let area = '';

export function setDockWorkspace(id: string): void {
  workspace = id;
  live?.enter();
}

let atHome = false;

export function setDockHome(on: boolean): void {
  if (atHome === on) return;
  live?.closeFly();
  atHome = on;
}

export function setDockArea(id: string): void {
  area = id;
  live?.enter();
}

const spaceNow = (): string => (workspace === 'bim' && area ? `bim:${area}` : workspace || 'drafting');

const clampWidth =(n: number): number => Math.min(DOCK_MAX, Math.max(DOCK_MIN, Math.round(n)));

export class Dock {
  private readonly groups = new Map<string, Group>();
  private readonly column: HTMLElement;
  private readonly grip: HTMLElement;
  private oldFolded: Record<string, boolean> = loadState();
  private oldOrder: string[] = loadOrder();
  private oldHeights: Record<string, number> = loadHeights();
  private spaces: Record<string, Arrangement> = loadSpaces();
  private space = spaceNow();
  private readonly scrolls = new Map<string, number>();
  private readonly more: HTMLButtonElement;
  private readonly moreStrip: HTMLButtonElement;
  private readonly moreMenu = new PopupMenu(commands, null, true);
  private menuClosedAt = 0;
  private readonly strip: HTMLElement;
  private readonly fly: HTMLElement;
  private readonly collapseBtn: HTMLButtonElement;
  private flyOpen: { g: Group; mark: Comment } | null = null;
  private readonly dropLine: HTMLElement;
  private justMoved = false;

  constructor(private readonly host: HTMLElement, private readonly deps: DockDeps) {
    this.grip = el('<div class="cv-dock-grip" role="separator" aria-orientation="vertical" aria-label="Resize panels" tabindex="0"></div>');
    this.column = el('<div class="cv-dock-column"></div>');
    this.dropLine = el('<div class="cv-drop-line" aria-hidden="true"></div>');
    this.more = el<HTMLButtonElement>(`<button class="cv-dock-more" type="button" aria-haspopup="menu">${icon('plus', 14)}<span class="cv-dock-more-name"></span></button>`);
    this.moreStrip = el<HTMLButtonElement>(`<button class="cv-strip-btn" type="button" aria-haspopup="menu">${icon('plus', 16)}</button>`);
    this.column.append(this.dropLine, this.more);
    this.strip = el('<div class="cv-dock-strip" role="toolbar" aria-orientation="vertical"></div>');
    const expand = el<HTMLButtonElement>(`<button class="cv-strip-btn cv-strip-expand" type="button">${icon('collapseLeft', 16)}</button>`);
    this.strip.append(expand, this.moreStrip);
    for (const b of [this.more, this.moreStrip]) b.addEventListener('click', () => this.openMore(b));
    this.moreMenu.onClose = () => { this.menuClosedAt = performance.now(); };
    this.fly = el('<div class="cv-dock-fly" hidden></div>');
    this.collapseBtn = el<HTMLButtonElement>(`<button class="cv-group-collapse" type="button">${icon('collapseRight', 14)}</button>`);
    const paintTitles = (): void => {
      for (const [b, text] of [[expand, t('Expand panels')], [this.collapseBtn, t('Collapse to icons')], [this.moreStrip, t('More Panels')]] as const) { b.title = text; if (b.getAttribute('aria-label') !== text) b.setAttribute('aria-label', text); }
      setText(q(this.more, '.cv-dock-more-name'), t('More Panels'));
    };
    paintTitles();
    onLanguage(paintTitles);
    expand.addEventListener('click', () => this.setCollapsed(false));
    this.collapseBtn.addEventListener('click', () => this.setCollapsed(true));
    setClass(host, 'is-collapsed', stored(COLLAPSE_KEY) === '1');
    host.append(this.grip, this.strip, this.column);
    (document.getElementById('overlay-root') ?? document.body).append(this.fly);
    document.addEventListener('pointerdown', (e) => { if (this.flyOpen && !this.fly.contains(e.target as Node) && !this.strip.contains(e.target as Node)) this.closeFly(); }, true);
    document.addEventListener('keydown', (e) => { if (this.flyOpen && e.key === 'Escape') this.closeFly(); });
    this.bindGrip();
    live = this;
    commands.add({ id: 'dock-more', label: 'More Panels', icon: 'dock', group: 'Window', run: () => { if (this.host.offsetWidth) this.openMore(this.isCollapsed() ? this.moreStrip : this.more); } });
    for (const p of pending.splice(0)) this.add(p);
  }

  enter(): void {
    const next = spaceNow();
    if (next === this.space) return;
    this.closeFly();
    if (this.moreMenu.isOpen) this.moreMenu.close();
    this.scrolls.set(this.space, this.column.scrollTop);
    const before = new Set(this.sorted().filter((g) => this.visible(g)));
    this.space = next;
    this.arrange(before);
    this.column.scrollTop = this.scrolls.get(next) ?? 0;
  }

  private get mine(): Arrangement { return this.spaces[this.space] ?? {}; }

  private keep(change: Arrangement): void {
    this.spaces = { ...this.spaces, [this.space]: { ...this.mine, ...change } };
    store(SPACE_KEY, JSON.stringify(this.spaces));
  }

  private visible(g: Group): boolean {
    const id = g.panel.id;
    return this.mine.panels?.[id] ?? (this.oldOrder.length > 0 || dockSet(this.space).includes(id));
  }

  private sorted(): Group[] {
    return Array.from(this.groups.values()).sort((a, b) => this.rank(a) - this.rank(b));
  }

  private arrange(before?: ReadonlySet<Group>): void {
    this.closeFly();
    const held = document.activeElement instanceof HTMLElement && this.column.contains(document.activeElement) ? document.activeElement : null;
    let rootAt: Element | null = this.column.firstElementChild, stripAt: Element | null = this.strip.firstElementChild?.nextElementSibling ?? null;
    for (const g of this.sorted()) {
      const on = this.visible(g);
      setClass(g.root, 'is-away', !on);
      setClass(g.strip, 'is-away', !on);
      if (g.root === rootAt) rootAt = rootAt.nextElementSibling;
      else { const at = g.body.scrollTop; this.column.insertBefore(g.root, rootAt); if (at) g.body.scrollTop = at; }
      if (g.strip === stripAt) stripAt = stripAt.nextElementSibling;
      else this.strip.insertBefore(g.strip, stripAt);
      this.paint(g, on && !before?.has(g));
    }
    this.crown();
    if (held && document.activeElement !== held && held.isConnected && held.offsetParent) held.focus({ preventScroll: true });
  }

  private crown(): void {
    const first = this.sorted().find((g) => this.visible(g))?.root;
    if (first && this.collapseBtn.parentElement !== first) first.appendChild(this.collapseBtn);
    setClass(this.column, 'is-bare', !first);
  }

  setPanel(id: string, on: boolean): void {
    const g = this.groups.get(id);
    if (!g || this.visible(g) === on) return;
    this.keep({ panels: { ...this.mine.panels, [id]: on } });
    this.arrange(new Set(this.sorted().filter((x) => x !== g)));
  }

  private openMore(from: HTMLElement): void {
    if (performance.now() - this.menuClosedAt < 250) return;
    const ids = this.ids().filter((id) => workspace === 'bim' || !id.startsWith('bim'));
    this.moreMenu.setItems(dockGroups(ids).map((g) => ({ label: g.label, items: g.ids.map((id) => `dock-panel-${id}`) })));
    this.moreMenu.relabel();
    from.focus({ preventScroll: true });
    const r = from.getBoundingClientRect();
    this.moreMenu.openAt(Math.round(r.left), Math.round(r.top));
  }

  add(panel: DockPanel): void {
    if (this.groups.has(panel.id)) return;
    const root = el(`<section class="cv-group" data-panel="${panel.id}"><button class="cv-group-head" type="button" aria-expanded="true"><span class="cv-group-grip" aria-hidden="true">${icon('grip', 14)}</span><span class="cv-group-icon">${icon(panel.icon, 16)}</span><span class="cv-group-label"></span><span class="cv-group-chev">${icon('chevronDown', 12)}</span></button><div class="cv-group-body"></div><div class="cv-dock-split" role="separator" aria-orientation="horizontal" tabindex="0"></div></section>`);
    const head = q<HTMLButtonElement>(root, '.cv-group-head');
    const body = q(root, '.cv-group-body');
    const label = q(root, '.cv-group-label');
    const strip = el<HTMLButtonElement>(`<button class="cv-strip-btn" type="button" data-strip="${panel.id}">${icon(panel.icon, 18)}</button>`);
    const split = q(root, '.cv-dock-split');
    const paint = (): void => {
      setText(label, t(panel.label));
      head.title = t(panel.label);
      strip.title = t(panel.label);
      if (strip.getAttribute('aria-label') !== t(panel.label)) strip.setAttribute('aria-label', t(panel.label));
      const resize = `${t('Resize')} ${t(panel.label)}`;
      if (split.getAttribute('aria-label') !== resize) split.setAttribute('aria-label', resize);
    };
    paint();
    onLanguage(paint);
    setClass(root, 'is-grow', !!panel.grow);
    const group: Group = { panel, root, head, body, api: undefined, strip };
    this.groups.set(panel.id, group);
    if (panel.eager) this.raise(group);
    head.addEventListener('click', (e) => {
      if (this.justMoved) { this.justMoved = false; e.preventDefault(); return; }
      this.fold(panel.id);
    });
    strip.addEventListener('click', () => this.toggleFly(group));
    this.bindMove(group, q(root, '.cv-group-grip'));
    this.bindSplit(group, split);
    this.place(group);
    this.paint(group);
    const cmd = `dock-panel-${panel.id}`;
    if (!commands.get(cmd)) {
      commands.add({
        id: cmd,
        label: panel.label,
        icon: panel.icon,
        group: 'Panels',
        checked: () => this.visible(group),
        enabled: () => workspace === 'bim' || !panel.id.startsWith('bim'),
        run: (params) => {
          const on = typeof params?.show === 'boolean' ? params.show : !this.visible(group);
          if (on) document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: `panel:reveal:${panel.id}` } }));
          else this.setPanel(panel.id, false);
        },
      });
    }
  }

  private rank(g: Group): number {
    const order = this.mine.order ?? this.oldOrder;
    const at = (order.length ? order : dockSet(this.space)).indexOf(g.panel.id);
    return at >= 0 ? at : UNRANKED + (g.panel.order ?? 100);
  }

  private sized(g: Group): number {
    return this.mine.heights?.[g.panel.id] ?? this.oldHeights[g.panel.id] ?? DOCK_HEIGHTS[g.panel.id] ?? 0;
  }

  private setHeight(g: Group, px: number, save: boolean): void {
    const next = px > 0 ? Math.max(GROUP_MIN, Math.round(px)) : 0;
    const heights = { ...this.mine.heights, [g.panel.id]: next };
    if (save) this.keep({ heights });
    else this.spaces = { ...this.spaces, [this.space]: { ...this.mine, heights } };
    this.paint(g);
  }

  private bindSplit(g: Group, split: HTMLElement): void {
    split.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      const y0 = e.clientY, h0 = g.root.getBoundingClientRect().height;
      let last = h0;
      split.setPointerCapture(e.pointerId);
      setClass(split, 'is-dragging', true);
      const move = (ev: PointerEvent): void => {
        last = Math.min(this.column.clientHeight, h0 + (ev.clientY - y0));
        this.setHeight(g, last, false);
      };
      const up = (): void => {
        split.removeEventListener('pointermove', move);
        split.removeEventListener('pointerup', up);
        split.removeEventListener('pointercancel', up);
        setClass(split, 'is-dragging', false);
        this.setHeight(g, last, true);
      };
      split.addEventListener('pointermove', move);
      split.addEventListener('pointerup', up);
      split.addEventListener('pointercancel', up);
    });
    split.addEventListener('keydown', (e) => {
      const step = e.key === 'ArrowUp' ? -16 : e.key === 'ArrowDown' ? 16 : 0;
      if (!step) return;
      e.preventDefault();
      this.setHeight(g, (this.sized(g) || g.root.getBoundingClientRect().height) + step, true);
    });
    split.addEventListener('dblclick', () => this.setHeight(g, 0, true));
  }

  private slotAt(y: number, moving: Group): { before: Group | null; top: number } {
    const rest = this.sorted().filter((g) => g !== moving && this.visible(g) && g.root.parentElement === this.column);
    const base = this.column.getBoundingClientRect().top - this.column.scrollTop;
    for (const g of rest) {
      const r = g.root.getBoundingClientRect();
      if (y < r.top + r.height / 2) return { before: g, top: r.top - base };
    }
    const end = rest[rest.length - 1]?.root.getBoundingClientRect();
    return { before: null, top: end ? end.bottom - base : 0 };
  }

  private bindMove(g: Group, grip: HTMLElement): void {
    grip.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 || this.isCollapsed()) return;
      const y0 = e.clientY;
      let moving = false, slot: { before: Group | null; top: number } | null = null;
      const move = (ev: PointerEvent): void => {
        if (!moving && Math.abs(ev.clientY - y0) < DRAG_START) return;
        if (!moving) { moving = true; setClass(g.root, 'is-moving', true); setClass(this.column, 'is-arranging', true); }
        slot = this.slotAt(ev.clientY, g);
        this.dropLine.style.transform = `translateY(${Math.round(slot.top)}px)`;
        setClass(this.dropLine, 'is-shown', true);
      };
      const up = (ev: PointerEvent): void => {
        document.removeEventListener('pointermove', move, true);
        document.removeEventListener('pointerup', up, true);
        document.removeEventListener('pointercancel', up, true);
        setClass(this.dropLine, 'is-shown', false);
        setClass(g.root, 'is-moving', false);
        setClass(this.column, 'is-arranging', false);
        if (!moving) return;
        this.justMoved = true;
        window.setTimeout(() => { this.justMoved = false; }, 0);
        if (ev.type === 'pointercancel' || !slot) return;
        this.moveBefore(g, slot.before);
      };
      document.addEventListener('pointermove', move, true);
      document.addEventListener('pointerup', up, true);
      document.addEventListener('pointercancel', up, true);
    });
  }

  private moveBefore(g: Group, before: Group | null): void {
    const was = this.sorted().filter((x) => this.visible(x)).map((x) => x.panel.id);
    const ids = was.filter((id) => id !== g.panel.id);
    const at = before ? ids.indexOf(before.panel.id) : ids.length;
    ids.splice(at < 0 ? ids.length : at, 0, g.panel.id);
    if (ids.join('|') === was.join('|')) return;
    this.keep({ order: ids });
    this.arrange(new Set(this.groups.values()));
  }

  has(id: string): boolean {
    return this.groups.has(id);
  }

  ids(): string[] {
    return Array.from(this.groups.keys());
  }

  isFolded(id: string): boolean {
    return this.mine.folded?.[id] ?? !!this.oldFolded[id];
  }

  fold(id: string, folded?: boolean): void {
    const g = this.groups.get(id);
    if (!g) return;
    this.keep({ folded: { ...this.mine.folded, [id]: folded ?? !this.isFolded(id) } });
    this.paint(g);
  }

  reveal(id: string): void {
    const g = this.groups.get(id);
    if (!g) return;
    if (atHome && g.panel.home) {
      if (this.flyOpen?.g === g) return;
      this.fold(id, false);
      this.setPanel(id, true);
      this.toggleFly(g);
      [...g.body.querySelectorAll<HTMLElement>('input')].find((n) => n.offsetParent)?.focus({ preventScroll: true });
      return;
    }
    if (this.isCollapsed()) this.setCollapsed(false);
    this.setPanel(id, true);
    this.fold(id, false);
    g.root.scrollIntoView({ block: 'nearest' });
  }

  resetLayout(): void {
    this.closeFly();
    this.oldFolded = {};
    this.oldOrder = [];
    this.oldHeights = {};
    this.spaces = {};
    store(STATE_KEY, '{}');
    store(ORDER_KEY, '[]');
    store(HEIGHT_KEY, '{}');
    store(SPACE_KEY, '{}');
    this.arrange();
    this.column.scrollTop = 0;
    this.deps.commit(300);
  }

  private place(group: Group): void {
    const rank = this.rank(group);
    const next = this.sorted().find((g) => g !== group && this.rank(g) > rank);
    const rootAt = next ? next.root : this.dropLine;
    const stripAt = next ? next.strip : this.moreStrip;
    setClass(group.root, 'is-away', !this.visible(group));
    setClass(group.strip, 'is-away', !this.visible(group));
    if (group.root.nextElementSibling !== rootAt || group.root.parentElement !== this.column) this.column.insertBefore(group.root, rootAt);
    if (group.strip.nextElementSibling !== stripAt || group.strip.parentElement !== this.strip) this.strip.insertBefore(group.strip, stripAt);
    this.crown();
  }

  isCollapsed(): boolean {
    return this.host.classList.contains('is-collapsed');
  }

  setCollapsed(on: boolean): void {
    this.closeFly();
    store(COLLAPSE_KEY, on ? '1' : '0');
    setClass(this.host, 'is-collapsed', on);
  }

  private toggleFly(g: Group): void {
    this.raise(g);
    const same = this.flyOpen?.g === g;
    this.closeFly();
    if (same) return;
    const mark = document.createComment(g.panel.id);
    g.root.replaceWith(mark);
    this.fly.appendChild(g.root);
    this.fly.style.visibility = 'hidden';
    setHidden(this.fly, false);
    this.flyOpen = { g, mark };
    setClass(g.strip, 'is-on', true);
    const r = g.strip.getBoundingClientRect(), st = this.strip.getBoundingClientRect();
    this.fly.style.right = atHome ? '12px' : `${Math.round(window.innerWidth - st.left + 6)}px`;
    this.fly.style.top = atHome ? '48px' : `${Math.round(Math.max(8, Math.min(r.top, window.innerHeight - this.fly.offsetHeight - 8)))}px`;
    this.fly.style.visibility = '';
    if (g.api && g.api.show) g.api.show();
  }

  closeFly(): void {
    const o = this.flyOpen;
    if (!o) return;
    this.flyOpen = null;
    o.mark.replaceWith(o.g.root);
    setClass(o.g.strip, 'is-on', false);
    setHidden(this.fly, true);
  }

  private paint(g: Group, wake = this.visible(g)): void {
    const folded = this.isFolded(g.panel.id);
    const h = folded ? 0 : this.sized(g);
    setClass(g.root, 'is-folded', folded);
    setClass(g.root, 'is-sized', h > 0);
    setStyleVar(g.root, '--group-h', h > 0 ? `${h}px` : '');
    setHidden(g.body, folded);
    g.head.setAttribute('aria-expanded', String(!folded));
    if (!wake || folded) return;
    this.raise(g);
    if (g.api && g.api.show) g.api.show();
  }

  /** A panel is built when it is first seen. */
  private raise(g: Group): void {
    if (g.built) return;
    g.built = true;
    g.api = g.panel.build(g.body);
  }

  private bindGrip(): void {
    this.grip.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      const x0 = e.clientX, w0 = this.deps.width();
      let last = w0;
      this.grip.setPointerCapture(e.pointerId);
      setClass(this.grip, 'is-dragging', true);
      const move = (ev: PointerEvent): void => {
        last = clampWidth(w0 + (x0 - ev.clientX));
        this.deps.preview(last);
      };
      const up = (): void => {
        this.grip.removeEventListener('pointermove', move);
        this.grip.removeEventListener('pointerup', up);
        this.grip.removeEventListener('pointercancel', up);
        setClass(this.grip, 'is-dragging', false);
        this.deps.commit(last);
      };
      this.grip.addEventListener('pointermove', move);
      this.grip.addEventListener('pointerup', up);
      this.grip.addEventListener('pointercancel', up);
    });
    this.grip.addEventListener('keydown', (e) => {
      const step = e.key === 'ArrowLeft' ? 16 : e.key === 'ArrowRight' ? -16 : 0;
      if (!step) return;
      e.preventDefault();
      const next = clampWidth(this.deps.width() + step);
      this.deps.preview(next);
      this.deps.commit(next);
    });
    this.grip.addEventListener('dblclick', () => this.deps.commit(288));
  }
}
