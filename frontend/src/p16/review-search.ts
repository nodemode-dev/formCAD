import { el, q, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { docUrl, req, text } from '../u8/net';
import { progressBar } from '../p14b/kit';
import { button, buttons, checkCtl, emptyWord, keyedList, reportBox, section, selectCtl, stacked, textField, tip } from './kit';
import { reviewView } from './review-view';
import { bim, type Json, type Lit } from './store';
import { numberResult, numberSheets, options, setRows, sheetName, type Part } from './takeoff-sets';

const enc = encodeURIComponent;
const HOW: Record<string, string> = { text: '', drawn: 'read from lines', scan: 'read from a scan', likely: 'not sure' };

export function searchSection(): Part {
  const s = section('Find in the sets');
  const bar = progressBar();
  let stop = false;
  bar.onCancel(() => { stop = true; });
  const rep = reportBox(2);
  const ask = textField('Words to find', '');
  const all = checkCtl('In every set', true);
  const list = emptyWord(el('<div class="bim-list rv-hits" role="list"></div>'), t('Words that are found show here and on the sheets.'));
  const render = keyedList<Json>(list, () => {
    const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span></div>');
    r.addEventListener('click', () => { const h = hits[Number(r.dataset.i)]; if (h) reviewView.goTo(String(h.set), Number(h.page), h.box as number[]); });
    return r;
  }, (r, h) => {
    r.dataset.i = String(h.i);
    setText(q(r, '.bim-name'), String(h.text));
    setText(q(r, '.bim-meta'), `${h.sheet}${HOW[String(h.source)] ? ` · ${t(HOW[String(h.source)])}` : ''}`);
  }, (h) => `${h.set}|${h.page}|${h.i}`);
  let hits: Json[] = [];
  bim.onSwitch(() => { hits = []; render(hits); });
  const show = (): void => {
    render(hits);
    bim.rlit = hits.map((h): Lit => ({ set: String(h.set), page: Number(h.page), box: h.box as number[], what: 'hit' }));
    bim.emit();
  };
  const go = async (): Promise<void> => {
    const word = ask.get();
    if (word.length < 2) { rep.set([t('Type at least two characters.')], true); return; }
    rep.set([t('Searching...')]);
    try {
      const r = await req<Json>('GET', docUrl(bim.docId, `review/search?q=${enc(word)}&sets=${all.get() ? '' : enc(bim.rset)}`));
      hits = ((r.hits ?? []) as Json[]).map((h, i) => ({ ...h, i }));
      rep.set([hits.length ? `${hits.length} ${t(hits.length === 1 ? 'place' : 'places')} · ${((n) => `${n} ${t(n === 1 ? 'sheet' : 'sheets')}`)(new Set(hits.map((h) => `${h.set}|${h.page}`)).size)}` : t('Not found on any sheet that has text or lettering.'), Number(r.unread) ? `${r.unread} ${t('scanned sheets are not read yet; choose Number the sheets first')}` : '']);
      show();
    } catch (e) { rep.set([text(e)], true); }
  };
  ask.input.addEventListener('keydown', (e) => { if (e.key === 'Enter') void go(); });
  s.body.append(ask.el, all.el, buttons(button('Find', () => void go(), 'primary'), button('Clear', () => { hits = []; rep.set([]); show(); })), rep.el, list,
    tip(t('Numbers and titles come from the PDF, from its text, or from lettering drawn as lines. Number the sheets also reads clear print on scanned sheets, which takes a while for each.')),
    buttons(button('Number the sheets', () => { stop = false; void numberSheets(bar, () => stop).then((r) => { if (r) rep.set(numberResult(r)); }); })), bar.el);
  return { root: s.root, paint: () => undefined };
}

export function pairPicker(state: (text: string, bad?: boolean) => void): { start(a: { set: string; page: number }, b: { set: string; page: number }, then: (a: number[][], b: number[][]) => void): void } {
  return {
    start(a, b, then) {
      const back = { set: bim.rset, page: bim.rpage };
      bim.rcompare = null;
      bim.setPage(a.set, a.page);
      const pair = { a: { ...a, pts: [] as number[][] }, b: null as null | { set: string; page: number; pts: number[][] }, done: () => {
        if (!pair.b) {
          pair.b = { ...b, pts: [] };
          bim.setPage(b.set, b.page);
          bim.rtool = '';
          bim.setTool('pair');
          state(t('Now click the same two places on the other sheet, in the same order.'));
        } else {
          bim.rpair = null;
          state('');
          bim.setPage(back.set, back.page);
          then(pair.a.pts, pair.b.pts);
        }
      } };
      bim.rpair = pair;
      bim.rtool = '';
      bim.setTool('pair');
      state(t('Click two places on this sheet that are also on the other one, far apart if you can.'));
    },
  };
}

export function fitWords(f: Json): string {
  if (f.how === 'as drawn') return t('Laid on top of each other as they are.');
  const parts = [t(f.how === 'by two points' ? 'Lined up by your points' : 'Lined up')];
  if (f.shift && Math.hypot(Number(f.shift[0]), Number(f.shift[1])) > 0.05) parts.push(`${t('moved')} ${Number(f.shift[0]).toFixed(1)}, ${Number(f.shift[1]).toFixed(1)} mm`);
  if (Math.abs(Number(f.scale) - 1) > 0.0005) parts.push(`${t('scaled')} ${Number(f.scale).toFixed(4)}`);
  if (Math.abs(Number(f.angle)) > 0.01) parts.push(`${t('turned')} ${Number(f.angle).toFixed(2)}°`);
  return `${parts.join(' · ')}${f.ok ? '' : ` · ${t('a poor match; pick two points')}`}`;
}

export function compareSection(): Part {
  const s = section('Compare sheets');
  const set = stacked(selectCtl('Against set', [], () => { pages(); }));
  const page = stacked(selectCtl('Sheet', []));
  const how = selectCtl('Line up', [['auto', 'By itself'], ['pair', 'By two points I pick'], ['none', 'Not at all']]);
  const rep = reportBox(5);
  const list = emptyWord(el('<div class="bim-list rv-hits" role="list"></div>'), t('Nothing compared yet.'));
  let places: Json[] = [];
  let asked = '';
  const pages = (): void => {
    const st = ((bim.review?.sets ?? []) as Json[]).find((x) => x.id === set.get());
    options(page.input as HTMLSelectElement, ((st?.pages ?? []) as Json[]).map((p) => [String(p.n), sheetName(p)]));
  };
  const render = keyedList<Json>(list, () => {
    const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span></div>');
    r.addEventListener('click', () => { const p = places[Number(r.dataset.i)]; if (p) reviewView.zoom.show(p.box as number[]); });
    return r;
  }, (r, p) => {
    r.dataset.i = String(p.i);
    const b = p.box as number[];
    setText(q(r, '.bim-name'), p.was && p.text ? `${p.was} → ${p.text}` : t(p.what === 'added' ? 'Only in the later one' : 'Only in the earlier one'));
    r.title = p.was && p.text ? `${t('Was')} ${p.was}, ${t('now')} ${p.text}` : '';
    setText(q(r, '.bim-meta'), `${(b[2] - b[0]).toFixed(0)} x ${(b[3] - b[1]).toFixed(0)} mm`);
  }, (p) => `${asked}|${p.i}`);
  bim.onSwitch(() => { places = []; render(places); });
  const run = async (body: Json): Promise<void> => {
    rep.set([t('Comparing...')]);
    try {
      const r = await req<Json>('POST', docUrl(bim.docId, 'review/compare'), body);
      const fit = r.fit as Json;
      asked = JSON.stringify(body);
      places = ((r.regions ?? []) as Json[]).map((p, i) => ({ ...p, i }));
      rep.set([fitWords(fit), ...((r.description ?? []) as string[])]);
      render(places);
      bim.rcompare = { a_set: String(body.a_set), a_page: Number(body.a_page), b_set: String(body.b_set), b_page: Number(body.b_page), m: fit.matrix as number[] };
      bim.rlit = [];
      bim.emit();
    } catch (e) { rep.set([text(e)], true); }
  };
  const picker = pairPicker((m, bad) => { if (m) rep.set([m], bad); });
  const go = (): void => {
    if (!bim.rset) return;
    const here = { set: bim.rset, page: bim.rpage }, there = { set: set.get() || bim.rset, page: Number(page.get() || 1) }, order = setRows().map(([id]) => id);
    const [a, b] = order.indexOf(there.set) < order.indexOf(here.set) ? [there, here] : [here, there];
    bim.setPage(a.set, a.page);
    const body: Json = { a_set: a.set, a_page: a.page, b_set: b.set, b_page: b.page, align: how.get() === 'none' ? 'none' : 'auto' };
    if (how.get() === 'pair') picker.start({ set: String(body.a_set), page: Number(body.a_page) }, { set: String(body.b_set), page: Number(body.b_page) }, (a, b) => void run({ ...body, a_points: a, b_points: b }));
    else void run(body);
  };
  s.body.append(set.el, page.el, how.el, buttons(button('Compare', go, 'primary'), button('Back to the sheet', () => { bim.rcompare = null; places = []; render([]); bim.emit(); })), list, rep.el);
  let chosen = '';
  return {
    root: s.root,
    paint() {
      const rows = setRows();
      options(set.input as HTMLSelectElement, rows);
      const here = `${bim.docId}|${rows.length}|${bim.rset}|${bim.rpage}`;
      if (here !== chosen && !bim.rcompare && !bim.rpair) {
        chosen = here;
        if (rows.length > 1 && (!set.get() || set.get() === bim.rset)) set.set(rows.find(([id]) => id !== bim.rset)?.[0] ?? bim.rset);
        pages();
        const mine = bim.reviewPage(), st = ((bim.review?.sets ?? []) as Json[]).find((x) => x.id === set.get());
        const twin = ((st?.pages ?? []) as Json[]).find((p) => mine && String(p.label) === String(mine.label)) ?? ((st?.pages ?? []) as Json[]).find((p) => p.n === bim.rpage);
        if (twin) page.set(String(twin.n));
      } else pages();
    },
  };
}
