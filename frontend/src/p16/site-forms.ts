import { el, q, setClass, setText, store, stored } from '../ui/dom';
import { t } from '../ui/i18n';
import { ICONS } from '../ui/icons';
import { button, keyedList, LONG, section as plain, selectCtl, textField } from './kit';
import { siteView, type PickKind } from './site-view';
import { bim, type Json } from './store';

export interface Section { root: HTMLElement; body: HTMLElement; paint?: () => void }

const FOLDS = 'formCAD.site.folds';
const OPEN = new Set(['Survey points', 'Draw an alignment', 'Parcels', 'Rainfall curves', 'Place on the map', 'Plan and profile sheets']);

const SHEETS: Array<{ title: string; root: HTMLElement; paint: () => void }> = [];

/** A part of the panel that folds. Opening one folds the others of the same tab, so that a tab stays short. */
export function section(title: string): { root: HTMLElement; body: HTMLElement; head: HTMLElement } {
  const s = plain(title);
  const all = (): Record<string, boolean> => { try { return (JSON.parse(stored(FOLDS) ?? '{}') ?? {}) as Record<string, boolean>; } catch { return {}; } };
  const open = (): boolean => all()[title] ?? OPEN.has(title);
  const paint = (): void => { setClass(s.root, 'is-folded', !open()); s.head.setAttribute('aria-expanded', String(open())); };
  const flip = (): void => {
    const next = { ...all(), [title]: !open() };
    const others = next[title] ? SHEETS.filter((x) => x.title !== title && x.root.parentElement === s.root.parentElement && x.root.isConnected && !x.root.classList.contains('is-gone') && !x.root.classList.contains('is-folded')) : [];
    const top = s.head.getBoundingClientRect().top;
    for (const x of others) next[x.title] = false;
    store(FOLDS, JSON.stringify(next));
    for (const x of others) x.paint();
    paint();
    let list = s.root.parentElement;
    while (list && !/auto|scroll/.test(getComputedStyle(list).overflowY)) list = list.parentElement;
    if (others.length && list) list.scrollTop += s.head.getBoundingClientRect().top - top;
  };
  SHEETS.push({ title, root: s.root, paint: () => paint() });
  s.root.classList.add('site-sec');
  s.head.setAttribute('role', 'button');
  s.head.tabIndex = 0;
  s.head.addEventListener('click', flip);
  s.head.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); flip(); } });
  paint();
  return s;
}

export const site = <T = Json>(op: string, v: Json = {}): Promise<T | null> => bim.siteCall<Json>('POST', `do/${op}`, v).then((r) => (r ? (r.result as T) : null));
export const ask = (op: string, v: Json = {}): Promise<Json | null> => bim.docCall<Json>('POST', `site/do/${op}`, v, false).then((r) => (r ? (r.result as Json) : null));
export const rows = (k: string): Json[] => ((bim.site?.[k] ?? []) as Json[]);
export const m = (v: unknown, d = 2): string => (Number(v) / 1000).toFixed(d);
export const mm = (v: number | null, d = 0): number => (v === null ? d : v * 1000);

export function pick(kind: PickKind, hint: string, done: (p: number[][]) => void, most?: number): void {
  siteView()?.start({ kind, hint: t(hint), most, done });
}

export function numbers(s: string): number[] { return s.split(/[,;\s]+/).filter(Boolean).map(Number).filter((n) => Number.isFinite(n)); }

export function lines(label: string, value: string, count: number): { el: HTMLElement; get(): string; set(v: string): void } {
  const root = el(`<label class="cv-field bim-lines-field"><span></span><textarea class="cv-input bim-lines" rows="${count}" spellcheck="false"></textarea></label>`);
  setText(q(root, 'span'), t(label));
  const area = q<HTMLTextAreaElement>(root, 'textarea');
  area.defaultValue = value;
  area.addEventListener('keydown', (e) => e.stopPropagation());
  return { el: root, get: () => area.value, set: (v) => { if (area.value !== v) area.value = v; } };
}

export interface PlaceCtl { el: HTMLElement; get(): number[] | null; set(p: number[] | null): void }

export function placeCtl(label: string, hint: string, onPick?: () => void): PlaceCtl {
  const f = textField(label, '');
  f.input.placeholder = t('x, y in metres');
  const b = button('Pick', () => pick('point', hint, (p) => { set(p[0]); onPick?.(); }));
  const root = el('<div class="site-place"></div>');
  root.append(f.el, b);
  const set = (p: number[] | null): void => { f.input.value = p ? p.slice(0, 2).map((v) => m(v, 3)).join(', ') : ''; };
  return { el: root, set, get: () => { const n = numbers(f.get()); return n.length >= 2 ? [n[0] * 1000, n[1] * 1000] : null; } };
}

