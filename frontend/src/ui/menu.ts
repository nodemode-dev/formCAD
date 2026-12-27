import { el, isMac, q, setClass, setDisabled, setText, setTitle } from './dom';
import { icon } from './icons';
import type { Commands } from './commands';
import { onLanguage, t } from './i18n';
import { anyDialogOpen } from './dialogs';

export type MenuItem = string | '-' | SubMenu;
export interface SubMenu { label: string; items: MenuItem[] }
export interface MenuDef { label: string; items: MenuItem[] | (() => MenuItem[]) }

const isSub = (i: MenuItem): i is SubMenu => typeof i === 'object';

const MENU_SHARE = 0.75, MENU_PAD = 4;
export const menuCap = (top: number): number => Math.max(0, Math.min(Math.floor(window.innerHeight * MENU_SHARE), Math.floor(window.innerHeight - top - MENU_PAD)));
export const barFloor = (): number => { const r = document.querySelector('.cv-menubar')?.getBoundingClientRect(); return r && r.height > 0 ? r.bottom + MENU_PAD : MENU_PAD; };

export const moreHint = (): HTMLElement => el<HTMLElement>('<div class="cv-menu-more" aria-hidden="true"><svg viewBox="0 0 12 8"><path d="M1.5 1.5 6 6l4.5-4.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg></div>');

export function flagMore(panel: HTMLElement, list: HTMLElement, instant = false): void {
  const more = !panel.hidden && list.scrollHeight - list.clientHeight - list.scrollTop > 1;
  if (instant) setClass(panel, 'no-fade', true);
  setClass(panel, 'has-more', more);
  if (instant) { void getComputedStyle(panel.lastElementChild ?? panel).opacity; setClass(panel, 'no-fade', false); }
}

export function placeAt(panel: HTMLElement, x: number, y: number, floor: number): void {
  const { width: w, height: h } = panel.getBoundingClientRect();
  const left = Math.max(MENU_PAD, Math.min(x + w <= window.innerWidth - MENU_PAD ? x : x - w, window.innerWidth - w - MENU_PAD));
  const top = Math.max(floor, Math.min(y + h <= window.innerHeight - MENU_PAD ? y : y - h, window.innerHeight - h - MENU_PAD));
  panel.style.left = `${Math.round(left)}px`;
  panel.style.top = `${Math.round(top)}px`;
}

export interface MenuKeys { isOpen: () => boolean; rows: () => HTMLButtonElement[]; close: () => void; into?: (row: HTMLButtonElement) => boolean; out?: () => boolean }

export function menuKeys(m: MenuKeys): void {
  document.addEventListener('keydown', (e) => {
    if (!m.isOpen() || e.ctrlKey || e.metaKey || e.altKey) return;
    const rows = m.rows(), at = rows.indexOf(document.activeElement as HTMLButtonElement);
    const go = (i: number): void => rows[(i + rows.length) % rows.length]?.focus();
    if (e.key === 'Escape') { if (!m.out?.()) m.close(); }
    else if (e.key === 'Tab') m.close();
    else if (e.key === 'ArrowDown') go(at + 1);
    else if (e.key === 'ArrowUp') go(at < 0 ? -1 : at - 1);
    else if (e.key === 'Home') go(0);
    else if (e.key === 'End') go(-1);
    else if (e.key === 'ArrowLeft') m.out?.();
    else if (e.key === 'ArrowRight') { if (at >= 0) m.into?.(rows[at]); }
    else if ((e.key === 'Enter' || e.key === ' ') && at >= 0) { if (!m.into?.(rows[at])) rows[at].click(); }
    else return;
    e.preventDefault();
    e.stopImmediatePropagation();
  }, true);
}

export function trimSeparators(items: MenuItem[]): MenuItem[] {
  const out: MenuItem[] = [];
  for (const i of items) {
    if (i === '-') {
      if (out.length && out[out.length - 1] !== '-') out.push(i);
      continue;
    }
    out.push(isSub(i) ? { label: i.label, items: trimSeparators(i.items) } : i);
  }
  while (out.length && out[out.length - 1] === '-') out.pop();
  return out;
}

export const itemsOf = (def: MenuDef): MenuItem[] => trimSeparators(typeof def.items === 'function' ? def.items() : def.items);

export class PopupMenu {
  readonly panel: HTMLElement;
  private readonly list: HTMLElement;
  private rows: Array<{ id: string; node: HTMLButtonElement }> = [];
  private subs: Array<{ sub: SubMenu; node: HTMLButtonElement; menu: PopupMenu }> = [];
  private key = '';
  private openSub: PopupMenu | null = null;
  private subTop = 0;
  private floor: number | null = null;
  private back: HTMLElement | null = null;
  onClose: (() => void) | null = null;

