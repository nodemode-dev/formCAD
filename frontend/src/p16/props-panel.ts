import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { t } from '../ui/i18n';
import { button, buttons, fmt, keyedList, note, readout, section, textField } from './kit';
import { bim, type Json } from './store';

interface Prop { key: string; set: string; name: string; value: unknown; editable: boolean; qto: boolean }

const ATTRS = ['Name', 'Description', 'ObjectType', 'Tag', 'LongName'];

function parse(raw: string, old: unknown): unknown {
  const s = raw.trim();
  if (s === '') return null;
  if (typeof old === 'boolean' || s === 'true' || s === 'false') return s === 'true';
  if (typeof old === 'number' && Number.isFinite(Number(s))) return Number(s);
  return s;
}

export function propsPanel(): DockPanel {
  return {
    id: 'bimprops', label: 'IFC properties', icon: 'properties', order: 62,
    build(body) {
      body.classList.add('bim-panel');
      const head = section('Element');
      const cls = readout('Class'), guid = readout('GlobalId'), container = readout('Container'), type = readout('Type');
      const empty = note();
      head.body.append(empty.el, cls.el, guid.el, container.el, type.el);

      const attrs = section('Attributes');
      const fields = new Map<string, ReturnType<typeof textField>>();
      for (const a of ATTRS) {
        const f = textField(a, '', (v) => { const p = bim.pick; if (p) void bim.edit(p.model, { op: 'attr', guid: p.guid, name: a, value: v }); });
        fields.set(a, f);
        attrs.body.appendChild(f.el);
      }

      const psets = section('Property sets');
      const list = el('<div class="bim-props" role="list"></div>');
      const newSet = textField('Property set', 'Pset_FormCAD');
      const newName = textField('Property', '');
      const newVal = textField('Value', '');
      psets.body.append(list, newSet.el, newName.el, newVal.el, buttons(button('Set property', () => {
        const p = bim.pick;
        if (!p || !newSet.get() || !newName.get()) return;
        void bim.edit(p.model, { op: 'pset', guid: p.guid, pset: newSet.get(), values: { [newName.get()]: parse(newVal.get(), undefined) } }).then((ok) => { if (ok) { newName.set(''); newVal.set(''); } });
      }, 'primary'), button('Delete element', () => { const p = bim.pick; if (p) void bim.edit(p.model, { op: 'delete', guids: [p.guid] }).then((ok) => { if (ok) bim.setPick(null); }); }, 'danger')));

      const render = keyedList<Prop>(list, () => {
        const row = el('<div class="bim-prop" role="listitem"><span class="bim-prop-set"></span><span class="bim-prop-name"></span><input class="cv-input bim-prop-val" type="text" spellcheck="false" autocomplete="off"></div>');
        const input = q<HTMLInputElement>(row, 'input');
        input.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); input.blur(); } });
        input.addEventListener('change', () => {
          const p = bim.pick;
          if (!p || row.dataset.editable !== '1') return;
          const old = JSON.parse(row.dataset.old ?? 'null') as unknown;
          void bim.edit(p.model, { op: 'pset', guid: p.guid, pset: row.dataset.set, values: { [row.dataset.name ?? '']: parse(input.value, old) } });
        });
        return row;
      }, (row, pr) => {
        row.dataset.set = pr.set; row.dataset.name = pr.name; row.dataset.editable = pr.editable ? '1' : '0'; row.dataset.old = JSON.stringify(pr.value ?? null);
        setText(q(row, '.bim-prop-set'), pr.set);
        setText(q(row, '.bim-prop-name'), pr.name);
        const input = q<HTMLInputElement>(row, 'input');
        const v = fmt(pr.value);
        if (document.activeElement !== input && input.value !== v) input.value = v;
        input.readOnly = !pr.editable;
        setClass(row, 'is-qto', pr.qto);
      }, (pr) => pr.key);

      const paint = (): void => {
        const d = bim.props;
        const p = bim.pick;
        empty.set(p ? (d ? '' : t('Reading the element...')) : t('Pick an element in the view or the model tree.'));
        cls.set(d ? String(d.class) : '');
        guid.set(d ? String(d.guid ?? '') : '');
        container.set(d?.container ? `${d.container.class} ${d.container.name ?? ''}` : '');
        type.set(d?.type ? `${d.type.class} ${d.type.name ?? ''}` : '');
        const a = (d?.attributes ?? {}) as Json;
        for (const [name, f] of fields) { f.input.disabled = !d || !(name in a); f.set(fmt(a[name])); }
        const rows: Prop[] = [];
        for (const [set, vals] of Object.entries((d?.psets ?? {}) as Record<string, Json>)) for (const [name, value] of Object.entries(vals)) rows.push({ key: `p:${set}:${name}`, set, name, value, editable: true, qto: false });
        for (const [set, vals] of Object.entries((d?.qtos ?? {}) as Record<string, Json>)) for (const [name, value] of Object.entries(vals)) rows.push({ key: `q:${set}:${name}`, set, name, value, editable: false, qto: true });
        render(rows);
      };
      body.append(head.root, attrs.root, psets.root);
      bim.onPick(paint);
      paint();
      return { show: paint };
    },
  };
}
