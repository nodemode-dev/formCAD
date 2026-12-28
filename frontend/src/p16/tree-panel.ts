import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { t } from '../ui/i18n';
import { icon } from '../ui/icons';
import { note, selectCtl, textField, windowed } from './kit';
import { bimStage } from './stage';
import { bim, type Json } from './store';

interface Line { key: string; depth: number; id: number; guid: string; cls: string; name: string; group: boolean; count: number }

const HIGH = 22;

export function flatten(node: Json, depth: number, out: Line[], filter: string, shut: ReadonlySet<string> = new Set()): void {
  const kids = (node.children ?? []) as Json[];
  const els = (node.elements ?? []) as Json[];
  const match = (x: Json): boolean => !filter || `${x.name} ${x.class} ${x.guid}`.toLowerCase().includes(filter);
  const key = `s${node.id}|${node.guid ?? ''}|${node.class}`;
  out.push({ key, depth, id: Number(node.id), guid: String(node.guid ?? ''), cls: String(node.class), name: String(node.name || node.class), group: true, count: els.length });
  if (shut.has(key) && !filter) return;
  for (const k of kids) flatten(k, depth + 1, out, filter, shut);
  for (const e of els) if (match(e)) out.push({ key: `e${e.id}`, depth: depth + 1, id: Number(e.id), guid: String(e.guid ?? ''), cls: String(e.class), name: String(e.name || ''), group: false, count: 0 });
}

export function treePanel(): DockPanel {
  return {
    id: 'bimtree', label: 'Model tree', icon: 'layers', order: 61,
    build(body) {
      body.classList.add('bim-panel');
      const which = selectCtl('Model', [], () => { model = which.get(); void load(); });
      const find = textField('Filter by name, class or GlobalId', '', () => paintRows());
      let wait = 0;
      find.input.addEventListener('input', () => { window.clearTimeout(wait); wait = window.setTimeout(() => paintRows(), 120); });
      const info = note();
      const list = el('<div class="bim-tree" role="tree"></div>');
      body.append(which.el, find.el, info.el, list);
      let model = '';
      let data: Json | null = null;
      const isOn = (l: Line): boolean => !l.group && bim.pick?.model === model && bim.pick.id === l.id;
      const shut = new Set<string>();
      let lines: Line[] = [];
      let shown = '';
      const tree = windowed<Line>(list, HIGH, () => {
        const row = el(`<div class="bim-node" role="treeitem"><span class="bim-node-fold" aria-hidden="true">${icon('chevronDown', 10)}</span><span class="bim-node-name"></span><span class="bim-node-cls"></span></div>`);
        row.addEventListener('click', () => {
          if (row.dataset.group === '1') { const k = row.dataset.key ?? ''; if (!shut.delete(k)) shut.add(k); paintRows(); return; }
          const p = { model, id: Number(row.dataset.id), guid: row.dataset.guid ?? '', cls: row.dataset.cls ?? '' };
          bim.setPick(p);
          bimStage.layer?.focus(p);
        });
        return row;
      }, (row, l) => {
        row.dataset.id = String(l.id); row.dataset.guid = l.guid; row.dataset.cls = l.cls; row.dataset.group = l.group ? '1' : '0';
        row.style.setProperty('--bim-depth', String(l.depth));
        setText(q(row, '.bim-node-name'), l.group ? `${l.name}` : l.name || t('(unnamed)'));
        setText(q(row, '.bim-node-cls'), l.group ? `${l.cls} · ${l.count}` : l.cls);
        row.dataset.key = l.key;
        setClass(row, 'is-group', l.group);
        setClass(row, 'is-shut', l.group && shut.has(l.key));
        if (l.group) row.setAttribute('aria-expanded', String(!shut.has(l.key))); else row.removeAttribute('aria-expanded');
        setClass(row, 'is-on', isOn(l));
      }, (l) => l.key);

      const paintRows = (): void => {
        const out: Line[] = [];
        const filter = find.get().toLowerCase();
        for (const root of (data?.tree ?? []) as Json[]) flatten(root, 0, out, filter, shut);
        const loose = ((data?.unplaced ?? []) as Json[]).filter((x) => !filter || `${x.name} ${x.class} ${x.guid}`.toLowerCase().includes(filter));
        if (loose.length) {
          out.push({ key: 'loose', depth: 0, id: -1, guid: '', cls: t('Not in a storey'), name: t('Unplaced elements'), group: true, count: Number(data?.unplaced_count ?? loose.length) });
          if (!shut.has('loose') || filter) for (const e of loose) out.push({ key: `e${e.id}`, depth: 1, id: Number(e.id), guid: String(e.guid ?? ''), cls: String(e.class), name: String(e.name || ''), group: false, count: 0 });
        }
        info.set(data ? (filter ? `${out.filter((l) => !l.group).length} ${t('found')}` : '') : bim.models().length ? t('Loading the tree...') : t('No model in this project.'));
        lines = out;
        tree.set(out);
      };

      const paintPick = (): void => {
        const p = bim.pick, now = p?.model === model ? String(p.id) : '';
        tree.set(lines);
        if (now && now !== shown) tree.show(lines.findIndex(isOn));
        shown = now;
      };

      async function load(force = false): Promise<void> {
        if (!model) { data = null; paintRows(); return; }
        const want = model;
        const r = await bim.tree(want, force);
        if (want !== model || (r === data && lines.length)) return;
        data = r;
        paintRows();
      }

      const sync = (): void => {
        const models = bim.models();
        const opts = models.map((m) => [String(m.id), String(m.name)] as const);
        const sel = which.input as HTMLSelectElement;
        const sig = opts.map((o) => o.join('|')).join(',');
        if (sel.dataset.sig !== sig) { sel.dataset.sig = sig; sel.replaceChildren(...opts.map(([v, n]) => { const o = document.createElement('option'); o.value = v; o.textContent = n; return o; })); }
        if (!models.some((m) => String(m.id) === model)) model = models[0] ? String(models[0].id) : '';
        if (sel.value !== model) sel.value = model;
        void load();
      };
      bim.onChange(sync);
      bim.onPick(paintPick);
      sync();
      return { show: sync };
    },
  };
}
