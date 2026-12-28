import { el, q, setText } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { docUrl, req, text } from '../u8/net';
import { progressBar } from '../p14b/kit';
import { button, buttons, checkCtl, emptyWord, keyedList, numberCtl, reportBox, selectCtl, stacked, textField, tip } from './kit';
import { section } from './takeoff-fold';
import { addSet } from './review-file';
import { toolButtons } from './review-tools';
import { reviewView, ropts } from './review-view';
import { bim, type Json } from './store';
import { topts } from './takeoff-draw';

export const SETS: FileKind[] = [{ name: 'Drawing set', extensions: ['pdf', 'dxf', 'dwg'] }];
const enc = encodeURIComponent;

export interface Part { root: HTMLElement; paint(): void; first?(open: boolean): void }

/** Currencies without a smaller coin show whole amounts, as in money.py. */
const WHOLE = new Set(['BIF', 'CLP', 'DJF', 'GNF', 'ISK', 'JPY', 'KMF', 'KRW', 'PYG', 'RWF', 'UGX', 'VND', 'VUV', 'XAF', 'XOF', 'XPF']);
export const amountIn = (v: unknown, currency: string): string => (v === null || v === undefined ? '' : Number(v).toFixed(WHOLE.has(currency) ? 0 : 2));
export const money = (v: unknown): string => amountIn(v, String((bim.review?.takeoff as Json | undefined)?.currency ?? ''));

export function table(heads: string[], cls = ''): { el: HTMLElement; body: HTMLElement } {
  const wrap = el(`<div class="bim-table-wrap${cls ? ` ${cls}` : ''}"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>`);
  q(wrap, 'thead tr').replaceChildren(...heads.map((h) => { const th = el('<th></th>'); setText(th, h ? t(h) : ''); return th; }));
  return { el: wrap, body: q(wrap, 'tbody') };
}

export function options(sel: HTMLSelectElement, rows: Array<[string, string]>): void {
  const sig = rows.map((r) => r.join('|')).join(',');
  if (sel.dataset.sig === sig) return;
  const keep = sel.value;
  sel.dataset.sig = sig;
  sel.replaceChildren(...rows.map(([v, s]) => new Option(s, v)));
  if (rows.some(([v]) => v === keep)) sel.value = keep;
}

export const sheetName = (p: Json): string => `${p.n} · ${p.number || p.label}${p.title ? ` · ${p.title}` : ''}`;
export const setRows = (): Array<[string, string]> => ((bim.review?.sets ?? []) as Json[]).map((s) => [String(s.id), String(s.name)]);

export async function numberSheets(bar: { set(f: number, label: string, on: boolean): void }, stopped: () => boolean): Promise<Json | null> {
  const set = bim.reviewSet();
  if (!set) return null;
  const pages = (set.pages ?? []) as Json[];
  for (let i = 0; i < pages.length; i++) {
    if (stopped()) { bar.set(0, '', false); return null; }
    bar.set(i / Math.max(1, pages.length), `${t('Reading sheet')} ${i + 1} / ${pages.length}`, true);
    await req<Json>('GET', docUrl(bim.docId, `review/sets/${enc(String(set.id))}/pages/${pages[i].n}/text`)).catch(() => null);
  }
  bar.set(1, t('Numbering'), true);
  const r = await bim.reviewCall<Json>('POST', `sets/${enc(String(set.id))}/index`);
  bar.set(0, '', false);
  return r ? r.result as Json : null;
}

export function numberResult(r: Json): string[] {
  const rows = (r.sheets ?? []) as Json[];
  const named = rows.filter((x) => /\d/.test(String(x.number)) && !/^page /i.test(String(x.number))).length;
  return [`${named} / ${rows.length} ${t('sheets numbered')}`, Number(r.scans) ? `${r.scans} ${t('sheets are pictures without lettering formCAD can read')}` : Number(r.unread) ? `${r.unread} ${t('sheets have no lettering formCAD can read')}` : ''];
}

export function setsPart(): Part {
  const s = section('Plan set');
  const set = stacked(selectCtl('Drawing set', [], () => bim.setPage(set.get(), 1)));
  const page = stacked(selectCtl('Sheet', [], () => bim.setPage(bim.rset, Number(page.get()))));
  const bar = progressBar();
  const rep = reportBox(2);
  let stop = false;
  bar.onCancel(() => { stop = true; });
  const step = (d: number): void => { const ps = (bim.reviewSet()?.pages ?? []) as Json[]; const i = ps.findIndex((p) => p.n === bim.rpage) + d; if (ps[i]) bim.setPage(bim.rset, Number(ps[i].n)); };
  s.body.append(set.el, page.el, buttons(button('Add a set...', () => void pickPath('open', 'Add Drawing Set', '', SETS, 'Add').then(async (p) => {
    if (!p) return;
    const r = await addSet(p);
    if (r) { await bim.refresh(); bim.setPage(String((r.result as Json).id), 1); }
  }), 'primary'), button('Previous sheet', () => step(-1)), button('Next sheet', () => step(1))),
  buttons(button('Number the sheets', () => { stop = false; void numberSheets(bar, () => stop).then((r) => { if (r) rep.set(numberResult(r)); }); })), bar.el, rep.el);
  return {
    root: s.root,
    first: s.first,
    paint() {
      options(set.input as HTMLSelectElement, setRows());
      if (set.get() !== bim.rset) set.set(bim.rset);
      options(page.input as HTMLSelectElement, ((bim.reviewSet()?.pages ?? []) as Json[]).map((p) => [String(p.n), sheetName(p)]));
      if (page.get() !== String(bim.rpage)) page.set(String(bim.rpage));
    },
  };
}

