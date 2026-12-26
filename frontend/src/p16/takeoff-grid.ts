import '../styles/takeoff-desk.css';
import { el, q, setClass, setText, setValue } from '../ui/dom';
import { t } from '../ui/i18n';
import { emptyWord, keyedList } from './kit';
import type { Json } from './store';

export interface Col {
  key: string;
  head: string;
  kind: 'text' | 'num' | 'pick' | 'tick' | 'said' | 'act';
  width?: number;
  picks?: () => Array<[string, string]>;
  say?: (r: Json) => string;
  off?: (r: Json) => boolean;
}
export interface Grid { el: HTMLElement; set(rows: Json[]): void }

const shown = (v: unknown): string => (typeof v === 'number' ? String(Number(v.toFixed(4))) : v === null || v === undefined ? '' : String(v));

/** A table people type into. A cell is sent when it is left or Enter is pressed; rows are patched in place, and the cell being typed in is left alone. */
export function editGrid(cols: readonly Col[], change: (row: Json, key: string, value: string | boolean) => void, act: (row: Json, key: string) => void, none: string, cls = 'tk-grid'): Grid {
  const wrap = emptyWord(el(`<div class="bim-table-wrap ${cls}"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>`), t(none));
  q(wrap, 'thead tr').replaceChildren(...cols.map((c) => { const th = el('<th></th>'); setText(th, c.kind === 'act' ? '' : t(c.head)); setClass(th, 'take-num', c.kind === 'num' || (c.kind === 'said' && c.width === 0)); return th; }));
  const data = new WeakMap<HTMLElement, Json>();
  const cell = (tr: HTMLElement, c: Col): HTMLElement => {
    const td = el('<td></td>');
    if (c.kind !== 'act') td.dataset.h = t(c.head);
    const row = (): Json => data.get(tr) as Json;
    if (c.kind === 'act') {
      const b = el('<button class="bim-mini" type="button"></button>');
      setText(b, t(c.head));
      b.addEventListener('click', () => act(row(), c.key));
      td.append(b);
    } else if (c.kind === 'said') {
      if (c.width === 0) td.className = 'take-num';
    } else {
      const inp = el<HTMLInputElement | HTMLSelectElement>(c.kind === 'pick' ? '<select class="bim-cell"></select>' : c.kind === 'tick' ? '<input type="checkbox">' : '<input class="bim-cell" type="text" spellcheck="false" autocomplete="off">');
      inp.setAttribute('aria-label', t(c.head));
      if (c.width) inp.style.setProperty('--tk-w', `${c.width}px`);
      if (c.kind === 'num') { inp.dataset.num = ''; (inp as HTMLInputElement).inputMode = 'decimal'; }
      inp.addEventListener('keydown', (e) => {
        const k = (e as KeyboardEvent).key;
        if (k !== 'Escape') e.stopPropagation();
        if (k === 'Enter') inp.blur();
      });
      inp.addEventListener('change', () => change(row(), c.key, c.kind === 'tick' ? (inp as HTMLInputElement).checked : inp.value.trim()));
      td.append(inp);
    }
    return td;
  };
  const put = keyedList<Json>(q(wrap, 'tbody'), () => {
    const tr = el('<tr></tr>');
    tr.append(...cols.map((c) => cell(tr, c)));
    return tr;
  }, (tr, r) => {
    data.set(tr, r);
    cols.forEach((c, i) => {
      const td = tr.children[i] as HTMLElement, inp = td.firstElementChild as HTMLInputElement | HTMLSelectElement | null;
      if (c.kind === 'act') { if (c.off) setClass(td.firstElementChild as HTMLElement, 'is-off', c.off(r)); return; }
      if (c.kind === 'said') { setText(td, c.say ? c.say(r) : shown(r[c.key])); return; }
      if (!inp) return;
      inp.disabled = !!c.off?.(r);
      if (c.kind === 'tick') { (inp as HTMLInputElement).checked = !!r[c.key]; return; }
      if (c.kind === 'pick') {
        const rows = c.picks?.() ?? [], now = shown(r[c.key]), all = rows.some(([v]) => v === now) ? rows : [...rows, [now, now] as [string, string]], sig = JSON.stringify(all);
        if (inp.dataset.sig !== sig) { inp.dataset.sig = sig; inp.replaceChildren(...all.map(([v, s]) => new Option(s, v))); }
      }
      if (document.activeElement !== inp) setValue(inp as HTMLInputElement, shown(r[c.key]));
    });
    setClass(tr, 'is-best', !!r.lowest);
    setClass(tr, 'is-over', !!r.bad);
  }, (r) => String(r.id));
  return { el: wrap, set: put };
}

export function said(): { el: HTMLElement; set(lines: string[], bad?: boolean): void } {
  const n = el('<div class="tk-say" role="status"></div>');
  return { el: n, set: (lines, bad = false) => { setText(n, lines.filter(Boolean).join('\n')); setClass(n, 'is-bad', bad); } };
}
