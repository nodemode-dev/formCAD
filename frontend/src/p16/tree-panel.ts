import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { t } from '../ui/i18n';
import { keyedList, note, selectCtl, textField } from './kit';
import { bimStage } from './stage';
import { bim, type Json } from './store';

interface Line { key: string; depth: number; id: number; guid: string; cls: string; name: string; group: boolean; count: number }

const LIMIT = 4000;

function flatten(node: Json, depth: number, out: Line[], filter: string): void {
  const kids = (node.children ?? []) as Json[];
  const els = (node.elements ?? []) as Json[];
  const match = (x: Json): boolean => !filter || `${x.name} ${x.class} ${x.guid}`.toLowerCase().includes(filter);
  out.push({ key: `s${node.id}`, depth, id: Number(node.id), guid: String(node.guid ?? ''), cls: String(node.class), name: String(node.name || node.class), group: true, count: els.length });
  for (const k of kids) flatten(k, depth + 1, out, filter);
  for (const e of els) if (match(e) && out.length < LIMIT) out.push({ key: `e${e.id}`, depth: depth + 1, id: Number(e.id), guid: String(e.guid ?? ''), cls: String(e.class), name: String(e.name || ''), group: false, count: 0 });
}

export function treePanel(): DockPanel {
  return {
    id: 'bimtree', label: 'Model tree', icon: 'layers', order: 61,
    build(body) {
      body.classList.add('bim-panel');
      const which = selectCtl('Model', [], () => { model = which.get(); void load(); });
      const find = textField('Filter by name, class or GlobalId', '', () => paintRows());
      const info = note();
      const list = el('<div class="bim-tree" role="tree"></div>');
      body.append(which.el, find.el, info.el, list);
      let model = '';
      let data: Json | null = null;
      const render = keyedList<Line>(list, () => {
        const row = el('<div class="bim-node" role="treeitem"><span class="bim-node-name"></span><span class="bim-node-cls"></span></div>');
        row.addEventListener('click', () => {
          if (row.dataset.group === '1') return;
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
        setClass(row, 'is-group', l.group);
        setClass(row, 'is-on', !l.group && bim.pick?.model === model && bim.pick.id === l.id);
      }, (l) => l.key);

      const paintRows = (): void => {
        const out: Line[] = [];
        const filter = find.get().toLowerCase();
        for (const root of (data?.tree ?? []) as Json[]) flatten(root, 0, out, filter);
        const loose = ((data?.unplaced ?? []) as Json[]).filter((x) => !filter || `${x.name} ${x.class} ${x.guid}`.toLowerCase().includes(filter));
        if (loose.length) {
          out.push({ key: 'loose', depth: 0, id: -1, guid: '', cls: t('Not in a storey'), name: t('Unplaced elements'), group: true, count: Number(data?.unplaced_count ?? loose.length) });
          for (const e of loose) if (out.length < LIMIT) out.push({ key: `e${e.id}`, depth: 1, id: Number(e.id), guid: String(e.guid ?? ''), cls: String(e.class), name: String(e.name || ''), group: false, count: 0 });
        }
        info.set(out.length >= LIMIT ? t('Showing the first 4000 rows; filter to narrow the list.') : data ? '' : bim.models().length ? t('Loading the tree...') : t('No model in this project.'));
        render(out);
      };

      async function load(force = false): Promise<void> {
        if (!model) { data = null; paintRows(); return; }
        const want = model;
        const r = await bim.tree(want, force);
        if (want !== model) return;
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
      bim.onPick(() => paintRows());
      sync();
      return { show: sync };
    },
  };
}
