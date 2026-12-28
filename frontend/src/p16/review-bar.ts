import { el, setClass, setDisabled, setText, setValue } from '../ui/dom';
import { t } from '../ui/i18n';
import { RowMore } from '../ui/row-more';
import { toast } from '../ui/toast';
import { docUrl, req, text } from '../u8/net';
import { inkOf, MARK_COLOURS } from './review-draw';
import { iconButton, labelOf, pagesOf, pickHand, step, TOOLS, useTool } from './review-kit';
import { changePicked, keep, kept, lookOf, picks, rememberLook } from './review-marks';
import { showSide, sideShown } from './review-side-shown';
import type { Style } from './review-math';
import { scaleOf } from './review-type';
import { reviewView, ropts } from './review-view';
import { twin } from './review-twin';
import { printSet, saveInto, saveSet } from './review-out';
import { OWN, ownStamp } from './review-stamp';
import { grabWords } from './review-words';
import { bim, type Json } from './store';

const PAPER = 96 / 25.4;
const COLOUR_NAME: Record<string, string> = { red: 'Red', blue: 'Blue', green: 'Green', amber: 'Amber', yellow: 'Yellow', orange: 'Orange', black: 'Black' };
const WIDTHS = [0.25, 0.35, 0.5, 0.7, 1, 1.4, 2, 3], SIZES = [2.5, 3.5, 5, 7, 10, 14, 20], SEEN = [1, 0.75, 0.5, 0.35, 0.2];
const SCALES = [1, 2, 5, 10, 20, 25, 50, 75, 100, 125, 200, 250, 500, 1000];
const enc = encodeURIComponent;

const sep = (): HTMLElement => el('<span class="rvw-sep"></span>');

function chooser(label: string, rows: Array<readonly [string, string]>, run: (v: string) => void, host: HTMLElement): HTMLSelectElement {
  const s = el<HTMLSelectElement>('<select class="bim-select rvw-pick"></select>');
  s.append(...rows.map(([v, name]) => new Option(name, v)));
  s.title = t(label);
  s.setAttribute('aria-label', t(label));
  s.addEventListener('change', () => { run(s.value); reviewView.focus(); });
  const room = el('<span class="rvw-opt"></span>');
  room.dataset.label = t(label);
  room.append(s);
  host.append(room);
  return s;
}

/** The kind whose style the controls show: the picked markup, the tool in hand, or the last one used. */
let lastKind = 'cloud';
function subject(): { kind: string; now: Partial<Style>; many: Json[] } {
  const many = picks.marks();
  if (many.length) return { kind: String(many[0].kind), now: { ...lookOf(String(many[0].kind)), ...many[0] } as Style, many };
  if (bim.rtool.startsWith('mark:')) lastKind = bim.rtool.slice(5);
  return { kind: lastKind, now: lookOf(lastKind), many };
}

function restyle(change: Partial<Style>): void {
  const s = subject();
  for (const kind of new Set(s.many.length ? s.many.map((m) => String(m.kind)) : [s.kind])) rememberLook(kind, change);
  if (s.many.length) void changePicked(change); else bim.emit();
}

async function setScale(said: string): Promise<void> {
  if (said === 'cal') { void useTool('known'); return; }
  if (said === 'region') { void useTool('region'); return; }
  const pg = bim.reviewPage(), every = said === 'all', scale = every ? Number(pg?.scale ?? 0) : scaleOf(said);
  if (!scale) { toast(t('Set the scale of this sheet first.'), 'info'); bim.emit(); return; }
  await bim.reviewCall('POST', `sets/${enc(bim.rset)}/pages/${bim.rpage}/calibrate`, { scale, all_pages: every });
}

