import { buffer, docUrl, req } from '../u8/net';
import { el, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { ICONS } from '../ui/icons';
import { toast } from '../ui/toast';
import { AwayCard } from './review-file';
import { Carry, grabNodes } from './review-grab';
import { Handles } from './review-handles';
import { Legend, overNodes, svg, takeColour, unitWord } from './review-over';
import { PageZoom } from './review-zoom';
import { bim, type Json } from './store';

const SNAPS = new Set(['calibrate', 'length', 'area', 'hole', 'verify', 'pair', 'region', 'mark:dimension', 'mark:area', 'mark:line', 'mark:polyline', 'mark:polygon']);
const TWO = new Set(['calibrate', 'symbol', 'verify', 'region', 'pair','mark:cloud', 'mark:rect', 'mark:highlight', 'mark:line', 'mark:arrow', 'mark:callout', 'mark:ellipse', 'mark:dimension', 'mark:textbox', 'mark:link', 'mark:image']);
const ONE = new Set(['mark:text', 'mark:stamp', 'punch', 'voice']);
const DONE = new Set(['Completed', 'Cancelled', 'Rejected']);
export const MARK_COLOURS = ['red', 'blue', 'green', 'amber', 'yellow', 'orange', 'black'] as const;

export const ropts = { chosen: false, text: '', stamp: 'Approved', colour: 'red', name: 'Item', unit_cost: 0, labour: 0, waste: 0, distance: 1000, all: true, link: 0, punch: '', assignee: '', url: '', image: '', priority: 'Normal',
  snap: true, turned: true, sizes: false, depth: 0, slope: 0, assembly: '', recipe: null as null | Json[], known: 1000, region: 50, regionName: '',
  checked: null as null | ((lines: string[], bad: boolean) => void), found: null as null | (() => void),
  voice: null as null | { data: string; mime: string; seconds: number } };
const { checked: _checked, found: _found, ...startOpts } = ropts;
bim.onSwitch(() => Object.assign(ropts, startOpts));

function cloud(x0: number, y0: number, x1: number, y1: number, r: number): string {
  const pts: string[] = [];
  const edge = (ax: number, ay: number, bx: number, by: number): void => {
    const len = Math.hypot(bx - ax, by - ay);
    const n = Math.max(1, Math.round(len / (2 * r)));
    for (let i = 0; i < n; i++) {
      const ex = ax + ((bx - ax) * (i + 1)) / n, ey = ay + ((by - ay) * (i + 1)) / n;
      pts.push(`A ${r} ${r} 0 0 1 ${ex.toFixed(2)} ${ey.toFixed(2)}`);
    }
  };
  const [l, tp, rt, b] = [Math.min(x0, x1), Math.min(y0, y1), Math.max(x0, x1), Math.max(y0, y1)];
  edge(l, tp, rt, tp); edge(rt, tp, rt, b); edge(rt, b, l, b); edge(l, b, l, tp);
  return `M ${l} ${tp} ${pts.join(' ')} Z`;
}

class ReviewView {
  box!: HTMLElement;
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
  private seq = 0;
  private size: [number, number] = [420, 297];
  private hover: number[] | null = null;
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
  private pictures = new Map<string, string>();
  zoom!: PageZoom;

  mount(stage: HTMLElement): void {
    this.box = el('<div class="bim-page is-off" aria-label="Sheet review"><div class="bim-page-frame"><img class="bim-page-img" alt=""><svg class="bim-page-svg" xmlns="http://www.w3.org/2000/svg"><g class="rv-grabs"></g><g class="rv-marks"></g><g class="rv-over"></g><g class="rv-draft"></g><g class="rv-snap"></g></svg></div>' +
      '<div class="rv-zoom"><button class="bim-mini" type="button" data-z="in"></button><button class="bim-mini" type="button" data-z="out"></button><button class="bim-mini" type="button" data-z="fit"></button></div><span class="bim-sheet-note"></span></div>');
    this.frame = this.box.querySelector('.bim-page-frame') as HTMLElement;
    this.img = this.box.querySelector('img') as HTMLImageElement;
    this.svgEl = this.box.querySelector('svg') as SVGSVGElement;
    this.marks = this.svgEl.querySelector('.rv-marks') as SVGGElement;
    this.grab = this.svgEl.querySelector('.rv-grabs') as SVGGElement;
    this.draft = this.svgEl.querySelector('.rv-draft') as SVGGElement;
    this.note = this.box.querySelector('.bim-sheet-note') as HTMLElement;
    this.over = this.svgEl.querySelector('.rv-over') as SVGGElement;
    this.hint = this.svgEl.querySelector('.rv-snap') as SVGGElement;
    this.box.append(this.legend.el, this.card.el);
    this.handles = new Handles(this.svgEl, (e) => this.at(e), (p) => this.snapped(p, true));
    this.carry = new Carry(this.svgEl, (e) => this.at(e), () => this.size, (on) => { this.zoom.panned = on; }, () => { this.paintMarks(); this.handles.paint(this.zoom.pixel()); });
    stage.appendChild(this.box);
    this.zoom = new PageZoom(this.box, this.frame, () => this.size, () => !bim.rtool, () => { this.handles.paint(this.zoom.pixel()); void this.sharpen(); });
    for (const [z, icon, label] of [['in', 'zoomIn', 'Zoom in'], ['out', 'zoomOut', 'Zoom out'], ['fit', 'fitView', 'Fit the sheet']] as const) {
      const b = this.box.querySelector(`[data-z="${z}"]`) as HTMLButtonElement;
      b.innerHTML = ICONS[icon];
      b.title = t(label);
      b.setAttribute('aria-label', t(label));
      b.addEventListener('click', () => { if (z === 'fit') this.zoom.fit(); else this.zoom.by(z === 'in' ? 1.5 : 1 / 1.5); });
    }
    new ResizeObserver(() => this.fit()).observe(this.box);
    this.svgEl.addEventListener('click', (e) => this.click(e));
    this.svgEl.addEventListener('dblclick', (e) => { e.preventDefault(); void this.finish(); });
    this.svgEl.addEventListener('pointermove', (e) => {
      if (this.inking) {
        const p = this.at(e), last = bim.rdraft[bim.rdraft.length - 1];
        if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) > 0.8) { bim.rdraft = [...bim.rdraft, p]; this.paintDraft(); }
      } else if (bim.rtool) {
        if (bim.rdraft.length) { this.hover = this.at(e); this.paintDraft(); }
        this.hintSnap(this.at(e));
      }
    });
    this.svgEl.addEventListener('pointerleave', () => this.showSnap(null));
    this.svgEl.addEventListener('pointerdown', (e) => {
      if (bim.rtool !== 'mark:ink' || bim.rcompare || e.button !== 0) return;
      this.inking = true;
      this.svgEl.setPointerCapture(e.pointerId);
      bim.rdraft = [this.at(e)];
    });
    this.svgEl.addEventListener('pointerup', () => { if (this.inking) { this.inking = false; void this.finish(); } });
    document.addEventListener('keydown', (e) => {
      if (this.box.classList.contains('is-off')) return;
      const typing = (e.target as Element | null)?.closest?.('input,textarea,select,[contenteditable]');
      if (!bim.rtool) {
        if (typing || !bim.rsel) return;
        if (e.key === 'Escape') { bim.select(null); e.preventDefault(); }
        else if (e.key === 'Delete' || e.key === 'Backspace') { const s = bim.rsel; e.preventDefault(); e.stopImmediatePropagation(); bim.select(null); void bim.reviewCall('DELETE', s.kind === 'mark' ? `marks/${encodeURIComponent(s.id)}` : `takeoff/items/${encodeURIComponent(s.id)}`); }
        return;
      }
      if (e.key === 'Escape') { bim.rpair = null; bim.setTool(''); e.preventDefault(); }
      else if ((e.key === 'Backspace' || e.key === 'Delete') && !typing && bim.rdraft.length) { bim.rdraft = bim.rdraft.slice(0, -1); this.paintDraft(); e.preventDefault(); e.stopImmediatePropagation(); }
      else if (e.key === 'Enter') { void this.finish(); e.preventDefault(); }
    });
  }

  show(on: boolean): void { setClass(this.box, 'is-off', !on); if (on) this.fit(); }

  private fit(): void {
    this.zoom.apply();
  }

  goTo(set: string, page: number, box: number[]): void {
    bim.setPage(set, page);
    void this.sync().then(() => this.zoom.show(box));
  }

  private dpi(): number {
    const [w, h] = this.size;
    const want = (this.zoom.base() * this.zoom.k * 25.4 * Math.min(2, window.devicePixelRatio || 1));
    const most = Math.sqrt((36e6 * 645.16) / (w * h));
    const step = [110, 160, 220, 300].find((v) => v >= want) ?? 300;
    return Math.max(40, Math.floor(Math.min(step, most)));
  }

  private async sharpen(): Promise<void> {
    if (!bim.rcompare && this.key && !this.key.endsWith(`dpi=${this.dpi()}`)) await this.sync();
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

  private at(e: MouseEvent): number[] {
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
      this.marks.replaceChildren();
      return;
    }
    if (pg) {
      const sz: [number, number] = [Number(pg.w), Number(pg.h)];
      if (sz[0] !== this.size[0] || sz[1] !== this.size[1]) { this.size = sz; this.svgEl.setAttribute('viewBox', `0 0 ${sz[0]} ${sz[1]}`); this.fit(); }
      else if (!this.svgEl.getAttribute('viewBox')) this.svgEl.setAttribute('viewBox', `0 0 ${sz[0]} ${sz[1]}`);
    }
    const place = `${bim.docId}|${bim.rset}|${bim.rpage}`;
    if (place !== this.pages) { this.pages = place; this.zoom.fit(); }
    const tail = cmp ? `review/compare.png?a_set=${encodeURIComponent(cmp.a_set)}&a_page=${cmp.a_page}&b_set=${encodeURIComponent(cmp.b_set)}&b_page=${cmp.b_page}${cmp.m ? `&m=${cmp.m.join(',')}` : ''}`
      : `review/sets/${encodeURIComponent(bim.rset)}/pages/${bim.rpage}.png?dpi=${this.dpi()}`;
    const key = `${bim.docId}|${tail}`;
    if (!this.carry.busy) this.paintMarks();
    this.paintDraft();
    this.over.replaceChildren(...(cmp ? bim.rlit.filter((l) => l.set === cmp.a_set && l.page === cmp.a_page).map((l) => svg('rect', { x: l.box[0] - 1, y: l.box[1] - 1, width: l.box[2] - l.box[0] + 2, height: l.box[3] - l.box[1] + 2, class: `rv-lit is-${l.what}` })) : overNodes()));
    this.handles.paint(this.zoom.pixel());
    this.legend.paint();
    if (!bim.rtool) this.showSnap(null);
    setClass(this.svgEl, 'is-idle', !bim.rtool);
    if (this.card.paint()) { this.key = ''; setClass(this.img, 'is-off', true); setText(this.note, ''); return; }
    if (key === this.key) return;
    this.key = key;
    const mine = ++this.seq;
    try {
      const data = await buffer(docUrl(bim.docId, tail));
      if (mine !== this.seq || !data) return;
      const url = URL.createObjectURL(new Blob([data], { type: 'image/png' }));
      const probe = new Image();
      probe.src = url;
      await probe.decode();
      if (mine !== this.seq) { URL.revokeObjectURL(url); return; }
      this.img.src = url;
      if (this.url) URL.revokeObjectURL(this.url);
      this.url = url;
      setClass(this.img, 'is-off', false);
      setText(this.note, cmp ? t('Red: only in the first sheet · blue: only in the second · grey: in both') : '');
    } catch (e) {
      if (mine !== this.seq) return;
      this.key = '';
      setText(this.note, e instanceof Error ? e.message : String(e));
    }
  }

  private paintMarks(): void {
    const R = bim.review;
    const nodes: SVGElement[] = [];
    if (R && !bim.rcompare) {
      const here = (x: Json): boolean => x.set === bim.rset && Number(x.page) === bim.rpage;
      for (const m of (R.marks ?? []) as Json[]) if (here(m)) nodes.push(this.markNode(m));
      for (const it of ((R.takeoff?.items ?? []) as Json[])) if (here(it)) nodes.push(this.itemNode(it));
      for (const p of (R.punch ?? []) as Json[]) if (here(p) && p.at) {
        const g = svg('g', { class: 'rv-pin' });
        g.append(svg('circle', { cx: p.at[0], cy: p.at[1], r: 3.2, class: 'rv-pin-dot' }));
        const tx = svg('text', { x: p.at[0] + 4, y: p.at[1] + 1.5, class: 'rv-label' });
        tx.textContent = `${p.id} ${p.title}`;
        g.append(tx);
        nodes.push(g);
      }
      for (const v of (R.voice ?? []) as Json[]) if (here(v)) {
        const g = svg('g', { class: 'rv-voice' });
        g.dataset.voice = String(v.id);
        g.append(svg('circle', { cx: v.at[0], cy: v.at[1], r: 3.2 }), svg('path', { d: `M ${v.at[0] - 1.2} ${v.at[1] - 1.8} L ${v.at[0] + 1.8} ${v.at[1]} L ${v.at[0] - 1.2} ${v.at[1] + 1.8} Z`, class: 'rv-play' }));
        nodes.push(g);
      }
    }
    this.marks.replaceChildren(...nodes);
    this.grab.replaceChildren(...grabNodes(this.marks));
  }

  private stroke(c: string): string { return `var(--mark-${(MARK_COLOURS as readonly string[]).includes(c) ? c : 'red'})`; }

  private markNode(m: Json): SVGElement {
    const p = m.pts as number[][];
    const col = this.stroke(String(m.colour));
    const g = svg('g', { class: `rv-mark rv-${m.kind}` });
    g.dataset.mark = String(m.id);
    g.style.setProperty('--rv-ink', col);
    const [a, b] = [p[0], p[p.length - 1]];
    const ptsAttr = p.map((q) => q.join(',')).join(' ');
    if (DONE.has(String(m.status))) g.classList.add('is-done');
    if (m.kind === 'ellipse') g.append(svg('ellipse', { cx: (a[0] + b[0]) / 2, cy: (a[1] + b[1]) / 2, rx: Math.abs(b[0] - a[0]) / 2, ry: Math.abs(b[1] - a[1]) / 2, class: 'rv-line' }));
    else if (m.kind === 'polygon') g.append(svg('polygon', { points: ptsAttr, class: 'rv-line' }));
    else if (m.kind === 'area') g.append(svg('polygon', { points: ptsAttr, class: 'rv-line rv-areafill' }));
    else if (m.kind === 'polyline' || m.kind === 'ink') g.append(svg('polyline', { points: ptsAttr, class: 'rv-line' }));
    else if (m.kind === 'dimension') {
      const ang = Math.atan2(b[1] - a[1], b[0] - a[0]) + Math.PI / 2;
      const tick = (q: number[]): SVGElement => svg('line', { x1: q[0] - 2 * Math.cos(ang), y1: q[1] - 2 * Math.sin(ang), x2: q[0] + 2 * Math.cos(ang), y2: q[1] + 2 * Math.sin(ang), class: 'rv-line' });
      g.append(svg('line', { x1: a[0], y1: a[1], x2: b[0], y2: b[1], class: 'rv-line' }), tick(a), tick(b));
    } else if (m.kind === 'textbox' || m.kind === 'image' || m.kind === 'link') {
      g.append(svg('rect', { x: Math.min(a[0], b[0]), y: Math.min(a[1], b[1]), width: Math.abs(b[0] - a[0]), height: Math.abs(b[1] - a[1]), class: m.kind === 'link' ? 'rv-line rv-dash' : 'rv-line' }));
      if (m.kind === 'image') g.append(this.picture(m, a, b));
      if (m.kind === 'link' && m.url) { g.dataset.url = String(m.url); g.classList.add('is-link'); }
    } else if (m.kind === 'cloud') g.append(svg('path', { d: cloud(a[0], a[1], b[0], b[1], 3), class: 'rv-line' }));
    else if (m.kind === 'rect') g.append(svg('rect', { x: Math.min(a[0], b[0]), y: Math.min(a[1], b[1]), width: Math.abs(b[0] - a[0]), height: Math.abs(b[1] - a[1]), class: 'rv-line' }));
    else if (m.kind === 'highlight') g.append(svg('rect', { x: Math.min(a[0], b[0]), y: Math.min(a[1], b[1]), width: Math.abs(b[0] - a[0]), height: Math.abs(b[1] - a[1]), class: 'rv-fill' }));
    else if (m.kind === 'line' || m.kind === 'arrow' || m.kind === 'callout') {
      g.append(svg('line', { x1: a[0], y1: a[1], x2: b[0], y2: b[1], class: 'rv-line' }));
      if (m.kind !== 'line') {
        const ang = Math.atan2(a[1] - b[1], a[0] - b[0]);
        const tip = (s: number): string => `${a[0] - 3 * Math.cos(ang + s)},${a[1] - 3 * Math.sin(ang + s)}`;
        g.append(svg('polygon', { points: `${a[0]},${a[1]} ${tip(0.4)} ${tip(-0.4)}`, class: 'rv-solid' }));
      }
    }
    if (m.text || m.kind === 'stamp') {
      const at = m.kind === 'callout' ? b : a;
      if (m.kind === 'stamp') {
        const w = Math.max(30, String(m.text).length * 2.8 + 6, (String(m.author).length + 19) * 1.45 + 6);
        g.append(svg('rect', { x: at[0], y: at[1], width: w, height: 14, rx: 1.5, class: 'rv-line' }));
        const t1 = svg('text', { x: at[0] + 3, y: at[1] + 6, class: 'rv-stamp' });
        t1.textContent = String(m.text).toUpperCase();
        const t2 = svg('text', { x: at[0] + 3, y: at[1] + 11.5, class: 'rv-label' });
        t2.textContent = `${m.author} · ${String(m.when).slice(0, 16).replace('T', ' ')}`;
        g.append(t1, t2);
      } else {
        const inside = m.kind === 'textbox' || m.kind === 'image' || m.kind === 'link';
        const mid = m.kind === 'dimension' ? [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] : inside ? [Math.min(a[0], b[0]) + 1, Math.min(a[1], b[1]) + 5] : at;
        const tx = svg('text', { x: mid[0] + 1, y: mid[1] - 1.5, class: 'rv-text' });
        tx.textContent = String(m.text);
        g.append(tx);
      }
    }
    const replies = (m.replies ?? []) as Json[];
    if (replies.length) {
      const badge = svg('text', { x: b[0] + 1.5, y: b[1] + 4, class: 'rv-label' });
      badge.textContent = `${replies.length}`;
      g.append(badge);
    }
    if (m.kind === 'callout' && m.link) { g.dataset.link = `${m.link.set}|${m.link.page}`; g.classList.add('is-link'); }
    return g;
  }

  private picture(m: Json, a: number[], b: number[]): SVGElement {
    const n = svg('image', { x: Math.min(a[0], b[0]), y: Math.min(a[1], b[1]), width: Math.abs(b[0] - a[0]), height: Math.abs(b[1] - a[1]), preserveAspectRatio: 'xMidYMid meet' });
    const key = `${bim.docId}|${m.id}`, have = this.pictures.get(key);
    if (have) n.setAttribute('href', have);
    else if (have === undefined) {
      this.pictures.set(key, '');
      void buffer(docUrl(bim.docId, `review/marks/${encodeURIComponent(String(m.id))}/image`)).then((d) => { if (!d) return; const u = URL.createObjectURL(new Blob([d])); this.pictures.set(key, u); n.setAttribute('href', u); }).catch(() => undefined);
    }
    return n;
  }

  private itemNode(it: Json): SVGElement {
    const p = (it.pts ?? []) as number[][];
    const g = svg('g', { class: `rv-item rv-${it.kind}${it.flag === 'check' ? ' is-check' : ''}${it.superseded ? ' is-old' : ''}` });
    g.dataset.item = String(it.id);
    g.style.setProperty('--rv-ink', takeColour(String(it.name)));
    if (it.kind === 'length') g.append(svg('polyline', { points: p.map((q) => q.join(',')).join(' '), class: 'rv-take' }));
    else if (it.kind === 'area') {
      const d = [p, ...((it.holes ?? []) as number[][][])].map((r) => `M ${r.map((q) => q.join(' ')).join(' L ')} Z`).join(' ');
      g.append(svg('path', { d, 'fill-rule': 'evenodd', class: 'rv-take rv-take-fill' }));
    }
    else for (const q of p) g.append(svg('circle', { cx: q[0], cy: q[1], r: 2.2, class: 'rv-take-dot' }));
    if (p.length) {
      const tx = svg('text', { x: p[0][0] + 2, y: p[0][1] - 2, class: 'rv-label' });
      tx.textContent = `${it.name}${it.quantity != null ? ` ${Number(it.quantity).toFixed(it.unit === 'each' ? 0 : 2)} ${unitWord(it.unit)}` : ''}`;
      g.append(tx);
    }
    return g;
  }

  private paintDraft(): void {
    const d = bim.rdraft;
    const pts = this.hover && d.length ? [...d, this.hover] : d;
    const kids: SVGElement[] = [];
    const boxed = ['symbol', 'region', 'mark:rect', 'mark:cloud', 'mark:highlight', 'mark:ellipse', 'mark:textbox', 'mark:image', 'mark:link'].includes(bim.rtool);
    if (pts.length) {
      if (boxed && pts.length === 2) kids.push(svg('rect', { x: Math.min(pts[0][0], pts[1][0]), y: Math.min(pts[0][1], pts[1][1]), width: Math.abs(pts[1][0] - pts[0][0]), height: Math.abs(pts[1][1] - pts[0][1]), class: 'rv-draft-line' }));
      else kids.push(svg(['area', 'hole', 'mark:area', 'mark:polygon'].includes(bim.rtool) ? 'polygon' : 'polyline', { points: pts.map((q) => q.join(',')).join(' '), class: 'rv-draft-line' }));
      const r = Math.min(1.2, 3.5 * this.zoom.pixel());
      for (const q of d) kids.push(svg('circle', { cx: q[0], cy: q[1], r, class: 'rv-draft-dot' }));
    }
    this.draft.replaceChildren(...kids);
  }

  private click(e: MouseEvent): void {
    const target = e.target as Element;
    const link = target.closest<SVGElement>('[data-link]')?.dataset.link;
    const voice = target.closest<SVGElement>('[data-voice]')?.dataset.voice;
    const url = target.closest<SVGElement>('[data-url]')?.dataset.url;
    if (target.closest('.rv-handles') || this.zoom.panned) return;
    if (!bim.rtool) {
      const find = target.closest<SVGElement>('[data-find]')?.dataset.find;
      const mark = target.closest<SVGElement>('[data-mark]')?.dataset.mark;
      const item = target.closest<SVGElement>('[data-item]')?.dataset.item;
      if (e.shiftKey && mark) bim.select({ kind: 'mark', id: mark });
      else if (find !== undefined && bim.rfinds) { const f = bim.rfinds.list[Number(find)]; f.keep = !f.keep; bim.emit(); }
      else if (link) { const [s, p] = link.split('|'); bim.setPage(s, Number(p)); }
      else if (voice) void this.play(voice);
      else if (url) window.open(url, '_blank', 'noopener');
      else if (item) bim.select({ kind: 'item', id: item });
      else if (mark) bim.select({ kind: 'mark', id: mark });
      else bim.select(null);
      return;
    }
    if (bim.rcompare || bim.rtool === 'mark:ink') return;
    void this.add(this.at(e));
  }

  private async add(raw: number[]): Promise<void> {
    const tool = bim.rtool, place = `${bim.rset}|${bim.rpage}`;
    bim.rdraft = [...bim.rdraft, raw];
    const i = bim.rdraft.length - 1;
    this.paintDraft();
    if (ropts.snap && SNAPS.has(tool)) {
      const wait = this.snapped(raw, true);
      this.pending = Promise.all([this.pending, wait.then((p) => { if (bim.rtool === tool && place === `${bim.rset}|${bim.rpage}` && bim.rdraft[i] === raw) { bim.rdraft[i] = p; this.paintDraft(); } })]).then(() => undefined);
    }
    if ((ONE.has(tool) && bim.rdraft.length >= 1) || (TWO.has(tool) && bim.rdraft.length >= 2)) await this.finish();
  }

  private async play(id: string): Promise<void> {
    const data = await buffer(docUrl(bim.docId, `review/voice/${encodeURIComponent(id)}`));
    if (!data) return;
    const v = ((bim.review?.voice ?? []) as Json[]).find((x) => x.id === id);
    if (this.audio) { this.audio.pause(); URL.revokeObjectURL(this.audio.src); }
    this.audio = new Audio(URL.createObjectURL(new Blob([data], { type: String(v?.mime ?? 'audio/webm') })));
    void this.audio.play().catch((err) => toast(String(err), 'error'));
  }

  async finish(): Promise<void> {
    if (this.ending) return;
    this.ending = true;
    try { await this.pending; } finally { this.ending = false; }
    const tool = bim.rtool;
    const near = 2.5 * this.zoom.pixel();
    const pts = bim.rdraft.filter((p, i, all) => !i || tool === 'mark:ink' || Math.hypot(p[0] - all[i - 1][0], p[1] - all[i - 1][1]) > near);
    bim.rdraft = [];
    this.hover = null;
    this.paintDraft();
    if (!tool || !pts.length) return;
    const base = { set: bim.rset, page: bim.rpage };
    if (tool === 'calibrate') {
      if (pts.length < 2) return;
      await bim.reviewCall('POST', `sets/${encodeURIComponent(bim.rset)}/pages/${bim.rpage}/calibrate`, { points: pts.slice(0, 2), distance: ropts.distance, all_pages: ropts.all });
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
      await bim.reviewCall('POST', `sets/${encodeURIComponent(bim.rset)}/pages/${bim.rpage}/scale-region`, { box: pts.slice(0, 2), scale: ropts.region, name: ropts.regionName });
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
    } else if (tool.startsWith('mark:')) {
      const kind = tool.slice(5);
      const need = kind === 'area' || kind === 'polygon' ? 3 : kind === 'polyline' || kind === 'ink' ? 2 : 1;
      if (pts.length < need) { toast(t(need === 3 ? 'This markup needs three points or more; finish with Enter or a double-click.' : 'This markup needs two points or more.'), 'info'); return; }
      await bim.reviewCall('POST', 'marks', { ...base, kind, pts, colour: ropts.colour, text: kind === 'stamp' ? ropts.stamp : ropts.text, link: kind === 'callout' ? { set: bim.rset, page: ropts.link || bim.rpage } : undefined,
        url: kind === 'link' ? ropts.url : undefined, image: kind === 'image' ? ropts.image : undefined });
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
