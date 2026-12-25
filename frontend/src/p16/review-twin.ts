import { el, q, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { grabWords } from './review-words';
import { SheetInk } from './review-draw';
import { keep, kept } from './review-marks';
import { shots } from './review-pages';
import { PageZoom } from './review-zoom';
import { reviewView } from './review-view';
import { bim, type Json } from './store';

const sets = (): Json[] => (bim.review?.sets ?? []) as Json[];

/** The second sheet beside the first, moving with it when the two are linked. */
class Twin {
  on = false;
  readonly root = el('<div class="rvw-twin is-off"><div class="rvw-twin-head"><select class="bim-select" data-s="set"></select><select class="bim-select" data-s="page"></select><button class="bim-mini" type="button" data-a="link"></button><button class="bim-mini" type="button" data-a="swap"></button><button class="bim-mini" type="button" data-a="off"></button></div>' +
    '<div class="rvw-view"><div class="bim-page-frame"><img class="rvw-twin-img is-off" alt=""><svg class="bim-page-svg is-idle" xmlns="http://www.w3.org/2000/svg"><g></g></svg></div><span class="bim-sheet-note"></span></div></div>');
  private readonly view = q(this.root, '.rvw-view');
  private readonly frame = q(this.root, '.bim-page-frame');
  private readonly img = q<HTMLImageElement>(this.root, 'img');
  private readonly art = this.root.querySelector('svg') as SVGSVGElement;
  private readonly ink = new SheetInk(this.art.querySelector('g') as SVGGElement);
  private readonly setSel = q<HTMLSelectElement>(this.root, '[data-s="set"]');
  private readonly pageSel = q<HTMLSelectElement>(this.root, '[data-s="page"]');
  private set = '';
  private page = 1;
  private size: [number, number] = [420, 297];
  private leading = false;
  private seq = 0;
  private url = '';
  private main = '';
  private zoom!: PageZoom;

  mount(): void {
    shots.shown.push(() => this.url);
    this.zoom = new PageZoom(this.view, this.frame, () => this.size, () => true, () => void this.load());
    this.zoom.least = 0.25;
    this.zoom.moved = () => this.lead();
    new ResizeObserver(() => { if (this.on) { if (kept.linked) this.follow(); else this.zoom.refit(); } }).observe(this.view);
    this.setSel.setAttribute('aria-label', t('Drawing set'));
    this.pageSel.setAttribute('aria-label', t('Sheet'));
    this.setSel.addEventListener('change', () => { this.set = this.setSel.value; this.page = this.match(); this.paint(); });
    this.pageSel.addEventListener('change', () => { this.page = Number(this.pageSel.value); this.paint(); });
    for (const [a, label] of [['link', 'Move together'], ['swap', 'Work on this sheet'], ['off', 'Close']] as const) setText(q(this.root, `[data-a="${a}"]`), t(label));
    this.root.addEventListener('click', (e) => {
      const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a;
      if (a === 'off') this.toggle();
      else if (a === 'link') { keep({ linked: !kept.linked }); this.paint(); this.follow(); }
      else if (a === 'swap') this.swap();
    });
    bim.onSwitch(() => { this.on = false; this.set = ''; this.main = ''; this.ink.clear(); setClass(this.img, 'is-off', true); });
  }

  private match(): number {
    const pages = (sets().find((s) => s.id === this.set)?.pages ?? []) as Json[], mine = bim.reviewPage();
    const same = pages.find((p) => mine && String(p.number || p.label) === String(mine.number || mine.label)) ?? pages.find((p) => p.n === bim.rpage) ?? pages[0];
    return Number(same?.n ?? 1);
  }

  open(set: string, page: number): void { this.set = set; this.page = page; this.on = true; bim.rcompare = null; bim.emit(); }

  toggle(): void {
    if (this.on) { this.on = false; bim.emit(); return; }
    const other = sets().find((s) => s.id !== bim.rset), pages = (bim.reviewSet()?.pages ?? []) as Json[];
    if (!pages.length) return;
    this.set = String(other?.id ?? bim.rset);
    this.page = other ? this.match() : Number((pages[pages.findIndex((p) => p.n === bim.rpage) + 1] ?? pages[0]).n);
    this.open(this.set, this.page);
  }

  private swap(): void {
    const [set, page] = [bim.rset, bim.rpage], [s, p] = [this.set, this.page];
    this.set = set; this.page = page;
    this.main = `${s}|${p}`;
    bim.setPage(s, p);
  }

  follow(): void {
    if (!this.on || !kept.linked || this.leading) return;
    const { at, scale } = reviewView.zoom.centre(), pg = bim.reviewPage(), k = this.size[0] / Number(pg?.w ?? this.size[0]);
    if (!scale) return;
    this.leading = true;
    this.zoom.look([at[0] * k, at[1] * k], scale / k);
    this.leading = false;
  }

  private lead(): void {
    if (!this.on || !kept.linked || this.leading) return;
    const { at, scale } = this.zoom.centre(), pg = bim.reviewPage(), k = this.size[0] / Number(pg?.w ?? this.size[0]);
    if (!scale) return;
    this.leading = true;
    reviewView.zoom.look([at[0] / k, at[1] / k], scale * k);
    this.leading = false;
  }

  paint(): void {
    const show = this.on && !bim.rcompare && sets().some((s) => s.id === this.set);
    const was = !this.root.classList.contains('is-off');
    setClass(this.root, 'is-off', !show);
    if (!show) return;
    const main = `${bim.rset}|${bim.rpage}`;
    if (main !== this.main) { if (this.main && this.set !== bim.rset && kept.linked) this.page = this.match(); this.main = main; }
    grabWords(this.setSel, sets().map((s) => [String(s.id), String(s.name)]), this.set);
    const pages = (sets().find((s) => s.id === this.set)?.pages ?? []) as Json[];
    grabWords(this.pageSel, pages.map((p) => [String(p.n), `${p.n} · ${p.number || p.label}`]), String(this.page));
    setClass(q(this.root, '[data-a="link"]'), 'is-on', kept.linked);
    const pg = pages.find((p) => Number(p.n) === this.page) ?? pages[0];
    if (!pg) return;
    this.page = Number(pg.n);
    const place = `${bim.docId}|${this.set}|${this.page}`, turned = this.root.dataset.place !== place;
    if (turned || !was) {
      this.root.dataset.place = place;
      this.size = [Number(pg.w), Number(pg.h)];
      this.art.setAttribute('viewBox', `0 0 ${this.size[0]} ${this.size[1]}`);
      const have = shots.best(this.set, this.page);
      if (have) this.put(have.url); else setClass(this.img, 'is-off', true);
      if (kept.linked) this.follow(); else this.zoom.refit();
    }
    this.ink.paint(this.set, this.page);
    void this.load();
  }

  private put(url: string): void {
    if (this.url !== url) { this.img.src = url; this.url = url; }
    setClass(this.img, 'is-off', false);
  }

  private async load(): Promise<void> {
    if (!this.on) return;
    const [w, h] = this.size, want = this.zoom.centre().scale * 25.4 * Math.min(2, window.devicePixelRatio || 1);
    const dpi = Math.max(40, Math.floor(Math.min([60, 90, 130, 200, 300].find((v) => v >= want) ?? 300, Math.sqrt((36e6 * 645.16) / (w * h)))));
    const mine = ++this.seq, note = q(this.root, '.bim-sheet-note');
    try {
      const shot = await shots.get(this.set, this.page, dpi);
      if (mine !== this.seq || !shot) return;
      this.put(shot.url);
      setText(note, '');
    } catch (e) { if (mine === this.seq) setText(note, e instanceof Error ? e.message : String(e)); }
  }
}

export const twin = new Twin();
