import { el } from '../ui/dom';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, keyedList, reportBox, section, selectCtl, tip } from './kit';
import { bim, type Json } from './store';
import { fill } from './structure-words';

export function copyStoreys(): HTMLElement {
  const s = section('Copy to other storeys');
  const what = selectCtl('Copy', [['', 'What is picked']], () => paint());
  const list = el('<div class="bim-checks"></div>');
  const line = reportBox(2);
  const boxes = new Map<string, ReturnType<typeof checkCtl>>();
  const storeys = (): Json[] => (bim.building?.storeys ?? []) as Json[];
  const nameOf = (id: string): string => String(storeys().find((x) => x.id === id)?.name ?? id);
  const chosen = (): string[] => [...boxes].filter(([id, c]) => c.get() && id !== what.get()).map(([id]) => id);

  const run = (): void => {
    const from = what.get(), to = chosen();
    if (!from && !bim.picked().length) { line.set([t('Pick what to copy in the view first. Shift and click picks more than one.')], true); return; }
    if (!to.length) { line.set([t('Tick the storeys to copy to.')], true); return; }
    void bim.build<Json>('POST', 'copy-to-storeys', { ...(from ? { from } : { elements: bim.picked() }), storeys: to }).then((r) => {
      if (!r) return;
      const x = r.result as Json;
      line.set([Object.entries((x.storeys ?? {}) as Json).map(([id, n]) => `${nameOf(id)}: ${n}`).join(', '), Number(x.already) ? fill('{n} stood there already', { n: x.already }) : '']);
    });
  };

  const show = keyedList<Json>(list, (x) => {
    const c = checkCtl(String(x.name), false);
    boxes.set(String(x.id), c);
    return c.el;
  }, (n, x) => {
    const c = boxes.get(String(x.id)), off = x.id === what.get();
    const word = n.querySelector('span');
    if (word && word.textContent !== x.name) word.textContent = String(x.name);
    if (c && (c.input as HTMLInputElement).disabled !== off) (c.input as HTMLInputElement).disabled = off;
  }, (x) => String(x.id));

  let sig = '';
  const paint = (): void => {
    const all = storeys();
    for (const id of [...boxes.keys()]) if (!all.some((x) => x.id === id)) boxes.delete(id);
    show(all);
    const next = all.map((x) => `${x.id}|${x.name}`).join(',');
    if (next === sig) return;
    sig = next;
    const sel = what.input as HTMLSelectElement, keep = sel.value;
    sel.replaceChildren(new Option(t('What is picked'), ''), ...all.map((x) => new Option(fill('All of {name}', { name: x.name }), String(x.id))));
    sel.value = all.some((x) => x.id === keep) ? keep : '';
  };
  bim.onSwitch(() => { (what.input as HTMLSelectElement).value = ''; for (const c of boxes.values()) c.set(false); });
  bim.onChange(paint);
  s.body.append(tip(t('Doors, windows, openings, bars and connections come along. What stands there already is not made twice.')), what.el, list,
    buttons(button('Tick all', () => { for (const c of boxes.values()) c.set(!(c.input as HTMLInputElement).disabled); }), button('Copy', run, 'primary')), line.el);
  paint();
  return s.root;
}
