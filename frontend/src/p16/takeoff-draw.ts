import '../styles/takeoff.css';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { docUrl, req } from '../u8/net';
import { svg, takeColour, unitWord } from './review-over';
import { reviewView, ropts } from './review-view';
import { bim, type Json } from './store';

const start = { trade: '', storey: '', zone: '', gives: '', width: '', sides: '1', times: 1, drop: '', drops: 1, pack: 0, unit: '', colour: '', pattern: '', depth: '', slope: '',
  rect: false, all: false, axis: '', distance: '1000', addTo: '' };
export const topts = { ...start };
bim.onSwitch(() => Object.assign(topts, start));

const MINE = new Set(['length', 'area', 'count', 'hole', 'calibrate']);
const LEAST: Record<string, number> = { length: 2, area: 3, hole: 3, count: 1, calibrate: 2 };

export function scalesHere(pts: number[][]): [number, number] | null {
  const pg = bim.reviewPage();
  if (!pg) return null;
  const at = ((pg.regions ?? []) as Json[]).find((g) => { const [x0, y0, x1, y1] = g.box as number[]; return pts.every((p) => p[0] >= x0 && p[0] <= x1 && p[1] >= y0 && p[1] <= y1); });
  if (at) return [Number(at.scale), Number(at.scale)];
  const xy = pg.scale_xy as Json | undefined;
  if (xy && xy.base === pg.scale && xy.said === pg.calibrated) return [Number(xy.x), Number(xy.y)];
  return pg.scale ? [Number(pg.scale), Number(pg.scale)] : null;
}

export function straight(a: number[], p: number[]): number[] {
  const turn = Math.round(Math.atan2(p[1] - a[1], p[0] - a[0]) / (Math.PI / 4)) * (Math.PI / 4);
  const [c, s] = [Math.cos(turn), Math.sin(turn)];
  const along = (p[0] - a[0]) * c + (p[1] - a[1]) * s;
  return [a[0] + along * c, a[1] + along * s];
}

export function soFar(tool: string, pts: number[][], k: [number, number] | null): string {
  if (tool === 'count') return `${pts.length}`;
  if (!k || pts.length < 2) return '';
  const feet = (bim.review?.takeoff as Json | undefined)?.units === 'imperial';
  const real = pts.map((p) => [(p[0] * k[0]) / 1000, (p[1] * k[1]) / 1000]);
  let len = 0, area = 0;
  real.forEach((p, i) => {
    const n = real[(i + 1) % real.length];
    if (i < real.length - 1) len += Math.hypot(n[0] - p[0], n[1] - p[1]);
    area += p[0] * n[1] - n[0] * p[1];
  });
  return (tool === 'area' || tool === 'hole') && pts.length > 2 ? `${(Math.abs(area) / 2 / (feet ? 0.3048 ** 2 : 1)).toFixed(2)} ${unitWord(feet ? 'ft2' : 'm2')}` : `${(len / (feet ? 0.3048 : 1)).toFixed(2)} ${feet ? 'ft' : 'm'}`;
}

export function given(): Json {
  const text = (v: string): string | undefined => v.trim() || undefined;
  return { unit_cost: ropts.unit_cost || undefined, labour: ropts.labour || undefined, waste: ropts.waste || undefined, assembly: ropts.assembly || undefined, formulas: ropts.recipe ?? undefined,
    trade: text(topts.trade), storey: text(topts.storey), zone: text(topts.zone), depth: text(topts.depth), slope: text(topts.slope), width: text(topts.width), drop: text(topts.drop),
    drops: topts.drop.trim() ? topts.drops : undefined, times: topts.times === 1 ? undefined : topts.times, pack: topts.pack || undefined, unit: text(topts.unit), colour: text(topts.colour), pattern: text(topts.pattern) };
}

class TakeDraw {
  private pts: number[][] = [];
  private undone: number[][] = [];
  private dropped: number[][] = [];
  private hover: number[] | null = null;
  private layer: SVGGElement | null = null;
  private place = '';
  private waiting: Promise<void> = Promise.resolve();
  private busy = false;
  private warned = '';