export interface ShapeCtl { el: HTMLElement; get(): number[][]; set(p: number[][]): void }

export function shapeCtl(label: string, kind: PickKind, hint: string, act = 'Draw', onDraw?: () => void): ShapeCtl {
  let pts: number[][] = [];
  const root = el('<div class="site-shape"><span class="site-shape-name"></span><output></output></div>');
  setText(q(root, '.site-shape-name'), t(label));
  const out = q(root, 'output');
  const paint = (): void => setText(out, pts.length ? `${pts.length} ${t('points')}` : t('not drawn'));
  const set = (p: number[][]): void => { pts = p; paint(); };
  root.append(button(act, () => pick(kind, hint, (p) => { set(p); onDraw?.(); })));
  paint();
  bim.onSwitch(() => set([]));
  return { el: root, set, get: () => pts };
}

export interface ChoiceCtl { el: HTMLElement; get(): string; set(v: string): void; paint(): void; input: HTMLSelectElement }

export function choice(label: string, read: () => Array<[string, string]>, empty: string, onChange?: () => void, latest = true): ChoiceCtl {
  const c = selectCtl(label, [['', empty]], onChange);
  const sel = c.input as HTMLSelectElement;
  let sig = '', known = new Set<string>();
  const paint = (): void => {
    const list = read();
    const next = JSON.stringify(list);
    if (next === sig) return;
    const fresh = sig !== '' ? list.filter(([k]) => !known.has(k)) : [];
    sig = next;
    known = new Set(list.map(([k]) => k));
    const keep = sel.value;
    setClass(c.el, 'is-stack', t(empty).length > LONG || list.some(([, n]) => n.length > LONG));
    sel.replaceChildren(new Option(t(empty), ''), ...list.map(([v, n]) => new Option(n, v)));
    const want = latest && fresh.length ? fresh[fresh.length - 1][0] : list.some(([k]) => k === keep) ? keep : latest ? list[list.length - 1]?.[0] ?? '' : '';
    sel.value = want;
    if (want !== keep) onChange?.();
  };
  return { el: c.el, input: sel, get: () => sel.value, set: (v) => { if (sel.value !== v) { sel.value = v; onChange?.(); } }, paint };
}

export const alignmentsOf = (): Array<[string, string]> => rows('alignments').map((a) => [String(a.id), String(a.name)]);

export function pair(...nodes: HTMLElement[]): HTMLElement { const r = el('<div class="site-pair"></div>'); r.append(...nodes); return r; }

export function thingList(empty: string, name: (x: Json) => string, meta: (x: Json) => string, remove: ((x: Json) => void) | null, onSelect?: (id: string) => void): { el: HTMLElement; paint(items: Json[]): void; selected(): string } {
  const host = el('<div class="bim-list site-list" role="list"></div>');
  const none = el('<div class="site-none"></div>');
  setText(none, t(empty));
  const root = el('<div class="site-list-box"></div>');
  root.append(host, none);
  let on = '', data = new Map<string, Json>();
  const mark = (): void => { for (const r of host.children) setClass(r, 'is-on', (r as HTMLElement).dataset.id === on); };
  const render = keyedList<Json>(host, () => {
    const r = el('<div class="bim-row site-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="bim-acts"></span></div>');
    if (remove) {
      const b = el('<button class="bim-mini" type="button" data-a="del"></button>');
      setText(b, t('Remove'));
      q(r, '.bim-acts').append(b);
    }
    r.addEventListener('click', (e) => {
      const x = data.get(r.dataset.id ?? '');
      if (!x) return;
      if ((e.target as Element).closest('[data-a="del"]')) { remove?.(x); return; }
      on = String(x.id);
      mark();
      onSelect?.(on);
    });
    return r;
  }, (r, x) => { r.dataset.id = String(x.id); setText(q(r, '.bim-name'), name(x)); setText(q(r, '.bim-meta'), meta(x)); }, (x) => String(x.id));
  return {
    el: root,
    paint(items) {
      data = new Map(items.map((x) => [String(x.id), x]));
      if (!data.has(on)) { on = String(items[items.length - 1]?.id ?? ''); onSelect?.(on); }
      render(items);
      setClass(none, 'is-gone', items.length > 0);
      mark();
    },
    selected: () => on,
  };
}

