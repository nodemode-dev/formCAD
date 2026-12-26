import { el, q, setClass, setText, setValue } from '../ui/dom';
import { t } from '../ui/i18n';
import { keyedList } from './kit';
import { inkOf } from './review-draw';
import { goMark, iconButton, KIND_LABEL, labelOf, STATUSES } from './review-kit';
import { allMarks, keep, kept, markOf, picks, send } from './review-marks';
import { menuAt } from './review-menu';
import { filterMarks, sortMarks, windowed, type Filter, type SortKey } from './review-math';
import { exportList } from './review-out';
import { reviewView } from './review-view';
import { grabWords } from './review-words';
import { bim, type Json } from './store';

const ROW = 26;
const HEADS: ReadonlyArray<readonly [SortKey, string]> = [['page', 'Sheet'], ['id', 'No.'], ['kind', 'Kind'], ['text', 'Text'], ['author', 'Author'], ['when', 'Date'], ['status', 'Status']];

export function reviewList(): { root: HTMLElement; paint(): void } {
  const root = el('<section class="rvw-list"><div class="rvw-list-grip" role="separator" aria-orientation="horizontal"></div><div class="rvw-list-head"><b></b><span class="rvw-list-count"></span><input class="cv-input" type="search" spellcheck="false" autocomplete="off"><select class="bim-select" data-f="status"></select><select class="bim-select" data-f="kind"></select><select class="bim-select" data-f="author"></select><button class="bim-tab" type="button" data-f="page"></button><span class="rvw-grow"></span></div><div class="rvw-table"><div class="rvw-row rvw-heads" role="row"></div><div class="rvw-rows" tabindex="0" role="listbox" aria-multiselectable="true"><div class="rvw-rows-in"></div></div></div></section>');
  root.setAttribute('aria-label', t('Markup list'));
  setText(q(root, 'b'), t('Markups'));
  const heads = q(root, '.rvw-heads'), rows = q(root, '.rvw-rows'), inner = q(root, '.rvw-rows-in'), words = q<HTMLInputElement>(root, 'input'), only = q<HTMLButtonElement>(root, '[data-f="page"]');
  const pick = (f: string): HTMLSelectElement => q<HTMLSelectElement>(root, `[data-f="${f}"]`);
  words.placeholder = t('Filter by words');
  words.setAttribute('aria-label', t('Filter by words'));
  setText(only, t('This sheet'));
  let sort: SortKey = 'page', down = false, here = false, shown: Json[] = [], from = '';
  const filter = (): Partial<Filter> => ({ set: here ? bim.rset : '', page: here ? bim.rpage : 0, status: pick('status').value, kind: pick('kind').value, author: pick('author').value, words: words.value });
  const clean = (): Json => Object.fromEntries(Object.entries(filter()).filter(([, v]) => v).map(([k, v]) => [k === 'words' ? 'text' : k, v]));
  q(root, '.rvw-list-head').append(iconButton('exportFile', 'Export the list...', () => void exportList(clean())), iconButton('close', 'Close', () => { keep({ list: false }); bim.emit(); }));
  words.addEventListener('input', () => paint());
  words.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Escape') { words.value = ''; paint(); reviewView.focus(); } });
  for (const f of ['status', 'kind', 'author']) pick(f).addEventListener('change', () => paint());
  only.addEventListener('click', () => { here = !here; paint(); });
  const cells = HEADS.map(([key, label]) => {
    const b = el<HTMLButtonElement>('<button type="button"><span></span><i></i></button>');
    setText(b.firstElementChild, t(label));
    b.addEventListener('click', () => { if (sort === key) down = !down; else { sort = key; down = false; } rows.scrollTop = 0; paint(); });
    heads.append(b);
    return [key, b] as const;
  });

  const choose = (id: string, e: { shiftKey: boolean; ctrlKey: boolean; metaKey: boolean }): void => {
    const m = markOf(id);
    if (!m) return;
    if (e.shiftKey && from) {
      const a = shown.findIndex((x) => x.id === from), b = shown.findIndex((x) => x.id === id);
      if (a >= 0) { picks.set(shown.slice(Math.min(a, b), Math.max(a, b) + 1).map((x) => String(x.id))); return; }
    }
    from = id;
    if (e.ctrlKey || e.metaKey) { picks.toggle(id); return; }
    bim.setPage(String(m.set), Number(m.page));
    picks.set([id]);
  };
  const render = keyedList<Json>(inner, () => {
    const r = el('<div class="rvw-row" role="option"><span></span><span></span><span class="rvw-kind"><i></i><span></span></span><span></span><span></span><span></span><span><select class="bim-select"></select><em></em></span></div>');
    const sel = q<HTMLSelectElement>(r, 'select');
    sel.append(...STATUSES.map((s) => new Option(t(s), s)));
    sel.setAttribute('aria-label', t('Status'));
    sel.addEventListener('change', () => { const id = String(r.dataset.id), ids = picks.has(id) ? picks.ids() : [id]; void send(ids.map((x) => ({ op: 'edit', id: x, status: sel.value }))); });
    r.addEventListener('click', (e) => { if (!(e.target as Element).closest('select, .cv-dd-btn')) choose(String(r.dataset.id), e); });
    r.addEventListener('contextmenu', (e) => { e.preventDefault(); e.stopPropagation(); menuAt(e, null, String(r.dataset.id)); });
    r.addEventListener('dblclick', (e) => { const m = markOf(String(r.dataset.id)); if (m && !(e.target as Element).closest('select, .cv-dd-btn')) { goMark(m); picks.set([String(m.id)]); } });
    return r;
  }, (r, m) => {
    r.dataset.id = String(m.id);
    r.style.top = `${Number(m.i) * ROW}px`;
    const c = r.children, said = ((m.replies ?? []) as Json[]).filter((x) => !x.status).length;
    setText(c[0], labelOf(String(m.set), Number(m.page)));
    setText(c[1], String(m.id).replace(/^\D+/, ''));
    (c[2] as HTMLElement).style.setProperty('--rv-ink', inkOf(m.colour));
    setText(c[2].lastElementChild, t(KIND_LABEL[String(m.kind)] ?? String(m.kind)));
    setText(c[3], [m.check ? t('Look again') : '', m.subject, m.text].filter(Boolean).join(' · '));
    (c[3] as HTMLElement).title = String(m.text ?? '');
    setText(c[4], String(m.author ?? ''));
    setText(c[5], String(m.when ?? '').slice(0, 16).replace('T', ' '));
    setValue(q<HTMLSelectElement>(r, 'select'), String(m.status ?? 'Open'));
    setText(c[6].querySelector('em'), said ? `${said} ${t(said === 1 ? 'reply' : 'replies')}` : '');
    setClass(r, 'is-on', picks.has(String(m.id)));
    r.setAttribute('aria-selected', String(picks.has(String(m.id))));
  }, (m) => String(m.id));
  const draw = (): void => {
    const [a, b] = windowed(shown.length, ROW, rows.scrollTop, rows.clientHeight);
    const h = `${shown.length * ROW}px`;
    if (inner.style.height !== h) inner.style.height = h;
    render(shown.slice(a, b).map((m, i) => ({ ...m, i: a + i })));
  };
  rows.addEventListener('scroll', draw, { passive: true });
  rows.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    e.preventDefault();
    e.stopPropagation();
    const i = shown.findIndex((m) => m.id === bim.rsel?.id), next = shown[Math.max(0, Math.min(shown.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))];
    if (next) { choose(String(next.id), { shiftKey: false, ctrlKey: false, metaKey: false }); reveal(String(next.id)); }
  });
  const reveal = (id: string): void => {
    const i = shown.findIndex((m) => m.id === id), top = i * ROW;
    if (i >= 0 && (top < rows.scrollTop || top + ROW > rows.scrollTop + rows.clientHeight)) rows.scrollTop = Math.max(0, top - rows.clientHeight / 2);
  };

  const grip = q(root, '.rvw-list-grip');
  grip.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    grip.setPointerCapture(e.pointerId);
    const y = e.clientY, h = root.offsetHeight, most = (root.parentElement?.offsetHeight ?? 700) - 220;
    const move = (v: PointerEvent): void => { const n = Math.round(Math.max(90, Math.min(most, h + y - v.clientY))); if (n !== kept.listHigh) { keep({ listHigh: n }); root.style.height = `${n}px`; } };
    grip.addEventListener('pointermove', move);
    grip.addEventListener('lostpointercapture', () => grip.removeEventListener('pointermove', move), { once: true });
  });
  new ResizeObserver(() => { if (rows.clientHeight) draw(); }).observe(rows);

  bim.onSwitch(() => { words.value = ''; for (const f of ['status', 'kind', 'author']) pick(f).value = ''; here = false; sort = 'page'; down = false; from = ''; rows.scrollTop = 0; });

  let last = '';
  function paint(): void {
    setClass(root, 'is-gone', !kept.list);
    if (!kept.list) return;
    root.style.height = `${kept.listHigh}px`;
    const all = allMarks(), order = new Map(((bim.review?.sets ?? []) as Json[]).map((s, i) => [String(s.id), i]));
    const one = (key: string): string[] => [...new Set(all.map((m) => String(m[key] ?? '')).filter(Boolean))].sort();
    grabWords(pick('status'), [['', t('Any status')], ...STATUSES.map((s) => [s, t(s)] as const)], pick('status').value);
    for (const [f, label] of [['kind', 'Any kind'], ['author', 'Any author']] as const) { const have = one(f), now = pick(f).value; grabWords(pick(f), [['', t(label)], ...have.map((k) => [k, f === 'kind' ? t(KIND_LABEL[k] ?? k) : k] as const)], have.includes(now) ? now : ''); }
    setClass(only, 'is-on', here);
    only.setAttribute('aria-pressed', String(here));
    for (const [key, b] of cells) { setClass(b, 'is-sorted', key === sort); setClass(b, 'is-down', key === sort && down); }
    shown = sortMarks(filterMarks(all, filter()), sort, down, (s) => order.get(s) ?? 0);
    setText(q(root, '.rvw-list-count'), shown.length === all.length ? String(all.length) : `${shown.length} / ${all.length}`);
    rows.dataset.none = t(all.length ? 'No markup fits the filter.' : 'No markups yet. Pick a tool and mark the sheet.');
    setClass(rows, 'is-empty', !shown.length);
    const sel = bim.rsel?.kind === 'mark' ? bim.rsel.id : '';
    if (sel !== last) { last = sel; if (sel) reveal(sel); }
    draw();
  }
  return { root, paint };
}
