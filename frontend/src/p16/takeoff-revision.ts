import { el, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { docUrl, req, text } from '../u8/net';
import { progressBar } from '../p14b/kit';
import { button, buttons, emptyWord, keyedList, reportBox, selectCtl, stacked, tip } from './kit';
import { section } from './takeoff-fold';
import { fitWords, pairPicker } from './review-search';
import { unitWord } from './review-over';
import { reviewView } from './review-view';
import { bim, type Json, type Lit } from './store';
import { options, setRows, table, type Part } from './takeoff-sets';

const enc = encodeURIComponent;
const SAYS: Record<string, string> = { same: 'Same', moved: 'Followed the drawing', check: 'Check', gone: 'Gone' };
const signed = (v: unknown, d: number): string => { const n = Number(v ?? 0); return Math.abs(n) < 0.5 * 10 ** -d ? '0' : `${n > 0 ? '+' : ''}${n.toFixed(d)}`; };

function around(pts: number[][]): number[] {
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  return pts.length ? [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)] : [0, 0, 1, 1];
}

export function revisionPart(): Part {
  const s = section('New issue of the drawings');
  const a = stacked(selectCtl('Earlier issue', [], () => clear()));
  const b = stacked(selectCtl('New issue', [], () => clear()));
  const how = selectCtl('Line up', [['auto', 'By itself'], ['pair', 'By two points I pick'], ['none', 'Not at all']]);
  const bar = progressBar();
  let stop = false;
  bar.onCancel(() => { stop = true; });
  const rep = reportBox(4);
  const HEADS = ['Item', 'Was', 'Is', 'Change', 'Cost', ''];
  const tb = table(HEADS, 'take-changes');
  let got: Json[] = [];
  let points: { a: number[][]; b: number[][] } | null = null;
  const rows = (): Json[] => got.flatMap((g) => ((g.rows ?? []) as Json[]).map((r) => ({ ...r, g })));
  const render = keyedList<Json>(tb.body, () => {
    const tr = el('<tr data-sub="0"><td></td><td class="take-num"></td><td class="take-num"></td><td class="take-num"></td><td class="take-num"></td><td></td></tr>');
    HEADS.slice(1, 5).forEach((h, i) => { (tr.children[i + 1] as HTMLElement).dataset.h = t(h); });
    tr.addEventListener('click', () => {
      const r = rows().find((x) => x.id === tr.dataset.id);
      if (!r) return;
      const pts = (r.pts ?? []) as number[][];
      if (pts.length) reviewView.goTo(String((r.g as Json).b.set), Number((r.g as Json).b.page), around(pts));
      if (r.note) rep.set([`${r.name}: ${r.note}`]);
    });
    return tr;
  }, (tr, r) => {
    tr.dataset.id = String(r.id);
    const d = r.unit === 'each' ? 0 : 2;
    [String(r.name), `${Number(r.a ?? 0).toFixed(d)} ${unitWord(r.unit)}`, `${Number(r.b ?? 0).toFixed(d)} ${unitWord(r.unit)}`, signed(r.change, d), signed(r.cost_change, 2), t(SAYS[String(r.status)] ?? String(r.status))].forEach((v, i) => setText(tr.children[i], v));
    setClass(tr, 'is-over', r.status === 'check' || r.status === 'gone');
    if (tr.title !== String(r.note ?? '')) tr.title = String(r.note ?? '');
  }, (r) => String(r.id));
  const clear = (): void => { got = []; points = null; render([]); bim.rlit = []; };
  const light = (): void => {
    bim.rlit = got.flatMap((g) => [
      ...((g.regions ?? []) as Json[]).map((r): Lit => ({ set: String((g.b as Json).set), page: Number((g.b as Json).page), box: r.b_box as number[], what: r.what === 'added' ? 'added' : 'removed' })),
      ...((g.regions ?? []) as Json[]).map((r): Lit => ({ set: String((g.a as Json).set), page: Number((g.a as Json).page), box: r.box as number[], what: r.what === 'added' ? 'added' : 'removed' })),
    ]);
    bim.emit();
  };
  const run = async (): Promise<void> => {
    clear();
    stop = false;
    if (!a.get() || !b.get() || a.get() === b.get()) { rep.set([t('Choose the earlier issue and the new one. Add the new PDF as its own set first.')], true); return; }
    try {
      const p = await req<Json>('GET', docUrl(bim.docId, `review/takeoff/revision/pairs?a_set=${enc(a.get())}&b_set=${enc(b.get())}`));
      let list = ((p.pairs ?? []) as Json[]).filter((x) => Number(x.items) > 0);
      const all = (bim.review?.sets ?? []) as Json[];
      const one = (id: string): number => { const st = all.find((x) => x.id === id); return id === bim.rset ? bim.rpage : Number(((st?.pages ?? []) as Json[])[0]?.n ?? 1); };
      if (!list.length && !((p.pairs ?? []) as Json[]).length) list = [{ a_page: one(a.get()), b_page: one(b.get()) }];
      if (!list.length) { rep.set([t('No sheet of the earlier issue has measurements and a sheet with the same number in the new one. Number the sheets of both sets first.')], true); return; }
      if (how.get() === 'pair' && !points) {
        const f = list[0];
        picker.start({ set: a.get(), page: Number(f.a_page) }, { set: b.get(), page: Number(f.b_page) }, (pa, pb) => { points = { a: pa, b: pb }; void compare(list); });
        return;
      }
      await compare(list);
    } catch (e) { bar.set(0, '', false); rep.set([text(e)], true); }
  };
  const compare = async (list: Json[]): Promise<void> => {
    try {
      for (let i = 0; i < list.length; i++) {
        if (stop) break;
        bar.set(i / list.length, `${t('Comparing sheet')} ${i + 1} / ${list.length}`, true);
        const extra: Json = points && i === 0 ? { a_points: points.a, b_points: points.b } : { align: how.get() === 'none' ? 'none' : 'auto' };
        got.push({ ...await req<Json>('POST', docUrl(bim.docId, 'review/takeoff/revision'), { a_set: a.get(), a_page: list[i].a_page, b_set: b.get(), b_page: list[i].b_page, ...extra }), extra });
      }
      bar.set(0, '', false);
      const all = rows();
      render(all);
      const cost = all.reduce((n, r) => n + Number(r.cost_change ?? 0), 0), check = all.filter((r) => r.status === 'check' || r.status === 'gone').length;
      rep.set([`${all.length} ${t('measurements')} · ${all.filter((r) => r.status === 'same').length} ${t('unchanged')} · ${check} ${t('to check')}`, `${t('Cost change')} ${signed(cost, 2)} ${got[0]?.currency ?? ''}`, got.length ? fitWords(got[0].fit as Json) : '', String(got.find((g) => g.note)?.note ?? '')], check > 0);
      light();
      if (got.length) bim.setPage(String((got[0].b as Json).set), Number((got[0].b as Json).page));
    } catch (e) { bar.set(0, '', false); rep.set([text(e)], true); }
  };
  const picker = pairPicker((m, bad) => { if (m) rep.set([m], bad); });
  const carry = async (): Promise<void> => {
    if (!got.length) { rep.set([t('Compare the two issues first.')], true); return; }
    const pairs = got.map((g) => ({ a_page: (g.a as Json).page, b_page: (g.b as Json).page, ...(g.extra as Json) }));
    rep.set([t('Carrying the measurements over...')]);
    const r = await bim.reviewCall<Json>('POST', 'takeoff/revision/carry', { a_set: a.get(), b_set: b.get(), pairs });
    if (!r) { rep.set([]); return; }
    const x = r.result as Json;
    rep.set([`${(x.items as string[]).length} ${t('measurements copied to the new issue')}`, `${x.moved} ${t('followed the drawing')} · ${x.check} ${t('to check')} · ${x.gone} ${t('gone')}`, t('The earlier issue stays in the list, struck through, and no longer counts in the total.')], Number(x.check) > 0);
  };
  s.body.append(tip(t('Add the new issue as its own set, then compare. Each measurement is looked up again on the new sheet and its change in quantity and cost is listed; changed places are lit on both sheets.')), a.el, b.el, how.el,
    buttons(button('Compare quantities', () => { points = null; void run(); }, 'primary'), button('Carry the measurements over', () => void carry()), button('Hide the changes', () => { bim.rlit = []; bim.emit(); })), emptyWord(tb.el, t('Nothing compared yet.')), bar.el, rep.el);
  return {
    root: s.root,
    paint() {
      const rowsNow = setRows();
      const fresh = (b.input as HTMLSelectElement).options.length;
      options(a.input as HTMLSelectElement, rowsNow);
      options(b.input as HTMLSelectElement, rowsNow);
      if (rowsNow.length > 1 && fresh !== rowsNow.length && a.get() === b.get()) b.set(rowsNow[rowsNow.length - 1][0]);
    },
  };
}
