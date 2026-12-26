import { el, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { docUrl, req, text } from '../u8/net';
import { PageZoom } from './review-zoom';
import { bim, type Json } from './store';

type P = [number, number];
type DeskTool = '' | 'dim' | 'row' | 'angle' | 'text' | 'tag' | 'level' | 'line' | 'section' | 'elevation' | 'callout' | 'cloud';
interface Pt { view: P; paper: P; ref: Json | null; label: string }
interface Hot { kind: 'note' | 'mark' | 'call' | 'view' | 'cloud'; view: string; id: string; part?: string }

const TOOLS: ReadonlyArray<readonly [DeskTool, string, string]> = [
  ['dim', 'Dimension', 'Click two points or more, then Enter or a click beside them places the line.'],
  ['row', 'Dimension a row', 'Draw a line across walls: two clicks. Every wall face it crosses is dimensioned.'],
  ['angle', 'Angle', 'Click a point on one side, the corner, then a point on the other side.'],
  ['text', 'Note', 'Type the text above, click what the note points to, then where the text goes. Enter places it.'],
  ['tag', 'Tag', 'Click an element, then where its tag goes.'],
  ['level', 'Level', 'Click the point whose height to show.'],
  ['line', 'Detail line', 'Click the points of the line. Enter finishes.'],
  ['section', 'Section', 'On a plan, click where the section line starts and ends; it looks to the left.'],
  ['elevation', 'Elevation', 'On a plan, click where you stand, then what you look at.'],
  ['callout', 'Callout', 'Click two corners of the part to enlarge.'],
  ['cloud', 'Revision cloud', 'Click two corners round what changed. The cloud belongs to the newest revision of the sheet.'],
];
const NEED: Record<DeskTool, number> = { '': 0, dim: 99, row: 2, angle: 3, text: 2, tag: 2, level: 2, line: 99, section: 2, elevation: 2, callout: 2, cloud: 2 };
const NS = 'http://www.w3.org/2000/svg';
const enc = encodeURIComponent;
const make = (tag: string, a: Record<string, string>): SVGElement => { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(a)) n.setAttribute(k, v); return n; };

class SheetDesk {
  private box!: HTMLElement;
  private frame!: HTMLElement;
  private art!: SVGSVGElement;
  private marks!: SVGElement;
  private draft!: SVGElement;
  private bar!: HTMLElement;
  private hint!: HTMLElement;
  private word!: HTMLInputElement;
  private zoom!: PageZoom;
  private map: Json | null = null;
  private size: [number, number] = [841, 594];
  private seq = 0;
  private snapSeq = 0;
  private tool: DeskTool = '';
  private view = '';
  private pts: Pt[] = [];
  private hover: Pt | null = null;
  private last = 0;
  private drag: { hot: Hot; from: P; now: P; base: P } | null = null;
  picked: Hot | null = null;
  what = 'mark';
  scale = 20;

