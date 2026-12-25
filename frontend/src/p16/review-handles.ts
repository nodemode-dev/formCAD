import { picks, send } from './review-marks';
import { svg } from './review-over';
import { bim, type Json } from './store';

const BOXED = new Set(['cloud', 'rect', 'highlight', 'ellipse', 'textbox', 'image', 'link']);
const OPEN = new Set(['length', 'polyline', 'dimension', 'perimeter']);
const CLOSED = new Set(['area', 'polygon', 'volume']);
const STILL = new Set(['ink', 'stamp', 'text', 'note', 'attachment']);

export type Snapper = (p: number[]) => Promise<number[]>;

export class Handles {
  readonly group = svg('g', { class: 'rv-handles' });
  private live: number[][] | null = null;
  private holes: number[][][] | null = null;
  private drag: { ring: number; i: number; id: number; side?: number[] } | null = null;

  constructor(private readonly host: SVGSVGElement, private readonly at: (e: MouseEvent) => number[], private readonly snap: Snapper) {
    host.appendChild(this.group);
    this.group.addEventListener('pointerdown', (e) => this.down(e));
    this.group.addEventListener('pointermove', (e) => this.move(e));
    this.group.addEventListener('pointerup', (e) => void this.up(e));
    this.group.addEventListener('dblclick', (e) => { e.stopPropagation(); void this.drop(e); });
  }

  paint(px: number): void {
    const x = bim.rcompare || picks.ids().length > 1 ? undefined : bim.selected();
    if (!x || x.locked || (bim.rsel?.kind === 'mark' && STILL.has(String(x.kind))) ||x.set !== bim.rset || Number(x.page) !== bim.rpage) { if (this.group.childNodes.length) this.group.replaceChildren(); this.live = null; return; }
    if (!this.drag) { this.live = ((x.pts ?? []) as number[][]).map((p) => [...p]); this.holes = ((x.holes ?? []) as number[][][]).map((h) => h.map((p) => [...p])); }
    const kind = String(x.kind);
    const kids: SVGElement[] = [];
    if (BOXED.has(kind) && (this.live ?? []).length > 1) {
      const live = this.live as number[][], a = live[0], b = live[live.length - 1], s = 4.5 * px;
      if (this.drag) kids.push(svg('polyline', { points: corners(live).map((p) => p.join(',')).join(' '), class: 'rv-draft-line' }));
      for (const u of [0, 0.5, 1]) for (const v of [0, 0.5, 1]) {
        if (u === 0.5 && v === 0.5) continue;
        const h = svg('rect', { x: a[0] + (b[0] - a[0]) * u - s, y: a[1] + (b[1] - a[1]) * v - s, width: 2 * s, height: 2 * s, class: `rv-handle${u === 0.5 ? ' is-ns' : v === 0.5 ? ' is-ew' : ''}` });
        h.dataset.h = `0|${u}:${v}|box`;
        kids.push(h);
      }
      this.group.replaceChildren(...kids);
      return;
    }
    const rings = [this.live ?? [], ...(this.holes ?? [])];
    rings.forEach((ring, r) => {
      const closed = r > 0 || CLOSED.has(kind);
      if (this.drag) kids.push(svg(closed ? 'polygon' : 'polyline', { points: (BOXED.has(kind) && ring.length > 1 ? corners(ring) : ring).map((p) => p.join(',')).join(' '), class: 'rv-draft-line' }));
      const s = 4.5 * px;
      if (closed || OPEN.has(kind)) for (let i = 0; i < ring.length - (closed ? 0 : 1); i++) {
        const a = ring[i], b = ring[(i + 1) % ring.length];
        if (Math.hypot(b[0] - a[0], b[1] - a[1]) < 26 * px) continue;
        const h = svg('circle', { cx: (a[0] + b[0]) / 2, cy: (a[1] + b[1]) / 2, r: s * 0.72, class: 'rv-handle is-mid' });
        h.dataset.h = `${r}|${i}|mid`;
        kids.push(h);
      }
      ring.forEach((p, i) => { const h = svg('rect', { x: p[0] - s, y: p[1] - s, width: 2 * s, height: 2 * s, class: 'rv-handle' }); h.dataset.h = `${r}|${i}|at`; kids.push(h); });
    });
    this.group.replaceChildren(...kids);
  }

  private ring(r: number): number[][] { return r === 0 ? (this.live ?? []) : ((this.holes ?? [])[r - 1] ?? []); }

  private down(e: PointerEvent): void {
    const h = (e.target as Element).closest<SVGElement>('[data-h]')?.dataset.h;
    if (!h || e.button !== 0) return;
    e.stopPropagation();
    const [r, i, what] = h.split('|');
    let at = Number(i);
    if (what === 'box') {
      const [u, v] = i.split(':').map(Number), live = this.live as number[][];
      this.live = [live[0], live[live.length - 1]].map((p) => [...p]);
      this.drag = { ring: 0, i: 0, id: e.pointerId, side: [u, v] };
      this.group.setPointerCapture(e.pointerId);
      return;
    }
    if (what === 'mid') { this.ring(Number(r)).splice(at + 1, 0, this.at(e)); at += 1; }
    this.drag = { ring: Number(r), i: at, id: e.pointerId };
    this.group.setPointerCapture(e.pointerId);
  }

  private move(e: PointerEvent): void {
    if (!this.drag || this.drag.id !== e.pointerId) return;
    this.put(this.at(e));
    this.paint(Number(getComputedStyle(this.host).getPropertyValue('--rv-px')) || 1);
  }

  private put(p: number[]): void {
    const d = this.drag;
    if (!d) return;
    if (!d.side) { this.ring(d.ring)[d.i] = p; return; }
    [0, 1].forEach((k) => { const w = d.side![k]; if (w !== 0.5) (this.live as number[][])[w][k] = p[k]; });
  }

  private async up(e: PointerEvent): Promise<void> {
    const d = this.drag;
    if (!d || d.id !== e.pointerId) return;
    this.put(d.side ? this.at(e) : await this.snap(this.at(e)));
    this.drag = null;
    if (d.side) {
      const [a, b] = this.live as number[][];
      if (Math.abs(a[0] - b[0]) < 1 || Math.abs(a[1] - b[1]) < 1) { this.live = null; bim.emit(); return; }
    }
    await this.send();
  }

  private async drop(e: MouseEvent): Promise<void> {
    const h = (e.target as Element).closest<SVGElement>('[data-h]')?.dataset.h;
    const x = bim.selected();
    if (!h || !x || !h.endsWith('at')) return;
    const [r, i] = h.split('|').map(Number);
    const ring = this.ring(r);
    const least = r > 0 || CLOSED.has(String(x.kind)) ? 3 : x.kind === 'count' ? 1 : 2;
    if (ring.length <= least || BOXED.has(String(x.kind))) return;
    ring.splice(i, 1);
    await this.send();
  }

  private async send(): Promise<void> {
    const x = bim.selected() as Json | undefined;
    if (!x || !this.live) return;
    const body: Json = { pts: this.live };
    if (this.holes?.length) body.holes = this.holes;
    if (bim.rsel?.kind === 'mark') await send([{ op: 'edit', id: String(x.id), ...body }]);
    else await bim.reviewCall('PATCH', `takeoff/items/${encodeURIComponent(String(x.id))}`, body);
  }
}

function corners(p: number[][]): number[][] {
  const [a, b] = [p[0], p[p.length - 1]];
  return [[a[0], a[1]], [b[0], a[1]], [b[0], b[1]], [a[0], b[1]], [a[0], a[1]]];
}
