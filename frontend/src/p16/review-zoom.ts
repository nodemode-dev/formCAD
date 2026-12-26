const MOST = 64;
const PAD = 16;

export class PageZoom {
  k = 1;
  private x = 0;
  private y = 0;
  private hold: { id: number; x: number; y: number; px: number; py: number; moved: boolean } | null = null;
  private changed = 0;
  private laid: { w: number; h: number; left: number; top: number } | null = null;
  panned = false;
  least = 1;
  mode: 'page' | 'width' | 'free' = 'page';
  space = false;
  moved: (() => void) | null = null;

  constructor(private readonly box: HTMLElement, private readonly frame: HTMLElement, private readonly size: () => [number, number], private readonly idle: () => boolean, private readonly after: () => void) {
    box.addEventListener('wheel', (e) => this.wheel(e), { passive: false });
    box.addEventListener('pointerdown', (e) => this.down(e));
    box.addEventListener('pointermove', (e) => this.move(e));
    box.addEventListener('pointerup', (e) => this.up(e));
    box.addEventListener('pointercancel', () => { this.hold = null; });
  }

  base(): number {
    const r = this.box.getBoundingClientRect();
    const [w, h] = this.size();
    const pad = Math.min(PAD, r.width * 0.04, r.height * 0.04);
    return r.width && r.height ? Math.max(0.01, Math.min((r.width - 2 * pad) / w, (r.height - 2 * pad) / h)) : 0;
  }

  pixel(): number { const b = this.base(); return b ? 1 / (b * this.k) : 1; }

  /** While the view is moving only a transform changes; at rest the sheet is laid out at its size, so lines and text are sharp. */
  apply(still = false): void {
    const r = this.box.getBoundingClientRect();
    const b = this.base();
    if (!b) return;
    const [w, h] = this.size();
    const fw = Math.max(1, w * b * this.k), fh = Math.max(1, h * b * this.k);
    const spanX = Math.max(0, (fw + r.width) / 2 - PAD * 6), spanY = Math.max(0, (fh + r.height) / 2 - PAD * 6);
    if (this.k <= 1.0001) { this.x = 0; this.y = 0; }
    this.x = Math.max(-spanX, Math.min(spanX, this.x));
    this.y = Math.max(-spanY, Math.min(spanY, this.y));
    const s = this.frame.style, left = (r.width - fw) / 2 + this.x, top = (r.height - fh) / 2 + this.y, was = this.laid;
    if (!still && was && Math.abs(fw / fh - was.w / was.h) < 1e-6) s.transform = `translate(${(left - was.left).toFixed(2)}px, ${(top - was.top).toFixed(2)}px) scale(${fw / was.w})`;
    else {
      const put = (key: 'width' | 'height' | 'left' | 'top', v: number): void => { const t = `${v.toFixed(2)}px`; if (s[key] !== t) s[key] = t; };
      put('width', fw); put('height', fh); put('left', left); put('top', top);
      if (s.transform) s.transform = '';
      s.setProperty('--rv-px', String(this.pixel()));
      this.laid = { w: fw, h: fh, left, top };
    }
    window.clearTimeout(this.changed);
    this.changed = window.setTimeout(() => { if (this.frame.style.transform) this.apply(true); window.clearTimeout(this.changed); this.after(); }, 160);
    this.moved?.();
  }

  /** The sheet point in the middle of the view and the pixels for one sheet millimetre. */
  centre(): { at: [number, number]; scale: number } {
    const scale = this.base() * this.k, [w, h] = this.size();
    return { at: scale ? [w / 2 - this.x / scale, h / 2 - this.y / scale] : [w / 2, h / 2], scale };
  }

  look(at: readonly number[], scale: number): void {
    const b = this.base(), [w, h] = this.size();
    if (!b) return;
    this.mode = 'free';
    this.k = Math.max(this.least, Math.min(MOST, scale / b));
    this.x = (w / 2 - at[0]) * b * this.k;
    this.y = (h / 2 - at[1]) * b * this.k;
    this.apply();
  }