  constructor(private readonly commands: Commands, private readonly parent: PopupMenu | null = null, standalone = false) {
    this.panel = el<HTMLElement>('<div class="cv-menu" role="menu" hidden><div class="cv-menu-list" role="none"></div></div>');
    this.list = q(this.panel, '.cv-menu-list');
    this.panel.appendChild(moreHint());
    document.getElementById('overlay-root')?.appendChild(this.panel);
    this.panel.addEventListener('contextmenu', (e) => e.preventDefault());
    this.list.addEventListener('scroll', () => { if (this.list.scrollTop !== this.subTop) this.closeSub(); this.showMore(); }, { passive: true });
    if (!standalone) return;
    document.addEventListener('pointerdown', (e) => { if (this.isOpen && !this.contains(e.target as Node)) this.close(); }, true);
    menuKeys({
      isOpen: () => this.isOpen,
      rows: () => this.deepest().items(),
      close: () => this.close(),
      into: (row) => { const sub = this.deepest().openSubAt(row); sub?.items()[0]?.focus(); return !!sub; },
      out: () => this.deepest().leave(),
    });
  }

  get isOpen(): boolean { return !this.panel.hidden; }

  contains(n: Node): boolean { return this.panel.contains(n) || !!this.openSub?.contains(n); }

  setItems(items: MenuItem[]): void {
    const key = JSON.stringify(items);
    if (key === this.key) return;
    this.key = key;
    this.closeSub();
    for (const s of this.subs) s.menu.panel.remove();
    this.list.replaceChildren();
    this.rows = [];
    this.subs = [];
    for (const item of items) {
      if (item === '-') {
        this.list.appendChild(el<HTMLElement>('<div class="cv-menu-sep"></div>'));
        continue;
      }
      if (isSub(item)) {
        const node = el<HTMLButtonElement>(`<button class="cv-menu-item cv-menu-sub" role="menuitem" aria-haspopup="menu" type="button"><span class="cv-menu-check"></span><span class="cv-menu-label"></span><span class="cv-menu-keys">${icon('chevronRight', 12)}</span></button>`);
        setText(q(node, '.cv-menu-label'), t(item.label));
        const menu = new PopupMenu(this.commands, this);
        menu.setItems(item.items);
        node.addEventListener('pointerenter', () => this.showSub(menu, node));
        node.addEventListener('click', () => this.showSub(menu, node));
        this.subs.push({ sub: item, node, menu });
        this.list.appendChild(node);
        continue;
      }
      const cmd = this.commands.get(item);
      if (!cmd) continue;
      const node = el<HTMLButtonElement>(`<button class="cv-menu-item" role="menuitem" type="button"><span class="cv-menu-check">${icon('check', 14)}</span><span class="cv-menu-label"></span><span class="cv-menu-keys"></span></button>`);
      setText(q(node, '.cv-menu-keys'), this.commands.keyLabel(cmd));
      node.addEventListener('pointerenter', () => this.closeSub());
      node.addEventListener('click', () => { this.root().close(); this.commands.run(item); });
      node.dataset.item = item;
      this.rows.push({ id: item, node });
      this.list.appendChild(node);
    }
  }

  private root(): PopupMenu {
    let m: PopupMenu = this;
    while (m.parent) m = m.parent;
    return m;
  }

  items(): HTMLButtonElement[] {
    return Array.from(this.list.children).filter((n): n is HTMLButtonElement => n instanceof HTMLButtonElement && !n.disabled);
  }

  deepest(): PopupMenu {
    let m: PopupMenu = this;
    while (m.openSub?.isOpen) m = m.openSub;
    return m;
  }

  openSubAt(row: HTMLElement): PopupMenu | null {
    const s = this.subs.find((x) => x.node === row);
    if (!s) return null;
    this.showSub(s.menu, row);
    return s.menu;
  }

  leave(): boolean {
    const p = this.parent;
    if (!p) return false;
    const row = p.subs.find((x) => x.menu === this)?.node;
    p.closeSub();
    row?.focus();
    return true;
  }

  private showSub(menu: PopupMenu, row: HTMLElement): void {
    if (this.openSub === menu && menu.isOpen) return;
    this.closeSub();
    this.openSub = menu;
    this.subTop = this.list.scrollTop;
    setClass(row, 'is-open', true);
    menu.onClose = () => setClass(row, 'is-open', false);
    menu.openBeside(row.getBoundingClientRect());
  }