export function scaleExtras(body: HTMLElement): () => void {
  const known = numberCtl('Known length to check (mm)', ropts.known, () => { ropts.known = Number(known.get() ?? 1000); });
  const crow = el('<div class="bim-toolrow"></div>');
  const paintCheck = toolButtons(crow, [['verify', 'Check a length']]);
  const crep = reportBox(2);
  ropts.checked = (lines, bad) => crep.set(lines, bad);
  const rs = numberCtl('Region scale 1:', ropts.region, () => { ropts.region = Number(rs.get() ?? 50); });
  const rn = textField('Region name', '', (v) => { ropts.regionName = v; });
  const rrow = el('<div class="bim-toolrow"></div>');
  const paintRegion = toolButtons(rrow, [['region', 'Draw a region with its own scale']]);
  const list = emptyWord(el('<div class="bim-list bim-rsets" role="list"></div>'), t('No region with its own scale on this sheet.'));
  const render = keyedList<Json>(list, () => {
    const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="bim-acts"><button class="bim-mini" type="button" data-a="del"></button></span></div>');
    setText(q(r, '[data-a="del"]'), t('Remove'));
    r.addEventListener('click', (e) => {
      const g = ((bim.reviewPage()?.regions ?? []) as Json[])[Number(r.dataset.i)];
      if ((e.target as Element).closest('[data-a="del"]')) void bim.reviewCall('DELETE', `sets/${enc(bim.rset)}/pages/${bim.rpage}/scale-region/${r.dataset.i}`);
      else if (g) reviewView.zoom.show(g.box as number[]);
    });
    return r;
  }, (r, g) => { r.dataset.i = String(g.i); setText(q(r, '.bim-name'), String(g.name || t('Region'))); setText(q(r, '.bim-meta'), `1:${Number(g.scale).toFixed(Number(g.scale) < 10 ? 2 : 0)}`); }, (g) => `${g.i}|${(g.box as number[]).join(',')}`);
  body.append(known.el, crow, crep.el, tip(t('A detail at another scale: type its scale, then click two corners around it. Measurements inside it use that scale.')), rs.el, rn.el, rrow, list);
  return () => { paintCheck(); paintRegion(); render(((bim.reviewPage()?.regions ?? []) as Json[]).map((g, i) => ({ ...g, i }))); };
}

export function findsPart(name: () => string): Part {
  const s = section('Found symbols');
  const turned = checkCtl('Also turned and mirrored', ropts.turned, () => { ropts.turned = turned.get(); });
  const sizes = checkCtl('Also from half to double size', ropts.sizes, () => { ropts.sizes = sizes.get(); });
  const row = el('<div class="bim-toolrow"></div>');
  const paintTool = toolButtons(row, [['symbol', 'Box one symbol']]);
  const state = tip(t('Click two corners of a box around one symbol. Every place that looks like it is marked on the sheets for you to check before anything is counted.'));
  const rep = reportBox(2);
  let at = -1;
  const all = (fn: (f: { sure: boolean; keep: boolean }) => boolean): void => { if (!bim.rfinds) return; for (const f of bim.rfinds.list) f.keep = fn(f); bim.emit(); };
  const next = (): void => {
    const f = bim.rfinds;
    if (!f) return;
    const n = f.list.length;
    for (let i = 1; i <= n; i++) { const k = (at + i) % n; if (!f.list[k].sure) { at = k; reviewView.goTo(f.set, f.list[k].page, f.list[k].box); return; } }
    rep.set([t('Nothing left to check.')]);
  };
  const count = async (): Promise<void> => {
    const f = bim.rfinds;
    if (!f) return;
    const keep = f.list.filter((x) => x.keep);
    if (!keep.length) { rep.set([t('No find is kept.')], true); return; }
    const r = await bim.reviewCall<Json>('POST', 'takeoff/count', { set: f.set, page: f.page, box: f.box, name: name(), any_rotation: f.any, scales: f.scales, finds: keep.map((x) => ({ page: x.page, at: x.at })), unit_cost: ropts.unit_cost || undefined, labour: ropts.labour || undefined, waste: ropts.waste || undefined, assembly: ropts.assembly });
    const more = Object.fromEntries(Object.entries({ trade: topts.trade.trim(), storey: topts.storey.trim(), zone: topts.zone.trim(), colour: topts.colour, times: topts.times === 1 ? '' : topts.times }).filter(([, v]) => v !== ''));
    if (r && Object.keys(more).length) await bim.reviewCall('PATCH', 'takeoff/items', { ids: (r.result as Json).items, values: more });
    if (r) { rep.set([`${(r.result as Json).count} ${t('counted as')} ${name()}`]); bim.rfinds = null; bim.emit(); }
  };
  ropts.found = () => { at = -1; };
  s.body.append(state, turned.el, sizes.el, row, buttons(button('Count the kept ones', () => void count(), 'primary'), button('Next to check', next), button('Keep all', () => all(() => true)), button('Keep only sure ones', () => all((f) => f.sure)),
    button('Discard', () => { bim.rfinds = null; bim.emit(); })), rep.el);
  return {
    root: s.root,
    paint() {
      paintTool();
      const f = bim.rfinds;
      if (!f) return;
      const here = f.list.filter((x) => x.page === bim.rpage && f.set === bim.rset).length;
      const kept = f.list.filter((x) => x.keep).length, unsure = f.list.filter((x) => !x.sure).length;
      rep.set([`${f.list.length} ${t('found')}, ${kept} ${t('kept')}, ${unsure} ${t('to check')} · ${here} ${t('on this sheet')}`,
        t(f.how === 'lines' ? 'Matched on the lines of the drawing. Click a find to keep or drop it.' : 'Matched on the picture of the sheet, which is less sharp. Click a find to keep or drop it.')]);
    },
  };
}
