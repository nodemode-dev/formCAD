import { el, q, setClass, setText, setTitle } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, keyedList, note, numberCtl, reportBox, selectCtl, textField, tip } from './kit';
import { section } from './takeoff-fold';
import { takeNames, unitWord } from './review-over';
import { toolButtons } from './review-tools';
import { reviewView, ropts } from './review-view';
import { sendReview } from './review-button';
import { bim, type Json } from './store';
import { inkOf, paintInks, takeDraw, topts } from './takeoff-draw';
import { alternatesPart } from './takeoff-bid';
import { quantitiesFromFile, readFilesAgain } from './takeoff-files';
import { bidPart, itemPart, loadRecipes, measureExtras } from './takeoff-money';
import { comparePart, detailsPart, issueWords, morePart, summaryPart } from './takeoff-more';
import { amountIn } from './takeoff-number';
import { pricesPart } from './takeoff-prices';
import { revisionPart } from './takeoff-revision';
import { findsPart, scaleExtras, setsPart } from './takeoff-sets';

const USUAL: Array<[string, string]> = [['', 'Choose a scale'], ...[1, 2, 5, 10, 20, 25, 50, 75, 100, 125, 150, 200, 250, 500, 1000, 1250, 2500].map((n): [string, string] => [String(n), `1:${n}`]),
  ...([['3"', 4], ['1 1/2"', 8], ['1"', 12], ['3/4"', 16], ['1/2"', 24], ['3/8"', 32], ['1/4"', 48], ['3/16"', 64], ['1/8"', 96], ['3/32"', 128], ['1/16"', 192]] as Array<[string, number]>).map(([w, n]): [string, string] => [String(n), `${w} = 1'-0"`]),
  ...[10, 20, 30, 40, 50, 60, 100].map((n): [string, string] => [String(n * 12), `1" = ${n}'`])];

const ROOMY = new Set([3, 4, 5, 7]);

function money(v: unknown): string { return v === null || v === undefined ? '' : Number(v).toFixed(2); }

