import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, keyedList, note, numberCtl, readout, section, selectCtl, textField } from './kit';
import { lengthOf } from './lengths';
import { bim, type Json } from './store';
import { tools } from './tools';

export const KINDS: ReadonlyArray<readonly [string, string]> = [['wall', 'Walls'], ['slab', 'Slabs'], ['roof', 'Roofs'], ['ceiling', 'Ceilings'], ['door', 'Doors'], ['window', 'Windows'], ['column', 'Columns'], ['beam', 'Beams'], ['stair', 'Stairs'], ['railing', 'Railings'], ['curtain', 'Curtain walls']];
const LAYERED = new Set(['wall', 'slab', 'roof', 'ceiling']);
const FUNCTIONS: ReadonlyArray<readonly [string, string]> = [['structure', 'Structure'], ['substrate', 'Substrate'], ['insulation', 'Insulation'], ['membrane', 'Membrane'], ['finish', 'Finish']];
const SIZES: Record<string, ReadonlyArray<readonly [string, string]>> = {
  wall: [['thickness', 'Thickness (mm)'], ['priority', 'Join priority (0 to 100)']], slab: [['thickness', 'Thickness (mm)']], roof: [['thickness', 'Thickness (mm)']], ceiling: [['thickness', 'Thickness (mm)'], ['tile', 'Tile size (mm, 0 for none)']],
  door: [['width', 'Width (mm)'], ['height', 'Height (mm)'], ['frame', 'Frame (mm)'], ['leaves', 'Leaves (1 or 2)']],
  window: [['width', 'Width (mm)'], ['height', 'Height (mm)'], ['sill', 'Sill (mm)'], ['frame', 'Frame (mm)'], ['cols', 'Panes across'], ['rows', 'Panes up']],
  column: [], beam: [], stair: [['width', 'Width (mm)'], ['going', 'Going (mm)'], ['waist', 'Waist (mm, 0 for solid)']], railing: [['height', 'Height (mm)'], ['spacing', 'Post spacing (mm)']], curtain: [['cols', 'Panels across'], ['rows', 'Panels up'], ['mullion', 'Mullion (mm)']],
};
const enc = encodeURIComponent;
export const typesOf = (kind: string): Json[] => ((bim.building?.types ?? []) as Json[]).filter((x) => x.kind === kind);

export function fillTypes(sel: HTMLSelectElement, kind: string, none: string): void {
  const rows = typesOf(kind);
  const sig = `${kind}|${rows.map((x) => `${x.id}:${x.name}`).join('|')}`;
  if (sel.dataset.sig === sig) return;
  sel.dataset.sig = sig;
  const keep = sel.value;
  sel.replaceChildren(new Option(t(none), ''), ...rows.map((x) => new Option(String(x.name), String(x.id))));
  sel.value = rows.some((x) => x.id === keep) ? keep : '';
}