export function reviewBars(): { top: HTMLElement; tools: HTMLElement; paint(): void } {
  const top = el('<div class="rvw-bar" role="toolbar"></div>'), tools = el('<div class="rvw-bar rvw-tools" role="toolbar"></div>');
  top.setAttribute('aria-label', t('Sheets and view'));
  tools.setAttribute('aria-label', t('Markup tools'));
  const z = (): typeof reviewView.zoom => reviewView.zoom;

  const side = iconButton('panelProps', 'Thumbnails, bookmarks and search', () => { showSide(!sideShown()); bim.emit(); });
  const prev = iconButton('chevronLeft', 'Previous sheet', () => step(-1), 'Page Up'), next = iconButton('chevronRight', 'Next sheet', () => step(1), 'Page Down');
  const go = el<HTMLInputElement>('<input class="cv-input rvw-go" type="text" spellcheck="false" autocomplete="off">');
  go.setAttribute('aria-label', t('Go to sheet number'));
  go.title = t('Go to sheet number');
  const of = el('<span class="rvw-of"></span>');
  go.addEventListener('focus', () => go.select());
  go.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'Escape') { go.value = labelOf(bim.rset, bim.rpage); reviewView.focus(); }
    if (e.key !== 'Enter' || !go.value.trim()) return;
    e.preventDefault();
    void req<Json>('GET', docUrl(bim.docId, `review/sets/${enc(bim.rset)}/find?label=${enc(go.value.trim())}`)).then((p) => { reviewView.focus(); bim.setPage(bim.rset, Number(p.n)); go.value = labelOf(bim.rset, bim.rpage); }).catch((err) => toast(text(err), 'error'));
  });
  go.addEventListener('blur', () => { go.value = labelOf(bim.rset, bim.rpage); });
  const pct = el('<output class="rvw-pct"></output>');
  const fitPage = iconButton('fitView', 'Whole sheet', () => z().fit(), 'F'), fitWide = iconButton('gcDomain', 'Sheet width', () => z().fitWidth(), 'W');
  const pointer = iconButton('cursor', 'Select', () => pickHand(false), 'V'), hand = iconButton('hand', 'Hand', () => pickHand(!reviewView.hand), 'Space');
  const pair = iconButton('dwViews', 'Two sheets side by side', () => twin.toggle());
  const list = iconButton('viewList', 'Markup list', () => { keep({ list: !kept.list }); bim.emit(); });
  const into = iconButton('save', 'Save the markups into the PDF', () => void saveInto()), save = iconButton('saveAs', 'Save a PDF with the markups as...', () => void saveSet(false)), flat = iconButton('smFlat', 'Save flattened PDF...', () => void saveSet(true)), print = iconButton('print', 'Print the sheets...', () => void printSet());
  const away = iconButton('zoomOut', 'Zoom out', () => z().by(1 / 1.4), '-'), near1 = iconButton('zoomIn', 'Zoom in', () => z().by(1.4), '+');
  top.append(side, sep(), prev, go, of, next, sep(), away, pct, near1, fitPage, fitWide, sep(), pointer, hand, sep(), pair, list, el('<span class="rvw-grow"></span>'));

  const btns = new Map<string, HTMLButtonElement>();
  let group = '';
  for (const x of TOOLS) {
    if (group && group !== x.group) tools.append(sep());
    group = x.group;
    const b = iconButton(x.icon, x.label, () => void useTool(x.id), x.key);
    b.dataset.tool = x.id;
    if (x.id === 'redact') b.dataset.holds = 'tr-redact';
    else if (x.id.startsWith('mark:')) b.dataset.holds = x.id === 'mark:rect' ? 'tr-box' : `tr-${x.id.slice(5)}`;
    btns.set(x.id, b);
    tools.append(b);
  }
  const stay = iconButton('lock', 'Keep the tool after each markup', () => { keep({ keep: !kept.keep }); bim.emit(); });
  tools.append(sep(), stay, el('<span class="rvw-grow"></span>'));
  const scale = chooser('Scale of this sheet', [], (v) => void setScale(v), tools);
  const inks = el('<span class="rvw-inks" role="group"></span>');
  inks.setAttribute('aria-label', t('Colour'));
  const dots = MARK_COLOURS.map((c) => {
    const b = el<HTMLButtonElement>('<button class="rvw-ink" type="button"><i></i></button>');
    b.dataset.ink = c;
    b.title = t(COLOUR_NAME[c]);
    b.setAttribute('aria-label', t(COLOUR_NAME[c]));
    b.style.setProperty('--rv-ink', inkOf(c));
    b.addEventListener('click', () => { restyle({ colour: c }); reviewView.focus(); });
    return b;
  });
  inks.append(...dots);
  top.append(inks);
  const width = chooser('Line width', WIDTHS.map((w) => [String(w), `${w} mm`]), (v) => restyle({ width: Number(v) }), top);
  const size = chooser('Text height', SIZES.map((w) => [String(w), `${w} mm`]), (v) => restyle({ font_size: Number(v) }), top);
  const seen = chooser('Opacity', SEEN.map((w) => [String(w), `${Math.round(w * 100)}%`]), (v) => restyle({ opacity: Number(v) }), top);
  const fill = chooser('Fill', [['', t('No fill')], ...MARK_COLOURS.map((c) => [c, t(COLOUR_NAME[c])] as const)], (v) => restyle({ fill: v }), top);
  const stamp = chooser('Stamp', [], (v) => {
    if (v === OWN) { void ownStamp().then((made) => { if (made) ropts.stamp = made; bim.emit(); }); return; }
    ropts.stamp = v; if (picks.marks().every((m) => m.kind === 'stamp') && picks.ids().length) void changePicked({ text: v, custom: true }); }, top);
  top.append(sep(), into, save, flat, print);
  const room = (s: HTMLSelectElement): HTMLElement => s.closest<HTMLElement>('.rvw-opt') ?? s;
  const upper = new RowMore(top, { items: [room(seen), room(fill), room(width), room(size), room(stamp), print, flat, save, pair, inks, list, fitWide, hand, pointer, into, near1, pct, away, fitPage], lines: '.rvw-sep' });
  const lower = new RowMore(tools, { items: [stay, ...[...btns.values()].reverse()], lines: '.rvw-sep', stays: (n) => n.classList.contains('is-on') });

  const near = (s: HTMLSelectElement, v: number): void => { const rows = [...s.options].map((o) => Number(o.value)), best = rows.reduce((a, b) => (Math.abs(b - v) < Math.abs(a - v) ? b : a), rows[0]); setValue(s, String(best)); };
  const hide = (s: HTMLSelectElement, gone: boolean): void => setClass(s.closest('.rvw-opt'), 'is-gone', gone);
  let scaleSig = '';
  const paintScale = (): void => {
    const now = Number(bim.reviewPage()?.scale ?? 0), sig = `${now}`;
    if (sig !== scaleSig) {
      scaleSig = sig;
      const rows = [...new Set([...SCALES, ...(now ? [Number(now.toFixed(3))] : [])])].sort((a, b) => a - b);
      scale.replaceChildren(...(now ? [] : [new Option(t('No scale'), '')]), ...rows.map((v) => new Option(`1:${v}`, String(v))), new Option(t('Calibrate...'), 'cal'), new Option(t('Region with its own scale...'), 'region'), new Option(t('This scale on every sheet'), 'all'));
    }
    const want = now ? String(Number(now.toFixed(3))) : '';
    if (scale.value !== want) scale.value = want;
  };
  const zoomed = (): void => {
    setText(pct, `${Math.round((z().centre().scale / PAPER) * 100)}%`);
    setClass(fitPage, 'is-on', z().mode === 'page');
    setClass(fitWide, 'is-on', z().mode === 'width');
  };
  return {
    top, tools,
    paint() {
      const pages = pagesOf(), at = pages.findIndex((p) => Number(p.n) === bim.rpage), on = pages.length > 0;
      if (document.activeElement !== go) { const v = on ? labelOf(bim.rset, bim.rpage) : ''; if (go.value !== v) go.value = v; }
      setText(of, on ? `${at + 1} / ${pages.length}` : '');
      setDisabled(prev, at <= 0);
      setDisabled(next, at < 0 || at >= pages.length - 1);
      setClass(side, 'is-on', sideShown());
      setClass(list, 'is-on', kept.list);
      setClass(pair, 'is-on', twin.on);
      setClass(hand, 'is-on', reviewView.hand && !bim.rtool);
      setClass(pointer, 'is-on', !reviewView.hand && !bim.rtool);
      const pdf = bim.reviewSet()?.kind === 'pdf';
      for (const b of [into, save, flat, print]) setDisabled(b, !pdf);
      for (const [id, b] of btns) { setClass(b, 'is-on', bim.rtool === id); b.setAttribute('aria-pressed', String(bim.rtool === id)); }
      setClass(stay, 'is-on', kept.keep);
      stay.setAttribute('aria-pressed', String(kept.keep));
      const s = subject();
      for (const b of dots) setClass(b, 'is-on', b.dataset.ink === (s.now.colour ?? 'red'));
      near(width, Number(s.now.width ?? 0.5));
      near(size, Number(s.now.font_size ?? 5));
      near(seen, Number(s.now.opacity ?? 1));
      setValue(fill, String(s.now.fill ?? ''));
      grabWords(stamp, [...((bim.review?.stamps ?? []) as string[]).map((x) => [x, t(x)] as const), ...(kept.stamps ?? []).map((x) => [x, x.split('\n')[0]] as const), [OWN, t('Own stamp...')]], ropts.stamp);
      hide(stamp, s.kind !== 'stamp');
      hide(fill, !['rect', 'cloud', 'ellipse', 'polygon', 'textbox'].includes(s.kind));
      hide(size, !['text', 'textbox', 'callout', 'dimension', 'area', 'perimeter', 'angle', 'volume'].includes(s.kind));
      hide(width, ['text', 'highlight', 'stamp', 'image', 'count'].includes(s.kind));
      paintScale();
      zoomed();
      reviewView.zoom.moved = () => { zoomed(); twin.follow(); };
      upper.fit();
      lower.fit();
    },
  };
}