  attach(): void {
    if (this.layer || !reviewView.box) return;
    const host = reviewView.box.querySelector('svg.bim-page-svg') as SVGSVGElement;
    this.layer = svg('g', { class: 'take-draft' });
    host.appendChild(this.layer);
    reviewView.box.addEventListener('click', (e) => this.click(e), true);
    reviewView.box.addEventListener('dblclick', (e) => { if (this.on(e)) { e.stopPropagation(); e.preventDefault(); void this.finish(); } }, true);
    reviewView.box.addEventListener('pointermove', (e) => { if (MINE.has(bim.rtool) && this.pts.length) { this.hover = this.at(e); if (e.shiftKey) this.hover = straight(this.pts[this.pts.length - 1], this.hover); this.paint(); } });
    window.addEventListener('keydown', (e) => this.key(e), true);
  }

  sync(): void {
    this.attach();
    const now = `${bim.docId}|${bim.rset}|${bim.rpage}|${bim.rtool}`;
    if (now !== this.place) {
      this.place = now;
      this.pts = []; this.undone = []; this.dropped = []; this.hover = null;
      if (bim.rtool !== 'count') topts.addTo = '';
      if (['length', 'area'].includes(bim.rtool) && bim.reviewPage() && !scalesHere([[-1, -1]]) && this.warned !== `${bim.rset}|${bim.rpage}`) {
        this.warned = `${bim.rset}|${bim.rpage}`;
        toast(t('This sheet has no scale yet. Set it under Scale, or what you measure stays out of the total.'), 'info');
      }
    }
    this.paint();
  }

  private on(e: Event): boolean { return MINE.has(bim.rtool) && !bim.rcompare && !!(e.target as Element).closest('svg.bim-page-svg') && !(e.target as Element).closest('.rv-handles'); }

  private at(e: MouseEvent): number[] {
    const pg = bim.reviewPage(), r = (reviewView.box.querySelector('svg.bim-page-svg') as SVGSVGElement).getBoundingClientRect();
    return [((e.clientX - r.left) / r.width) * Number(pg?.w ?? 1), ((e.clientY - r.top) / r.height) * Number(pg?.h ?? 1)];
  }

  private click(e: MouseEvent): void {
    if (!this.on(e) || e.button !== 0) return;
    e.stopPropagation();
    if (reviewView.zoom.panned || e.detail > 1) return;
    const p = this.at(e), px = reviewView.zoom.pixel(), first = this.pts[0], tool = bim.rtool;
    if ((tool === 'area' || tool === 'hole') && this.pts.length > 2 && Math.hypot(p[0] - first[0], p[1] - first[1]) < 9 * px) { void this.finish(); return; }
    const last = this.pts[this.pts.length - 1];
    const raw = e.shiftKey && last ? straight(last, p) : p;
    this.pts.push(raw);
    this.undone = []; this.dropped = [];
    if (ropts.snap && tool !== 'count') this.waiting = Promise.all([this.waiting, this.snapped(p, px).then((s) => { const i = this.pts.indexOf(raw); if (i >= 0) { this.pts[i] = e.shiftKey && i ? straight(this.pts[i - 1], s) : s; this.paint(); } })]).then(() => undefined);
    this.paint();
    if (this.pts.length === 2 && (tool === 'calibrate' || (topts.rect && (tool === 'area' || tool === 'hole')))) void this.finish();
  }

  private async snapped(p: number[], px: number): Promise<number[]> {
    try {
      const r = await req<{ snap: { at: number[] } | null }>('GET', docUrl(bim.docId, `review/sets/${encodeURIComponent(bim.rset)}/pages/${bim.rpage}/snap?x=${p[0].toFixed(3)}&y=${p[1].toFixed(3)}&r=${Math.max(0.02, 9 * px).toFixed(3)}`));
      return r.snap ? r.snap.at : p;
    } catch { return p; }
  }

