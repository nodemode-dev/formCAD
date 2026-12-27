import { el, q, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { docUrl, req } from '../u8/net';
import { change } from './draw';
import { bimStage } from './stage';
import { button, buttons, checkCtl, keyedList, note, numberCtl, reportBox, section, selectCtl, textField, tip } from './kit';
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
  const both = el('<div class="bim-panel"></div>');
  both.append(changeStorey(), s.root, checkBuilding());
  return both;
}

function checkBuilding(): HTMLElement {
  const s = section('Check the building');
  const line = note('');
  const list = el('<div class="bim-list" role="list"></div>');
  const rows = keyedList<Json>(list, () => {
    const row = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span></div>');
    row.addEventListener('click', () => { const p = bimStage.layer?.pickOf(row.dataset.id ?? ''); if (p) { bim.setPick(p); bimStage.layer?.focus(p); } });
    return row;
  }, (row, x) => {
    row.dataset.id = String(x.id);
    setText(q(row, '.bim-name'), String(x.id));
    setText(q(row, '.bim-meta'), t(String(x.problem)) + (x.other ? ` (${String(x.other)})` : ''));
  }, (x) => `${x.id}|${x.problem}|${x.other ?? ''}`);
  const run = async (): Promise<void> => {
    const r = await req<Json>('GET', docUrl(bim.docId, 'building/check')).catch(() => null);
    if (!r) return;
    const found = r.problems as Json[];
    line.set(found.length ? fill('{n} found. Click one to see it.', { n: found.length }) : t('Nothing found.'), found.length > 0);
    rows(found);
  };
  bim.onSwitch(() => rows([]));
  s.body.append(tip(t('Looks for elements that stand in each other, stairs outside the chosen limits, rooms that do not close and elements that lost their place.')), buttons(button('Check', () => void run(), 'primary')), line.el, list);
  return s.root;
}

function changeStorey(): HTMLElement {
  const s = section('Change a storey');
  const storeys = (): Json[] => (bim.building?.storeys ?? []) as Json[];
  const now = (): Json | undefined => storeys().find((x) => x.id === which.get());
  const which = selectCtl('Storey', [['', '-']], () => show());
  const name = textField('Name', '');
  const height = numberCtl('Height (mm)', 3000);
  const level = numberCtl('Level (mm)', 0);
  const along = checkCtl('Walls, columns, stairs and roofs go along', true);
  const show = (): void => { const x = now(); if (!x) return; name.set(String(x.name)); height.set(Number(x.height)); level.set(Number(x.elevation)); };
  const run = (): void => {
    const x = now();
    if (!x) return;
    const v: Json = { follow: along.get() };
    if (name.get() && name.get() !== x.name) v.name = name.get();
    if (height.get() !== null && height.get() !== Number(x.height)) v.height = height.get();
    if (level.get() !== null && level.get() !== Number(x.elevation)) v.elevation = level.get();
    if (Object.keys(v).length > 1) void change('PATCH', `storeys/${encodeURIComponent(String(x.id))}`, v);
  };
  s.body.append(tip(t('What is as high as the storey takes its new height, and the storeys above move with it.')), which.el, name.el, height.el, level.el, along.el, buttons(button('Change', run, 'primary')));
  let sig = '';
  const paint = (): void => {
    const next = `${bim.docId}|${storeys().map((x) => `${x.id}|${x.name}|${x.height}|${x.elevation}`).join(',')}`;
    if (next === sig) return;
    sig = next;
    const sel = which.input as HTMLSelectElement, keep = sel.value;
    sel.replaceChildren(...storeys().map((x) => new Option(String(x.name), String(x.id))));
    sel.value = storeys().some((x) => x.id === keep) ? keep : String(storeys()[0]?.id ?? '');
    show();
  };
  bim.onChange(paint);
  paint();
  return s.root;
}
