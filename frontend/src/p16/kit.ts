import { el, setClass, setText } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';

export { button, buttons, checkCtl, guard, numberCtl, readout, reportBox, selectCtl, textField, dirOf } from '../p14b/kit';
export { section } from '../u8/ui';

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
  return { el: n, set };
}

export function tip(text: string): HTMLElement {
  const n = note(text).el;
  n.classList.add('is-long');
  return n;
}

export const fmt =(v: unknown): string => (v === null || v === undefined ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v));