  private key(e: KeyboardEvent): void {
    if (!MINE.has(bim.rtool) || !reviewView.box || reviewView.box.classList.contains('is-off') || (e.target as Element | null)?.closest?.('input,textarea,select,[contenteditable]')) return;
    const mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
    const take = (): void => { e.preventDefault(); e.stopImmediatePropagation(); this.paint(); };
    if (((mod && k === 'z' && !e.shiftKey) || k === 'backspace' || k === 'delete') && this.pts.length) { this.undone.push(this.pts.pop() as number[]); take(); }
    else if (mod && (k === 'y' || (k === 'z' && e.shiftKey)) && this.undone.length) { this.pts.push(this.undone.pop() as number[]); take(); }
    else if ((k === 'enter' || (k === 'escape' && bim.rtool === 'count')) && this.pts.length) { take(); void this.finish(); }
    else if (k === 'escape' && this.pts.length) { this.drop(); take(); }
    else if (mod && (k === 'z' || k === 'y') && this.dropped.length) { this.bringBack(); take(); }
    else if (k === 'r' && !mod && !e.altKey && !this.pts.length && (bim.rtool === 'area' || bim.rtool === 'hole')) { topts.rect = !topts.rect; take(); bim.emit(); }
  }

  /** Escape takes the points back, and Undo brings them again as long as nothing else was started. */
  private drop(): void {
    this.dropped = this.pts;
    this.pts = []; this.undone = [];
    if (this.dropped.length > 2) toast(t('The points were taken back.'), 'info', { actions: [{ label: t('Bring them back'), run: () => { this.bringBack(); this.paint(); } }] });
  }

  private bringBack(): void {
    if (!this.dropped.length || this.pts.length) return;
    this.pts = this.dropped;
    this.dropped = [];
  }

  private shape(pts: number[][]): number[][] {
    const [a, b] = pts;
    return topts.rect && pts.length === 2 && (bim.rtool === 'area' || bim.rtool === 'hole') ? [[a[0], a[1]], [b[0], a[1]], [b[0], b[1]], [a[0], b[1]]] : pts;
  }

  private paint(): void {
    if (!this.layer) return;
    const tool = bim.rtool;
    if (!MINE.has(tool) || !this.pts.length || bim.rcompare) { if (this.layer.childNodes.length) this.layer.replaceChildren(); return; }
    const px = reviewView.zoom.pixel(), kids: SVGElement[] = [], filled = tool === 'area' || tool === 'hole';
    const pts = this.shape(this.hover && tool !== 'count' ? [...this.pts, this.hover] : this.pts);
    this.layer.style.setProperty('--rv-ink', topts.colour ? `var(--take-${topts.colour})` : takeColour(ropts.name));
    if (tool !== 'count') kids.push(svg(filled ? 'polygon' : 'polyline', { points: pts.map((p) => p.join(',')).join(' '), class: `take-draft-line${filled ? ' is-fill' : ''}` }));
    for (const p of this.pts) kids.push(svg('circle', { cx: p[0], cy: p[1], r: (tool === 'count' ? 6 : 3.5) * px, class: 'take-draft-dot' }));
    if (filled && this.pts.length > 2) kids.push(svg('circle', { cx: this.pts[0][0], cy: this.pts[0][1], r: 9 * px, class: 'take-draft-first' }));
    const said = tool === 'calibrate' ? '' : soFar(tool, pts, scalesHere(pts)), at = this.hover ?? this.pts[this.pts.length - 1];
    if (said) { const n = svg('text', { x: at[0] + 14 * px, y: at[1] - 10 * px, class: 'take-draft-said' }); n.textContent = said; kids.push(n); }
    this.layer.replaceChildren(...kids);
  }

  async finish(): Promise<void> {
    if (this.busy) return;
    this.busy = true;
    try {
      await this.waiting;
      const tool = bim.rtool, place = this.place, near = 2.5 * reviewView.zoom.pixel();
      const pts = this.shape(this.pts).filter((p, i, all) => !i || Math.hypot(p[0] - all[i - 1][0], p[1] - all[i - 1][1]) > near);
      if (!MINE.has(tool) || !pts.length) return;
      if (pts.length < LEAST[tool]) { toast(t(LEAST[tool] === 3 ? 'An area needs three points or more.' : 'A length needs two points or more.'), 'info'); return; }
      if (!(await this.send(tool, pts))) return;
      if (place === this.place) { this.pts = []; this.undone = []; this.hover = null; }
      this.paint();
      if (tool === 'hole' || tool === 'calibrate') bim.setTool('');
    } finally { this.busy = false; }
  }

