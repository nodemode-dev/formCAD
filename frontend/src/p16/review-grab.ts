import { svg } from './review-over';
import { bim, type Json } from './store';

const FILLED = new Set(['textbox', 'image', 'highlight', 'link', 'stamp']);
const SHAPES = 'line,polyline,polygon,path,rect,ellipse';

export function grabNodes(marks: SVGGElement): SVGElement[] {
  const out: SVGElement[] = [];
  for (const g of marks.querySelectorAll<SVGGElement>(':scope > [data-mark], :scope > [data-item]')) {
    const h = svg('g', { class: 'rv-grab-one' });
    for (const k of ['mark', 'item', 'link', 'url']) if (g.dataset[k] !== undefined) h.dataset[k] = g.dataset[k];
    const inside = [...FILLED].some((k) => g.classList.contains(`rv-${k}`));
    for (const n of g.querySelectorAll<SVGElement>(SHAPES)) {
      const c = n.cloneNode(false) as SVGElement;
      c.setAttribute('class', `rv-grab${inside ? ' is-inside' : ''}`);
      h.append(c);
    }
    for (const n of g.querySelectorAll<SVGCircleElement>('circle')) h.append(svg('circle', { cx: n.cx.baseVal.value, cy: n.cy.baseVal.value, r: n.r.baseVal.value, class: 'rv-grab is-inside' }));
    if (g.dataset.mark !== undefined) for (const n of g.querySelectorAll<SVGTextElement>('.rv-text')) {
      const b = n.getBBox();
      if (b.width) h.append(svg('rect', { x: b.x, y: b.y, width: b.width, height: b.height, class: 'rv-grab is-inside' }));
    }
    out.push(h);
  }
  return out;
}

export class Carry {
  private hold: { kind: 'mark' | 'item'; id: string; x: number; y: number; from: number[]; pointer: number; by: number[] | null } | null = null;

  constructor(private readonly host: SVGSVGElement, private readonly at: (e: MouseEvent) => number[], private readonly page: () => [number, number], private readonly moved: (on: boolean) => void, private readonly repaint: () => void) {
    host.addEventListener('pointerdown', (e) => this.down(e));
    host.addEventListener('pointermove', (e) => this.move(e));
    host.addEventListener('pointerup', (e) => { void this.up(e); });
    host.addEventListener('pointercancel', () => this.stop());
  }

  get busy(): boolean { return !!this.hold?.by; }

  private find(kind: 'mark' | 'item', id: string): Json | undefined {
    return ((kind === 'mark' ? bim.review?.marks : bim.review?.takeoff?.items) as Json[] | undefined)?.find((x) => x.id === id);
  }

  private down(e: PointerEvent): void {
    if (e.button !== 0 || bim.rtool || bim.rcompare || (e.target as Element).closest('[data-h]')) return;
    const n = (e.target as Element).closest<SVGElement>('[data-mark],[data-item]');
    if (!n) return;
    const kind = n.dataset.mark !== undefined ? 'mark' : 'item', id = String(n.dataset.mark ?? n.dataset.item);
    if (kind === 'item' && bim.rsel?.id !== id) return;
    e.stopPropagation();
    this.moved(false);
    this.hold = { kind, id, x: e.clientX, y: e.clientY, from: this.at(e), pointer: e.pointerId, by: null };
  }

  private move(e: PointerEvent): void {
    const h = this.hold;
    if (!h || h.pointer !== e.pointerId) return;
    if (!h.by && Math.hypot(e.clientX - h.x, e.clientY - h.y) < 4) return;
    if (!h.by) { this.host.setPointerCapture(e.pointerId); this.moved(true); }
    const x = this.find(h.kind, h.id);
    const pts = (x?.pts ?? []) as number[][], [w, high] = this.page(), p = this.at(e);
    const keep = (d: number, axis: number, most: number): number => {
      const v = pts.map((q) => q[axis]), lo = Math.min(...v), hi = Math.max(...v);
      return Math.min(Math.max(d, Math.min(0, -lo)), Math.max(0, most - hi));
    };
    h.by = [keep(p[0] - h.from[0], 0, w), keep(p[1] - h.from[1], 1, high)];
    this.shift(h.by);
  }

  private shift(by: number[]): void {
    const h = this.hold;
    if (!h) return;
    for (const n of this.host.querySelectorAll<SVGElement>(`[data-${h.kind}="${CSS.escape(h.id)}"]`)) n.setAttribute('transform', `translate(${by[0]} ${by[1]})`);
    const grips = this.host.querySelector('.rv-handles');
    if (bim.rsel?.id === h.id) grips?.setAttribute('transform', `translate(${by[0]} ${by[1]})`);
  }

  private stop(): void {
    if (!this.hold) return;
    this.hold = null;
    this.host.querySelector('.rv-handles')?.removeAttribute('transform');
    this.repaint();
  }

  private async up(e: PointerEvent): Promise<void> {
    const h = this.hold;
    if (!h || h.pointer !== e.pointerId) return;
    if (!h.by) { this.hold = null; return; }
    const x = this.find(h.kind, h.id), by = h.by;
    const put = (r: number[][]): number[][] => r.map((p) => [p[0] + by[0], p[1] + by[1]]);
    if (x) {
      const body: Json = { pts: put(x.pts as number[][]) };
      if (((x.holes ?? []) as number[][][]).length) body.holes = (x.holes as number[][][]).map(put);
      const r = await bim.reviewCall('PATCH', `${h.kind === 'mark' ? 'marks' : 'takeoff/items'}/${encodeURIComponent(h.id)}`, body);
      if (r) { x.pts = body.pts; if (body.holes) x.holes = body.holes; }
    }
    this.stop();
    bim.select({ kind: h.kind, id: h.id });
  }
}