export interface GridCol { key: string; label: string; kind?: 'number' | 'text' | 'select' | 'check'; options?: ReadonlyArray<readonly [string, string]>; width?: string; wide?: boolean }

export function gridTable(cols: GridCol[], onChange?: () => void, fixedRows = false): { el: HTMLElement; get(): Json[]; set(r: Json[]): void; start(r: Json[]): void; add(r?: Json): void } {
  let first: Json[] = [];
  const wrap = el('<div class="site-grid"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
  setClass(wrap, 'is-cards', cols.some((c) => c.wide));
  const head = q(wrap, 'thead tr'), body = q(wrap, 'tbody');
  head.replaceChildren(...cols.map((c) => { const h = el('<th></th>'); setText(h, t(c.label)); if (c.width) h.style.width = c.width; return h; }), ...(fixedRows ? [] : [el('<th class="is-x"></th>')]));
  const make = (r: Json): HTMLElement => {
    const tr = el('<tr></tr>');
    for (const c of cols) {
      const td = el(`<td${c.wide ? ' class="is-wide"' : ''}></td>`);
      td.dataset.h = t(c.label);
      let i: HTMLInputElement | HTMLSelectElement;
      if (c.kind === 'select') {
        i = el<HTMLSelectElement>('<select class="bim-cell site-cell"></select>');
        for (const [v, n] of c.options ?? []) { const o = new Option(t(n), v); o.dataset.fixed = '1'; i.append(o); }
      } else i = el<HTMLInputElement>(c.kind === 'check' ? '<input type="checkbox">' : '<input class="bim-cell site-cell" type="text" spellcheck="false" autocomplete="off">');
      if (fixedRows && i instanceof HTMLInputElement) i.readOnly = true;
      i.dataset.k = c.key;
      i.setAttribute('aria-label', t(c.label));
      if (c.kind === 'check') (i as HTMLInputElement).checked = !!r[c.key]; else i.value = r[c.key] === undefined || r[c.key] === null ? '' : String(r[c.key]);
      i.addEventListener('keydown', (e) => { e.stopPropagation(); if ((e as KeyboardEvent).key === 'Enter') (i as HTMLElement).blur(); });
      i.addEventListener('change', () => onChange?.());
      td.append(i);
      tr.append(td);
    }
    if (!fixedRows) {
      const td = el('<td></td>');
      const x = el(`<button class="bim-mini bim-x" type="button">${ICONS.close}</button>`);
      x.title = t('Remove');
      x.setAttribute('aria-label', t('Remove'));
      x.addEventListener('click', () => { tr.remove(); onChange?.(); });
      td.append(x);
      tr.append(td);
    }
    return tr;
  };
  const read = (tr: Element): Json => {
    const o: Json = {};
    for (const c of cols) {
      const i = q<HTMLInputElement>(tr, `[data-k="${c.key}"]`);
      o[c.key] = c.kind === 'check' ? i.checked : c.kind === 'number' ? (i.value.trim() === '' || !Number.isFinite(Number(i.value.replace(',', '.'))) ? null : Number(i.value.replace(',', '.'))) : i.value.trim();
    }
    return o;
  };
  bim.onSwitch(() => fill(first));
  const fill = (r: Json[]): void => {
    const n = body.children.length;
    r.forEach((x, k) => {
      const tr = body.children[k];
      if (!tr) { body.append(make(x)); return; }
      for (const c of cols) {
        const i = q<HTMLInputElement>(tr, `[data-k="${c.key}"]`), v = x[c.key];
        const s = v === undefined || v === null ? '' : String(v);
        if (c.kind === 'check') i.checked = !!v; else if (i.value !== s) i.value = s;
      }
    });
    for (let k = n - 1; k >= r.length; k--) body.children[k].remove();
  };
  return {
    el: wrap,
    get: () => [...body.children].map(read),
    set: (r) => { if (!wrap.contains(document.activeElement)) fill(r); },
    start: (r) => { first = r; fill(r); },
    add: (r = {}) => { body.append(make(r)); wrap.scrollTop = wrap.scrollHeight; },
  };
}

const NS = 'http://www.w3.org/2000/svg';
export interface Series { pts: number[][]; cls: string; drag?: (i: number, x: number, y: number, done: boolean) => void }

export function chart(label: string, height = 150): { el: HTMLElement; set(s: Series[], opt?: { equal?: boolean; unitX?: string; unitY?: string }): void } {
  const root = el('<figure class="site-chart"><svg role="img"></svg><figcaption></figcaption></figure>');
  root.style.setProperty('--site-chart-h', `${height}px`);
  const svg = q<SVGSVGElement>(root, 'svg');
  svg.setAttribute('aria-label', t(label));
  const cap = q(root, 'figcaption');
  const W = 300, H = height, P = 6, L = 34, B = 14;
  let live: { s: Series; i: number } | null = null;
  let map = { x: (v: number): number => v, y: (v: number): number => v, ix: (v: number): number => v, iy: (v: number): number => v };
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  const node = (tag: string, a: Record<string, string | number>): SVGElement => { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(a)) n.setAttribute(k, String(v)); return n; };
  const at = (e: PointerEvent): [number, number] => { const r = svg.getBoundingClientRect(); return [map.ix(((e.clientX - r.left) / r.width) * W), map.iy(((e.clientY - r.top) / r.height) * H)]; };
  svg.addEventListener('pointermove', (e) => { if (live) { const [x, y] = at(e); live.s.drag?.(live.i, x, y, false); } });
  const end = (e: PointerEvent): void => { if (!live) return; const l = live; live = null; const [x, y] = at(e); l.s.drag?.(l.i, x, y, true); };
  svg.addEventListener('pointerup', end);
  bim.onSwitch(() => svg.replaceChildren());
  return {
    el: root,
    set(list, opt = {}) {
      const all = list.flatMap((s) => s.pts);
      if (!all.length) { svg.replaceChildren(); setText(cap, t('Nothing to show yet.')); return; }
      let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
      for (const [x, y] of all) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
      if (!live) {
        const px = x1 - x0 || 1, py = Math.max(y1 - y0, 1e-6);
        let kx = (W - L - P) / px, ky = (H - B - 2 * P) / (py * 1.1);
        if (opt.equal) kx = ky = Math.min(kx, ky);
        const ox = L + (W - L - P - px * kx) / 2, oy = P + (H - B - 2 * P + py * ky) / 2;
        map = { x: (v) => ox + (v - x0) * kx, y: (v) => oy - (v - y0) * ky, ix: (v) => x0 + (v - ox) / kx, iy: (v) => y0 + (oy - v) / ky };
      }
      const f = document.createDocumentFragment();
      const step = (span: number, n: number): number => { const r = span / n, k = 10 ** Math.floor(Math.log10(r || 1)); return ([1, 2, 5, 10].find((v) => v * k >= r) ?? 10) * k; };
      const dy = step(Math.max(y1 - y0, 1e-6), 3), dx = step(Math.max(x1 - x0, 1e-6), 4);
      for (let v = Math.ceil(y0 / dy) * dy; v <= y1 + 1e-9; v += dy) {
        f.append(node('line', { x1: L, x2: W - P, y1: map.y(v), y2: map.y(v), class: 'sc-grid' }));
        const tx = node('text', { x: L - 3, y: map.y(v) + 3, class: 'sc-tick', 'text-anchor': 'end' });
        tx.textContent = String(Number(v.toFixed(3)));
        f.append(tx);
      }
      for (let v = Math.ceil(x0 / dx) * dx; v <= x1 + 1e-9; v += dx) {
        const tx = node('text', { x: map.x(v), y: H - 3, class: 'sc-tick', 'text-anchor': 'middle' });
        tx.textContent = String(Number(v.toFixed(3)));
        f.append(tx);
      }
      for (const s of list) {
        if (s.pts.length > 1) f.append(node('polyline', { points: s.pts.map(([x, y]) => `${map.x(x).toFixed(1)},${map.y(y).toFixed(1)}`).join(' '), class: s.cls }));
        if (s.drag) s.pts.forEach(([x, y], i) => {
          const c = node('circle', { cx: map.x(x), cy: map.y(y), r: 4, class: 'sc-dot' });
          c.addEventListener('pointerdown', (e) => { live = { s, i }; svg.setPointerCapture((e as PointerEvent).pointerId); e.preventDefault(); });
          f.append(c);
        });
      }
      if (live) { const l = live; const s = list.find((x) => x.cls === l.s.cls && x.drag); if (s) live = { s, i: l.i }; }
      svg.replaceChildren(f);
      setText(cap, `${opt.unitX ?? ''}${opt.unitX && opt.unitY ? ' · ' : ''}${opt.unitY ?? ''}`);
    },
  };
}