export function takeoffPanel(): DockPanel {
  return {
    id: 'bimtakeoff', label: 'Takeoff', icon: 'checklist', order: 69,
    build(body) {
      body.classList.add('bim-panel');
      const cal = section('Scale');
      const state = note('');
      const typed = numberCtl('Scale 1:', 100), up = numberCtl('Up the sheet 1: (0 for the same)', 0);
      const usual = selectCtl('Usual scales', USUAL, () => { if (usual.get()) typed.set(Number(usual.get())); });
      const all = checkCtl('Use for every sheet of the set', false, () => { topts.all = all.get(); });
      const dist = textField('Known distance', '1000', (v) => { topts.distance = v; });
      const axis = selectCtl('It sets the scale', [['', 'Both ways'], ['x', 'Across the sheet'], ['y', 'Up the sheet']], () => { topts.axis = axis.get(); });
      const ctools = el('<div class="bim-toolrow"></div>');
      const paintCal = toolButtons(ctools, [['calibrate', 'Pick two points']]);
      const pages = (): number[] => (all.get() ? ((bim.reviewSet()?.pages ?? []) as Json[]).map((p) => Number(p.n)) : [bim.rpage]);
      cal.body.append(state.el, usual.el, typed.el, up.el, all.el, buttons(button('Set the scale', () => void bim.reviewCall('POST', 'takeoff/scale', { set: bim.rset, pages: pages(), scale: typed.get(), up: up.get() || null }), 'primary')),
        tip(t('Or click two points a known distance apart. Type the distance in mm or with its unit, such as 10m or 32\'6".')), dist.el, axis.el, ctools);

      const ms = section('Measure', true);
      if (ropts.name === 'Item') ropts.name = t('Item');
      const name = textField('Item', t('Item'), (v) => { ropts.name = v; });
      const cost = numberCtl('Unit cost', 0, () => { ropts.unit_cost = amountIn(cost, ropts.unit_cost); });
      const lab = numberCtl('Labour per unit', 0, () => { ropts.labour = amountIn(lab, ropts.labour); });
      const waste = numberCtl('Waste %', 0, () => { ropts.waste = amountIn(waste, ropts.waste); });
      const mtools = el('<div class="bim-toolrow"></div>');
      const paintMeasure = toolButtons(mtools, [['length', 'Length'], ['area', 'Area'], ['count', 'Count']]);
      const snap = checkCtl('Snap to the lines of the drawing', ropts.snap, () => { ropts.snap = snap.get(); });
      const rect = checkCtl('Areas as rectangles, by two corners (R)', false, () => { topts.rect = rect.get(); });
      ms.body.append(tip(t('Click points on the sheet. Enter, a double click or a click on the first point finishes; hold Shift for straight lines. Backspace or Undo takes back one click, Redo puts it back, and Escape drops the shape. Turn the wheel to zoom and hold the wheel to move the sheet.')), mtools, name.el, cost.el, lab.el, waste.el);
      const paintExtras = measureExtras(ms.body);
      ms.body.append(snap.el, rect.el);
      const paintScale = scaleExtras(cal.body);
      const ps = setsPart(), fs = findsPart(() => name.get() || t('Symbol')), ip = itemPart(() => bim.emit()), ap = alternatesPart(), bp = bidPart(ap), lp = pricesPart(), rv = revisionPart(), dp = detailsPart(), mp = morePart(), sp = summaryPart(), cp = comparePart();
      void loadRecipes().then(() => bim.emit());

      const it = section('Items', true);
      const wrap = el('<div class="bim-table-wrap take-items"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
      wrap.dataset.none = t('Nothing measured yet. Choose Length, Area or Count and click on the sheet.');
      const heads = ['Item', 'Quantity', 'Unit', 'Unit cost', 'Labour', 'Waste %', 'Total', ''];
      q(wrap, 'thead tr').replaceChildren(...heads.map((h, i) => { const th = el('<th></th>'); setText(th, h ? t(h) : ''); setClass(th, 'is-roomy', ROOMY.has(i)); setClass(th, 'take-num', i === 1 || i === 6); return th; }));
      const total = reportBox(2);
      const editCell = (tr: HTMLElement, i: number, key: string): HTMLInputElement => {
        let inp = tr.children[i].querySelector<HTMLInputElement>('input');
        if (!inp) {
          inp = el<HTMLInputElement>('<input class="bim-cell" type="text" inputmode="decimal" spellcheck="false" autocomplete="off">');
          inp.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); inp?.blur(); } });
          inp.addEventListener('change', () => void bim.reviewCall('PATCH', `takeoff/items/${encodeURIComponent(tr.dataset.id ?? '')}`, { [key]: inp?.value.trim() || 0 }).then((r) => { if (!r) bim.emit(); }));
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
        (first.firstElementChild as HTMLElement).style.setProperty('--rv-ink', r.source === 'model' ? 'transparent' : inkOf(r, names));
        const odd = !!((r.issue ?? []) as string[]).length && !r.superseded;
        setText(first.lastElementChild, `${r.name}${Number(r.times ?? 1) === 1 ? '' : ` x${r.times}`}${r.source === 'model' ? ` (${r.file || t('model')}${r.storey ? `, ${r.storey}` : ''})` : r.superseded ? ` (${t('earlier issue')})` : r.flag === 'check' || odd ? ` (${t('check')})` : ''}${r.state === 'alternate' ? ` (${r.alternate})` : r.state ? ` (${t(r.state === 'omitted' ? 'left out' : 'quoted')})` : ''}${r.unseen ? ` · ${t('not looked at')}` : ''}`);
        setTitle(tr, odd ? issueWords(r) : '');
        setClass(tr, 'is-old', !!r.superseded); setClass(tr, 'is-flag', r.flag === 'check' || odd); setClass(tr, 'is-on', bim.rsel?.kind === 'item' && bim.rsel.id === r.id);
        setText(tr.children[1] as HTMLElement, r.quantity === null || r.quantity === undefined ? t(((r.issue ?? []) as string[]).includes('scale') ? 'no scale' : 'size missing') : Number(r.quantity).toFixed(r.unit === 'each' && Number.isInteger(r.quantity) ? 0 : 3));
        setText(tr.children[2] as HTMLElement, unitWord(r.unit));
        ([[3, 'unit_cost'], [4, 'labour'], [5, 'waste']] as Array<[number, string]>).forEach(([i, k]) => { const inp = editCell(tr, i, k); const s = String(Number(Number(r[k] ?? 0).toFixed(4))); if (document.activeElement !== inp && inp.value !== s) inp.value = s; });
        setText(tr.children[6] as HTMLElement, money(r.line_total));
      }, (r) => String(r.id));
      const fromFiles = reportBox(2), looked = note('');
      const rows = (): Json[] => (bim.review?.takeoff?.items ?? []) as Json[];
      const nextUnseen = (after: string): void => {
        const all = rows(), at = all.findIndex((x) => x.id === after), next = [...all.slice(at + 1), ...all.slice(0, at + 1)].find((x) => x.unseen && x.id !== after);
        if (!next) return;
        const p = (next.pts ?? []) as number[][];
        bim.select({ kind: 'item', id: String(next.id) });
        if (next.set && p.length) reviewView.goTo(String(next.set), Number(next.page), [Math.min(...p.map((v) => v[0])), Math.min(...p.map((v) => v[1])), Math.max(...p.map((v) => v[0])), Math.max(...p.map((v) => v[1]))]);
      };
      const here = (): string => (bim.rsel?.kind === 'item' ? String(bim.rsel.id) : '');
      const look = buttons(button('Next not looked at', () => nextUnseen(here())), button('This one is right', () => { const id = here(); if (id) void bim.reviewCall('PATCH', 'takeoff/items', { ids: [id], values: { seen: true, flag: '' } }).then((r) => { if (r) nextUnseen(id); }); }),
        button('All are right', () => { const ids = rows().filter((x) => x.unseen).map((x) => x.id); if (ids.length) void bim.reviewCall('PATCH', 'takeoff/items', { ids, values: { seen: true, flag: '' } }); }));
      it.body.append(wrap, total.el, looked.el, look, buttons(button('Quantities from the building', () => void bim.reviewCall('POST', 'takeoff/model')), button('Quantities from a file...', () => void quantitiesFromFile()), button('Read the files again', () => void readFilesAgain((l, bad) => fromFiles.set(l, bad)))), fromFiles.el, sendReview('Takeoff', () => [it.root, bp.root]));

      let names: string[] = [];
      body.append(ps.root, cal.root, ms.root, it.root, ip.root, mp.root, sp.root, lp.root, bp.root, ap.root, fs.root, dp.root, rv.root, cp.root);
      bim.onSwitch(() => { ropts.all = false; });
      const paint = (): void => {
        names = takeNames();
        for (const p of [ps, fs, ip, mp, sp, bp, ap, rv, cp]) p.paint();
        paintScale(); paintExtras(); paintInks(); takeDraw.sync();
        rect.set(topts.rect);
        const pg = bim.reviewPage();
        ps.first?.(!pg);
        cal.first(!!pg && !pg.scale);
        state.set(pg ? (pg.scale ? `${t('Scale')} 1:${Number(Number(pg.scale).toFixed(Number(pg.scale) < 10 ? 3 : 1))} ·${pg.calibrated}` : t('This sheet is not calibrated yet.')) : t('Add a drawing set first.'), !!pg && !pg.scale);
        const tk = (bim.review?.takeoff ?? {}) as Json;
        renderItems((tk.items ?? []) as Json[]);
        const fresh = Number(tk.unseen ?? 0);
        looked.set(fresh ? `${fresh} ${t('made by the program and not looked at yet')}` : '', fresh > 0);
        look.hidden = !fresh;
        const bare = Number(tk.uncounted ?? 0);
        total.set([`${t('Total')} ${money(tk.total)} ${tk.currency ?? ''}`, bare ? `${bare} ${t('not counted: no scale or a size is missing')}` : ''], bare > 0);
        paintCal(); paintMeasure();
      };
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