export function typesPanel(): DockPanel {
  return {
    id: 'bimtypes', label: 'Types', icon: 'layers', order: 66,
    build(body) {
      body.classList.add('bim-panel');
      let current = '';
      bim.onSwitch(() => { current = ''; });
      const cur =(): Json | undefined => ((bim.building?.types ?? []) as Json[]).find((x) => x.id === current);
      const send = (values: Json): void => { if (current) void bim.build<Json>('PATCH', `types/${enc(current)}`, values).then((r) => { if (r) done.set(`${((r.result as Json).changed as string[]).length} ${t('elements follow the change')}`); }); };

      const top = section('Element types');
      const kind = selectCtl('Types of', KINDS, () => { current = ''; paint(); });
      const list = el('<div class="bim-list bim-types" role="listbox"></div>');
      const done = note(t('Change a type and every element of it follows.'));
      top.body.append(kind.el, list, done.el, buttons(
        button('New type', () => void bim.build<Json>('POST', 'types', { kind: kind.get(), name: free('New type') }).then((r) => { if (r) { current = String((r.result as Json).id); paint(); } }), 'primary'),
        button('Duplicate', () => { if (current) void bim.build<Json>('POST', `types/${enc(current)}/duplicate`, {}).then((r) => { if (r) current = String((r.result as Json).id); }); }),
        button('Use for drawing', () => { if (current) { tools.options.types = { ...(tools.options.types as Json), [kind.get()]: current }; done.set(`${t('New ones are drawn as')} ${cur()?.name ?? ''}`); tools.refresh(); } }),
      ), buttons(
        button('Give to picked', () => { const p = bim.pick; if (current && p?.model === 'B') void bim.build('POST', 'types/assign', { elements: [p.guid], type: current }); }),
        button('Show its elements', () => { if (current) bim.setTint('find', ((bim.building?.elements ?? []) as Json[]).filter((x) => x.type === current).map((x) => String(x.id))); }),
        button('Remove', () => { if (current) void bim.build('DELETE', `types/${enc(current)}${into.get() ? `?into=${enc(into.get())}` : ''}`).then((r) => { if (r) { current = ''; paint(); } }); }, 'danger'),
      ));
      const into = selectCtl('When removed, its elements become', [['', 'Refuse if used']]);
      top.body.append(into.el, buttons(button('Load common types', () => void bim.build('POST', 'types/starters', {})), button('Make types from the elements', () => void bim.build('POST', 'types/collect', {}))));
      const free = (n: string): string => { const have = new Set(typesOf(kind.get()).map((x) => String(x.name).toLowerCase())); let k = n, i = 2; while (have.has(k.toLowerCase())) k = `${n} ${i++}`; return k; };

      const ed = section('Selected type');
      const name = textField('Name', '', (v) => send({ name: v }));
      const sizes = el('<div class="bim-slot bim-type-sizes"></div>');
      const material = textField('Material', '', (v) => send({ material: v }));
      const profile = textField('Section (HEA200 or 400x400)', '', (v) => { const m = /^\s*(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*$/.exec(v); send({ profile: m ? { kind: 'rect', w: Number(m[1]), d: Number(m[2]) } : v }); });
      const form = selectCtl('Shape', [['rect', 'Rectangular'], ['arch', 'Arched'], ['round', 'Round']], () => send({ form: form.get() }));
      const infill = selectCtl('Infill', [['none', 'None'], ['balusters', 'Balusters'], ['rails', 'Rails'], ['glass', 'Glass']], () => send({ infill: infill.get() }));
      const external = checkCtl('External', false, () => send({ external: external.get() }));
      const fire = textField('Fire rating', '', (v) => send({ fire: v }));
      const u = numberCtl('U-value (W/m²K)', 0, () => send({ u_value: u.get() ?? '' }));
      const g = numberCtl('Solar gain factor (0 to 1)', 0, () => send({ shgc: g.get() ?? '' }));
      const key = textField('Keynote', '', (v) => send({ keynote: v }));
      const calc = readout('U-value of the layers');
      ed.body.append(name.el, sizes, material.el, profile.el, form.el, infill.el, external.el, fire.el, u.el, g.el, key.el, calc.el);

      const ly = section('Layers');
      const lwrap = el('<div class="bim-layers" role="list"></div>');
      ly.body.append(note(t('From the outside in, as drawn: the right side of the wall first; for slabs and roofs from the top.')).el, lwrap, buttons(button('Add layer', () => { const c = cur(); send({ layers: [...((c?.layers ?? []) as Json[]), { material: 'Material', thickness: 20, function: 'finish' }] }); })));
      const rows = new Map<string, ReturnType<typeof numberCtl>>();
      const ctlFor = (k: string): void => {
        rows.clear();
        sizes.replaceChildren(...(SIZES[k] ?? []).map(([key2, label]) => { const c = numberCtl(label, 0, () => { const v = c.get(); if (v !== null) send({ [key2]: v }); }); rows.set(key2, c); return c.el; }));
      };
      const layerRow = keyedList<Json>(lwrap, () => {
        const r = el('<div class="bim-layer" role="listitem"><input class="cv-input" data-k="material" type="text" spellcheck="false" aria-label="Material"><input class="cv-input u8-num" data-k="thickness" type="text" inputmode="decimal" aria-label="Thickness"><select class="cv-input" data-k="function" aria-label="Function"></select><input class="cv-input u8-num" data-k="k" type="text" inputmode="decimal" aria-label="Conductivity"><button class="bim-mini" type="button" data-a="up"></button><button class="bim-mini" type="button" data-a="del"></button></div>');
        const sel = q<HTMLSelectElement>(r, 'select');
        sel.append(...FUNCTIONS.map(([v, l]) => new Option(t(l), v)));
        setText(q(r, '[data-a="up"]'), t('Up'));
        setText(q(r, '[data-a="del"]'), t('Remove'));
        q<HTMLInputElement>(r, '[data-k="k"]').title = t('Conductivity, W/mK');
        q<HTMLInputElement>(r, '[data-k="thickness"]').title = t('Thickness (mm)');
        const change = (fn: (ls: Json[], i: number) => Json[]): void => { const c = cur(); if (c) send({ layers: fn(((c.layers ?? []) as Json[]).map((x) => ({ ...x })), Number(r.dataset.i)) }); };
        r.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') (e.target as HTMLElement).blur(); });
        r.addEventListener('change', (e) => {
          const f = e.target as HTMLInputElement;
          const k = f.dataset.k ?? '';
          change((ls, i) => { const v = k === 'thickness' || k === 'k' ? (f.value.trim() === '' ? null : k === 'thickness' ? lengthOf(f.value) ?? NaN : Number(f.value.replace(',', '.'))) : f.value; ls[i] = { ...ls[i], [k]: v }; if (k === 'material') { delete ls[i].k; delete ls[i].rho; delete ls[i].cp; } return ls; });
        });
        r.addEventListener('click', (e) => {
          const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a;
          if (a === 'del') change((ls, i) => ls.filter((_, j) => j !== i));
          if (a === 'up') change((ls, i) => { if (i > 0) [ls[i - 1], ls[i]] = [ls[i], ls[i - 1]]; return ls; });
        });
        return r;
      }, (r, x) => {
        r.dataset.i = String(x.i);
        for (const f of r.querySelectorAll<HTMLInputElement>('[data-k]')) { const v = String(x[f.dataset.k ?? ''] ?? ''); if (document.activeElement !== f && f.value !== v) f.value = v; }
      }, (x) => String(x.i));

      body.append(top.root, ed.root, ly.root);
      const render = keyedList<Json>(list, () => {
        const r = el('<div class="bim-row" role="option"><span class="bim-name"></span><span class="bim-meta"></span></div>');
        r.addEventListener('click', () => { current = r.dataset.id ?? ''; paint(); });
        return r;
      }, (r, x) => {
        r.dataset.id = String(x.id);
        setText(q(r, '.bim-name'), String(x.name));
        setText(q(r, '.bim-meta'), `${x.used} ${t('used')}${x.with_own ? ` · ${x.with_own} ${t('with own values')}` : ''}`);
        setClass(r, 'is-on', x.id === current);
      }, (x) => String(x.id));
      let shown = '';
      const paint = (): void => {
        const k = kind.get();
        const all = typesOf(k);
        if (!all.some((x) => x.id === current)) current = String(all[0]?.id ?? '');
        render(all);
        const isel = into.input as HTMLSelectElement;
        fillTypes(isel, k, 'Refuse if used');
        const c = cur();
        if (shown !== k) { shown = k; ctlFor(k); }
        setClass(ed.root, 'is-off', !c);
        setClass(ly.root, 'is-gone', !LAYERED.has(k));
        setClass(ly.root, 'is-off', !c);
        setClass(profile.el, 'is-gone', k !== 'column' && k !== 'beam');
        setClass(form.el, 'is-gone', k !== 'door' && k !== 'window');
        setClass(infill.el, 'is-gone', k !== 'railing');
        setClass(external.el, 'is-gone', !['wall', 'door', 'window', 'roof'].includes(k));
        setClass(g.el, 'is-gone', k !== 'window');
        setClass(calc.el, 'is-gone', !LAYERED.has(k));
        name.set(String(c?.name ?? ''));
        for (const [key2, ctl] of rows) if (document.activeElement !== ctl.input) ctl.set(c?.[key2] === undefined ? null : Number(c[key2]));
        material.set(String(c?.material ?? ''));
        const p = (c?.profile ?? {}) as Json;
        profile.set(p.name ? String(p.name) : p.w ? `${p.w}x${p.d}` : '');
        form.set(String(c?.form ?? 'rect'));
        infill.set(String(c?.infill ?? 'none'));
        external.set(!!c?.external);
        fire.set(String(c?.fire ?? ''));
        if (document.activeElement !== u.input) u.set((c?.u_value as number) ?? null);
        if (document.activeElement !== g.input) g.set((c?.shgc as number) ?? null);
        key.set(String(c?.keynote ?? ''));
        calc.set(c?.u_calc ? `${c.u_calc} W/m²K` : '');
        layerRow(((c?.layers ?? []) as Json[]).map((x, i) => ({ ...x, i })));
      };
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