  /** The part of the sheet in view, in sheet millimetres. */
  seen(): [number, number, number, number] {
    const r = this.box.getBoundingClientRect(), { at, scale } = this.centre(), [w, h] = this.size();
    if (!scale) return [0, 0, w, h];
    return [Math.max(0, at[0] - r.width / 2 / scale), Math.max(0, at[1] - r.height / 2 / scale), Math.min(w, at[0] + r.width / 2 / scale), Math.min(h, at[1] + r.height / 2 / scale)];
  }

  refit(): void {
    if (this.mode === 'page') this.fit(); else if (this.mode === 'width') this.fitWidth(); else this.apply(true);
  }

  fitWidth(): void {
    const r = this.box.getBoundingClientRect(), b = this.base(), [w, h] = this.size();
    if (!b) return;
    this.mode = 'width';
    this.k = Math.max(1, Math.min(MOST, (r.width - 2 * PAD) / (w * b)));
    this.x = 0;
    this.y = Math.max(0, (h * b * this.k - r.height) / 2 + PAD);
    this.apply(true);
  }

  by(f: number, cx?: number, cy?: number): void {
    const r = this.box.getBoundingClientRect();
    const px = (cx ?? r.left + r.width / 2) - r.left - r.width / 2, py = (cy ?? r.top + r.height / 2) - r.top - r.height / 2;
    const next = Math.max(this.least, Math.min(MOST, this.k * f));
    const q = next / this.k;
    this.mode = next === 1 ? 'page' : 'free';
    this.x = px - (px - this.x) * q;
    this.y = py - (py - this.y) * q;
    this.k = next;
    this.apply();
  }

  fit(): void { this.mode = 'page'; this.k = 1; this.x = 0; this.y = 0; this.apply(true); }

  show(box: number[]): void {
    const r = this.box.getBoundingClientRect();
    const b = this.base();
    if (!b) return;
    const [w, h] = this.size();
    const bw = Math.max(70, (box[2] - box[0]) * 1.9), bh = Math.max(50, (box[3] - box[1]) * 1.9);
    this.mode = 'free';
    this.k = Math.max(1, Math.min(14,Math.min(r.width / (bw * b), r.height / (bh * b))));
    this.x = (w / 2 - (box[0] + box[2]) / 2) * b * this.k;
    this.y = (h / 2 - (box[1] + box[3]) / 2) * b * this.k;
    this.apply(true);
  }

  private wheel(e: WheelEvent): void {
    e.preventDefault();
    e.stopPropagation();
    if (e.shiftKey) { this.x -= e.deltaY || e.deltaX; this.apply(); return; }
    this.by(Math.exp(-Math.max(-120, Math.min(120, e.deltaY * (e.deltaMode === 1 ? 30 : 1))) * 0.0022), e.clientX, e.clientY);
  }

  private down(e: PointerEvent): void {
    this.panned = false;
    if (e.button !== 1 && !(e.button === 0 && this.space) && !(e.button === 0 && this.idle() && !(e.target as Element).closest('[data-h],button'))) return;
    this.hold = { id: e.pointerId, x: e.clientX, y: e.clientY, px: this.x, py: this.y, moved: false };
    if (e.button === 1 || this.space) { e.preventDefault(); this.box.setPointerCapture(e.pointerId); }
  }

  private move(e: PointerEvent): void {
    const h = this.hold;
    if (!h || h.id !== e.pointerId) return;
    const dx = e.clientX - h.x, dy = e.clientY - h.y;
    if (!h.moved && Math.hypot(dx, dy) < 4) return;
    if (!h.moved) { h.moved = true; this.box.setPointerCapture(e.pointerId); }
    this.panned = true;
    if (this.k !== 1) this.mode = 'free';
    this.x = h.px + dx;
    this.y = h.py + dy;
    this.apply();
  }

  private up(e: PointerEvent): void { if (this.hold?.id === e.pointerId) this.hold = null; }
}
