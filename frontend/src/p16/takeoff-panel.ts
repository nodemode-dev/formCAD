import { el, q, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, keyedList, note, numberCtl, reportBox, section, textField } from './kit';
import { toolButtons } from './review-panel';
import { ropts } from './review-view';
import { bim, type Json } from './store';

const TABLE: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }];

function money(v: unknown): string { return v === null || v === undefined ? '' : Number(v).toFixed(2); }

export function takeoffPanel(): DockPanel {
  return {
    id: 'bimtakeoff', label: 'Takeoff', icon: 'checklist', order: 69,
    build(body) {
      body.classList.add('bim-panel');
      const cal = section('Scale');
      const state = note('');
      const dist = numberCtl('Known distance (mm)', 1000, () => { ropts.distance = Number(dist.get() ?? 1000); });
      const all = checkCtl('Use for every sheet of the set', true, () => { ropts.all = all.get(); });
      const typed = numberCtl('Or type the scale 1:', 100);
      const ctools = el('<div class="bim-toolrow"></div>');
      const paintCal = toolButtons(ctools, [['calibrate', 'Pick two points']]);
      cal.body.append(state.el, dist.el, all.el, ctools, typed.el, buttons(button('Set typed scale', () => void bim.reviewCall('POST', `sets/${encodeURIComponent(bim.rset)}/pages/${bim.rpage}/calibrate`, { scale: typed.get(), all_pages: all.get() }))));

      const ms = section('Measure');
      const name = textField('Item', 'Item', (v) => { ropts.name = v; });
      const cost = numberCtl('Unit cost', 0, () => { ropts.unit_cost = Number(cost.get() ?? 0); });
      const lab = numberCtl('Labour per unit', 0, () => { ropts.labour = Number(lab.get() ?? 0); });
      const waste = numberCtl('Waste %', 0, () => { ropts.waste = Number(waste.get() ?? 0); });
      const mtools = el('<div class="bim-toolrow"></div>');
      const paintMeasure = toolButtons(mtools, [['length', 'Length'], ['area', 'Area'], ['count', 'Count'], ['symbol', 'Count a symbol in the set']]);
      ms.body.append(note(t('Click points on the sheet; Enter or a double click finishes a length or an area. For a symbol, click two corners of a box around one of them.')).el, name.el, cost.el, lab.el, waste.el, mtools);

      const it = section('Items');
      const wrap = el('<div class="bim-table-wrap"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
      const heads = ['Item', 'Quantity', 'Unit', 'Unit cost', 'Labour', 'Waste %', 'Total', ''];
      q(wrap, 'thead tr').replaceChildren(...heads.map((h) => { const th = el('<th></th>'); setText(th, t(h)); return th; }));
      const total = reportBox(1);
      const editCell = (tr: HTMLElement, i: number, key: string): HTMLInputElement => {
        let inp = tr.children[i].querySelector<HTMLInputElement>('input');
        if (!inp) {
          inp = el<HTMLInputElement>('<input class="bim-cell" type="text" inputmode="decimal" spellcheck="false" autocomplete="off">');
          inp.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); inp?.blur(); } });
          inp.addEventListener('change', () => void bim.reviewCall('PATCH', `takeoff/items/${encodeURIComponent(tr.dataset.id ?? '')}`, { [key]: Number(inp?.value) }));
          tr.children[i].appendChild(inp);
        }
        return inp;
      };
      const renderItems = keyedList<Json>(q(wrap, 'tbody'), () => {
        const tr = el('<tr><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td><button class="bim-mini" type="button" data-a="del"></button></td></tr>');
        setText(q(tr, '[data-a="del"]'), t('Remove'));
        q(tr, '[data-a="del"]').addEventListener('click', () => void bim.reviewCall('DELETE', `takeoff/items/${encodeURIComponent(tr.dataset.id ?? '')}`));
        tr.addEventListener('click', (e) => { if ((e.target as Element).closest('input,button')) return; const x = ((bim.review?.takeoff?.items ?? []) as Json[]).find((y) => y.id === tr.dataset.id); if (x?.set) bim.setPage(String(x.set), Number(x.page)); });
        return tr;
      }, (tr, r) => {
        tr.dataset.id = String(r.id);
        setText(tr.children[0] as HTMLElement, `${r.name}${r.source === 'model' ? ` (${t('model')})` : ''}`);
        setText(tr.children[1] as HTMLElement, r.quantity === null || r.quantity === undefined ? t('calibrate') : Number(r.quantity).toFixed(r.unit === 'each' ? 0 : 3));
        setText(tr.children[2] as HTMLElement, String(r.unit));
        ([[3, 'unit_cost'], [4, 'labour'], [5, 'waste']] as Array<[number, string]>).forEach(([i, k]) => { const inp = editCell(tr, i, k); const s = String(r[k] ?? 0); if (document.activeElement !== inp && inp.value !== s) inp.value = s; });
        setText(tr.children[6] as HTMLElement, money(r.total));
      }, (r) => String(r.id));
      const rep = reportBox(1);
      it.body.append(wrap, total.el, buttons(button('Quantities from the building', () => void bim.reviewCall('POST', 'takeoff/model')),
        button('Export...', () => void pickPath('save', 'Export Takeoff', 'takeoff.xlsx', TABLE, 'Export').then(async (p) => { if (!p) return; const r = await bim.reviewCall<Json>('POST', 'takeoff/export', { path: p }); if (r) rep.set([`${r.path} · ${r.items} ${t('items')}`]); }), 'primary')), rep.el);

      body.append(cal.root, ms.root, it.root);
      const paint = (): void => {
        const pg = bim.reviewPage();
        state.set(pg ? (pg.scale ? `${t('Scale')} 1:${Number(pg.scale).toFixed(Number(pg.scale) < 10 ? 3 : 1)} · ${pg.calibrated}` : t('This sheet is not calibrated yet.')) : t('Add a drawing set in the Review panel.'), !!pg && !pg.scale);
        const tk = (bim.review?.takeoff ?? {}) as Json;
        renderItems((tk.items ?? []) as Json[]);
        total.set([`${t('Total')} ${money(tk.total)} ${tk.currency ?? ''}`]);
        paintCal(); paintMeasure();
      };
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
