import { el, q, setClass, setText } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { docUrl, req, text } from '../u8/net';
import { progressBar } from '../p14b/kit';
import { button, buttons, checkCtl, emptyWord, keyedList, reportBox, section, selectCtl, stacked, tip } from './kit';
import { reviewView } from './review-view';
import { bim, type Json, type Lit } from './store';
import { options, setRows, type Part } from './takeoff-sets';

const TABLE: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }, { name: 'PDF report', extensions: ['pdf'] }];
const WHAT: Record<string, string> = { wait: 'waiting', same: 'no change', changed: 'changed', a: 'only in the first set', b: 'only in the second set', bad: 'not compared' };

/** Two issues of a set, sheet by sheet: a list of what changed, and the markups of the old one taken along. */
export function compareSetsSection(): Part {
  const s = section('Compare two issues');
  const first = stacked(selectCtl('Earlier issue', [])), second = stacked(selectCtl('New issue', []));
  const by = selectCtl('Pair the sheets', [['number', 'By number'], ['order', 'By order']]);
  const only = checkCtl('Changed sheets only', false, () => draw());
  const bar = progressBar(), rep = reportBox(3), say = reportBox(8);
  const list = emptyWord(el('<div class="bim-list rv-hits rvw-pairs" role="list"></div>'), t('Nothing compared yet.'));
  let rows: Json[] = [], run = 0, ask: Json = {}, on = -1;
  bar.onCancel(() => { run++; });
  const name = (x: Json | undefined): string => (x ? `${x.number}${x.title ? ` · ${x.title}` : ''}` : '');
  const render = keyedList<Json>(list, () => {
    const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span></div>');
    r.addEventListener('click', () => show(Number(r.dataset.i)));
    return r;
  }, (r, x) => {
    r.dataset.i = String(x.i);
    setText(q(r, '.bim-name'), name(x.b as Json) || name(x.a as Json));
    const c = (x.words?.counts ?? []) as number[], n = (c[0] ?? 0) + (c[1] ?? 0) + (c[2] ?? 0);
    const unsure = ((x.words?.unsure ?? []) as Json[]).length;
    setText(q(r, '.bim-meta'), [...(x.state === 'changed' ? [x.places ? `${x.places} ${t(x.places === 1 ? 'place' : 'places')}` : '', n ? `${n} ${t(n === 1 ? 'text' : 'texts')}` : ''] : [t(WHAT[String(x.state)])]), unsure ? `${unsure} ${t('not sure')}` : ''].filter(Boolean).join(' · '));
    setClass(r, 'is-changed', x.state === 'changed' || x.state === 'a' || x.state === 'b');
    setClass(r, 'is-on', x.i === on);
  }, (x) => String(x.i));
  const draw = (): void => render(only.get() ? rows.filter((x) => x.state !== 'same') : rows);
  const show = (i: number): void => {
    const x = rows[i];
    if (!x) return;
    on = i;
    draw();
    if (x.state === 'a' || x.state === 'b') { bim.setPage(String(x.state === 'a' ? ask.a_set : ask.b_set), Number((x.a ?? x.b).page)); say.set([]); return; }
    if (!x.words) return;
    const w = x.words as Json, lit = (what: string, r: Json): Lit => ({ set: String(ask.a_set), page: Number(x.a_page), box: r.box as number[], what, laid: true } as Lit);
    say.set([...(w.note ? [t(String(w.note))] : []), ...((w.unsure ?? []) as Json[]).map((r) => `? ${[r.was, r.now].filter(Boolean).join(' / ')}`), ...(w.changed as Json[]).map((r) => `${r.was} → ${r.now}`), ...(w.added as Json[]).map((r) => `+ ${r.text}`), ...(w.removed as Json[]).map((r) => `− ${r.text}`)].slice(0, 60));
    bim.setPage(String(ask.a_set), Number(x.a_page));
    bim.rcompare = { a_set: String(ask.a_set), a_page: Number(x.a_page), b_set: String(ask.b_set), b_page: Number(x.b_page), m: x.fit.matrix as number[] };
    bim.rlit = [...(w.changed as Json[]).map((r) => lit('added', r)), ...(w.added as Json[]).map((r) => lit('added', r)), ...(w.removed as Json[]).map((r) => lit('removed', r))];
    bim.emit();
    reviewView.focus();
  };
  const total = (): string => {
    const n = (k: string): number => rows.filter((x) => x.state === k).length;
    return `${n('changed')} ${t('changed')} · ${n('same')} ${t('without a change')}${n('a') + n('b') ? ` · ${n('b')} ${t('new')} · ${n('a')} ${t('gone')}` : ''}`;
  };
  const go = async (): Promise<void> => {
    const mine = ++run, doc = bim.docId;
    ask = { a_set: first.get(), b_set: second.get(), by: by.get() };
    on = -1;
    say.set([]);
    try {
      const plan = await req<Json>('GET', docUrl(doc, `review/compare-sets?a_set=${encodeURIComponent(first.get())}&b_set=${encodeURIComponent(second.get())}&by=${by.get()}`));
      if (mine !== run) return;
      rows = [...(plan.pairs as Json[]).map((p) => ({ ...p, state: 'wait' })), ...(plan.only_b as Json[]).map((p) => ({ b: p, state: 'b' })), ...(plan.only_a as Json[]).map((p) => ({ a: p, state: 'a' }))].map((x, i) => ({ ...x, i })) as Json[];
      draw();
      const pairs = rows.filter((x) => x.state === 'wait');
      if (!pairs.length) { rep.set([t('No sheet has a partner. Number the sheets of both sets first, or pair them by order.')], true); return; }
      let done = 0;
      const next = async (): Promise<void> => {
        for (let x = pairs.shift(); x && mine === run && doc === bim.docId; x = pairs.shift()) {
          try { const r = await req<Json>('POST', docUrl(doc, 'review/compare-sets/sheet'), { ...ask, a_page: x.a_page, b_page: x.b_page }); Object.assign(x, r, { state: r.what }); } catch { x.state = 'bad'; }
          if (mine !== run) return;
          done++;
          bar.set(done / (done + pairs.length + 1), `${done} / ${rows.filter((y) => y.a && y.b).length}`, true);
          draw();
        }
      };
      await Promise.all([next(), next()]);
      bar.set(0, '', false);
      if (doc === bim.docId) rep.set([total()]);
    } catch (e) { bar.set(0, '', false); rep.set([text(e)], true); }
  };
  const save = async (): Promise<void> => {
    const path = await pickPath('save', 'Export the Comparison', 'comparison.xlsx', TABLE, 'Export');
    if (!path) return;
    rep.set([t('Comparing...')]);
    try { const r = await req<Json>('POST', docUrl(bim.docId, 'review/compare-sets/export'), { a_set: first.get(), b_set: second.get(), by: by.get(), path }); rep.set([`${r.path} · ${r.changed} ${t('changed')}`]); } catch (e) { rep.set([text(e)], true); }
  };
  const carry = async (): Promise<void> => {
    rep.set([t('Lining up the sheets...')]);
    try {
      const r = (await req<{ result: Json }>('POST', docUrl(bim.docId, 'review/carry-marks'), { a_set: first.get(), b_set: second.get(), by: by.get() })).result, left = r.sheets_without_partner as number[];
      rep.set([`${(r.marks as string[]).length} ${t('markups taken over')}${r.pins ? ` · ${r.pins} ${t('pins')}` : ''}`, Number(r.check) ? `${r.check} ${t('lie where the drawing changed; the markup list shows them as Look again')}` : '', left.length ? `${t('Sheets without a partner stay in the earlier issue:')} ${left.join(', ')}` : ''].filter(Boolean));
      bim.schedule(0);
    } catch (e) { rep.set([text(e)], true); }
  };
  bim.onSwitch(() => { run++; rows = []; on = -1; draw(); bar.set(0, '', false); });
  s.body.append(tip(t('Finds the changed sheets of a new issue, with the words that read otherwise. Click a sheet to see both laid over each other.')), first.el, second.el, by.el, buttons(button('Compare the sets', () => void go(), 'primary'), button('Export...', () => void save())), bar.el, only.el, list, say.el,
    buttons(button('Take the markups over', () => void carry())), rep.el);
  let sig = '';
  return {
    root: s.root,
    paint() {
      const sets = setRows(), now = `${bim.docId}|${sets.length}`;
      options(first.input as HTMLSelectElement, sets);
      options(second.input as HTMLSelectElement, sets);
      if (now !== sig) { sig = now; if (sets.length > 1) { first.set(sets[sets.length - 2][0]); second.set(sets[sets.length - 1][0]); } }
    },
  };
}
