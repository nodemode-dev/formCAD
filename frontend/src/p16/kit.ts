import { el, setClass, setText } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { button, checkCtl as plainCheck, numberCtl as plainNumber, readout as baseReadout, reportBox as baseReport, selectCtl as plainSelect, textField as baseField, type ReportBox } from '../p14b/kit';
import { again, starts } from './fresh';
import { bim, NATIVE, type Json } from './store';

export { button, buttons, guard, dirOf } from '../p14b/kit';
export { section } from '../u8/ui';
export { lasts, starts } from './fresh';

function fresh<T extends unknown[]>(set: (...v: T) => void, start: T): (...v: T) => void {
  let first = start, building = true;
  queueMicrotask(() => { building = false; });
  bim.onSwitch(() => set(...first));
  return (...v) => { if (building) first = v; set(...v); };
}

export function reportBox(rows: number): ReportBox {
  const r = baseReport(rows);
  return { el: r.el, set: fresh<[string[], boolean?]>((lines, bad) => r.set(lines, bad), [[]]) };
}

export function readout(label: string): ReturnType<typeof baseReadout> {
  const r = baseReadout(label);
  return { ...r, set: fresh<[string]>((v) => r.set(v), ['']) };
}

export function textField(label: string, value = '', onChange?: (v: string) => void): ReturnType<typeof baseField> {
  const f = starts(baseField(label, value, onChange), value);
  if (!onChange) bim.onSwitch(() => again(f.input));
  return f;
}

export const numberCtl = (...a: Parameters<typeof plainNumber>): ReturnType<typeof plainNumber> => starts(plainNumber(...a), String(a[1]));

export function checkCtl(...a: Parameters<typeof plainCheck>): ReturnType<typeof plainCheck> {
  const c = plainCheck(...a);
  (c.input as HTMLInputElement).defaultChecked = !!a[1];
  return c;
}

export interface IdField { el: HTMLElement; input: HTMLInputElement; get(): string; set(v: string): void }

export function idField(label: string, kinds: readonly string[], onPick?: (id: string) => void): IdField {
  const f = textField(label, '');
  const b = button('Pick', () => {
    const on = !b.classList.contains('is-on');
    for (const x of document.querySelectorAll('.bim-idpick.is-on')) setClass(x as HTMLElement, 'is-on', false);
    setClass(b, 'is-on', on);
    b.setAttribute('aria-pressed', String(on));
    bim.want(on ? (p) => {
      const row = ((bim.building?.elements ?? []) as Json[]).find((x) => x.id === p.guid);
      if (p.model !== NATIVE || !row || !kinds.includes(String(row.kind))) return false;
      f.input.value = p.guid;
      onPick?.(p.guid);
      setClass(b, 'is-on', false);
      b.setAttribute('aria-pressed', 'false');
      return true;
    } : null);
  });
  b.classList.add('bim-idpick');
  b.title = t('Then click it in the view');
  bim.onSwitch(() => setClass(b, 'is-on', false));
  const row = el('<div class="bim-idrow"></div>');
  row.append(f.el, b);
  return { el: row, input: f.input, get: f.get, set: f.set };
}

export const IFC: FileKind[] = [{ name: 'IFC model', extensions: ['ifc', 'ifczip', 'ifcxml'] }];
export const IFC_SAVE: FileKind[] = [{ name: 'IFC model', extensions: ['ifc'] }, { name: 'Compressed IFC model', extensions: ['ifczip'] }];
export const BCF: FileKind[] = [{ name: 'BCF issues', extensions: ['bcf', 'bcfzip'] }];
export const IDS: FileKind[] = [{ name: 'IDS specification', extensions: ['ids', 'xml'] }];

export const pickIfc = (): Promise<string | null> => pickPath('open', 'Add IFC Model', '', IFC, 'Add');

export interface Row<T> { key: string; node: HTMLElement; data: T }

export function keyedList<T>(host: HTMLElement, make: (item: T) => HTMLElement, update: (node: HTMLElement, item: T) => void, keyOf: (item: T) => string): (items: T[]) => void {
  const rows = new Map<string, HTMLElement>();
  return (items) => {
    const want = new Set<string>();
    let prev: HTMLElement | null = null;
    for (const item of items) {
      const k = keyOf(item);
      want.add(k);
      let node = rows.get(k);
      if (!node) { node = make(item); rows.set(k, node); }
      update(node, item);
      const next: Element | null = prev ? prev.nextElementSibling : host.firstElementChild;
      if (next !== node) host.insertBefore(node, next);
      prev = node;
    }
    for (const [k, node] of rows) if (!want.has(k)) { node.remove(); rows.delete(k); }
  };
}

export function note(text = ''): { el: HTMLElement; set(v: string, bad?: boolean): void } {
  const n = el('<div class="bim-note"></div>');
  const set = (v: string, bad = false): void => { setText(n, v); setClass(n, 'is-bad', bad); setClass(n, 'is-empty', !v); };
  set(text);
  return { el: n, set: fresh<[string, boolean?]>(set, [text]) };
}

export function stacked<T extends { el: HTMLElement }>(c: T): T { c.el.classList.add('is-stack'); return c; }

export const LONG = 12;

export function selectCtl(...a: Parameters<typeof plainSelect>): ReturnType<typeof plainSelect> {
  const c = plainSelect(...a);
  return a[1].some(([, name]) => t(name).length > LONG) ? stacked(c) : c;
}

export function cardTable(heads: readonly string[]): { el: HTMLElement; body: HTMLElement; row(): HTMLElement } {
  const wrap = el('<div class="bim-table-wrap bim-cards"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
  const cell = (tag: 'th' | 'td', h: string): HTMLElement => { const c = el(`<${tag}></${tag}>`); if (tag === 'th') setText(c, t(h)); else c.dataset.h = t(h); return c; };
  (wrap.querySelector('thead tr') as HTMLElement).append(...heads.map((h) => cell('th', h)));
  return { el: wrap, body: wrap.querySelector('tbody') as HTMLElement, row: () => { const tr = el('<tr></tr>'); tr.append(...heads.map((h) => cell('td', h))); return tr; } };
}

export function emptyWord(host: HTMLElement, text: string): HTMLElement { host.dataset.none = text; return host; }

export function tip(text: string): HTMLElement {
  const n = note(text).el;
  n.classList.add('is-long');
  return n;
}

export const fmt =(v: unknown): string => (v === null || v === undefined ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v));
