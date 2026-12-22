import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, keyedList, note, numberCtl, reportBox, section, textField, tip } from './kit';
import { takeColour, takeNames, unitWord } from './review-over';
import { toolButtons } from './review-tools';
import { reviewView, ropts } from './review-view';
import { sendReview } from './review-button';
import { bim, type Json } from './store';
import { bidPart, itemPart, loadRecipes, measureExtras } from './takeoff-money';
import { revisionPart } from './takeoff-revision';
import { findsPart, scaleExtras, setsPart } from './takeoff-sets';

const TABLE: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }];

const ROOMY = new Set([3, 4, 5, 7]);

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
      const paintMeasure = toolButtons(mtools, [['length', 'Length'], ['area', 'Area'], ['count', 'Count']]);
      const snap = checkCtl('Snap to the lines of the drawing', ropts.snap, () => { ropts.snap = snap.get(); });
      ms.body.append(tip(t('Click points on the sheet; Enter or a double click finishes, Backspace takes the last point back. Turn the wheel to zoom and hold the wheel to move the sheet.')), name.el, cost.el, lab.el, waste.el);
      const paintExtras = measureExtras(ms.body);
      ms.body.append(snap.el, mtools);
      const paintScale = scaleExtras(cal.body);
      const ps = setsPart(), fs = findsPart(() => name.get() || t('Symbol')), ip = itemPart(() => bim.emit()), bp = bidPart(), rv = revisionPart();
      void loadRecipes().then(() => bim.emit());

      const it = section('Items');
      const wrap = el('<div class="bim-table-wrap take-items"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
      wrap.dataset.none = t('Nothing measured yet. Choose Length, Area or Count and click on the sheet.');
      const heads = ['Item', 'Quantity', 'Unit', 'Unit cost', 'Labour', 'Waste %', 'Total', ''];
      q(wrap, 'thead tr').replaceChildren(...heads.map((h, i) => { const th = el('<th></th>'); setText(th, h ? t(h) : ''); setClass(th, 'is-roomy', ROOMY.has(i)); setClass(th, 'take-num', i === 1 || i === 6); return th; }));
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
        const tr = el('<tr><td></td><td class="take-num"></td><td></td><td class="is-roomy"></td><td class="is-roomy"></td><td class="is-roomy"></td><td class="take-num"></td><td class="is-roomy"><button class="bim-mini" type="button" data-a="del"></button></td></tr>');
        setText(q(tr, '[data-a="del"]'), t('Remove'));
        q(tr, '[data-a="del"]').addEventListener('click', () => void bim.reviewCall('DELETE', `takeoff/items/${encodeURIComponent(tr.dataset.id ?? '')}`));
        tr.addEventListener('click', (e) => { if ((e.target as Element).closest('input,button')) return; const x = ((bim.review?.takeoff?.items ?? []) as Json[]).find((y) => y.id === tr.dataset.id); if (!x) return; if (x.set) bim.setPage(String(x.set), Number(x.page)); bim.select({ kind: 'item', id: String(x.id) }); });
        tr.addEventListener('dblclick', (e) => { if ((e.target as Element).closest('input,button')) return; const x = ((bim.review?.takeoff?.items ?? []) as Json[]).find((y) => y.id === tr.dataset.id); const p = (x?.pts ?? []) as number[][]; if (x?.set && p.length) reviewView.goTo(String(x.set), Number(x.page), [Math.min(...p.map((v) => v[0])), Math.min(...p.map((v) => v[1])), Math.max(...p.map((v) => v[0])), Math.max(...p.map((v) => v[1]))]); });
        return tr;
      }, (tr, r) => {
        tr.dataset.id = String(r.id);
        const first = tr.children[0] as HTMLElement;
        if (!first.firstElementChild) first.append(el('<i class="take-swatch"></i>'), el('<span></span>'));
        (first.firstElementChild as HTMLElement).style.setProperty('--rv-ink', r.source === 'model' ? 'transparent' : takeColour(String(r.name), names));
        setText(first.lastElementChild, `${r.name}${r.source === 'model' ? ` (${t('model')})` : r.superseded ? ` (${t('earlier issue')})` : r.flag === 'check' ? ` (${t('check')})` : ''}`);
        setClass(tr, 'is-old', !!r.superseded); setClass(tr, 'is-flag', r.flag === 'check'); setClass(tr, 'is-on', bim.rsel?.kind === 'item' && bim.rsel.id === r.id);
        setText(tr.children[1] as HTMLElement, r.quantity === null || r.quantity === undefined ? t('calibrate') : Number(r.quantity).toFixed(r.unit === 'each' ? 0 : 3));
        setText(tr.children[2] as HTMLElement, unitWord(r.unit));
        ([[3, 'unit_cost'], [4, 'labour'], [5, 'waste']] as Array<[number, string]>).forEach(([i, k]) => { const inp = editCell(tr, i, k); const s = String(r[k] ?? 0); if (document.activeElement !== inp && inp.value !== s) inp.value = s; });
        setText(tr.children[6] as HTMLElement, money(r.line_total));
      }, (r) => String(r.id));
      const rep = reportBox(1);
      it.body.append(wrap, total.el, buttons(button('Quantities from the building', () => void bim.reviewCall('POST', 'takeoff/model')),
        button('Export...', () => void pickPath('save', 'Export Takeoff', 'takeoff.xlsx', TABLE, 'Export').then(async (p) => { if (!p) return; const r = await bim.reviewCall<Json>('POST', 'takeoff/export', { path: p }); if (r) rep.set([`${r.path} · ${r.items} ${t('items')}`]); }), 'primary')), rep.el, sendReview('Takeoff', () => [it.root, bp.root]));

      let names: string[] = [];
      body.append(ps.root, cal.root, ms.root, fs.root, it.root, ip.root, bp.root, rv.root);
      const paint = (): void => {
        names = takeNames();
        for (const p of [ps, fs, ip, bp, rv]) p.paint();
        paintScale(); paintExtras();
        const pg = bim.reviewPage();
        state.set(pg ? (pg.scale ? `${t('Scale')} 1:${Number(Number(pg.scale).toFixed(Number(pg.scale) < 10 ? 3 : 1))} ·${pg.calibrated}` : t('This sheet is not calibrated yet.')) : t('Add a drawing set first.'), !!pg && !pg.scale);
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
