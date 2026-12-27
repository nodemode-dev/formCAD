import { barOf, markState } from '../../canvas/cmarks';
import type { CanvasApi, ConstraintDim, Pt, Rect } from '../../canvas/types';
import { onThemeChange } from '../../canvas/ink';

/** A dimension of a sketch with the points it measures, as the engine places it. */
export interface PlacedDim extends ConstraintDim { a?: Pt; b?: Pt; u?: Pt; c?: Pt }
export interface DimPath { line: [Pt, Pt]; extensions: Array<[Pt, Pt]>; arrows: Array<[Pt, Pt]> }

const LABEL_DROP = 19;
const GAP = 3;
const OVER = 5;
const ARROW = 7;
const EVERYTHING: Rect = [-1e12, -1e12, 1e12, 1e12];

const along = (p: Pt, d: Pt, k: number): Pt => [p[0] + d[0] * k, p[1] + d[1] * k];

function unit(p: Pt, q: Pt): Pt | null {
  const n = Math.hypot(q[0] - p[0], q[1] - p[1]);
  return n > 1e-6 ? [(q[0] - p[0]) / n, (q[1] - p[1]) / n] : null;
}

/** Dimension and extension lines in pixels, with the dimension line running through the middle of the label. */
export function pathOf(a: Pt, b: Pt, u: Pt, label: Pt): DimPath {
  const foot = (p: Pt): Pt => along(label, u, (p[0] - label[0]) * u[0] + (p[1] - label[1]) * u[1]);
  const fa = foot(a);
  const fb = foot(b);
  const extensions: Array<[Pt, Pt]> = [];
  for (const [p, f] of [[a, fa], [b, fb]]) {
    const d = unit(p, f);
    if (d && Math.hypot(f[0] - p[0], f[1] - p[1]) > GAP) extensions.push([along(p, d, GAP), along(f, d, OVER)]);
  }
  const run = unit(fa, fb);
  const back: Pt = run ? [-run[0], -run[1]] : [0, 0];
  return { line: [fa, fb], extensions, arrows: run ? [[fa, back], [fb, run]] : [] };
}

/** Draws the lines that belong to the size labels of an open sketch, under the labels. */
export class DimLines {
  private readonly layer = document.createElement('canvas');
  private readonly shifts = new Map<number, number>();
  private dims: PlacedDim[] = [];
  private frame = 0;
  private ink = '';
  private quiet = '';
  private drawn = false;

  constructor(private readonly canvas: CanvasApi, private readonly host: HTMLElement) {
    this.layer.className = 'cv-canvas-layer pm-dim-lines';
    this.layer.setAttribute('aria-hidden', 'true');
    this.layer.style.pointerEvents = 'none';
    host.querySelector('.cv-canvas-top')?.before(this.layer);
    canvas.on('display', () => { this.read(); this.schedule(); });
    canvas.on('view', () => this.schedule());
    onThemeChange(() => { this.ink = ''; this.schedule(); });
    new ResizeObserver(() => this.schedule()).observe(host);
  }

  private read(): void {
    this.dims = [];
    if (!this.canvas.marked()) return;
    const seen = new Set<number>();
    for (const it of this.canvas.itemsIn(EVERYTHING)) {
      for (const d of (barOf(it.prims)?.dims ?? []) as PlacedDim[]) {
        if (d.a && !seen.has(d.id)) { seen.add(d.id); this.dims.push(d); }
      }
    }
  }

  private schedule(): void {
    if (this.frame || (!this.dims.length && !this.drawn)) return;
    this.frame = requestAnimationFrame(() => { this.frame = 0; this.paint(); });
  }

  private colours(): void {
    if (this.ink) return;
    const css = getComputedStyle(this.host);
    this.ink = css.getPropertyValue('--text-secondary').trim() || css.color;
    this.quiet = css.getPropertyValue('--text-muted').trim() || this.ink;
  }

  private labelOf(d: PlacedDim, at: Pt): Pt {
    const put = markState.placed.find((p) => p.kind === 'dim' && p.id === d.id);
    if (put && Math.abs(put.x + put.w / 2 - at[0]) <= 1) this.shifts.set(d.id, put.y + put.h / 2 - at[1] - LABEL_DROP);
    return [at[0], at[1] + LABEL_DROP + (this.shifts.get(d.id) ?? 0)];
  }

  private paint(): void {
    const w = this.host.clientWidth;
    const h = this.host.clientHeight;
    const k = window.devicePixelRatio || 1;
    if (this.layer.width !== Math.round(w * k) || this.layer.height !== Math.round(h * k)) { this.layer.width = Math.round(w * k); this.layer.height = Math.round(h * k); }
    const c = this.layer.getContext('2d');
    if (!c) return;
    c.setTransform(k, 0, 0, k, 0, 0);
    c.clearRect(0, 0, w, h);
    this.drawn = this.dims.length > 0;
    this.colours();
    c.lineWidth = 1;
    for (const d of this.dims) {
      const px = (p: Pt): Pt => this.canvas.screenFromWorld(p[0], p[1]);
      const label = this.labelOf(d, px(d.p));
      const a = px(d.a as Pt);
      let path: DimPath;
      if (d.b && d.u) path = pathOf(a, px(d.b), [d.u[0], -d.u[1]], label);
      else { const dir = unit(label, a); path = { line: [label, a], extensions: [], arrows: dir ? [[a, dir]] : [] }; }
      c.strokeStyle = c.fillStyle = d.driving ? this.ink : this.quiet;
      c.beginPath();
      for (const [p, q] of [path.line, ...path.extensions]) { c.moveTo(p[0], p[1]); c.lineTo(q[0], q[1]); }
      c.stroke();
      for (const [tip, dir] of path.arrows) {
        const root = along(tip, dir, -ARROW);
        c.beginPath();
        c.moveTo(tip[0], tip[1]);
        c.lineTo(root[0] - dir[1] * 2.5, root[1] + dir[0] * 2.5);
        c.lineTo(root[0] + dir[1] * 2.5, root[1] - dir[0] * 2.5);
        c.fill();
      }
    }
  }
}