  private closeSub(): void {
    const s = this.openSub;
    this.openSub = null;
    s?.close();
  }

  openAt(x: number, y: number): void {
    const from = document.activeElement;
    if (from instanceof HTMLElement && !from.closest('.cv-menu')) this.back = from;
    this.floor = barFloor();
    this.refresh();
    this.panel.style.visibility = 'hidden';
    this.panel.hidden = false;
    this.panel.style.maxHeight = `${menuCap(this.floor)}px`;
    this.list.scrollTop = 0;
    placeAt(this.panel, x, y, this.floor);
    this.showMore(true);
    this.panel.style.visibility = '';
  }

  openUnder(x: number, y: number): void {
    this.floor = y;
    this.refresh();
    this.panel.style.visibility = 'hidden';
    this.panel.hidden = false;
    this.panel.style.maxHeight = `${menuCap(y)}px`;
    this.list.scrollTop = 0;
    const w = this.panel.offsetWidth;
    const left = Math.max(MENU_PAD, Math.min(x, window.innerWidth - w - MENU_PAD));
    this.panel.style.left = `${Math.round(left)}px`;
    this.panel.style.top = `${Math.round(y)}px`;
    this.showMore(true);
    this.panel.style.visibility = '';
  }

  private openBeside(row: DOMRect): void {
    this.refresh();
    this.panel.style.visibility = 'hidden';
    this.panel.hidden = false;
    const floor = this.root().floor, pad = MENU_PAD;
    this.panel.style.maxHeight = floor === null ? '' : `${menuCap(floor)}px`;
    this.list.scrollTop = 0;
    const w = this.panel.offsetWidth, h = this.panel.offsetHeight;
    const right = row.right - 2, left = row.left - w + 2;
    const x = right + w <= window.innerWidth - pad ? right : Math.max(pad, left);
    const y = Math.max(floor ?? pad, Math.min(row.top - pad, window.innerHeight - h - pad));
    this.panel.style.left = `${Math.round(x)}px`;
    this.panel.style.top = `${Math.round(y)}px`;
    this.showMore(true);
    this.panel.style.visibility = '';
  }

  private showMore(instant = false): void {
    if (this.root().floor !== null) flagMore(this.panel, this.list, instant);
  }

  refresh(): void {
    for (const r of this.rows) {
      const cmd = this.commands.get(r.id);
      if (!cmd) continue;
      setText(q(r.node, '.cv-menu-label'), t(this.commands.label(cmd)));
      setDisabled(r.node, !this.commands.enabled(cmd));
      const why = t(this.commands.why(cmd));
      if (why || r.node.dataset.why) { setTitle(r.node, why); r.node.dataset.why = why; }
      setClass(r.node, 'is-checked', !!cmd.checked?.());
    }
  }

  relabel(): void {
    this.refresh();
    for (const s of this.subs) {
      setText(q(s.node, '.cv-menu-label'), t(s.sub.label));
      s.menu.relabel();
    }
  }

  close(): void {
    this.closeSub();
    if (this.panel.hidden) return;
    const inside = this.panel.contains(document.activeElement), back = this.back;
    this.back = null;
    this.panel.hidden = true;
    if (inside && back?.isConnected) back.focus();
    this.onClose?.();
  }
}

export class MenuBar {
  private readonly bars: Array<{ btn: HTMLButtonElement; menu: PopupMenu; def: MenuDef }> = [];
  private openIndex = -1;
  private returnTo: HTMLElement | null = null;
  private typed = '';
  private typedAt = 0;
  private altLone = false;
  private barBack: HTMLElement | null = null;

  private firstHidden = Number.MAX_SAFE_INTEGER;

  private fit(host: HTMLElement): void {
    const n = this.bars.length - 1;
    if (n < 1 || !host.offsetParent) return;
    const more = this.bars[n].btn;
    for (const b of this.bars) b.btn.hidden = false;
    const gap = 2, avail = host.clientWidth;
    const ws = this.bars.slice(0, n).map((b) => b.btn.offsetWidth);
    const total = ws.reduce((a, w) => a + w + gap, 0) - gap;
    if (total <= avail) { more.hidden = true; this.firstHidden = Number.MAX_SAFE_INTEGER; return; }
    const reserve = more.offsetWidth + gap;
    let used = 0, k = 0;
    while (k < n && used + ws[k] + gap + reserve <= avail) { used += ws[k] + gap; k++; }
    for (let i = k; i < n; i++) this.bars[i].btn.hidden = true;
    this.firstHidden = k;
    if (this.openIndex >= 0 && this.bars[this.openIndex].btn.hidden) this.close();
  }

