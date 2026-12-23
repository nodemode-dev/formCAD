import { el, q, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import type { CameraSpec } from '../view3d/types';
import type { Viewport3D } from '../view3d/viewport';
import { bodiesOf, direct, ownerOf, walk, type Node, type SceneRow } from './api';
import type { DirectTools } from './manager';

const GLIDE = 900;

export function glide(vp: Viewport3D, to: CameraSpec, done: () => void = () => undefined): () => void {
  const from = vp.getCamera();
  const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches || document.body.classList.contains('animations-disabled');
  if (still || from.projection !== to.projection) { vp.setCamera(to, true); const id = window.setTimeout(done, 260); return () => window.clearTimeout(id); }
  const t0 = performance.now();
  let raf = 0;
  const mix = (a: number[], b: number[], k: number): [number, number, number] => [0, 1, 2].map((i) => a[i] + (b[i] - a[i]) * k) as [number, number, number];
  const reach = (c: CameraSpec): number => Math.hypot(...[0, 1, 2].map((i) => c.position[i] - c.target[i]));
  const way = (c: CameraSpec): number[] => { const r = reach(c) || 1; return [0, 1, 2].map((i) => (c.position[i] - c.target[i]) / r); };
  const a = way(from), b = way(to), ra = reach(from) || 1, rb = reach(to) || 1;
  const step = (now: number): void => {
    const k = Math.min(1, Math.max(0, now - t0) / GLIDE);
    const e = k * k * k * (k * (k * 6 - 15) + 10);
    const target = mix(from.target, to.target, e);
    const d = mix(a, b, e);
    const l = Math.hypot(...d);
    if (l < 1e-4) { vp.setCamera(to, false); done(); return; }
    const r = Math.exp(Math.log(ra) + (Math.log(rb) - Math.log(ra)) * e);
    vp.setCamera({ ...to, target, position: [0, 1, 2].map((i) => target[i] + (d[i] / l) * r) as [number, number, number], height: Math.exp(Math.log(from.height) + (Math.log(to.height) - Math.log(from.height)) * e) }, false);
    if (k < 1) raf = requestAnimationFrame(step); else done();
  };
  raf = requestAnimationFrame(step);
  return () => cancelAnimationFrame(raf);
}

export class DirectLive {
  private readonly bar: HTMLElement;
  private stopShow: (() => void) | null = null;
  private showTimer = 0;
  playing = false;
  onPlay: () => void = () => undefined;

  constructor(private readonly vp: Viewport3D, private readonly tools: DirectTools) {
    this.bar = el('<div class="dx-inside" role="status" aria-hidden="true"><span class="dx-inside-text"></span><button class="v3-seg" type="button"></button></div>');
    const close = q<HTMLButtonElement>(this.bar, 'button');
    setText(close, t('Close group'));
    close.addEventListener('click', () => void this.tools.run('compclose', {}));
    vp.host.appendChild(this.bar);
    vp.host.addEventListener('dblclick', (e) => this.double(e));
    vp.canvas.addEventListener('pointerdown', () => this.stop(), true);
    direct.onChange(() => this.follow());
    this.follow();
  }

  private double(e: MouseEvent): void {
    if (this.tools.tool || e.target !== this.vp.canvas) return;
    const r = this.vp.canvas.getBoundingClientRect();
    const hit = this.vp.look(e.clientX - r.left, e.clientY - r.top).face;
    if (!hit) { if (direct.state?.inside) void this.tools.run('compclose', {}); return; }
    const own = ownerOf(hit.body.data.id);
    if (own && own.kind !== 'body') { this.vp.setSelection({ bodies: [], faces: [], edges: [] }, true); void this.tools.run('compedit', { instance: own.id }); }
  }

  private inside(): Node | null {
    const s = direct.state;
    let found: Node | null = null;
    if (s?.inside) walk(s.items, (n) => { if (n.id === s.inside && n.kind !== 'body') found = n; });
    return found;
  }

  private follow(): void {
    const s = direct.state;
    if (!s) this.stop();
    const n = this.inside();
    this.vp.setFocus(n ? bodiesOf(n) : null);
    this.tools.layer.sceneChanged();
    setClass(this.bar, 'is-on', !!n);
    this.bar.setAttribute('aria-hidden', String(!n));
    if (n) setText(q(this.bar, '.dx-inside-text'), `${t('Editing')} ${n.name}${(n.uses ?? 1) > 1 ? ` · ${n.uses} ${t('copies follow')}` : ''}`);
    if (this.tools.current !== 'sectionbox') {
      const b = s?.boxes.find((x) => x.on);
      const now = this.vp.clipBox;
      if (b ? !now || now.min.join() !== b.min.join() || now.max.join() !== b.max.join() : now) this.vp.setClipBox(b ? { min: b.min, max: b.max } : null);
    }
    if (s) this.vp.setSun(s.sun.shadows, s.sun.direction);
    else this.vp.setSun(false, [0, 0, 1]);
  }

  show(scene: SceneRow, done: () => void = () => undefined): void {
    this.stopShow?.();
    const cam: CameraSpec = { ...this.vp.getCamera(), position: scene.camera.position, target: scene.camera.target, projection: scene.camera.projection, height: scene.camera.height };
    const box = direct.state?.boxes.find((b) => b.id === scene.box) ?? null;
    this.vp.setClipBox(box ? { min: box.min, max: box.max } : null);
    this.stopShow = glide(this.vp, cam, () => { this.stopShow = null; done(); });
  }

  play(rows: SceneRow[], at = 0): void {
    if (!rows.length) return;
    this.playing = true;
    this.onPlay();
    this.show(rows[at], () => {
      if (at + 1 >= rows.length) { this.stop(); return; }
      this.showTimer = window.setTimeout(() => this.play(rows, at + 1), 1200);
    });
  }

  stop(): void {
    this.stopShow?.();
    this.stopShow = null;
    window.clearTimeout(this.showTimer);
    if (this.playing) { this.playing = false; this.onPlay(); }
  }
}