  mount(box: HTMLElement, img: HTMLElement): void {
    this.box = box;
    this.frame = el('<div class="bim-desk-frame"></div>');
    this.art = make('svg', { class: 'bim-desk-art' }) as SVGSVGElement;
    this.marks = make('g', {});
    this.draft = make('g', { class: 'bim-desk-draft' });
    this.art.append(this.marks, this.draft);
    this.frame.append(img, this.art as unknown as HTMLElement);
    const pan = el('<div class="bim-desk-pan"></div>');
    pan.append(this.frame);
    box.prepend(pan);
    this.bar = el('<div class="bim-desk-bar"></div>');
    for (const [id, label] of TOOLS) {
      const b = el<HTMLButtonElement>('<button class="bim-tab" type="button"></button>');
      b.dataset.t = id;
      setText(b, t(label));
      b.addEventListener('click', () => this.set(id));
      this.bar.append(b);
    }
    const fit = el<HTMLButtonElement>('<button class="bim-btn" type="button"></button>');
    setText(fit, t('Fit'));
    fit.addEventListener('click', () => this.zoom.fit());
    this.word = el<HTMLInputElement>('<input class="cv-input bim-desk-word is-gone" type="text" spellcheck="false" autocomplete="off">');
    this.word.placeholder = t('Text of the note');
    this.word.setAttribute('aria-label', t('Text of the note'));
    this.bar.append(fit, this.word);
    this.hint = el('<p class="bim-desk-hint is-gone" role="status"></p>');
    box.append(this.bar, this.hint);
    this.zoom = new PageZoom(pan, this.frame, () => this.size, () => !this.tool && !this.drag, () => undefined);
    new ResizeObserver(() => this.zoom.apply()).observe(pan);
    this.art.addEventListener('pointerdown', (e) => this.down(e));
    this.art.addEventListener('pointermove', (e) => this.move(e));
    this.art.addEventListener('pointerup', (e) => this.up(e));
    this.art.addEventListener('click', (e) => void this.click(e));
    document.addEventListener('keydown', (e) => this.key(e), true);
    this.word.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Enter') { e.preventDefault(); void this.finish(); }
      else if (e.key === 'Escape') { e.preventDefault(); if (this.pts.length) { this.pts = []; this.view = ''; this.paintDraft(); } else this.set(this.tool); }
    });
    this.art.addEventListener('mousedown', (e) => { if (this.tool === 'text') { e.preventDefault(); this.word.focus({ preventScroll: true }); } });
    bim.onSwitch(() => {
      if (this.tool) this.set(this.tool);
      this.word.value = '';
      this.picked = null;
      this.map = null;
      this.paint();
    });
  }

  private say(text: string, bad = false): void { setText(this.hint, text); setClass(this.hint, 'is-bad', bad); }

  set(id: DeskTool): void {
    this.tool = this.tool === id ? '' : id;
    this.pts = [];
    this.hover = null;
    this.view = '';
    for (const b of this.bar.querySelectorAll<HTMLElement>('[data-t]')) setClass(b, 'is-on', b.dataset.t === this.tool);
    setClass(this.hint, 'is-gone', !this.tool);
    setClass(this.word, 'is-gone', this.tool !== 'text');
    this.say(t(TOOLS.find(([x]) => x === this.tool)?.[2] ?? ''));
    setClass(this.frame, 'is-drawing', !!this.tool);
    if (this.tool === 'text') this.word.focus({ preventScroll: true });
    else if (document.activeElement === this.word) this.word.blur();
    this.paint();
  }

  async load(sheet: string): Promise<void> {
    const seq = ++this.seq;
    const m = sheet ? await req<Json>('GET', docUrl(bim.docId, `sheets/sheets/${enc(sheet)}/map`)).catch(() => null) : null;
    if (seq !== this.seq) return;
    this.map = m;
    if (m) {
      const [w, h] = m.paper as number[];
      if (w !== this.size[0] || h !== this.size[1]) { this.size = [w, h]; this.zoom.fit(); }
      this.art.setAttribute('viewBox', `0 0 ${w} ${h}`);
      this.zoom.apply();
    }
    this.paint();
  }

  private at(e: MouseEvent): P {
    const r = this.art.getBoundingClientRect();
    return [((e.clientX - r.left) / r.width) * this.size[0], this.size[1] - ((e.clientY - r.top) / r.height) * this.size[1]];
  }

  private y(v: number): number { return this.size[1] - v; }
  private rec(id: string): Json | undefined { return ((this.map?.views ?? []) as Json[]).find((v) => v.view === id); }
  private clouds(): Json[] { return (this.map?.clouds ?? []) as Json[]; }
  private under(p: P): Json | undefined {
    let best: Json | undefined, bd = 60;
    for (const v of (this.map?.views ?? []) as Json[]) {
      if (!['plan', 'section', 'elevation', 'axon'].includes(String(v.type))) continue;
      const r = v.rect as number[];
      const d = Math.hypot(Math.max(r[0] - p[0], 0, p[0] - r[2]), Math.max(r[1] - p[1], 0, p[1] - r[3]));
      if (d < bd || (d === 0 && bd === 0)) { bd = d; best = v; }
    }
    return best;
  }
  private toView(v: Json, p: P): P { return [(p[0] - v.base[0]) * v.scale + v.origin[0], (p[1] - v.base[1]) * v.scale + v.origin[1]]; }
  private toPaper(v: Json, p: number[]): P { return [(p[0] - v.origin[0]) / v.scale + v.base[0], (p[1] - v.origin[1]) / v.scale + v.base[1]]; }

  private async cloud(a: P, b: P): Promise<void> {
    const box = [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
    const v = ((this.map?.views ?? []) as Json[]).find((x) => { const r = x.rect as number[]; return box[0] >= r[0] && box[1] >= r[1] && box[2] <= r[2] && box[3] <= r[3]; });
    const cloud = v ? { view: v.view, box: [...this.toView(v, [box[0], box[1]]), ...this.toView(v, [box[2], box[3]])] } : { box };
    const r = await bim.sheetCall('PATCH', `sheets/${enc(bim.sheet)}`, { cloud });
    if (!r) this.say(bim.refused, true);
  }

  private async point(p: P): Promise<Pt | null> {
    if (this.tool === 'cloud') return { view: p, paper: p, ref: null, label: '' };
    const v = this.view ? this.rec(this.view) : this.under(p);
    if (!v || !['plan', 'section', 'elevation', 'axon'].includes(String(v.type))) return null;
    const w = this.toView(v, p);
    if (v.type === 'axon') return { view: w, paper: p, ref: { t: 'view', p: w }, label: '' };
    const r = await req<Json>('POST', docUrl(bim.docId, `sheets/views/${enc(String(v.view))}/snap`), { p: w, tol: this.zoom.pixel() * 14 * v.scale }).catch(() => null);
    if (!r) return { view: w, paper: p, ref: { t: 'view', p: w }, label: '' };
    const q2 = r.p as number[];
    return { view: [q2[0], q2[1]], paper: this.toPaper(v, q2), ref: r.ref as Json, label: String(r.label ?? '') };
  }

  private down(e: PointerEvent): void {
    if (this.tool || e.button !== 0) return;
    const h = (e.target as Element).closest<SVGElement>('[data-kind]');
    if (!h) { if (this.picked) { this.picked = null; this.paint(); } return; }
    e.stopPropagation();
    const d = h.dataset;
    const hot: Hot = { kind: d.kind as Hot['kind'], view: d.view ?? '', id: d.id ?? '', part: d.part };
    this.picked = hot;
    const p = this.at(e);
    this.drag = { hot, from: p, now: p, base: [0, 0] };
    this.art.setPointerCapture(e.pointerId);
    this.paint();
  }

  private move(e: PointerEvent): void {
    const p = this.at(e);
    if (this.drag) { this.drag.now = p; this.paintDraft(); return; }
    if (!this.tool) return;
    const now = performance.now();
    this.hover = { view: p, paper: p, ref: null, label: '' };
    this.paintDraft();
    if (now - this.last < 45) return;
    this.last = now;
    const seq = ++this.snapSeq;
    void this.point(p).then((r) => { if (seq === this.snapSeq && r && this.tool) { this.hover = r; this.paintDraft(); } });
  }

  private up(e: PointerEvent): void {
    const d = this.drag;
    this.drag = null;
    if (!d) return;
    if (this.art.hasPointerCapture(e.pointerId)) this.art.releasePointerCapture(e.pointerId);
    const p = this.at(e);
    const dx = p[0] - d.from[0], dy = p[1] - d.from[1];
    if (Math.hypot(dx, dy) < this.zoom.pixel() * 4) { this.paintDraft(); return; }
    void this.drop(d.hot, dx, dy);
  }

  private async drop(h: Hot, dx: number, dy: number): Promise<void> {
    const v = this.rec(h.view);
    if (h.kind === 'cloud') {
      const c = this.clouds().find((x) => x.id === h.id);
      if (!c) return;
      const b = (c.box as number[]).map((x, i) => x + (i % 2 ? dy : dx));
      await bim.sheetCall('PATCH', `sheets/${enc(bim.sheet)}`, { cloud: { id: h.id, box: v ? [...this.toView(v, [b[0], b[1]]), ...this.toView(v, [b[2], b[3]])] : b } });
      return;
    }
    if (!v) return;
    if (h.kind === 'view') { await bim.sheetCall('POST', `sheets/${enc(bim.sheet)}/place`, { view: h.view, at: [v.at[0] + dx, v.at[1] + dy] }); return; }
    if (h.kind === 'note') {
      const n = (v.notes as Json[]).find((x) => x.id === h.id);
      if (!n?.hot) return;
      const to = this.toView(v, [n.hot[0] + dx, n.hot[1] + dy]);
      await bim.sheetCall('PATCH', `views/${enc(h.view)}/notes/${enc(h.id)}`, n.type === 'dim' ? { at: to } : { p: to });
      return;
    }
    if (h.kind === 'call') {
      const c = (v.calls as Json[]).find((x) => x.view === h.id);
      if (!c) return;
      const b = [...(c.box as number[])];
      if (h.part === 'size') { b[2] += dx; b[1] += dy; } else { b[0] += dx; b[2] += dx; b[1] += dy; b[3] += dy; }
      const a = this.toView(v, [b[0], b[1]]), z = this.toView(v, [b[2], b[3]]);
      await bim.sheetCall('PATCH', `views/${enc(h.id)}`, { crop: [...a, ...z] });
      return;
    }
    const m = (v.marks as Json[]).find((x) => x.view === h.id);
    if (!m) return;
    const s = Number(v.scale);
    if (m.type === 'elevation') { await bim.sheetCall('PATCH', `views/${enc(h.id)}`, { mark: this.toView(v, [m.at[0] + dx, m.at[1] + dy]) }); return; }
    const a: P = [m.p0[0], m.p0[1]], z: P = [m.p1[0], m.p1[1]];
    if (h.part === 'depth') {
      const L = Math.hypot(z[0] - a[0], z[1] - a[1]) || 1, n = [-(z[1] - a[1]) / L, (z[0] - a[0]) / L];
      await bim.sheetCall('PATCH', `views/${enc(h.id)}`, { depth: Math.max(100, (Number(m.depth) + dx * n[0] + dy * n[1]) * s) });
      return;
    }
    if (h.part !== 'p1') { a[0] += dx; a[1] += dy; }
    if (h.part !== 'p0') { z[0] += dx; z[1] += dy; }
    await bim.sheetCall('PATCH', `views/${enc(h.id)}`, { p0: this.toView(v, a), p1: this.toView(v, z) });
  }

  private async click(e: MouseEvent): Promise<void> {
    if (!this.tool || this.zoom.panned) return;
    const r = await this.point(this.at(e));
    if (!r) return;
    if (!this.view) this.view = String(this.under(r.paper)?.view ?? this.under(this.at(e))?.view ?? '');
    if (this.tool === 'dim' && this.pts.length >= 2 && (r.ref?.t === 'view' || e.shiftKey)) { this.hover = r; await this.finish(); return; }
    this.pts.push(r);
    if (this.tool === 'text') {
      if (this.pts.length > 2) this.pts = [this.pts[0], r];
      this.paintDraft();
      if (this.pts.length === 2) this.say(this.word.value.trim() ? t('Enter places the note.') : t('Type the text above, then Enter places it.'));
      return;
    }
    if (this.pts.length >= NEED[this.tool]) await this.finish(); else this.paintDraft();
  }

  async finish(): Promise<void> {
    const v = this.rec(this.view), p = this.pts, k = this.tool;
    if (k === 'text') { await this.placeNote(v, p); return; }
    if (k === 'cloud') { this.pts = []; this.view = ''; this.paintDraft(); if (p.length > 1) await this.cloud(p[0].paper, p[1].paper); return; }
    if (!v || !p.length) { this.pts = []; this.view = ''; this.paintDraft(); return; }
    const at = this.hover?.view ?? p[p.length - 1].view;
    const refs = p.map((x) => x.ref);
    const url = `views/${enc(this.view)}`;
    const send = (tail: string, body: Json): Promise<unknown> => bim.sheetCall('POST', `${url}/${tail}`, body).then((r) => { if (!r) this.say(bim.refused, true); return r; });
    this.pts = [];
    this.view = '';
    this.paintDraft();
    if (k === 'dim' && p.length >= 2) await send('notes', { type: 'dim', refs, at });
    else if (k === 'row') await send('notes', { type: 'row', p0: p[0].view, p1: p[1].view, at: p[0].view });
    else if (k === 'angle') await send('notes', { type: 'angle', refs, r: 12 * Number(v.scale) });
    else if (k === 'level') await send('notes', { type: 'level', to: refs[0], p: p[1].view, leader: true });
    else if (k === 'line' && p.length >= 2) await send('notes', { type: 'line', refs });
    else if (k === 'tag') {
      const r = refs[0] ?? {};
      const eid = String(r.e ?? (r.a as unknown[])?.[0] ?? '');
      const near = eid || (await this.elementAt(v, p[0].view));
      if (near) await send('notes', { type: 'tag', e: near, what: this.what, p: p[1].view });
    } else if (k === 'callout') await send('callout', { crop: [...p[0].view, ...p[1].view], scale: this.scale }).then(async (r) => { const id = ((r as Json | null)?.result as Json | undefined)?.id; if (id) await bim.sheetCall('POST', `sheets/${enc(bim.sheet)}/place`, { view: id }); });
    else if ((k === 'section' || k === 'elevation') && v.type === 'plan') {
      const [a, b] = [p[0].view, p[1].view];
      let body: Json = { type: 'section', p0: a, p1: b, scale: v.scale, depth: 20000 };
      if (k === 'elevation') {
        const L = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1, d = [(b[0] - a[0]) / L, (b[1] - a[1]) / L], u = [d[1], -d[0]], w = 6000;
        body = { type: 'elevation', side: 'south', p0: [a[0] - u[0] * w, a[1] - u[1] * w], p1: [a[0] + u[0] * w, a[1] + u[1] * w], depth: Math.max(L * 1.5, 3000), mark: a, scale: v.scale, name: t('Interior elevation') };
      }
      const r = await bim.sheetCall<Json>('POST', 'views', body);
      if (r) await bim.sheetCall('POST', `sheets/${enc(bim.sheet)}/place`, { view: (r.result as Json).id });
    }
  }

  private async placeNote(v: Json | undefined, p: Pt[]): Promise<void> {
    const s = this.word.value.trim();
    if (!v || p.length < 2) { this.say(t('Click what the note points to, then where the text goes.'), true); return; }
    if (!s) { this.say(t('Type the text above, then Enter places it.'), true); return; }
    try {
      await req('POST', docUrl(bim.docId, `sheets/views/${enc(this.view)}/notes`), { type: 'text', s, to: p[0].ref, p: p[1].view, leader: true });
    } catch (e) {
      this.say(e instanceof Error && /command is running/i.test(text(e)) ? t('A command is waiting in the command line. End it with Esc, then press Enter here again.') : text(e), true);
      return;
    }
    this.pts = [];
    this.view = '';
    this.word.value = '';
    this.say(t('Placed. Click for the next note, or Esc to stop.'));
    this.paintDraft();
    bim.schedule(0);
  }

  private async elementAt(v: Json, p: P): Promise<string> {
    const r = await req<Json>('POST', docUrl(bim.docId, `sheets/views/${enc(String(v.view))}/snap`), { p, tol: 1500 }).catch(() => null);
    const ref = (r?.ref ?? {}) as Json;
    return String(ref.e ?? (ref.a as unknown[])?.[0] ?? '');
  }

  async remove(): Promise<void> {
    const h = this.picked;
    if (!h) return;
    this.picked = null;
    if (h.kind === 'cloud') await bim.sheetCall('PATCH', `sheets/${enc(bim.sheet)}`, { cloud_remove: h.id });
    else if (h.kind === 'note') await bim.sheetCall('DELETE', `views/${enc(h.view)}/notes/${enc(h.id)}`);
    else if (h.kind === 'view') await bim.sheetCall('POST', `sheets/${enc(bim.sheet)}/unplace`, { view: h.view });
    else await bim.sheetCall('DELETE', `views/${enc(h.id)}`);
  }

  private key(e: KeyboardEvent): void {
    if (bim.area !== 'sheets' || !this.box.isConnected || this.box.classList.contains('is-off') || (e.target as HTMLElement)?.closest?.('input, textarea, select')) return;
    if (e.key === 'Escape' && (this.tool || this.picked)) { if (this.pts.length) { this.pts = []; this.view = ''; this.paintDraft(); } else if (this.tool) this.set(this.tool); else { this.picked = null; this.paint(); } }
    else if (e.key === 'Enter' && this.pts.length) void this.finish();
    else if (e.key === 'Delete' && this.picked) void this.remove();
    else return;
    e.preventDefault();
    e.stopPropagation();
  }

  private paint(): void {
    const out: SVGElement[] = [];
    const px = 'non-scaling-stroke';
    const same = (k: string, v: string, id: string): boolean => this.picked?.kind === k && this.picked.view === v && this.picked.id === id;
    const rect = (b: number[], cls: string, d: Record<string, string>): SVGElement => make('rect', { class: cls, x: String(b[0]), y: String(this.y(b[3])), width: String(Math.max(0.5, b[2] - b[0])), height: String(Math.max(0.5, b[3] - b[1])), 'vector-effect': px, ...d });
    const dot = (p: number[], d: Record<string, string>): SVGElement => make('circle', { class: 'bim-desk-dot', cx: String(p[0]), cy: String(this.y(p[1])), r: '1.6', 'vector-effect': px, ...d });
    for (const v of (this.map?.views ?? []) as Json[]) {
      const id = String(v.view);
      const r = v.rect as number[];
      out.push(rect([r[0], r[1], r[2], r[1] + 11], `bim-desk-title${same('view', id, '') ? ' is-on' : ''}`, { 'data-kind': 'view', 'data-view': id }));
      if (same('view', id, '')) out.push(rect(r, 'bim-desk-frameline', {}));
      for (const n of v.notes as Json[]) out.push(rect((n.box as number[]).map((x, i) => x + (i < 2 ? -1 : 1)), `bim-desk-hot${same('note', id, String(n.id)) ? ' is-on' : ''}`, { 'data-kind': 'note', 'data-view': id, 'data-id': String(n.id) }));
      for (const c of v.calls as Json[]) {
        const d = { 'data-kind': 'call', 'data-view': id, 'data-id': String(c.view) };
        out.push(rect(c.box as number[], `bim-desk-call${same('call', id, String(c.view)) ? ' is-on' : ''}`, d), dot([c.box[2], c.box[1]], { ...d, 'data-part': 'size' }));
      }
      for (const m of v.marks as Json[]) {
        const d = { 'data-kind': 'mark', 'data-view': id, 'data-id': String(m.view) };
        if (m.type === 'elevation') { out.push(make('circle', { class: `bim-desk-hot${same('mark', id, String(m.view)) ? ' is-on' : ''}`, cx: String(m.at[0]), cy: String(this.y(m.at[1])), r: '6', 'vector-effect': px, ...d })); continue; }
        out.push(make('line', { class: `bim-desk-line${same('mark', id, String(m.view)) ? ' is-on' : ''}`, x1: String(m.p0[0]), y1: String(this.y(m.p0[1])), x2: String(m.p1[0]), y2: String(this.y(m.p1[1])), 'vector-effect': px, ...d }));
        if (same('mark', id, String(m.view))) {
          const L = Math.hypot(m.p1[0] - m.p0[0], m.p1[1] - m.p0[1]) || 1, n = [-(m.p1[1] - m.p0[1]) / L, (m.p1[0] - m.p0[0]) / L], mid = [(m.p0[0] + m.p1[0]) / 2 + n[0] * m.depth, (m.p0[1] + m.p1[1]) / 2 + n[1] * m.depth];
          out.push(dot(m.p0, { ...d, 'data-part': 'p0' }), dot(m.p1, { ...d, 'data-part': 'p1' }), dot(mid, { ...d, 'data-part': 'depth' }));
        }
      }
    }
    for (const c of this.clouds()) out.push(rect(c.box as number[], `bim-desk-call${same('cloud', String(c.view ?? ''), String(c.id)) ? ' is-on' : ''}`, { 'data-kind': 'cloud', 'data-view': String(c.view ?? ''), 'data-id': String(c.id) }));
    this.marks.replaceChildren(...out);
    this.paintDraft();
  }

  private paintDraft(): void {
    const out: SVGElement[] = [];
    const px = 'non-scaling-stroke';
    const line = (a: number[], b: number[], cls = 'bim-desk-ink'): SVGElement => make('line', { class: cls, x1: String(a[0]), y1: String(this.y(a[1])), x2: String(b[0]), y2: String(this.y(b[1])), 'vector-effect': px });
    if (this.drag) {
      const d = this.drag;
      const dx = d.now[0] - d.from[0], dy = d.now[1] - d.from[1];
      const v = this.rec(d.hot.view);
      const n = d.hot.kind === 'note' ? ((v?.notes ?? []) as Json[]).find((x) => x.id === d.hot.id) : undefined;
      const b = (d.hot.kind === 'view' ? v?.rect : d.hot.kind === 'cloud' ? this.clouds().find((x) => x.id === d.hot.id)?.box : n?.box) as number[] | undefined;
      if (b) out.push(make('rect', { class: 'bim-desk-ghost', x: String(b[0] + dx), y: String(this.y(b[3] + dy)), width: String(b[2] - b[0]), height: String(b[3] - b[1]), 'vector-effect': px }));
      else out.push(line(d.from, d.now));
    }
    if (this.tool) {
      const h = this.hover;
      const path = [...this.pts.map((p) => p.paper), ...(h ? [h.paper] : [])];
      if ((this.tool === 'callout' || this.tool === 'cloud') && this.pts.length && h) { const a = this.pts[0].paper; out.push(make('rect', { class: 'bim-desk-ghost', x: String(Math.min(a[0], h.paper[0])), y: String(this.y(Math.max(a[1], h.paper[1]))), width: String(Math.abs(a[0] - h.paper[0])), height: String(Math.abs(a[1] - h.paper[1])), 'vector-effect': px })); }
      else if (this.tool === 'dim' && this.pts.length >= 2 && h) {
        const a = this.pts[0].paper, z = this.pts[this.pts.length - 1].paper;
        const flat = Math.abs(a[1] - z[1]) < 0.02, up = Math.abs(a[0] - z[0]) < 0.02;
        const L = Math.hypot(z[0] - a[0], z[1] - a[1]) || 1, u = flat ? [1, 0] : up ? [0, 1] : [(z[0] - a[0]) / L, (z[1] - a[1]) / L], m = [-u[1], u[0]];
        const k = (h.paper[0] - a[0]) * m[0] + (h.paper[1] - a[1]) * m[1];
        const feet = this.pts.map((p) => { const s = (p.paper[0] - a[0]) * u[0] + (p.paper[1] - a[1]) * u[1]; return [a[0] + u[0] * s + m[0] * k, a[1] + u[1] * s + m[1] * k]; });
        this.pts.forEach((p, i) => out.push(line(p.paper, feet[i], 'bim-desk-ghost')));
        out.push(line(feet[0], feet[feet.length - 1]));
      } else for (let i = 1; i < path.length; i++) out.push(line(path[i - 1], path[i]));
      for (const p of this.pts) out.push(make('circle', { class: 'bim-desk-dot', cx: String(p.paper[0]), cy: String(this.y(p.paper[1])), r: String(this.zoom.pixel() * 3.5), 'vector-effect': px }));
      if (h) {
        const s = this.zoom.pixel() * 5;
        out.push(make('rect', { class: `bim-desk-snap${h.label ? ' is-on' : ''}`, x: String(h.paper[0] - s), y: String(this.y(h.paper[1]) - s), width: String(2 * s), height: String(2 * s), 'vector-effect': px }));
        if (h.label) { const tx = make('text', { class: 'bim-desk-say', x: String(h.paper[0] + 3 * s), y: String(this.y(h.paper[1]) + 3 * s), 'font-size': String(this.zoom.pixel() * 11) }); tx.textContent = t(h.label); out.push(tx); }
      }
    }
    this.draft.replaceChildren(...out);
  }
}

export const desk = new SheetDesk();
