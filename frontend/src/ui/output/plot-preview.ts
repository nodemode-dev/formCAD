import { Dialog } from '../dialogs';
import { el, q, setClass, setHidden, setText } from '../dom';
import { t } from '../i18n';
import { failure, previewImage, type PreviewImage } from './output-api';

export class PreviewCache {
  private last: { key: string; image: PreviewImage } | null = null;
  private seq = 0;
  private ctl: AbortController | null = null;

  async get(doc: string, request: Record<string, unknown>): Promise<PreviewImage> {
    const key = `${doc}|${JSON.stringify(request)}`;
    if (this.last?.key === key) return this.last.image;
    this.ctl?.abort();
    const ctl = new AbortController();
    this.ctl = ctl;
    const mine = ++this.seq;
    const image = await previewImage(doc, request, ctl.signal);
    if (mine !== this.seq) { URL.revokeObjectURL(image.url); throw new DOMException('stale', 'AbortError'); }
    if (this.last) URL.revokeObjectURL(this.last.image.url);
    this.last = { key, image };
    return image;
  }

  peek(doc: string, request: Record<string, unknown>): PreviewImage | null {
    return this.last?.key === `${doc}|${JSON.stringify(request)}` ? this.last.image : null;
  }
}

export const previews = new PreviewCache();

export class PlotPreview extends Dialog {
  private readonly caption: HTMLElement;
  private readonly frame: HTMLElement;
  private readonly img: HTMLImageElement;
  private readonly err: HTMLElement;
  private readonly print: HTMLButtonElement;
  private token = 0;
  private zoom = 1;
  private dx = 0;
  private dy = 0;
  private fine = '';
  private asked: { doc: string; request: Record<string, unknown> } | null = null;
  private onPrint: (() => void) | null = null;

  constructor() {
    super('Plot Preview', 820);
    this.body.appendChild(el('<p class="cv-note op-prev-cap"></p>'));
    this.body.appendChild(el('<div class="op-prev-frame"><img alt="" decoding="async"><p class="op-prev-err" hidden></p></div>'));
    this.caption = q(this.body, '.op-prev-cap');
    this.frame = q(this.body, '.op-prev-frame');
    this.img = q<HTMLImageElement>(this.frame, 'img');
    this.err = q(this.frame, '.op-prev-err');
    this.button('Close', 'ghost', () => this.close());
    this.print = this.button('Print...', 'primary', () => { const run = this.onPrint; this.close(); run?.(); });
    this.img.draggable = false;
    this.frame.addEventListener('wheel', (e) => {
      e.preventDefault();
      const r = this.frame.getBoundingClientRect();
      this.zoomAt(e.clientX - r.left - r.width / 2, e.clientY - r.top - r.height / 2, Math.exp(-e.deltaY * 0.0015));
    }, { passive: false });
    this.frame.addEventListener('dblclick', () => this.place(1, 0, 0));
    this.frame.addEventListener('pointerdown', (e) => {
      if (this.zoom === 1) return;
      this.frame.setPointerCapture(e.pointerId);
      let [x, y] = [e.clientX, e.clientY];
      const move = (m: PointerEvent): void => { this.place(this.zoom, this.dx + m.clientX - x, this.dy + m.clientY - y); [x, y] = [m.clientX, m.clientY]; };
      const up = (): void => { this.frame.removeEventListener('pointermove', move); this.frame.removeEventListener('pointerup', up); this.frame.removeEventListener('pointercancel', up); };
      this.frame.addEventListener('pointermove', move);
      this.frame.addEventListener('pointerup', up);
      this.frame.addEventListener('pointercancel', up);
    });
  }

  private zoomAt(x: number, y: number, by: number): void {
    const zoom = Math.max(1, Math.min(12, this.zoom * by));
    const k = zoom / this.zoom;
    this.place(zoom, x - (x - this.dx) * k, y - (y - this.dy) * k);
    if (zoom > 1.4) void this.sharpen();
  }

  private place(zoom: number, dx: number, dy: number): void {
    const [w, h] = [this.img.clientWidth * (zoom - 1) / 2 + 40, this.img.clientHeight * (zoom - 1) / 2 + 40];
    this.zoom = zoom;
    this.dx = zoom === 1 ? 0 : Math.max(-w, Math.min(w, dx));
    this.dy = zoom === 1 ? 0 : Math.max(-h, Math.min(h, dy));
    setClass(this.frame, 'is-near', zoom > 1);
    this.img.style.transform = zoom === 1 ? '' : `translate(${this.dx}px, ${this.dy}px) scale(${zoom})`;
  }

  /** A close look needs more pixels: the sheet is drawn once more, finer, and takes the place of the first picture. */
  private async sharpen(): Promise<void> {
    if (!this.asked || this.fine) return;
    const mine = this.token;
    this.fine = 'coming';
    try {
      const shot = await previewImage(this.asked.doc, { ...this.asked.request, long_side: 5000 });
      const pic = new Image();
      pic.src = shot.url;
      await pic.decode();
      if (mine !== this.token) { URL.revokeObjectURL(shot.url); return; }
      this.fine = shot.url;
      this.img.style.width = `${this.img.clientWidth}px`;
      this.img.src = shot.url;
    } catch {
      if (mine === this.token) this.fine = 'none';
    }
  }

  private fresh(): void {
    if (this.fine.startsWith('blob:')) { this.img.removeAttribute('src'); URL.revokeObjectURL(this.fine); }
    this.fine = '';
    this.img.style.width = '';
    this.place(1, 0, 0);
  }

  async show(doc: string, request: Record<string, unknown>, label: string, onPrint: () => void): Promise<void> {
    this.onPrint = onPrint;
    const mine = ++this.token;
    this.asked = { doc, request };
    this.fresh();
    setText(this.caption, label);
    setHidden(this.err, true);
    this.print.disabled = true;
    this.open(this.print);
    try {
      const shot = await previews.get(doc, request);
      if (mine !== this.token) return;
      if (this.img.getAttribute('src') !== shot.url) this.img.setAttribute('src', shot.url);
      const land = shot.sheetMm.length > 1 && shot.sheetMm[0] >= shot.sheetMm[1] ? `, ${t('landscape')}` : '';
      setText(this.caption, `${shot.sheet}, ${Number(shot.sheetMm[0]?.toFixed(2))} x ${Number(shot.sheetMm[1]?.toFixed(2))} mm${land}, ${Math.round(shot.dpi)} dpi`);
      this.print.disabled = false;
    } catch (e) {
      if (e instanceof DOMException && e.name === 'AbortError') return;
      if (mine !== this.token) return;
      setText(this.err, failure(e));
      setHidden(this.err, false);
    }
  }
}