  private async send(tool: string, pts: number[][]): Promise<unknown> {
    const enc = encodeURIComponent;
    if (tool === 'calibrate') {
      const pages = topts.all ? ((bim.reviewSet()?.pages ?? []) as Json[]).map((p) => p.n) : [bim.rpage];
      return bim.reviewCall('POST', 'takeoff/scale', { set: bim.rset, pages, points: pts.slice(0, 2), distance: topts.distance, axis: topts.axis });
    }
    if (tool === 'hole') {
      const it = bim.rsel?.kind === 'item' ? bim.selected() : undefined;
      if (!it || it.kind !== 'area') { toast(t('Pick a measured area first, then click three points or more of the cut-out inside it.'), 'info'); return null; }
      return bim.reviewCall('PATCH', `takeoff/items/${enc(String(it.id))}`, { holes: [...((it.holes ?? []) as number[][][]), pts] });
    }
    const old = tool === 'count' && topts.addTo ? ((bim.review?.takeoff?.items ?? []) as Json[]).find((x) => x.id === topts.addTo) : undefined;
    if (old) {
      const r = await bim.reviewCall('PATCH', `takeoff/items/${enc(String(old.id))}`, { pts: [...(old.pts as number[][]), ...pts] });
      if (r) { bim.setTool(''); bim.select({ kind: 'item', id: String(old.id) }); }
      return r;
    }
    const gives = tool === 'length' && (topts.gives === 'area' || topts.gives === 'volume') ? { gives: topts.gives, sides: Number(topts.sides) } : tool === 'area' && topts.gives && topts.gives !== 'length' ? { gives: topts.gives } : {};
    return bim.reviewCall('POST', 'takeoff/items', { set: bim.rset, page: bim.rpage, kind: tool, pts, name: ropts.name, ...given(), ...gives });
  }
}

export const takeDraw = new TakeDraw();

let inks: CSSStyleSheet | null = null;
let said = '';

export const inkOf = (r: Json, names?: string[]): string => (/^[1-8]$/.test(String(r.colour ?? '')) ? `var(--take-${r.colour})` : takeColour(String(r.name), names));

function patterns(): void {
  if (document.querySelector('.take-defs')) return;
  const host = svg('svg', { class: 'take-defs', 'aria-hidden': 'true' }), defs = svg('defs', {});
  for (let i = 1; i <= 8; i++) for (const [name, d] of [['lines', 'M -1 1 l 2 -2 M 0 4 l 4 -4 M 3 5 l 2 -2'], ['cross', 'M -1 1 l 2 -2 M 0 4 l 4 -4 M 3 5 l 2 -2 M -1 3 l 2 2 M 0 0 l 4 4 M 3 -1 l 2 2']]) {
    const p = svg('pattern', { id: `take-${name}-${i}`, width: 4, height: 4, patternUnits: 'userSpaceOnUse' });
    const line = svg('path', { d, class: 'take-pattern' });
    line.style.setProperty('--rv-ink', `var(--take-${i})`);
    p.append(line);
    defs.append(p);
  }
  host.append(defs);
  document.body.append(host);
}

export function paintInks(): void {
  const rules: string[] = [];
  for (const r of (bim.review?.takeoff?.items ?? []) as Json[]) {
    if (r.source === 'model' || (!r.colour && !r.pattern)) continue;
    const at = `.rv-item[data-item="${CSS.escape(String(r.id))}"]`, ink = inkOf(r), n = ink.replace(/\D/g, '');
    rules.push(`${at}{--rv-ink:${ink} !important}`);
    if (r.pattern === 'outline') rules.push(`${at} .rv-take-fill{fill:none}`);
    else if (r.pattern === 'lines' || r.pattern === 'cross') rules.push(`${at} .rv-take-fill{fill:url("#take-${r.pattern}-${n}");fill-opacity:1}`);
  }
  const now = rules.join('');
  if (now === said) return;
  said = now;
  if (now) patterns();
  if (!inks) { inks = new CSSStyleSheet(); document.adoptedStyleSheets = [...document.adoptedStyleSheets, inks]; }
  inks.replaceSync(now);
}
