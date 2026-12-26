import { el, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { docUrl, req } from '../u8/net';
import { emptyWord, keyedList } from './kit';
import { pagesOf } from './review-kit';
import { allMarks, keep, kept } from './review-marks';
import { windowed } from './review-math';
import { looks, shots } from './review-pages';
import { formPart, layersPart } from './review-parts';
import { sheetMenu } from './review-sheets';
import { leaveSide, showSide, sideShown } from './review-side-shown';
import { reviewView } from './review-view';
import { bim, type Json } from './store';

const TABS = [['thumbs', 'Sheets'], ['marks', 'Bookmarks'], ['find', 'Find'], ['layers', 'Layers'], ['form', 'Form']] as const;
const HIGH = 142, THUMB = 24;

export function reviewSide(search: HTMLElement): { root: HTMLElement; paint(): void; open(tab: string): void } {
  const root = el('<aside class="rvw-side"><div class="rvw-side-tabs" role="tablist"></div><div class="rvw-thumbs"><div class="rvw-thumbs-in"></div></div><div class="rvw-marks"></div><div class="rvw-find"></div></aside>');
  const [tabs, thumbs, outline, find] = [...root.children] as HTMLElement[];
  const inner = thumbs.firstElementChild as HTMLElement;
  find.append(search);
  const layers = layersPart(), fields = formPart((page, box) => reviewView.goTo(bim.rset, page, [box[0] - 40, box[1] - 30, box[2] + 40, box[3] + 30]));
  root.append(layers.root, fields.root);
  const btns = TABS.map(([id, label]) => {
    const b = el<HTMLButtonElement>('<button class="bim-tab" type="button" role="tab"></button>');
    setText(b, t(label));
    b.addEventListener('click', () => open(id));
    tabs.append(b);
    return [id, b] as const;
  });
  const open = (id: string): void => { keep({ side: id }); showSide(true); bim.emit(); if (id === 'find') find.querySelector<HTMLInputElement>('input[type="text"]')?.focus(); };

  const waiting = new Map<string, () => Promise<unknown>>();
  let busy = false;
  const pump = async (): Promise<void> => {
    if (busy) return;
    busy = true;
    for (let one = waiting.entries().next(); !one.done; one = waiting.entries().next()) { const [k, run] = one.value; waiting.delete(k); await run().catch(() => undefined); }
    busy = false;
  };
  const fill = (b: HTMLElement, p: Json): void => {
    const img = b.querySelector('img') as HTMLImageElement, set = bim.rset, n = Number(p.n), doc = bim.docId, key = `${doc}|${set}|${n}`;
    const look = looks(bim.reviewSet());
    if (img.dataset.look === look || waiting.has(key)) return;
    const put = (url: string): void => { img.src = url; img.dataset.look = look; setClass(img, 'is-off', false); }, have = shots.best(set, n);
    if (have) put(have.url); else waiting.set(key, async () => { if (!b.isConnected || doc !== bim.docId || img.dataset.look === look) return; const s = await shots.get(set, n, THUMB); if (s) put(s.url); });
  };
  let counts = new Map<string, number>();
  const renderThumbs = keyedList<Json>(inner, (p) => {
    const b = el('<button class="rvw-thumb" type="button"><span class="rvw-thumb-pic"><img class="is-off" alt=""></span><span class="rvw-thumb-name"></span><span class="rvw-thumb-count"></span></button>');
    b.addEventListener('click', () => { bim.setPage(bim.rset, Number(b.dataset.n)); leaveSide(); reviewView.focus(); });
    b.addEventListener('contextmenu', (e) => { e.preventDefault(); e.stopPropagation(); sheetMenu(e, Number(b.dataset.n)); });
    const k = Math.min(148 / Number(p.w), 104 / Number(p.h)), pic = b.firstElementChild as HTMLElement;
    pic.style.width = `${Math.round(Number(p.w) * k)}px`;
    pic.style.height = `${Math.round(Number(p.h) * k)}px`;
    return b;
  }, (b, p) => {
    b.dataset.n = String(p.n);
    b.style.top = `${Number(p.i) * HIGH}px`;
    setText(b.children[1], `${p.number || p.label}${p.title ? ` · ${p.title}` : ''}`);
    b.title = `${p.n} · ${p.number || p.label}${p.title ? ` · ${p.title}` : ''}`;
    const c = counts.get(`${bim.rset}|${p.n}`) ?? 0;
    setText(b.children[2], c ? String(c) : '');
    setClass(b, 'is-on', Number(p.n) === bim.rpage);
    fill(b, p);
  }, (p) => `${bim.docId}|${bim.rset}|${bim.reviewSet()?.path}|${bim.reviewSet()?.stamp ?? ''}|${p.n}|${p.w}x${p.h}`);
  const window_ = (): void => {
    if (!thumbs.offsetHeight) return;
    const pages = pagesOf(), [a, b] = windowed(pages.length, HIGH, thumbs.scrollTop, thumbs.clientHeight, 2), h = `${pages.length * HIGH}px`;
    if (inner.style.height !== h) inner.style.height = h;
    renderThumbs(pages.slice(a, b).map((p, i) => ({ ...p, i: a + i })));
    void pump();
  };
  thumbs.addEventListener('scroll', () => { waiting.clear(); window_(); }, { passive: true });
  new ResizeObserver(window_).observe(thumbs);

  emptyWord(outline, t('This file has no bookmarks.'));
  outline.classList.add('bim-list');
  const renderMarks = keyedList<Json>(outline, () => {
    const b = el<HTMLButtonElement>('<button class="rvw-bookmark" type="button"></button>');
    b.addEventListener('click', () => { if (b.dataset.page) bim.setPage(bim.rset, Number(b.dataset.page)); leaveSide(); reviewView.focus(); });
    return b;
  }, (b, m) => { setText(b, String(m.title)); b.title = String(m.title); b.dataset.page = m.page ? String(m.page) : ''; b.style.setProperty('--rvw-level', String(m.level ?? 0)); setClass(b, 'is-on', Number(m.page) === bim.rpage); }, (m) => String(m.i));
  let asked = '', rows: Json[] = [];
  const loadOutline = async (): Promise<void> => {
    const s = bim.reviewSet(), key = `${bim.docId}|${s?.id}|${s?.path}`;
    if (key === asked) { renderMarks(rows); return; }
    asked = key;
    rows = [];
    renderMarks(rows);
    if (s?.kind !== 'pdf') return;
    const r = await req<Json>('GET', docUrl(bim.docId, `review/sets/${encodeURIComponent(String(s.id))}/outline`)).catch(() => null);
    if (key !== asked) return;
    rows = ((r?.items ?? []) as Json[]).map((m, i) => ({ ...m, i }));
    renderMarks(rows);
  };

  let at = '';
  return {
    root, open,
    paint() {
      setClass(root, 'is-gone', !sideShown());
      for (const [id, b] of btns) { setClass(b, 'is-on', kept.side === id); b.setAttribute('aria-selected', String(kept.side === id)); }
      setClass(thumbs, 'is-gone', kept.side !== 'thumbs');
      setClass(outline, 'is-gone', kept.side !== 'marks');
      setClass(find, 'is-gone', kept.side !== 'find');
      setClass(layers.root, 'is-gone', kept.side !== 'layers');
      setClass(fields.root, 'is-gone', kept.side !== 'form');
      if (!sideShown()) return;
      if (kept.side === 'marks') { void loadOutline(); return; }
      if (kept.side === 'layers') { layers.paint(); return; }
      if (kept.side === 'form') { fields.paint(); return; }
      if (kept.side !== 'thumbs') return;
      counts = new Map();
      for (const m of allMarks()) { const k = `${m.set}|${m.page}`; counts.set(k, (counts.get(k) ?? 0) + 1); }
      const place = `${bim.docId}|${bim.rset}|${bim.rpage}`;
      if (place !== at) {
        at = place;
        const i = pagesOf().findIndex((p) => Number(p.n) === bim.rpage), top = i * HIGH;
        inner.style.height = `${pagesOf().length * HIGH}px`;
        if (i >= 0 && (top < thumbs.scrollTop || top + HIGH > thumbs.scrollTop + thumbs.clientHeight)) thumbs.scrollTop = Math.max(0, top - (thumbs.clientHeight - HIGH) / 2);
      }
      window_();
    },
  };
}