  private spill(): MenuItem[] {
    return this.bars.slice(this.firstHidden, this.bars.length - 1).map((b) => ({ label: b.def.label, items: itemsOf(b.def) }));
  }

  constructor(host: HTMLElement, commands: Commands, defs: MenuDef[]) {
    for (const def of [...defs, { label: 'More', items: () => this.spill() }]) {
      const btn = el<HTMLButtonElement>('<button class="cv-menu-btn" type="button" aria-haspopup="menu"></button>');
      setText(btn, t(def.label));
      host.appendChild(btn);
      const menu = new PopupMenu(commands);
      const idx = this.bars.length;
      menu.onClose = () => {
        if (this.openIndex !== idx) return;
        const inside = !!document.activeElement?.closest('.cv-menu'), back = this.returnTo;
        this.openIndex = -1;
        setClass(btn, 'is-open', false);
        this.returnTo = null;
        if (inside && back?.isConnected) back.focus();
      };
      btn.addEventListener('pointerdown', (e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        if (this.openIndex === idx) this.close(); else this.open(idx);
      });
      btn.addEventListener('pointerenter', () => { if (this.openIndex >= 0 && this.openIndex !== idx) this.open(idx); });
      this.bars.push({ btn, menu, def });
    }
    document.addEventListener('pointerdown', (e) => {
      if (this.openIndex < 0) return;
      const m = this.bars[this.openIndex];
      const n = e.target as Node;
      if (!m.menu.contains(n) && !m.btn.contains(n)) this.close();
    }, true);
    window.addEventListener('resize', () => this.close());
    window.addEventListener('blur', () => {
      this.close();
      this.altLone = false;
      setClass(document.documentElement, 'is-menu-mnemonics', false);
    });
    document.addEventListener('keydown', (e) => this.key(e), true);
    document.addEventListener('keyup', (e) => this.altUp(e), true);
    document.addEventListener('pointerdown', () => { this.altLone = false; }, true);
    onLanguage(() => {
      for (const b of this.bars) {
        setText(b.btn, t(b.def.label));
        b.menu.relabel();
      }
      this.fit(host);
    });
    this.bars[this.bars.length - 1].btn.hidden = true;
    new ResizeObserver(() => this.fit(host)).observe(host);
  }

  get isOpen(): boolean { return this.openIndex >= 0; }

  private altUp(e: KeyboardEvent): void {
    if (e.key !== 'Alt') return;
    setClass(document.documentElement, 'is-menu-mnemonics', false);
    if (!this.altLone) return;
    this.altLone = false;
    if (this.openIndex >= 0 || anyDialogOpen() || !this.bars.length) return;
    e.preventDefault();
    const from = document.activeElement;
    this.barBack = from instanceof HTMLElement && !this.bars.some((b) => b.btn === from) ? from : this.barBack;
    this.bars[0].btn.focus();
  }

  private leaveBar(): void {
    const back = this.barBack;
    this.barBack = null;
    if (back?.isConnected && back !== document.body) back.focus(); else (document.activeElement as HTMLElement | null)?.blur();
  }

