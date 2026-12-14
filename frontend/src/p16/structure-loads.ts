import { setDisabled } from '../ui/dom';
import { onLanguage, t } from '../ui/i18n';
import { numberCtl, selectCtl } from './kit';
import { bim, type Json } from './store';

export function areaLoad(): { els: HTMLElement[]; areas(): Json[]; paint(): void } {
  const q = numberCtl('Area load (kN/m2)', 0);
  const target = selectCtl('Load on', [['slabs', 'All slabs'], ['roofs', 'All roofs']], () => sync());
  const per = selectCtl('Load per', [['plan', 'per plan area'], ['surface', 'per surface']]);
  const sel = target.input as HTMLSelectElement;
  const sync = (): void => setDisabled(per.input as HTMLSelectElement, !sel.value.startsWith('R') && sel.value !== 'roofs');
  let sig = '';
  const paint = (force = false): void => {
    const els = ((bim.building?.elements ?? []) as Json[]).filter((e) => e.kind === 'slab' || e.kind === 'roof');
    const next = els.map((e) => `${e.kind}:${e.id}`).join(',');
    if (next === sig && !force) return;
    sig = next;
    const want: [string, string][] = [['slabs', t('All slabs')], ['roofs', t('All roofs')],
      ...els.map((e): [string, string] => [`${e.kind === 'roof' ? 'R' : 'S'}:${e.id}`, `${t(e.kind === 'roof' ? 'Roof' : 'Slab')} ${e.id}`])];
    const keep = sel.value;
    if (sel.options.length === want.length && [...sel.options].every((o, i) => o.value === want[i][0])) [...sel.options].forEach((o, i) => { if (o.text !== want[i][1]) o.text = want[i][1]; });
    else sel.replaceChildren(...want.map(([v, l]) => new Option(l, v)));
    sel.value = want.some(([v]) => v === keep) ? keep : 'slabs';
    sync();
  };
  onLanguage(() => paint(true));
  sync();
  return {
    els: [q.el, target.el, per.el],
    areas: () => {
      const v = q.get() ?? 0;
      if (!(v > 0)) return [];
      const k = sel.value;
      if (k === 'slabs') return [{ q: v }];
      const roof = k === 'roofs' || k.startsWith('R:');
      const a: Json = { q: v };
      if (k === 'roofs') a.roof = '';
      else if (k.startsWith('R:')) a.roof = k.slice(2);
      else a.slab = k.slice(2);
      if (roof && per.get() === 'surface') a.per = 'surface';
      return [a];
    },
    paint: () => paint(),
  };
}
