import { drawingCanvas } from '../../canvas/mount';
import { bimStage } from '../../p16/stage';
import { bim } from '../../p16/store';
import { view3d } from '../../view3d/mount';
import { el, q, setHidden, setText } from '../dom';
import { icon } from '../icons';

const HOP = 900;

type Spot = { x: number; y: number };

/** A place of the drawing, the model or the sheet as a place on the screen. */
function onScreen(p: number[]): Spot | null {
  const at = (r: DOMRect, s: Spot | null): Spot | null => (s ? { x: r.left + s.x, y: r.top + s.y } : null);
  const page = document.querySelector<SVGElement>('svg.bim-page-svg')?.getBoundingClientRect();
  const sheet = bim.isBim() && bimStage.isOpen() && (bim.area === 'review' || bim.area === 'takeoff') ? bim.reviewPage() : undefined;
  if (sheet && page?.width) return { x: page.left + p[0] / Number(sheet.w) * page.width, y: page.top + p[1] / Number(sheet.h) * page.height };
  if (bim.isBim() && bimStage.isOpen() && bimStage.vp) {
    const o = (bim.sum?.origin as number[] | undefined) ?? [0, 0, 0];
    const flat = bimStage.plan.on ? document.querySelector('.bim-plan-host')?.getBoundingClientRect() : undefined;
    if (flat?.width) return at(flat, bimStage.plan.screenOf([p[0] - o[0], p[1] - o[1], 0]));
    return at(bimStage.vp.canvas.getBoundingClientRect(), bimStage.vp.project([p[0] - o[0], p[1] - o[1], (p[2] ?? 0) - o[2]]));
  }
  const v = view3d();
  if (v?.on && v.vp) return at(v.vp.canvas.getBoundingClientRect(), v.vp.project([p[0], p[1], p[2] ?? 0]));
  const scene = document.querySelector('.cv-canvas-scene')?.getBoundingClientRect(), c = drawingCanvas();
  if (!scene || !c) return null;
  const [x, y] = c.screenFromWorld(p[0], p[1]);
  return at(scene, { x, y });
}

/** The model fills the part of the view that the card leaves free. */
export function fitBeside(card: HTMLElement): void {
  const vp = bim.isBim() && bimStage.isOpen() ? bimStage.vp : view3d()?.on ? view3d()?.vp : null;
  if (!vp) return;
  vp.fitLayers();
  const view = vp.canvas.getBoundingClientRect(), box = card.getBoundingClientRect();
  const free = box.left - view.left;
  if (!box.width || !view.height || free < view.width / 2 || free >= view.width) return;
  const c = vp.getCamera(), height = c.height * view.width / free, off = (view.width - free) / 2 * height / view.height;
  const dx = c.target[0] - c.position[0], dy = c.target[1] - c.position[1], flat = Math.hypot(dx, dy);
  if (!flat) return;
  const by = [dy / flat * off, -dx / flat * off];
  vp.setCamera({ ...c, height, position: [c.position[0] + by[0], c.position[1] + by[1], c.position[2]], target: [c.target[0] + by[0], c.target[1] + by[1], c.target[2]] }, false);
}

/** A pointer that walks over the places a step is about, with the words that are typed there. */
export class MovePointer {
  private readonly root = el(`<div class="cv-guide-pointer" aria-hidden="true" hidden><i></i>${icon('cursor', 22)}<b></b></div>`);
  private timers: number[] = [];

  constructor(private readonly stage: HTMLElement) { stage.append(this.root); }

  get playing(): boolean { return this.timers.length > 0; }

  play(from: HTMLElement | null, path: readonly number[][], keys: readonly string[]): boolean {
    this.stop();
    const box = this.stage.getBoundingClientRect();
    const seen = (s: Spot | null): s is Spot => !!s && Number.isFinite(s.x) && Number.isFinite(s.y) && s.x >= box.left && s.x <= box.right && s.y >= box.top && s.y <= box.bottom;
    const spots = path.map(onScreen).filter(seen);
    if (!spots.length) return false;
    const label = q(this.root, 'b');
    const go = (s: Spot, press: boolean, word: string): void => {
      this.root.style.transform = `translate(${Math.round(s.x - box.left)}px, ${Math.round(s.y - box.top)}px)`;
      setText(label, word);
      this.root.classList.remove('is-press');
      if (press) this.later(HOP - 250, () => this.root.classList.add('is-press'));
    };
    const tool = from?.getBoundingClientRect();
    this.root.classList.add('is-still');
    go(tool ? { x: tool.left + tool.width / 2, y: Math.min(box.bottom, Math.max(box.top, tool.bottom)) } : spots[0], false, '');
    setHidden(this.root, false);
    void this.root.offsetWidth;
    this.root.classList.remove('is-still');
    spots.forEach((s, i) => this.later(300 + i * HOP, () => go(s, true, keys.length === spots.length ? keys[i] : i === 0 && keys.length === 1 ? keys[0] : '')));
    this.later(300 + spots.length * HOP + 700, () => this.stop());
    return true;
  }

  stop(): void {
    for (const t of this.timers) window.clearTimeout(t);
    this.timers = [];
    this.root.classList.remove('is-press');
    setHidden(this.root, true);
  }

  private later(ms: number, fn: () => void): void { this.timers.push(window.setTimeout(fn, ms)); }
}