  private key(e: KeyboardEvent): void {
    const stop = (): void => { e.preventDefault(); e.stopPropagation(); };
    if (e.key === 'Alt') {
      if (!e.repeat && !isMac && this.openIndex < 0 && !anyDialogOpen() && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
        this.altLone = true;
        setClass(document.documentElement, 'is-menu-mnemonics', true);
      }
      return;
    }
    this.altLone = false;
    const first = (b: { btn: HTMLButtonElement }): string => (b.btn.textContent ?? '').trim().charAt(0).toLowerCase();
    if (this.openIndex < 0) {
      if (anyDialogOpen() || e.ctrlKey || e.metaKey) return;
      const at = this.bars.findIndex((b) => b.btn === document.activeElement);
      if (at >= 0 && !e.altKey && !e.shiftKey) {
        const step = e.key === 'ArrowLeft' || e.key === 'End' ? -1 : 1;
        const focus = (i: number): void => {
          for (let k = 0; k < this.bars.length; k++) {
            const b = this.bars[(((i + k * step) % this.bars.length) + this.bars.length) % this.bars.length].btn;
            if (!b.hidden) { b.focus(); return; }
          }
        };
        if (e.key === 'ArrowRight') { stop(); focus(at + 1); return; }
        if (e.key === 'ArrowLeft') { stop(); focus(at - 1); return; }
        if (e.key === 'Home') { stop(); focus(0); return; }
        if (e.key === 'End') { stop(); focus(-1); return; }
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Enter' || e.key === ' ') { stop(); this.open(at, true); return; }
        if (e.key === 'Escape') { stop(); this.leaveBar(); return; }
        if (e.key.length === 1 && /\S/.test(e.key)) {
          const hit = this.bars.findIndex((b) => first(b) === e.key.toLowerCase());
          if (hit >= 0) { stop(); this.open(hit, true); }
          return;
        }
      }
      if (e.key === 'F10' && !e.altKey && !e.shiftKey && this.bars[0]?.btn.offsetParent) { stop(); this.open(0, true); return; }
      if (!e.altKey || e.shiftKey || isMac || !/^Key[A-Z]$/.test(e.code)) return;
      const letter = e.code.slice(3).toLowerCase();
      const hits = this.bars.map((b, i) => (first(b) === letter ? i : -1)).filter((i) => i >= 0);
      if (!hits.length || !this.bars[0].btn.offsetParent) return;
      stop();
      this.open(hits[0], true);
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const cur = this.bars[this.openIndex].menu.deepest(), items = cur.items(), row = document.activeElement, at = items.findIndex((n) => n === row);
    const go = (i: number): void => { if (items.length) items[(i + items.length) % items.length].focus(); };
    if (e.key === 'ArrowDown') { stop(); go(at + 1); }
    else if (e.key === 'ArrowUp') { stop(); go(at < 0 ? -1 : at - 1); }
    else if (e.key === 'Home') { stop(); go(0); }
    else if (e.key === 'End') { stop(); go(-1); }
    else if (e.key === 'ArrowRight') {
      stop();
      const sub = at >= 0 ? cur.openSubAt(items[at]) : null;
      if (sub) sub.items()[0]?.focus(); else this.open((this.openIndex + 1) % this.bars.length, true);
    } else if (e.key === 'ArrowLeft') {
      stop();
      if (!cur.leave()) this.open((this.openIndex + this.bars.length - 1) % this.bars.length, true);
    } else if ((e.key === 'Enter' || e.key === ' ') && at >= 0) {
      stop();
      const sub = cur.openSubAt(items[at]);
      if (sub) sub.items()[0]?.focus(); else items[at].click();
    } else if (e.key === 'Escape') {
      stop();
      if (!cur.leave()) this.close();
    } else if (e.key === 'Tab') {
      stop();
      this.close();
    } else if (e.key.length === 1 && /\S/.test(e.key) && !e.shiftKey) {
      stop();
      const now = performance.now(), word = now - this.typedAt < 700 ? this.typed + e.key.toLowerCase() : e.key.toLowerCase();
      this.typed = word;
      this.typedAt = now;
      const starts = (n: HTMLElement): boolean => (n.querySelector('.cv-menu-label')?.textContent ?? '').trim().toLowerCase().startsWith(word);
      const from = word.length === 1 ? at + 1 : Math.max(0, at);
      for (let k = 0; k < items.length; k++) {
        const n = items[(from + k) % items.length];
        if (starts(n)) { n.focus(); break; }
      }
    }
  }

  open(i: number, keyboard = false): void {
    const from = document.activeElement, keep = this.returnTo;
    if (i === this.bars.length - 1 && this.bars[i].btn.hidden) i = 0;
    this.shut();
    this.returnTo = keep ?? (keyboard && from instanceof HTMLElement && !from.closest('.cv-menu') ? from : null);
    const b = this.bars[i];
    b.menu.setItems(itemsOf(b.def));
    this.openIndex = i;
    setClass(b.btn, 'is-open', true);
    const r = (b.btn.hidden ? this.bars[this.bars.length - 1].btn : b.btn).getBoundingClientRect();
    b.menu.openUnder(r.left, r.bottom + 4);
    if (keyboard) b.menu.items()[0]?.focus();
  }

  private shut(): void {
    if (this.openIndex < 0) return;
    const b = this.bars[this.openIndex];
    this.openIndex = -1;
    setClass(b.btn, 'is-open', false);
    b.menu.close();
  }

  close(): void {
    const inside = !!document.activeElement?.closest('.cv-menu');
    this.shut();
    const back = this.returnTo;
    this.returnTo = null;
    if (inside && back && back.isConnected) back.focus();
  }
}
