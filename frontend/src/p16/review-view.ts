import { buffer, docUrl } from '../u8/net';
import { el, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { bim, type Json } from './store';

const NS = 'http://www.w3.org/2000/svg';
const TWO = new Set(['calibrate', 'symbol', 'mark:cloud', 'mark:rect', 'mark:highlight', 'mark:line', 'mark:arrow', 'mark:callout', 'mark:ellipse', 'mark:dimension', 'mark:textbox', 'mark:link', 'mark:image']);
const ONE = new Set(['mark:text', 'mark:stamp', 'punch', 'voice']);
const DONE = new Set(['Completed', 'Cancelled', 'Rejected']);
const COLOUR: Record<string, string> = { red: 'var(--bim-clash)', green: 'var(--bim-added)', amber: 'var(--bim-changed)', blue: 'var(--bim-select)' };

export const ropts = { text: '', stamp: 'Approved', colour: 'red', name: 'Item', unit_cost: 0, labour: 0, waste: 0, distance: 1000, all: true, link: 0, punch: '', assignee: '', url: '', image: '', priority: 'Normal',
  voice: null as null | { data: string; mime: string; seconds: number } };

function svg<K extends keyof SVGElementTagNameMap>(tag: K, attrs: Record<string, string | number>): SVGElementTagNameMap[K] {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
  return n;
}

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
  private draft!: SVGGElement;
  private note!: HTMLElement;
  private key = '';
  private url = '';
  private seq = 0;
  private size: [number, number] = [420, 297];
  private hover: number[] | null = null;
  private inking = false;
  private audio: HTMLAudioElement | null = null;

  mount(stage: HTMLElement): void {
    this.box = el('<div class="bim-page is-off" aria-label="Sheet review"><div class="bim-page-frame"><img class="bim-page-img" alt=""><svg class="bim-page-svg" xmlns="http://www.w3.org/2000/svg"><g class="rv-marks"></g><g class="rv-draft"></g></svg></div><span class="bim-sheet-note"></span></div>');
    this.frame = this.box.querySelector('.bim-page-frame') as HTMLElement;
    this.img = this.box.querySelector('img') as HTMLImageElement;
    this.svgEl = this.box.querySelector('svg') as SVGSVGElement;
    this.marks = this.svgEl.querySelector('.rv-marks') as SVGGElement;
    this.draft = this.svgEl.querySelector('.rv-draft') as SVGGElement;
    this.note = this.box.querySelector('.bim-sheet-note') as HTMLElement;
    stage.appendChild(this.box);
    new ResizeObserver(() => this.fit()).observe(this.box);
    this.svgEl.addEventListener('click', (e) => this.click(e));
    this.svgEl.addEventListener('dblclick', (e) => { e.preventDefault(); void this.finish(); });
    this.svgEl.addEventListener('pointermove', (e) => {
      if (this.inking) {
        const p = this.at(e), last = bim.rdraft[bim.rdraft.length - 1];
        if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) > 0.8) { bim.rdraft = [...bim.rdraft, p]; this.paintDraft(); }
      } else if (bim.rtool && bim.rdraft.length) { this.hover = this.at(e); this.paintDraft(); }
    });
    this.svgEl.addEventListener('pointerdown', (e) => {
      if (bim.rtool !== 'mark:ink' || bim.rcompare || e.button !== 0) return;
      this.inking = true;
      this.svgEl.setPointerCapture(e.pointerId);
      bim.rdraft = [this.at(e)];
    });
    this.svgEl.addEventListener('pointerup', () => { if (this.inking) { this.inking = false; void this.finish(); } });
    document.addEventListener('keydown', (e) => {
      if (this.box.classList.contains('is-off') || !bim.rtool) return;
      if (e.key === 'Escape') { bim.setTool(''); e.preventDefault(); }
      else if (e.key === 'Enter') { void this.finish(); e.preventDefault(); }
    });
  }

  show(on: boolean): void { setClass(this.box, 'is-off', !on); if (on) this.fit(); }

  private fit(): void {
    const r = this.box.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const pad = 16;
    const [w, h] = this.size;
    const k = Math.min((r.width - 2 * pad) / w, (r.height - 2 * pad) / h);
    const fw = Math.max(1, Math.floor(w * k)), fh = Math.max(1, Math.floor(h * k));
    if (this.frame.style.width !== `${fw}px`) this.frame.style.width = `${fw}px`;
    if (this.frame.style.height !== `${fh}px`) this.frame.style.height = `${fh}px`;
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
    const tail = cmp ? `review/compare.png?a_set=${encodeURIComponent(cmp.a_set)}&a_page=${cmp.a_page}&b_set=${encodeURIComponent(cmp.b_set)}&b_page=${cmp.b_page}` : `review/sets/${encodeURIComponent(bim.rset)}/pages/${bim.rpage}.png?dpi=110`;
    const key = `${bim.docId}|${tail}`;
    this.paintMarks();
    this.paintDraft();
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
  }

  private stroke(c: string): string { return COLOUR[c] ?? COLOUR.red; }

  private markNode(m: Json): SVGElement {
    const p = m.pts as number[][];
    const col = this.stroke(String(m.colour));
    const g = svg('g', { class: `rv-mark rv-${m.kind}` });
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
        const w = Math.max(30, String(m.text).length * 2.4 + 6);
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

  private itemNode(it: Json): SVGElement {
    const p = (it.pts ?? []) as number[][];
    const g = svg('g', { class: `rv-item rv-${it.kind}` });
    if (it.kind === 'length') g.append(svg('polyline', { points: p.map((q) => q.join(',')).join(' '), class: 'rv-take' }));
    else if (it.kind === 'area') g.append(svg('polygon', { points: p.map((q) => q.join(',')).join(' '), class: 'rv-take rv-take-fill' }));
    else for (const q of p) g.append(svg('circle', { cx: q[0], cy: q[1], r: 2.2, class: 'rv-take-dot' }));
    if (p.length) {
      const tx = svg('text', { x: p[0][0] + 2, y: p[0][1] - 2, class: 'rv-label' });
      tx.textContent = `${it.name}${it.quantity != null ? ` ${Number(it.quantity).toFixed(it.unit === 'each' ? 0 : 2)} ${it.unit}` : ''}`;
      g.append(tx);
    }
    return g;
  }

  private paintDraft(): void {
    const d = bim.rdraft;
    const pts = this.hover && d.length ? [...d, this.hover] : d;
    const kids: SVGElement[] = [];
    if (pts.length) {
      kids.push(svg('polyline', { points: pts.map((q) => q.join(',')).join(' '), class: 'rv-draft-line' }));
      for (const q of d) kids.push(svg('circle', { cx: q[0], cy: q[1], r: 1.2, class: 'rv-draft-dot' }));
    }
    this.draft.replaceChildren(...kids);
  }

  private click(e: MouseEvent): void {
    const target = e.target as Element;
    const link = target.closest<SVGElement>('[data-link]')?.dataset.link;
    const voice = target.closest<SVGElement>('[data-voice]')?.dataset.voice;
    const url = target.closest<SVGElement>('[data-url]')?.dataset.url;
    if (!bim.rtool) {
      if (link) { const [s, p] = link.split('|'); bim.setPage(s, Number(p)); }
      else if (voice) void this.play(voice);
      else if (url) window.open(url, '_blank', 'noopener');
      return;
    }
    if (bim.rcompare || bim.rtool === 'mark:ink') return;
    const p = this.at(e);
    bim.rdraft = [...bim.rdraft, p];
    const tool = bim.rtool;
    if ((ONE.has(tool) && bim.rdraft.length >= 1) || (TWO.has(tool) && bim.rdraft.length >= 2)) void this.finish();
    else this.paintDraft();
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
    const tool = bim.rtool;
    const pts = bim.rdraft;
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
      await bim.reviewCall('POST', 'takeoff/items', { ...base, kind: tool, pts, name: ropts.name, unit_cost: ropts.unit_cost, labour: ropts.labour, waste: ropts.waste });
    } else if (tool === 'symbol') {
      const r = await bim.reviewCall<Json>('POST', 'takeoff/count', { ...base, box: [...pts[0], ...pts[1]], name: ropts.name });
      if (r) toast(`${(r.result as Json).count} ${t('found in the set')}`, 'info');
      bim.setTool('');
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
      await bim.reviewCall('POST', 'voice', { ...base, at: pts[0], ...ropts.voice });
      ropts.voice = null;
      bim.setTool('');
    }
  }
}

export const reviewView = new ReviewView();
