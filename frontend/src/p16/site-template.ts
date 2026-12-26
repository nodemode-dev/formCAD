import { setClass } from '../ui/dom';
import { t } from '../ui/i18n';
import { button, buttons, textField, type numberCtl } from './kit';
import { ask, choice, gridTable, site } from './site-forms';
import { bim, type Json } from './store';

const PARTS: ReadonlyArray<readonly [string, string]> = [['lane', 'Lane'], ['shoulder', 'Shoulder'], ['curb', 'Kerb'], ['sidewalk', 'Sidewalk'], ['median', 'Median'], ['verge', 'Verge'], ['ditch', 'Ditch']];
type Num = ReturnType<typeof numberCtl>;

export interface SectionPicker { top: HTMLElement; more: HTMLElement[]; regions(): Json[] | null; paint(): void; on(): boolean }

/** The cross section of a road by its name, with its parts open to change, and other ones further along the road. */
export function sectionPicker(cut: Num, fill: Num, onChange: () => void): SectionPicker {
  let list: Json[] = [], stamp = '\0';
  const names = (): Array<[string, string]> => list.map((x) => [String(x.id), x.own ? String(x.name) : t(String(x.name))]);
  const sel = choice('Cross section', names, 'The values below', () => { load(); onChange(); }, false);
  const grid = gridTable([{ key: 'side', label: 'Side', kind: 'select', options: [['both', 'Both'], ['left', 'Left'], ['right', 'Right']] }, { key: 'type', label: 'Part', kind: 'select', options: PARTS }, { key: 'w', label: 'Width m', kind: 'number' }, { key: 's', label: 'Slope %', kind: 'number' }, { key: 'h', label: 'Height or depth m', kind: 'number' }]);
  const name = textField('Name for your own', '');
  const along = gridTable([{ key: 'from', label: 'From m', kind: 'number' }, { key: 'to', label: 'To m', kind: 'number' }, { key: 'name', label: 'Cross section', width: '150px' }]);
  const size = (v: unknown): number | '' => (v === undefined || v === null || v === '' ? '' : Number(v) / 1000);
  const row = (side: string, c: Json): Json => ({ side, type: c.type, w: size(c.type === 'ditch' ? c.bottom : c.width), s: c.slope ?? '', h: size(c.type === 'ditch' ? c.depth : c.height) });
  const load = (): void => {
    const a = list.find((x) => x.id === sel.get())?.assembly as Record<string, Json[]> | undefined;
    if (!a) return;
    const day = a.right.find((c) => c.type === 'daylight');
    if (day) { cut.set(Number(day.cut ?? 2)); fill.set(Number(day.fill ?? 3)); }
    const parts = (side: string): Json[] => a[side].filter((c) => c.type !== 'daylight');
    grid.set(JSON.stringify(a.left) === JSON.stringify(a.right) ? parts('left').map((c) => row('both', c)) : ['left', 'right'].flatMap((k) => parts(k).map((c) => row(k, c))));
  };
  const assembly = (): Json => {
    const part = (r: Json): Json => {
      const w = r.w === null ? undefined : Number(r.w) * 1000, h = r.h === null ? undefined : Number(r.h) * 1000;
      if (r.type === 'ditch') return { type: 'ditch', foreslope: 4, backslope: 3, bottom: w ?? 600, depth: h ?? 600 };
      if (r.type === 'curb') return { type: 'curb', width: w ?? 150, height: h ?? 150 };
      return { type: r.type, ...(w === undefined ? {} : { width: w }), ...(r.s === null ? {} : { slope: Number(r.s) }) };
    };
    const day = (cut.get() ?? 0) > 0 && (fill.get() ?? 0) > 0 ? [{ type: 'daylight', cut: cut.get(), fill: fill.get() }] : [];
    const of = (k: string): Json[] => [...grid.get().filter((r) => r.side === 'both' || r.side === k).map(part), ...day];
    return { left: of('left'), right: of('right') };
  };
  const find = async (want = ''): Promise<void> => {
    const r = await ask('road_templates');
    if (!r) return;
    list = r.templates as Json[];
    sel.paint();
    if (want) sel.set(want);
    setClass(drop, 'is-gone', !list.some((x) => x.own));
  };
  const keep = button('Keep as my cross section', () => void site('road_template_save', { name: name.get(), assembly: assembly() }).then((r) => { if (r) void find(String(r.id)); }));
  const drop = button('Remove mine', () => { if (list.find((x) => x.id === sel.get())?.own) void site('road_template_remove', { id: sel.get() }).then(() => find()); });
  const more = [grid.el, buttons(button('Add a part', () => grid.add({ side: 'both', type: 'lane', w: 3.5 }))), name.el, buttons(keep, drop), along.el, buttons(button('Add a stretch with another cross section', () => along.add({ from: 0, to: 50, name: names()[0]?.[1] ?? '' })))];
  return {
    top: sel.el, more, on: () => !!sel.get(),
    regions: () => {
      if (!sel.get()) return null;
      const cuts = along.get().filter((r) => r.from !== null && r.to !== null && Number(r.to) > Number(r.from)).map((r) => {
        const hit = names().find(([, n]) => n.toLowerCase() === String(r.name).toLowerCase()) ?? names().find(([, n]) => r.name && n.toLowerCase().startsWith(String(r.name).toLowerCase()));
        if (!hit) throw new Error(`${t('No cross section of that name')}: ${r.name}`);
        return { from: Number(r.from) * 1000, to: Number(r.to) * 1000, template: hit[0] };
      }).sort((a, b) => a.from - b.from);
      const mine = assembly(), out: Json[] = [];
      let at = -1e12;
      for (const c of cuts) { if (c.from > at) out.push({ from: at, to: c.from, assembly: mine }); out.push(c); at = c.to; }
      return [...out, { from: at, to: 1e12, assembly: mine }];
    },
    paint: () => { if (bim.docId && stamp !== bim.docId) { stamp = bim.docId; void find(); } sel.paint(); },
  };
}
