import { buffer, docUrl, EngineError, req } from '../u8/net';
import { el, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { SheetInk } from './review-draw';
import { AwayCard } from './review-file';
import { Carry, grabNodes } from './review-grab';
import { Handles } from './review-handles';
import { addMark, allMarks, kept, lookOf, markOf, onSheet, picks, send } from './review-marks';
import { boxOf, caught, read, REMOVAL, SPOKEN, WORDY, type Box } from './review-math';
import { PageLinks, staleNotice } from './review-notice';
import { unlockSet } from './review-out';
import { Legend, overNodes, svg } from './review-over';
import { looks, shots } from './review-pages';
import { fillHere } from './review-parts';
import { lengthOf, letGo, scaleOf, stopTyping, typeOn, typing } from './review-type';
import { PageZoom } from './review-zoom';
import { bim, type Json } from './store';

export { MARK_COLOURS } from './review-draw';

const SNAPS = new Set(['calibrate', 'known', 'length', 'area', 'hole', 'verify', 'pair', 'region', 'mark:dimension', 'mark:area', 'mark:perimeter', 'mark:volume', 'mark:angle', 'mark:line', 'mark:polyline', 'mark:polygon']);
const TWO = new Set(['redact', 'known', 'symbol','verify', 'region', 'pair','mark:cloud', 'mark:rect', 'mark:highlight', 'mark:line', 'mark:arrow', 'mark:callout', 'mark:ellipse', 'mark:dimension', 'mark:textbox', 'mark:link', 'mark:image']);
const ONE = new Set(['mark:text', 'mark:stamp', 'punch', 'voice']);
const BOXES = new Set(['redact', 'symbol','region', 'mark:rect', 'mark:cloud', 'mark:highlight', 'mark:ellipse', 'mark:textbox', 'mark:image', 'mark:link']);
const RINGS = new Set(['area', 'hole', 'mark:area', 'mark:polygon', 'mark:volume']);
const NEED: Record<string, number> = { area: 3, polygon: 3, perimeter: 2, volume: 3, angle: 3, polyline: 2, ink: 2, dimension: 2, line: 2, arrow: 2, callout: 2, cloud: 2, rect: 2, ellipse: 2, highlight: 2, textbox: 2, image: 2, link: 2 };
const SCALED = new Set(['length', 'area', 'mark:dimension', 'mark:area', 'mark:perimeter', 'mark:volume']);

export const scaleAt = (page: Json | undefined, pts: number[][]): number => {
  const inside = ((page?.regions ?? []) as Json[]).find((g) => pts.every((p) => p[0] >= g.box[0] && p[0] <= g.box[2] && p[1] >= g.box[1] && p[1] <= g.box[3]));
  return Number(inside?.scale ?? page?.scale ?? 0);
};

export const ropts = { text: '', stamp: 'Approved', name: 'Item', unit_cost: 0, labour: 0, waste: 0, distance: 1000, told: 0, all: true, link: 0, punch: '', assignee: '', url: '', image: '', priority: 'Normal',
  snap: true, turned: true, sizes: false, depth: 0, slope: 0, assembly: '', recipe: null as null | Json[], known: 1000, region: 50, regionName: '',
  checked: null as null | ((lines: string[], bad: boolean) => void), found: null as null | (() => void),
  voice: null as null | { data: string; mime: string; seconds: number } };
const { checked: _checked, found: _found, ...startOpts } = ropts;
bim.onSwitch(() => Object.assign(ropts, startOpts));

class ReviewView {
  box!: HTMLElement;
  view!: HTMLElement;
  hand = false;
  onShow: (() => void) | null = null;
  private readonly mounted: Array<() => void> = [];
  private ink!: SheetInk;
  private links!: PageLinks;
  private readonly stale = staleNotice();
  private asked = '';
  private pickLayer!: SVGGElement;
  private chip!: HTMLElement;
  private from: { p: number[]; x: number; y: number; id: number; kind: 'draw' | 'catch'; add: boolean } | null = null;
  private net: Box | null = null;
  private touching = false;
  private swallow = false;
  private drawn = false;
  private busyAt = 0;
  private near: HTMLImageElement | null = null;
  private nearSeq = 0;
  private frame!: HTMLElement;
  private img!: HTMLImageElement;
  private svgEl!: SVGSVGElement;
  private marks!: SVGGElement;
  private grab!: SVGGElement;
  private carry!: Carry;
  private draft!: SVGGElement;
  private note!: HTMLElement;
  private key = '';
  private url = '';
  private own = false;
  private seq = 0;
  private size: [number, number] = [420, 297];
  private hover: number[] | null = null;
  private dropped: { tool: string; place: string; pts: number[][] } | null = null;
  private inking = false;
  private audio: HTMLAudioElement | null = null;
  private over!: SVGGElement;
  private hint!: SVGGElement;
  private handles!: Handles;
  private readonly legend = new Legend();
  private readonly card = new AwayCard();
  private snapAt = 0;
  private snapSeq = 0;
  private busy = false;
  private pending: Promise<void> = Promise.resolve();
  private ending = false;
  private pages = '';
  zoom!: PageZoom;

  whenMounted(fn: () => void): void { if (this.box) fn(); else this.mounted.push(fn); }

  mount(stage: HTMLElement): void {
    this.box = el('<div class="bim-page is-off" aria-label="Sheet review"><div class="rvw-view" tabindex="-1"><div class="bim-page-frame"><img class="bim-page-img" alt=""><svg class="bim-page-svg" xmlns="http://www.w3.org/2000/svg"><g class="rv-links"></g><g class="rv-grabs"></g><g class="rv-marks"></g><g class="rv-over"></g><g class="rv-picks"></g><g class="rv-draft"></g><g class="rv-snap"></g></svg><output class="rvw-chip is-off"></output></div>' +
      '<span class="bim-sheet-note"></span></div></div>');
    this.view = this.box.querySelector('.rvw-view') as HTMLElement;
    this.chip = this.box.querySelector('.rvw-chip') as HTMLElement;
    this.pickLayer = this.box.querySelector('.rv-picks') as SVGGElement;
    this.frame = this.box.querySelector('.bim-page-frame') as HTMLElement;
    this.img = this.box.querySelector('img') as HTMLImageElement;
    this.svgEl = this.box.querySelector('svg') as SVGSVGElement;
    this.marks = this.svgEl.querySelector('.rv-marks') as SVGGElement;
    this.grab = this.svgEl.querySelector('.rv-grabs') as SVGGElement;
    this.draft = this.svgEl.querySelector('.rv-draft') as SVGGElement;
    this.note = this.box.querySelector('.bim-sheet-note') as HTMLElement;
    this.over = this.svgEl.querySelector('.rv-over') as SVGGElement;
    this.hint = this.svgEl.querySelector('.rv-snap') as SVGGElement;
    this.ink = new SheetInk(this.marks);
    this.links = new PageLinks(this.svgEl.querySelector('.rv-links') as SVGGElement);
    this.view.append(this.legend.el, this.card.el, this.stale.root);
    this.handles = new Handles(this.svgEl, (e) => this.at(e), (p) => this.snapped(p, true));
    this.carry = new Carry(this.svgEl, (e) => this.at(e), () => this.size, (on) => { this.zoom.panned = on; }, () => { this.paintMarks(); this.handles.paint(this.zoom.pixel()); });
    stage.appendChild(this.box);
    this.zoom = new PageZoom(this.view, this.frame, () => this.size, () => this.hand && !bim.rtool, () => { this.handles.paint(this.zoom.pixel()); void this.sharpen(); });
    this.zoom.least = 0.25;
    this.view.addEventListener('pointerdown', (e) => { this.drawn = false; letGo(e.target); this.swallow = typing(); if (!this.swallow) this.focus(); }, true);
    new ResizeObserver(() => this.zoom.refit()).observe(this.view);
    this.svgEl.addEventListener('click', (e) => this.click(e));
    this.svgEl.addEventListener('dblclick', (e) => {
      e.preventDefault();
      if (bim.rtool) { void this.finish(); return; }
      const id = (e.target as Element).closest<SVGElement>('[data-mark]')?.dataset.mark;
      if (id && !this.zoom.panned) void this.editText(id);
    });
    this.view.addEventListener('pointerdown', (e) => this.press(e));
    this.view.addEventListener('pointermove', (e) => this.pull(e));
    this.view.addEventListener('pointerup', (e) => this.release(e));
    this.view.addEventListener('pointercancel', () => { this.from = null; this.net = null; this.paintDraft(); });
    this.svgEl.addEventListener('pointermove', (e) => {
      if (this.inking) {
        const p = this.at(e), last = bim.rdraft[bim.rdraft.length - 1];
        if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) > 0.8) { bim.rdraft = [...bim.rdraft, p]; this.paintDraft(); }
      } else if (bim.rtool) {
        if (bim.rdraft.length) { this.hover = this.straight(this.at(e), e.shiftKey); this.paintDraft(); }
        this.hintSnap(this.at(e));
      }
    });
    this.svgEl.addEventListener('pointerleave', () => this.showSnap(null));
    this.svgEl.addEventListener('pointerdown', (e) => {
      if (bim.rtool !== 'mark:ink' || bim.rcompare || e.button !== 0 || this.zoom.space || this.swallow) return;
      this.inking = true;
      this.svgEl.setPointerCapture(e.pointerId);
      bim.rdraft = [this.at(e)];
    });
    this.svgEl.addEventListener('pointerup', () => { if (this.inking) { this.inking = false; void this.finish(); } });
    shots.shown.push(() => this.url);
    for (const fn of this.mounted.splice(0)) fn();
  }

  get shown(): boolean { return !!this.box && !this.box.classList.contains('is-off'); }

  focus(): void { if (document.activeElement !== this.view) this.view.focus({ preventScroll: true }); }

  show(on: boolean): void {
    setClass(this.box, 'is-off', !on);
    if (!on) { stopTyping(false); return; }
    this.onShow?.();
    void req('POST', '/api/review/ready').catch(() => undefined);
    this.zoom.refit();
    if (!document.activeElement?.closest('.bim-panel, .cv-dialog')) this.focus();
  }

  /** Takes the last point back; false when nothing is being drawn. */
  stepBack(): boolean {
    if (!bim.rdraft.length) return false;
    bim.rdraft = bim.rdraft.slice(0, -1);
    this.paintDraft();
    return true;
  }

  /** Whether the points that Escape took are still the last thing that was done on this sheet. */
  get canBringBack(): boolean { const d = this.dropped; return !!d && !bim.rdraft.length && (!bim.rtool || bim.rtool === d.tool) && d.place === `${bim.docId}|${bim.rset}|${bim.rpage}`; }

  bringBack(): boolean {
    const d = this.dropped;
    if (!d || !this.canBringBack) return false;
    if (bim.rtool !== d.tool) bim.setTool(d.tool);
    bim.rdraft = d.pts;
    this.dropped = null;
    this.paintDraft();
    this.focus();
    return true;
  }

  get engaged(): boolean { return bim.rdraft.length > 0 || !!this.from || !!bim.rtool || !!bim.rsel || !!bim.rcompare; }

  /** Esc: first the points, then the tool, then the selection. */
  cancel(): boolean {
    if (bim.rtool === 'mark:count' && bim.rdraft.length) { void this.finish(); return true; }
    if (bim.rdraft.length || this.from) {
      if (bim.rdraft.length > 2 && !TWO.has(bim.rtool) && bim.rtool !== 'mark:ink') {
        this.dropped = { tool: bim.rtool, place: `${bim.docId}|${bim.rset}|${bim.rpage}`, pts: bim.rdraft };
        toast(t('The points were taken back.'), 'info', { actions: [{ label: t('Bring them back'), run: () => { this.bringBack(); } }] });
      }
      bim.rdraft = [];
      this.hover = null;
      this.from = null;
      this.net = null;
      this.inking = false;
      this.paintDraft();
      return true;
    }
    if (bim.rtool) { bim.rpair = null; bim.setTool(''); return true; }
    if (bim.rcompare) { bim.rcompare = null; bim.emit(); return true; }
    if (bim.rsel) { picks.set([]); return true; }
    return false;
  }

  private straight(p: number[], on: boolean): number[] {
    const last = bim.rdraft[bim.rdraft.length - 1];
    if (!on || !last) return p;
    const [dx, dy] = [p[0] - last[0], p[1] - last[1]];
    if (BOXES.has(bim.rtool)) { const s = Math.max(Math.abs(dx), Math.abs(dy)); return [last[0] + Math.sign(dx || 1) * s, last[1] + Math.sign(dy || 1) * s]; }
    const step = Math.PI / 4, ang = Math.round(Math.atan2(dy, dx) / step) * step, long = dx * Math.cos(ang) + dy * Math.sin(ang);
    return [last[0] + long * Math.cos(ang), last[1] + long * Math.sin(ang)];
  }

  private press(e: PointerEvent): void {
    if (e.button !== 0 || this.swallow || this.zoom.space || bim.rcompare || (e.target as Element).closest('button, .rv-handles, .rv-legend, .rv-away, .rvw-typer')) return;
    const at = { p: this.at(e), x: e.clientX, y: e.clientY, id: e.pointerId, add: e.shiftKey || e.ctrlKey || e.metaKey };
    if (TWO.has(bim.rtool) && !bim.rdraft.length) this.from = { ...at, kind: 'draw' };
    else if (!bim.rtool && !this.hand) this.from = { ...at, kind: 'catch' };
  }

  private pull(e: PointerEvent): void {
    const f = this.from;
    if (!f || f.id !== e.pointerId || this.carry.busy) return;
    if (!this.net && !bim.rdraft.length && Math.hypot(e.clientX - f.x, e.clientY - f.y) < 5) return;
    const p = this.at(e);
    if (f.kind === 'draw') {
      if (!bim.rdraft.length) { bim.rdraft = [f.p]; this.view.setPointerCapture(e.pointerId); }
      this.hover = this.straight(p, e.shiftKey);
    } else {
      if (!this.net) this.view.setPointerCapture(e.pointerId);
      this.net = boxOf([f.p, p]);
      this.touching = p[0] < f.p[0];
    }
    this.drawn = true;
    this.paintDraft();
  }

  private release(e: PointerEvent): void {
    const f = this.from, net = this.net;
    this.from = null;
    this.net = null;
    if (!f || f.id !== e.pointerId || !this.drawn) return;
    if (f.kind === 'draw') { void this.dragged(f.p, this.straight(this.at(e), e.shiftKey)); return; }
    this.paintDraft();
    if (!net) return;
    const got = allMarks().filter((m) => onSheet(m) && caught(m, net, this.touching)).map((m) => String(m.id));
    picks.set(f.add ? [...picks.ids(), ...got] : got);
  }

  private async dragged(a: number[], b: number[]): Promise<void> {
    bim.rdraft = [];
    await this.add(a);
    await this.add(b);
  }

  /** Changes the words of a markup in place. */
  async editText(id: string): Promise<void> {
    const m = markOf(id);
    if (!m || !this.shown || m.locked) return;
    const box = boxOf(m.pts as number[][]), last = (m.pts as number[][])[(m.pts as number[][]).length - 1];
    const said = await typeOn(this.frame, { at: m.kind === 'callout' ? last : [box[0], box[1]], page: this.size, start: String(m.text ?? ''), size: Number(m.font_size ?? 5), width: m.kind === 'textbox' ? box[2] - box[0] : undefined, colour: String(m.colour) });
    this.focus();
    if (said !== null && said !== String(m.text ?? '')) await send([{ op: 'edit', id, text: said, ...(m.kind === 'stamp' ? { custom: true } : {}) }]);
  }

  goTo(set: string, page: number, box: number[]): void {
    bim.setPage(set, page);
    void this.sync().then(() => this.zoom.show(box));
  }

  private dpi(): number {
    const [w, h] = this.size;
    const want = (this.zoom.base() * this.zoom.k * 25.4 * Math.min(2, window.devicePixelRatio || 1));
    const most = Math.sqrt((36e6 * 645.16) / (w * h));
    const step = [60, 90, 130, 200, 300].find((v) => v >= want) ?? 300;
    return Math.max(40, Math.floor(Math.min(step, most)));
  }

  private async sharpen(): Promise<void> {
    if (!bim.rcompare && this.key && !this.key.includes(`dpi=${this.dpi()}|`)) void this.sync();
    await this.closeUp();
  }

  /** Zoomed in further than a picture of the whole sheet can follow, the part in view is drawn on its own. */
  private async closeUp(): Promise<void> {
    const mine = ++this.nearSeq, want = this.zoom.centre().scale * 25.4 * Math.min(2, window.devicePixelRatio || 1);
    if (!this.shown || bim.rcompare || !bim.reviewPage() || want <= this.dpi() * 1.15) { this.dropNear(); return; }
    const [x0, y0, x1, y1] = this.zoom.seen(), dpi = Math.min(1200, Math.round(want));
    if (x1 - x0 < 0.1 || y1 - y0 < 0.1) { this.dropNear(); return; }
    const place = `${bim.docId}|${bim.rset}|${bim.rpage}`;
    try {
      const data = await buffer(docUrl(bim.docId, `review/sets/${encodeURIComponent(bim.rset)}/pages/${bim.rpage}/region.png?x0=${x0.toFixed(3)}&y0=${y0.toFixed(3)}&x1=${x1.toFixed(3)}&y1=${y1.toFixed(3)}&dpi=${dpi}`));
      if (!data || mine !== this.nearSeq) return;
      const next = new Image(), url = URL.createObjectURL(new Blob([data], { type: 'image/png' })), [w, h] = this.size;
      next.src = url;
      await next.decode();
      if (mine !== this.nearSeq || place !== `${bim.docId}|${bim.rset}|${bim.rpage}`) { URL.revokeObjectURL(url); return; }
      next.className = 'rvw-near';
      next.alt = '';
      Object.assign(next.style, { left: `${(x0 / w) * 100}%`, top: `${(y0 / h) * 100}%`, width: `${((x1 - x0) / w) * 100}%`, height: `${((y1 - y0) / h) * 100}%` });
      const old = this.near;
      this.near = next;
      this.img.after(next);
      if (old) { old.remove(); URL.revokeObjectURL(old.src); }
    } catch { /* the picture of the whole sheet stays */ }
  }

  private dropNear(): void {
    if (!this.near) return;
    this.near.remove();
    URL.revokeObjectURL(this.near.src);
    this.near = null;
  }

  private showPicture(url: string, own: boolean): void {
    if (this.url === url) { setClass(this.img, 'is-off', false); return; }
    if (this.own && this.url) URL.revokeObjectURL(this.url);
    this.img.src = url;
    this.url = url;
    this.own = own;
    setClass(this.img, 'is-off', false);
  }

  /** Gets the sheets on either side ready while the person looks at this one. */
  private warm(dpi: number): void {
    window.clearTimeout(this.busyAt);
    const doc = bim.docId, set = bim.rset, at = bim.rpage;
    this.busyAt = window.setTimeout(() => {
      if (doc !== bim.docId || set !== bim.rset || at !== bim.rpage || !this.shown) return;
      const near = [at + 1, at - 1].filter((n) => bim.pageAt(set, n));
      void near.reduce((p, n) => p.then(() => (doc === bim.docId && at === bim.rpage ? shots.get(set, n, dpi) : null)).catch(() => null), Promise.resolve<unknown>(null));
    }, 120);
  }

  private async snapped(p: number[], asked: boolean): Promise<number[]> {
    if (!asked || !ropts.snap || !bim.rset || bim.rcompare) return p;
    try {
      const r = await req<{ snap: { at: number[]; kind: string } | null }>('GET', docUrl(bim.docId, `review/sets/${encodeURIComponent(bim.rset)}/pages/${bim.rpage}/snap?x=${p[0].toFixed(3)}&y=${p[1].toFixed(3)}&r=${Math.max(0.02, 9 * this.zoom.pixel()).toFixed(3)}`));
      return r.snap ? r.snap.at : p;
    } catch { return p; }
  }

  private hintSnap(p: number[]): void {
    if (!ropts.snap || !SNAPS.has(bim.rtool) || bim.rcompare) { this.showSnap(null); return; }
    const now = performance.now();
    if (now - this.snapAt < 70 || this.busy) return;
    this.snapAt = now;
    this.busy = true;
    const mine = ++this.snapSeq;
    void req<{ snap: { at: number[]; kind: string } | null }>('GET', docUrl(bim.docId, `review/sets/${encodeURIComponent(bim.rset)}/pages/${bim.rpage}/snap?x=${p[0].toFixed(3)}&y=${p[1].toFixed(3)}&r=${Math.max(0.02, 9 * this.zoom.pixel()).toFixed(3)}`))
      .then((r) => { if (mine === this.snapSeq) this.showSnap(r.snap); }).catch(() => this.showSnap(null)).finally(() => { this.busy = false; });
  }

  private showSnap(s: { at: number[]; kind: string } | null): void {
    if (!s || !bim.rtool) { if (this.hint.childNodes.length) this.hint.replaceChildren(); return; }
    const r = 6 * this.zoom.pixel(), [x, y] = s.at;
    const d = s.kind === 'end' ? `M ${x - r} ${y - r} h ${2 * r} v ${2 * r} h ${-2 * r} Z` : s.kind === 'cross' ? `M ${x - r} ${y - r} l ${2 * r} ${2 * r} M ${x - r} ${y + r} l ${2 * r} ${-2 * r}` : `M ${x - r} ${y - r} h ${2 * r} l ${-2 * r} ${2 * r} h ${2 * r} Z`;
    this.hint.replaceChildren(svg('path', { d, class: 'rv-snapmark' }));
  }

  at(e: MouseEvent): number[] {
    const r = this.svgEl.getBoundingClientRect();
    return [((e.clientX - r.left) / r.width) * this.size[0], ((e.clientY - r.top) / r.height) * this.size[1]];
  }

  async sync(): Promise<void> {
    if (this.box.classList.contains('is-off')) return;
    const pg = bim.reviewPage();
    const cmp = bim.rcompare;
    if (!pg && !cmp) {
      this.key = '';
      this.card.paint();
      setText(this.note, t('No drawing set yet. Add a PDF, DXF or DWG set in the Review panel.'));
      setClass(this.img, 'is-off', true);
      setClass(this.frame, 'is-off', true);
      this.ink.clear();
      this.grab.replaceChildren();
      this.pickLayer.replaceChildren();
      this.handles.paint(this.zoom.pixel());
      return;
    }
    setClass(this.frame, 'is-off', false);
    const place = `${bim.docId}|${bim.rset}|${bim.rpage}`, turned = place !== this.pages, seen = this.zoom.centre();
    if (turned || cmp) { this.nearSeq++; this.dropNear(); }
    if (turned) stopTyping(false);
    if (pg) {
      const sz: [number, number] = [Number(pg.w), Number(pg.h)], other = sz[0] !== this.size[0] || sz[1] !== this.size[1];
      this.size = sz;
      if (other || !this.svgEl.getAttribute('viewBox')) this.svgEl.setAttribute('viewBox', `0 0 ${sz[0]} ${sz[1]}`);
      if (other || turned) { if (this.zoom.mode === 'free' && this.pages.startsWith(`${bim.docId}|`) && seen.scale) this.zoom.look(seen.at, seen.scale); else this.zoom.refit(); }
    }
    if (turned) {
      this.pages = place;
      if (!cmp) { const have = shots.best(bim.rset, bim.rpage); if (have) this.showPicture(have.url, false); else setClass(this.img, 'is-off', true); }
    }
    const dpi = this.dpi();
    const tail = cmp ? `review/compare.png?a_set=${encodeURIComponent(cmp.a_set)}&a_page=${cmp.a_page}&b_set=${encodeURIComponent(cmp.b_set)}&b_page=${cmp.b_page}${cmp.m ? `&m=${cmp.m.join(',')}` : ''}`
      : `review/sets/${encodeURIComponent(bim.rset)}/pages/${bim.rpage}.png?dpi=${dpi}`;
    const key = `${bim.docId}|${tail}${cmp ? '' : `|${looks(bim.reviewSet())}`}`;
    if (!this.carry.busy) this.paintMarks();
    this.paintDraft();
    this.over.replaceChildren(...(cmp ? bim.rlit.filter((l) => l.set === cmp.a_set && l.page === cmp.a_page).map((l) => svg('rect', { x: l.box[0] - 1, y: l.box[1] - 1, width: l.box[2] - l.box[0] + 2, height: l.box[3] - l.box[1] + 2, class: `rv-lit is-${l.what}` })) : overNodes()));
    this.handles.paint(this.zoom.pixel());
    this.legend.paint();
    this.links.paint();
    this.stale.paint();
    if (!bim.rtool) this.showSnap(null);
    setClass(this.svgEl, 'is-idle', !bim.rtool);
    if (this.card.paint()) { this.key = ''; setClass(this.img, 'is-off', true); setText(this.note, ''); return; }
    if (key === this.key) return;
    this.key = key;
    const mine = ++this.seq;
    try {
      if (!cmp) {
        const shot = await shots.get(bim.rset, bim.rpage, dpi);
        if (mine !== this.seq || !shot) return;
        this.showPicture(shot.url, false);
        setText(this.note, '');
        if (this.near) void this.closeUp();
        this.warm(dpi);
        return;
      }
      const data = await buffer(docUrl(bim.docId, tail));
      if (mine !== this.seq || !data) return;
      const url = URL.createObjectURL(new Blob([data], { type: 'image/png' }));
      const probe = new Image();
      probe.src = url;
      await probe.decode();
      if (mine !== this.seq) { URL.revokeObjectURL(url); return; }
      this.showPicture(url, true);
      setText(this.note, cmp ? t('Red: only in the first sheet · blue: only in the second · grey: in both') : '');
    } catch (e) {
      if (mine !== this.seq) return;
      this.key = '';
      setText(this.note, e instanceof Error ? e.message : String(e));
      const s = bim.reviewSet(), locked = `${bim.docId}|${s?.id}`;
      if (!s || !(e instanceof EngineError) || e.status !== 423 || this.asked === locked) return;
      this.asked = locked;
      if (await unlockSet(s)) { this.asked = ''; await this.sync(); }
    }
  }

  private paintMarks(): void {
    if (bim.rcompare) { if (this.marks.childNodes.length) { this.ink.clear(); this.grab.replaceChildren(); } } else if (this.ink.paint(bim.rset, bim.rpage).changed) this.grab.replaceChildren(...grabNodes(this.marks));
    this.paintPicks();
  }

  private paintPicks(): void {
    const ids = bim.rcompare ? [] : picks.ids(), pad = 4 * this.zoom.pixel();
    const kids = ids.flatMap((id) => {
      const n = this.marks.querySelector<SVGGElement>(`[data-mark="${CSS.escape(id)}"]`), m = n && markOf(id);
      if (!n || !m) return [];
      if (ids.length === 1 && !['ink', 'stamp', 'text', 'note', 'attachment'].includes(String(m.kind)) && !m.locked) return [];
      const b = n.getBBox(), box = svg('rect', { x: b.x - pad, y: b.y - pad, width: b.width + 2 * pad, height: b.height + 2 * pad, class: 'rv-picked' });
      box.dataset.pick = id;
      return [box];
    });
    if (kids.length || this.pickLayer.childNodes.length) this.pickLayer.replaceChildren(...kids);
  }

  private paintDraft(): void {
    const d = bim.rdraft;
    const pts = this.hover && d.length ? [...d, this.hover] : d;
    const kids: SVGElement[] = [];
    if (this.net) kids.push(svg('rect', { x: this.net[0], y: this.net[1], width: this.net[2] - this.net[0], height: this.net[3] - this.net[1], class: `rv-net${this.touching ? ' is-touching' : ''}` }));
    if (pts.length) {
      if (BOXES.has(bim.rtool) && pts.length === 2) kids.push(svg('rect', { x: Math.min(pts[0][0], pts[1][0]), y: Math.min(pts[0][1], pts[1][1]), width: Math.abs(pts[1][0] - pts[0][0]), height: Math.abs(pts[1][1] - pts[0][1]), class: 'rv-draft-line' }));
      else kids.push(svg(RINGS.has(bim.rtool) ? 'polygon' : 'polyline', { points: pts.map((q) => q.join(',')).join(' '), class: 'rv-draft-line' }));
      const r = Math.min(1.2, 3.5 * this.zoom.pixel());
      if (bim.rtool !== 'mark:ink') for (const q of d) kids.push(svg('circle', { cx: q[0], cy: q[1], r, class: 'rv-draft-dot' }));
    }
    if (kids.length || this.draft.childNodes.length) this.draft.replaceChildren(...kids);
    this.tell(pts);
  }

  /** Says beside the pointer what the points measure so far. */
  private tell(pts: number[][]): void {
    const tool = bim.rtool, scale = pts.length > 1 ? scaleAt(bim.reviewPage(), pts) : 0;
    let words = '';
    if (pts.length > 1 && tool === 'mark:angle') { const a = read(pts, 1).angle; words = a === null ? '' : `${a.toFixed(1)}°`; } else if (scale && SCALED.has(tool)) {
      const r = read(pts, scale), mm = (v: number): string => (v >= 1e5 ? `${(v / 1000).toFixed(2)} m` : `${v.toFixed(0)} mm`);
      words = RINGS.has(tool) && pts.length > 2 ? `${r.area.toFixed(2)} m² · ${mm(r.perimeter)}${r.crossed ? ` · ${t('crosses itself')}` : ''}` : pts.length > 2 ? `${mm(read(pts.slice(-2), scale).length)} · ${t('Total')} ${mm(r.length)}` : mm(r.length);
    }
    setClass(this.chip, 'is-off', !words);
    if (!words) return;
    setText(this.chip, words);
    const p = pts[pts.length - 1];
    this.chip.style.left = `${(p[0] / this.size[0]) * 100}%`;
    this.chip.style.top = `${(p[1] / this.size[1]) * 100}%`;
  }

  private click(e: MouseEvent): void {
    const target = e.target as Element;
    const link = target.closest<SVGElement>('[data-link]')?.dataset.link;
    const voice = target.closest<SVGElement>('[data-voice]')?.dataset.voice;
    const url = target.closest<SVGElement>('[data-url]')?.dataset.url;
    if (target.closest('.rv-handles') || this.zoom.panned || this.zoom.space || this.swallow || this.drawn || e.detail > 1 && !!bim.rtool && !bim.rdraft.length) return;
    if (!bim.rtool) {
      const find = target.closest<SVGElement>('[data-find]')?.dataset.find;
      const mark = target.closest<SVGElement>('[data-mark]')?.dataset.mark;
      const item = target.closest<SVGElement>('[data-item]')?.dataset.item;
      const field = target.closest<SVGElement>('[data-field]')?.dataset;
      if (field?.field !== undefined && !mark) { void fillHere(this.frame, field.field, Number(field.at), this.size).then(() => this.focus()); return; }
      if (find !== undefined && bim.rfinds) { const f = bim.rfinds.list[Number(find)]; f.keep = !f.keep; bim.emit(); }
      else if (link && (!mark || e.ctrlKey || e.metaKey)) { const [s, p] = link.split('|'); bim.setPage(s, Number(p)); }
      else if (url && (!mark || e.ctrlKey || e.metaKey)) window.open(url, '_blank', 'noopener');
      else if (mark && (e.shiftKey || e.ctrlKey || e.metaKey)) picks.toggle(mark);
      else if (voice) void this.play(voice);
      else if (item) bim.select({ kind: 'item', id: item });
      else if (mark) { if (!picks.has(mark) || picks.ids().length > 1) picks.set([mark]); }
      else if (bim.rsel) picks.set([]);
      return;
    }
    if (bim.rcompare || bim.rtool === 'mark:ink') return;
    void this.add(this.straight(this.at(e), e.shiftKey));
  }

  private async add(raw: number[]): Promise<void> {
    const tool = bim.rtool, place = `${bim.rset}|${bim.rpage}`, start = bim.rdraft[0];
    if (start && bim.rdraft.length > 2 && (tool === 'mark:perimeter' || RINGS.has(tool)) && Math.hypot(raw[0] - start[0], raw[1] - start[1]) < 9 * this.zoom.pixel()) {
      await this.pending;
      if (tool === 'mark:perimeter') bim.rdraft = [...bim.rdraft, [...bim.rdraft[0]]];
      await this.finish();
      return;
    }
    this.dropped = null;
    bim.rdraft = [...bim.rdraft, raw];
    const i = bim.rdraft.length - 1;
    this.paintDraft();
    if (ropts.snap && SNAPS.has(tool)) {
      const wait = this.snapped(raw, true);
      this.pending = Promise.all([this.pending, wait.then((p) => { if (bim.rtool === tool && place === `${bim.rset}|${bim.rpage}` && bim.rdraft[i] === raw) { bim.rdraft[i] = p; this.paintDraft(); } })]).then(() => undefined);
    }
    if ((ONE.has(tool) && bim.rdraft.length >= 1) || (TWO.has(tool) && bim.rdraft.length >= 2) || (tool === 'mark:angle' && bim.rdraft.length >= 3)) await this.finish();
  }

  private async play(id: string): Promise<void> {
    const data = await buffer(docUrl(bim.docId, `review/voice/${encodeURIComponent(id)}`));
    if (!data) return;
    const v = ((bim.review?.voice ?? []) as Json[]).find((x) => x.id === id);
    if (this.audio) { this.audio.pause(); URL.revokeObjectURL(this.audio.src); }
    this.audio = new Audio(URL.createObjectURL(new Blob([data], { type: String(v?.mime ?? 'audio/webm') })));
    void this.audio.play().catch((err) => toast(String(err), 'error'));
  }

  private async mark(kind: string, pts: number[][], asked: Promise<string | null> | null): Promise<void> {
    const least = NEED[kind] ?? 1;
    if (pts.length < least) { if (asked) stopTyping(false); if (pts.length > 1 || least === 3) toast(t(least === 3 ? 'This markup needs three points or more; finish with Enter or a double-click.' : 'This markup needs two points or more.'), 'info'); return; }
    const look = lookOf(kind), body: Json = {}, box = boxOf(pts), last = pts[pts.length - 1];
    if (WORDY.has(kind)) {
      const said = ropts.text || await typeOn(this.frame, { at: kind === 'textbox' ? [box[0], box[1]] : last, page: this.size, width: kind === 'textbox' ? box[2] - box[0] : undefined, size: look.font_size, colour: look.colour });
      this.focus();
      if (!said) return;
      body.text = said;
    }
    else if (ropts.text) body.text = ropts.text;
    if (kind === 'stamp') {
      const said: Json = {};
      for (const [, ask] of ropts.stamp.matchAll(/\{\?([^{}\n]{1,60})\}/g)) {
        const v = await typeOn(this.frame, { at: last, page: this.size, one: true, hint: ask.trim() });
        this.focus();
        if (!v) return;
        said[ask.trim()] = v;
      }
      Object.assign(body, { text: ropts.stamp, custom: true, said });
    }
    if (kind === 'callout') body.link = { set: bim.rset, page: ropts.link || bim.rpage };
    if (kind === 'link') {
      const said = ropts.url || await typeOn(this.frame, { at: [box[0], box[1]], page: this.size, start: 'https://', one: true, width: Math.max(80, box[2] - box[0]), hint: t('Web address') });
      this.focus();
      if (!said || said === 'https://') return;
      body.url = said;
    }
    if (kind === 'volume') {
      const said = await typeOn(this.frame, { at: [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2], page: this.size, start: ropts.depth ? String(ropts.depth) : '', one: true, hint: t('Depth, for example 200 mm') });
      this.focus();
      const depth = said ? lengthOf(said) : null;
      if (!depth) { if (said) toast(t('Type a depth such as 200, 0.2 m or 8".'), 'info'); return; }
      body.depth = depth;
    }
    if (kind === 'image') { if (!ropts.image) return; body.image = ropts.image; }
    const doc = bim.docId;
    const made = await addMark(kind, pts, body);
    if (asked) void asked.then((said) => { if (said && made && doc === bim.docId && markOf(String(made.id))) void send([{ op: 'edit', id: String(made.id), text: said }]); });
    if (!made || kept.keep) return;
    if (bim.rtool === `mark:${kind}`) bim.setTool('');
    if (made.set === bim.rset && made.page === bim.rpage) picks.set([String(made.id)]);
  }

  /** Opens the box for the words of a shape at once, before the engine has the shape. */
  private askWords(kind: string, pts: number[][]): Promise<string | null> | null {
    if (bim.rtool !== `mark:${kind}` || !SPOKEN.has(kind) || pts.length < (NEED[kind] ?? 1) || ropts.text || window.matchMedia('(pointer: coarse)').matches) return null;
    const box = boxOf(pts), look = lookOf(kind);
    return typeOn(this.frame, { at: [box[0], box[1]], page: this.size, size: look.font_size, colour: look.colour, above: true,
      loose: (key) => { this.focus(); if (key) this.view.dispatchEvent(key); } });
  }

  private async askScale(pts: number[][], tool: 'known' | 'region'): Promise<number | null> {
    const mid = [(pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2], region = tool === 'region';
    const said = await typeOn(this.frame, { at: mid, page: this.size, one: true, hint: t(region ? 'Scale, for example 1:50' : 'Real length, for example 5000 or 5 m') });
    this.focus();
    if (!said) return null;
    const v = region ? scaleOf(said) : lengthOf(said);
    if (!v) toast(t(region ? 'Type a scale such as 1:50 or 1/4"=1\'.' : 'Type a length such as 5000, 5 m or 16\'-5".'), 'info');
    return v;
  }

  async finish(): Promise<void> {
    if (this.ending) return;
    this.ending = true;
    const near = 2.5 * this.zoom.pixel();
    const clear = (): number[][] => bim.rdraft.filter((p, i, all) => !i || bim.rtool === 'mark:ink' || Math.hypot(p[0] - all[i - 1][0], p[1] - all[i - 1][1]) > near);
    const asked = this.askWords(bim.rtool.slice(5), clear());
    try { await this.pending; } finally { this.ending = false; }
    const tool = bim.rtool;
    const pts = clear();
    bim.rdraft = [];
    this.hover = null;
    this.paintDraft();
    if (!tool || !pts.length) return;
    const base = { set: bim.rset, page: bim.rpage };
    if (tool === 'known') {
      if (pts.length < 2) return;
      const told = ropts.told, real = told || await this.askScale(pts, 'known');
      if (!real) return;
      ropts.told = 0;
      await bim.reviewCall('POST', `sets/${encodeURIComponent(base.set)}/pages/${base.page}/calibrate`, { points: pts.slice(0, 2), distance: real, all_pages: told > 0 && ropts.all });
      bim.setTool('');
    } else if (tool === 'length' || tool === 'area' || tool === 'count') {
      if ((tool === 'length' && pts.length < 2) || (tool === 'area' && pts.length < 3)) { toast(t(tool === 'area' ? 'An area needs three points or more.' : 'A length needs two points or more.'), 'info'); return; }
      await bim.reviewCall('POST', 'takeoff/items', { ...base, kind: tool, pts, name: ropts.name, unit_cost: ropts.unit_cost, labour: ropts.labour, waste: ropts.waste, assembly: ropts.assembly || undefined,
        depth: ropts.depth || undefined, slope: ropts.slope || undefined, formulas: ropts.recipe ?? undefined });
    } else if (tool === 'hole') {
      const it = bim.rsel?.kind === 'item' ? bim.selected() : undefined;
      if (!it || it.kind !== 'area' || pts.length < 3) { toast(t('Pick a measured area first, then click three points or more of the cut-out inside it.'), 'info'); return; }
      await bim.reviewCall('PATCH', `takeoff/items/${encodeURIComponent(String(it.id))}`, { holes: [...((it.holes ?? []) as number[][][]), pts] });
      bim.setTool('');
    } else if (tool === 'region') {
      if (pts.length < 2) return;
      const scale = bim.area === 'review' ? await this.askScale(pts, 'region') : ropts.region;
      if (!scale) return;
      await bim.reviewCall('POST', `sets/${encodeURIComponent(base.set)}/pages/${base.page}/scale-region`, { box: pts.slice(0, 2), scale, name: ropts.regionName });
      bim.setTool('');
    } else if (tool === 'verify') {
      if (pts.length < 2) return;
      try {
        const r = await req<Json>('POST', docUrl(bim.docId, `review/sets/${encodeURIComponent(bim.rset)}/pages/${bim.rpage}/verify-scale`), { points: pts.slice(0, 2), distance: ropts.known });
        ropts.checked?.([`${t('Measured')} ${Number(r.measured_mm).toFixed(0)} mm · ${t('off by')} ${r.error_percent}%`, t(r.ok ? 'The scale holds.' : 'The scale does not fit; calibrate the sheet again.')], !r.ok);
      } catch (e) { ropts.checked?.([e instanceof Error ? e.message : String(e)], true); }
      bim.setTool('');
    } else if (tool === 'pair') {
      const pair = bim.rpair;
      if (!pair || pts.length < 2) return;
      if (!pair.b) { pair.a.pts = pts.slice(0, 2); bim.setTool(''); pair.done(); }
      else { pair.b.pts = pts.slice(0, 2); bim.setTool(''); pair.done(); }
    } else if (tool === 'symbol') {
      if (pts.length < 2) return;
      const box = [...pts[0], ...pts[1]], scales = ropts.sizes ? [0.5, 0.75, 1, 1.5, 2] : [1];
      bim.setTool('');
      setText(this.note, t('Looking for the symbol on every sheet...'));
      try {
        const r = await req<Json>('POST', docUrl(bim.docId, 'review/takeoff/find'), { ...base, box, any_rotation: ropts.turned, scales });
        bim.rfinds = { set: base.set, how: String(r.how), box, page: base.page, any: ropts.turned, scales, list: ((r.finds ?? []) as Json[]).map((f) => ({ ...f, keep: !!f.sure })) as never };
        ropts.found?.();
      } catch (e) { toast(e instanceof Error ? e.message : String(e), 'error'); }
      setText(this.note, '');
      bim.emit();
    } else if (tool === 'redact') {
      if (pts.length > 1) await addMark('rect', pts.slice(0, 2), { colour: 'red', fill: 'black', opacity: 0.6, subject: REMOVAL });
    } else if (tool.startsWith('mark:')) {
      await this.mark(tool.slice(5), pts, asked);
    } else if (tool === 'punch') {
      if (!ropts.punch.trim()) { toast(t('Type the punch item title in the Review panel first.'), 'info'); return; }
      await bim.reviewCall('POST', 'punch', { ...base, at: pts[0], title: ropts.punch, assignee: ropts.assignee, priority: ropts.priority });
    } else if (tool === 'voice') {
      if (!ropts.voice) { toast(t('Record a voice note in the Review panel first.'), 'info'); return; }
      if (!(await bim.reviewCall('POST', 'voice', { ...base, at: pts[0], ...ropts.voice }))) return;
      ropts.voice = null;
      bim.setTool('');
    }
  }
}

export const reviewView = new ReviewView();
