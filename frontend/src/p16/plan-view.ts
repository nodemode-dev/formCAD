import { onThemeChange, tokenCss } from '../canvas/ink';
import { MEDIA } from '../canvas/media';
import { docUrl, req, text } from '../u8/net';
import { el, q, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { RowMore } from '../ui/row-more';
import { toast } from '../ui/toast';
import type { Vec3 } from '../view3d/types';
import { change } from './draw';
import { infer, type Guide } from './infer';
import { lengthOf } from './lengths';
import { areaOf, drawPrims, hitAt, pill, px, ringPath, world, type Eye, type Inks, type P2 } from './plan-ink';
import { bim, NATIVE, type Json } from './store';

type Cursor = { p: Vec3; label: string; snap: string } | null;
interface Grip { id: string; at: P2; kind: 'end' | 'jamb' | 'corner' }
interface Spot { rect: [number, number, number, number]; value: number; a: Json; b: Json; note?: string; part?: number; locked?: boolean; owner?: string; dir?: string }
interface Hold { id: string; grip: string; from: P2; now: P2; moved: boolean; item: Json | null; note?: Json }

const enc = encodeURIComponent;
const STEPS = [1, 5, 10, 25, 50, 100, 250, 500];
const TOP = 96;
const SCALES = [20, 50, 100, 200, 500];

export class PlanView {
  root!: HTMLElement;
  storey = '';
  clickHook: ((x: number, y: number) => boolean) | null = null;
  moveHook: ((x: number, y: number) => void) | null = null;
  measuring: '' | 'plandim' | 'planrow' = '';
  private shown = false;
  private base!: HTMLCanvasElement;
  private top!: HTMLCanvasElement;
  private ask!: HTMLInputElement;
  private card!: HTMLElement;
  private hint!: HTMLElement;
  private storeySel!: HTMLSelectElement;
  private eye: Eye = { cx: 0, cy: 0, k: 0.05, w: 0, h: 0 };
  private ink: Inks | null = null;
  private data: Json | null = null;
  private under: Json | null = null;
  private underKey = '';
  private key = '';
  private fitted = '';
  private scale = 100;
  private below = false;
  private near: { id: string; rev: number; dims: Json[] } | null = null;
  private spots: Spot[] = [];
  private over: string | null = null;
  private hot = -1;
  private seq = 0;
  private hold: Hold | null = null;
  private frame: [P2, P2, boolean] | null = null;
  private pan: { x: number; y: number; cx: number; cy: number } | null = null;
  private readonly fingers = new Map<number, P2>();
  private pinch = 0;
  private preview: Vec3[] = [];
  private guides: Guide[] = [];
  private cursor: Cursor = null;
  private pts: Array<{ p: P2; ref: Json; label: string }> = [];
  private aim: { p: P2; ref: Json; label: string } | null = null;
  private aimed = 0;
  private aimSeq = 0;
  private raf = 0;
  private dirty = false;
  private asked: ((v: string) => void) | null = null;

  mount(stage: HTMLElement): void {
    this.root = el('<section class="bim-plan is-off" aria-label="Plan"><div class="bim-plan-bar"><select class="bim-select" data-c="storey"></select><select class="bim-select" data-c="scale"></select>' +
      '<label class="bim-plan-tick"><input type="checkbox" data-c="below"><span></span></label><span class="bim-grow"></span><button class="bim-btn" type="button" data-c="rooms"></button><button class="bim-btn" type="button" data-c="fit"></button></div>' +
      '<div class="bim-plan-host"><canvas></canvas><canvas tabindex="0" role="application"></canvas><div class="bim-plan-ask is-off"><input class="cv-input" type="text" spellcheck="false" autocomplete="off"><button class="bim-btn" type="button" data-c="lock"></button><button class="bim-btn" type="button" data-c="drop"></button></div><p class="bim-plan-hint" role="status"></p></div></section>');
    stage.appendChild(this.root);
    [this.base, this.top] = [...this.root.querySelectorAll('canvas')];
    this.top.setAttribute('aria-label', t('Plan'));
    this.card = q(this.root, '.bim-plan-ask');
    this.ask = q<HTMLInputElement>(this.card, 'input');
    const drop = q(this.card, '[data-c="drop"]');
    setText(drop, t('Remove'));
    this.card.addEventListener('mousedown', (e) => { if (e.target !== this.ask) e.preventDefault(); });
    drop.addEventListener('click', () => { this.shut(); this.remove(); });
    q(this.card, '[data-c="lock"]').addEventListener('click', () => { this.shut(); this.lock(); });
    this.hint = q(this.root, '.bim-plan-hint');
    this.storeySel = q<HTMLSelectElement>(this.root, '[data-c="storey"]');
    this.storeySel.setAttribute('aria-label', t('Storey of the plan'));
    this.storeySel.addEventListener('change', () => { this.storey = this.storeySel.value; if (bim.storey && bim.storey !== this.storey) bim.setView({ storey: this.storey }); this.near = null; void this.load(true); });
    const scale = q<HTMLSelectElement>(this.root, '[data-c="scale"]');
    scale.setAttribute('aria-label', t('Scale of texts and marks'));
    scale.append(...SCALES.map((s) => new Option(`1:${s}`, String(s))));
    scale.value = String(this.scale);
    scale.addEventListener('change', () => { this.scale = Number(scale.value); void this.load(true); });
    const below = q<HTMLInputElement>(this.root, '[data-c="below"]');
    setText(below.nextElementSibling, t('Storey below'));
    below.addEventListener('change', () => { this.below = below.checked; void this.loadUnder(); });
    const fit = q(this.root, '[data-c="fit"]'), rooms = q(this.root, '[data-c="rooms"]');
    setText(fit, t('Fit'));
    fit.addEventListener('click', () => this.fit());
    setText(rooms, t('Find rooms'));
    rooms.title = t('Makes a room with its name and area in every space that walls enclose.');
    rooms.addEventListener('click', () => { void change('POST', 'spaces', { storey: this.floor() }).then((r) => { if (r && !((r.result ?? []) as unknown[]).length) toast(t('No new room is enclosed by walls here.')); }); });
    new RowMore(q(this.root, '.bim-plan-bar'), { items: [rooms, q(this.root, '.bim-plan-tick'), fit] });
    new ResizeObserver(() => this.resize()).observe(this.root);
    onThemeChange(() => { this.ink = null; this.draw(true); });
    const c = this.top;
    c.addEventListener('pointerdown', (e) => this.down(e));
    c.addEventListener('pointermove', (e) => this.move(e));
    c.addEventListener('pointerup', (e) => this.up(e));
    c.addEventListener('pointercancel', (e) => { this.fingers.delete(e.pointerId); this.pan = null; this.hold = null; this.frame = null; this.draw(); });
    c.addEventListener('pointerleave', () => { this.over = null; this.hot = -1; this.draw(); });
    c.addEventListener('dblclick', (e) => this.twice(e));
    c.addEventListener('contextmenu', (e) => e.preventDefault());
    c.addEventListener('wheel', (e) => { e.preventDefault(); const r = c.getBoundingClientRect(); this.zoom(Math.exp(-Math.max(-240, Math.min(240, e.deltaY)) * 0.0022), e.clientX - r.left, e.clientY - r.top); }, { passive: false });
    this.ask.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Enter') { e.preventDefault(); const f = this.asked, v = this.ask.value; this.shut(); f?.(v); } else if (e.key === 'Escape') { e.preventDefault(); this.shut(); }
    });
    this.ask.addEventListener('blur', () => this.shut());
    bim.onPick(() => { void this.around(); this.draw(); });
    bim.onSwitch(() => { this.data = null; this.under = null; this.key = ''; this.underKey = ''; this.fitted = ''; this.near = null; this.storey = ''; this.pts = []; this.shut(); window.setTimeout(() => { if (!this.data) this.draw(true); }, 400); });
  }

  get on(): boolean { return this.shown; }

  show(on: boolean): void {
    if (this.shown === on) return;
    this.shown = on;
    setClass(this.root, 'is-off', !on);
    if (on) { this.resize(); void this.load(); } else this.shut();
  }

  floor(): string {
    const all = (bim.building?.storeys ?? []) as Json[];
    return bim.storey || (all.some((s) => s.id === this.storey) ? this.storey : String(all[0]?.id ?? 'L0'));
  }

  async load(force = false): Promise<void> {
    if (!this.shown || !bim.docId || !bim.building) return;
    const floor = this.floor();
    const all = (bim.building.storeys ?? []) as Json[], sig = all.map((s) => `${s.id}|${s.name}`).join(',');
    if (this.storeySel.dataset.sig !== sig) { this.storeySel.dataset.sig = sig; this.storeySel.replaceChildren(...all.map((s) => new Option(String(s.name), String(s.id)))); }
    if (this.storeySel.value !== floor) this.storeySel.value = floor;
    const key = `${bim.docId}|${floor}|${this.scale}`;
    if (!force && key === this.key && this.data?.rev === bim.building.rev) return;
    const seq = ++this.seq, id = bim.docId;
    try {
      const got = await req<Json>('GET', docUrl(id, `building/plan?storey=${enc(floor)}&scale=${this.scale}`));
      if (seq !== this.seq || id !== bim.docId) return;
      this.data = got;
      this.key = key;
      const place = `${id}|${floor}`;
      if (this.fitted !== place) { if (!this.fitted.startsWith(`${id}|`)) this.fit(); this.fitted = place; }
      this.draw(true);
      void this.around();
      if (this.below) void this.loadUnder();
    } catch (e) {
      if (seq === this.seq) toast(text(e), 'error');
    }
  }

  private async loadUnder(): Promise<void> {
    const all = [...((bim.building?.storeys ?? []) as Json[])].sort((a, b) => Number(a.elevation) - Number(b.elevation));
    const s = this.below ? all[all.findIndex((x) => x.id === this.floor()) - 1] : undefined;
    const key = s ? `${bim.docId}|${s.id}|${bim.building?.rev}` : '';
    if (key === this.underKey) return;
    this.underKey = key;
    this.under = s ? await req<Json>('GET', docUrl(bim.docId, `building/plan?storey=${enc(String(s.id))}&scale=${this.scale}&detail=coarse`)).catch(() => null) : null;
    this.draw(true);
  }

  private async around(): Promise<void> {
    const id = this.one()?.id as string | undefined, rev = Number(this.data?.rev ?? 0);
    if (!id) { if (this.near) { this.near = null; this.draw(); } return; }
    if (this.near?.id === id && this.near.rev === rev) return;
    const got = await req<Json>('GET', docUrl(bim.docId, `building/plan/near?id=${enc(id)}`)).catch(() => null);
    if (!got || this.one()?.id !== id) return;
    this.near = { id, rev: Number(got.rev), dims: got.dims as Json[] };
    this.draw();
  }

  item(id: string): Json | undefined { return ((this.data?.picks ?? []) as Json[]).find((x) => x.id === id); }
  private one(): Json | undefined { return bim.pick?.model === NATIVE && !bim.more.length ? this.item(bim.pick.guid) : undefined; }

  fit(): void {
    const b = (this.data?.box ?? [-1000, -1000, 11000, 8000]) as number[];
    if (!this.eye.w) return;
    const k = Math.max(1e-4, Math.min(2, Math.min((this.eye.w - 60) / Math.max(1, b[2] - b[0]), (this.eye.h - TOP - 30) / Math.max(1, b[3] - b[1]))));
    this.eye = { ...this.eye, cx: (b[0] + b[2]) / 2, cy: (b[1] + b[3]) / 2 + (TOP - 30) / 2 / k, k };
    this.draw(true);
  }

  private zoom(f: number, x: number, y: number): void {
    const p = world(this.eye, x, y), k = Math.max(1e-4, Math.min(5, this.eye.k * f));
    this.eye = { ...this.eye, k, cx: p[0] - (x - this.eye.w / 2) / k, cy: p[1] + (y - this.eye.h / 2) / k };
    this.shut();
    this.draw(true);
  }

  private resize(): void {
    const h = this.base.parentElement as HTMLElement, w = h.clientWidth, n = h.clientHeight, d = Math.min(window.devicePixelRatio || 1, 2);
    if (w < 2 || n < 2 || (w === this.eye.w && n === this.eye.h && this.base.width === Math.round(w * d))) return;
    const first = !this.eye.w;
    this.eye = { ...this.eye, w, h: n };
    for (const c of [this.base, this.top]) { c.width = Math.round(w * d); c.height = Math.round(n * d); }
    if (first) this.fit();
    if (this.raf) { cancelAnimationFrame(this.raf); this.raf = 0; }
    this.dirty = true;
    this.render();
  }

  private org(): number[] { return (bim.sum?.origin ?? [0, 0, 0]) as number[]; }
  groundAt(x: number, y: number, z: number): Vec3 { const p = world(this.eye, x, y), o = this.org(); return [p[0] - o[0], p[1] - o[1], z]; }
  screenOf(p: Vec3): { x: number; y: number } { const o = this.org(), s = px(this.eye, [p[0] + o[0], p[1] + o[1]]); return { x: s[0], y: s[1] }; }
  surfaceAt(): null { return null; }
  setPreview(points: Vec3[]): void { this.preview = points; this.draw(); }
  setGuides(guides: Guide[], cursor: Cursor): void { this.guides = guides; this.cursor = cursor; this.draw(); }

  draw(all = false): void {
    this.dirty ||= all;
    if (!this.shown || this.raf) return;
    this.raf = requestAnimationFrame(() => { this.raf = 0; this.render(); });
  }

  private inks(): Inks {
    const c = (n: string, f: readonly number[]): string => tokenCss(n, f as never, this.root);
    return this.ink ??= { text: c('--text-primary', MEDIA.bimElement), soft: c('--text-secondary', MEDIA.bimElement), muted: c('--text-muted', MEDIA.bimElement), accent: c('--accent-color', MEDIA.bimSelect), pick: c('--bim-select', MEDIA.bimSelect), back: c('--canvas-bg', MEDIA.bimElement),
      field: c('--surface-raised', MEDIA.bimElement), line: c('--line-2', MEDIA.bimElement), bad: c('--danger', MEDIA.bimClash), glass: c('--accent-ink', MEDIA.bimSelect), font: getComputedStyle(this.root).fontFamily };
  }

  private pen(c: HTMLCanvasElement): CanvasRenderingContext2D {
    const g = c.getContext('2d') as CanvasRenderingContext2D, d = c.width / Math.max(1, this.eye.w);
    g.setTransform(d, 0, 0, d, 0, 0);
    g.clearRect(0, 0, this.eye.w, this.eye.h);
    return g;
  }

  private render(): void {
    if (!this.shown || !this.eye.w) return;
    const ink = this.inks(), e = this.eye, d = this.data;
    if (this.dirty) {
      this.dirty = false;
      const g = this.pen(this.base);
      if (d) {
        g.fillStyle = ink.accent;
        g.globalAlpha = 0.07;
        for (const x of d.picks as Json[]) if (x.kind === 'space') { ringPath(g, e, [...(x.rings as number[][][]), ...((x.holes ?? []) as number[][][])]); g.fill('evenodd'); }
        g.globalAlpha = 1;
        if (this.under) drawPrims(g, e, this.under.prims as Json[], this.scale, ink, true);
        drawPrims(g, e, d.prims as Json[], Number(d.scale), ink);
      }
    }
    this.overlay(this.pen(this.top), ink);
  }

  private overlay(g: CanvasRenderingContext2D, ink: Inks): void {
    const e = this.eye, d = this.data, o = this.org();
    this.spots = [];
    if (!d) return;
    const ring = (id: string, alpha: number): void => {
      const x = this.item(id);
      if (!x) return;
      ringPath(g, e, x.rings as number[][][]);
      g.fillStyle = g.strokeStyle = ink.pick;
      g.globalAlpha = alpha;
      g.fill();
      g.globalAlpha = 1;
      g.lineWidth = 1.5;
      g.stroke();
    };
    const picked = [...(bim.pick ? [bim.pick] : []), ...bim.more].filter((p) => p.model === NATIVE).map((p) => p.guid);
    if (this.over && !picked.includes(this.over)) ring(this.over, 0.1);
    for (const id of picked) ring(id, 0.28);
    for (const n of d.dims as Json[]) for (const [i, p] of (n.parts as Json[]).entries()) {
      const c = px(e, p.p as number[]), s = 2 * this.scale * e.k * 1.25, r = Math.max(14, s * 3);
      this.spots.push({ rect: [c[0] - r, c[1] - Math.max(10, s * 1.4), r * 2, Math.max(20, s * 2)], value: Number(p.value), a: p.a as Json, b: p.b as Json, note: String(n.id), part: i, locked: !!n.locked });
      if (n.locked) this.padlock(g, [c[0] + (p.rot ? -s - 6 : 0), c[1] - (p.rot ? 0 : s + 10)], ink);
    }
    const h = this.hold;
    if (h?.moved && !h.note) this.ghost(g, h, ink);
    else if (!this.clickHook) this.close(g, ink);
    if (this.spots[this.hot]?.note) { const r = this.spots[this.hot].rect; g.strokeStyle = ink.accent; g.lineWidth = 1; g.strokeRect(...r); }
    if (h?.moved && h.note) { const a = px(e, h.from), b = px(e, h.now); g.strokeStyle = ink.accent; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(...a); g.lineTo(...b); g.stroke(); g.setLineDash([]); }
    if (this.frame) {
      const [a, b, cross] = this.frame;
      g.fillStyle = g.strokeStyle = ink.accent;
      g.globalAlpha = 0.12;
      g.fillRect(a[0], a[1], b[0] - a[0], b[1] - a[1]);
      g.globalAlpha = 1;
      g.setLineDash(cross ? [5, 4] : []);
      g.lineWidth = 1;
      g.strokeRect(a[0], a[1], b[0] - a[0], b[1] - a[1]);
      g.setLineDash([]);
    }
    const at = (p: readonly number[]): P2 => px(e, [p[0] + o[0], p[1] + o[1]]);
    for (const s of this.guides) {
      const a = at(s.a), b = at(s.b);
      g.strokeStyle = s.kind === 'snap' ? ink.muted : ink.accent;
      g.lineWidth = 1;
      g.setLineDash(s.kind === 'x' || s.kind === 'y' ? [] : [6, 4]);
      g.beginPath(); g.moveTo(...a); g.lineTo(...b); g.stroke();
    }
    g.setLineDash([]);
    if (this.preview.length > 1) {
      g.strokeStyle = g.fillStyle = ink.pick;
      g.beginPath();
      this.preview.forEach((p, i) => { const s = at(p); if (i) g.lineTo(...s); else g.moveTo(...s); });
      if (this.preview.length > 3) { g.globalAlpha = 0.18; g.fill(); g.globalAlpha = 1; }
      g.lineWidth = 1.5;
      g.stroke();
    }
    if (this.cursor) this.mark(g, at(this.cursor.p), this.cursor.label, !!this.cursor.snap, ink);
    if (this.measuring) {
      const row = [...this.pts, ...(this.aim ? [this.aim] : [])].map((x) => px(e, x.p));
      g.strokeStyle = ink.pick;
      g.lineWidth = 1.5;
      g.beginPath();
      row.forEach((s, i) => (i ? g.lineTo(...s) : g.moveTo(...s)));
      g.stroke();
      for (const x of this.pts) { const s = px(e, x.p); g.fillStyle = ink.pick; g.fillRect(s[0] - 3, s[1] - 3, 6, 6); }
      if (this.aim) this.mark(g, px(e, this.aim.p), this.aim.label ? t(this.aim.label) : '', this.aim.ref.t !== 'view', ink);
    }
  }

  private mark(g: CanvasRenderingContext2D, s: P2, label: string, snap: boolean, ink: Inks): void {
    if (snap) { g.strokeStyle = ink.accent; g.lineWidth = 2; g.strokeRect(s[0] - 5, s[1] - 5, 10, 10); }
    if (!label) return;
    g.font = `12px ${ink.font}`;
    pill(g, [s[0] + 22 + g.measureText(label).width / 2, s[1] + 24], label, ink);
  }

  private padlock(g: CanvasRenderingContext2D, s: P2, ink: Inks): void {
    g.strokeStyle = g.fillStyle = ink.accent;
    g.lineWidth = 1.5;
    g.fillRect(s[0] - 4, s[1] - 1, 8, 6);
    g.beginPath(); g.arc(s[0], s[1] - 1, 2.6, Math.PI, 0); g.stroke();
  }

  private close(g: CanvasRenderingContext2D, ink: Inks, dx: P2 = [0, 0]): void {
    const x = this.one(), e = this.eye;
    if (!x) return;
    for (const n of this.near && this.near.id === x.id ? this.near.dims : []) {
      const mine = (r: Json): boolean => r.e === x.id || ((r.a as unknown[])?.[0] === x.id);
      const pa = (n.pa as number[]).map((v, i) => v + (mine(n.a as Json) ? dx[i] : 0)), pb = (n.pb as number[]).map((v, i) => v + (mine(n.b as Json) ? dx[i] : 0));
      const a = px(e, pa), b = px(e, pb), L = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (L < 16) continue;
      const u: P2 = [(b[0] - a[0]) / L, (b[1] - a[1]) / L], c = px(e, this.middle(x));
      let m: P2 = [-u[1], u[0]];
      if ((a[0] - c[0]) * m[0] + (a[1] - c[1]) * m[1] < 0) m = [-m[0], -m[1]];
      const off = x.kind === 'wall' ? (n.what === 'length' ? 26 + (Number(x.t) / 2) * e.k : 0) : x.host ? 26 : 0;
      const p: P2 = [a[0] + m[0] * off, a[1] + m[1] * off], r: P2 = [b[0] + m[0] * off, b[1] + m[1] * off];
      g.strokeStyle = ink.accent;
      g.lineWidth = 1;
      g.setLineDash([3, 3]);
      g.beginPath(); g.moveTo(...a); g.lineTo(...p); g.lineTo(...r); g.lineTo(...b); g.stroke();
      const value = Math.hypot(pb[0] - pa[0], pb[1] - pa[1]), i = this.spots.length;
      const rect = pill(g, [(p[0] + r[0]) / 2, (p[1] + r[1]) / 2], String(Math.round(value)), ink, this.hot === i);
      this.spots.push({ rect, value, a: n.a as Json, b: n.b as Json, owner: String(x.id) });
    }
    if (this.hold?.moved) return;
    for (const k of this.grips(x)) {
      const s = px(e, k.at);
      g.fillStyle = ink.back;
      g.strokeStyle = ink.pick;
      g.lineWidth = 2;
      g.beginPath();
      if (k.kind === 'end') g.arc(s[0], s[1], 5, 0, Math.PI * 2); else g.rect(s[0] - 4, s[1] - 4, 8, 8);
      g.fill();
      g.stroke();
    }
  }

  private middle(x: Json): P2 {
    if (x.a && x.b) return [(x.a[0] + x.b[0]) / 2, (x.a[1] + x.b[1]) / 2];
    return ((x.at as P2 | undefined) ?? (x.rings as number[][][])[0][0]) as P2;
  }

  private grips(x: Json): Grip[] {
    if (x.kind === 'wall' || x.kind === 'curtain' || x.kind === 'beam') return [{ id: 'start', at: x.a as P2, kind: 'end' }, { id: 'end', at: x.b as P2, kind: 'end' }];
    if (x.host) return [{ id: 'left', at: x.a as P2, kind: 'jamb' }, { id: 'right', at: x.b as P2, kind: 'jamb' }];
    if (x.free && x.kind !== 'space') return (x.rings as number[][][])[0].map((p, i) => ({ id: `v${i}`, at: p as P2, kind: 'corner' }));
    return [];
  }

  private step(): number { return STEPS.find((s) => s * this.eye.k >= 3) ?? 1000; }

  /** Where a drag stands: how far a body went, or the place an end goes to. */
  private target(h: Hold, free: boolean): { by: P2; to: P2; label: string } {
    const x = h.item as Json, s = this.step(), r = (v: number): number => Math.round(v / s) * s;
    let d: P2 = [h.now[0] - h.from[0], h.now[1] - h.from[1]];
    if (h.grip === 'body') {
      if (x.host) {
        const o = this.org(), w = infer.wallAt([h.now[0] - o[0], h.now[1] - o[1], 0]);
        if (!w) return { by: d, to: h.now, label: '' };
        const L = Math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]) || 1, u = [(w.b[0] - w.a[0]) / L, (w.b[1] - w.a[1]) / L], half = Math.min(Number(x.width) / 2, L / 2);
        const c = this.middle(x), same = Math.abs((c[0] - o[0] - w.a[0]) * u[1] - (c[1] - o[1] - w.a[1]) * u[0]) < 1;
        const raw = same ? (c[0] - o[0] - w.a[0]) * u[0] + (c[1] - o[1] - w.a[1]) * u[1] + r(d[0] * u[0] + d[1] * u[1]) : r((h.now[0] - o[0] - w.a[0]) * u[0] + (h.now[1] - o[1] - w.a[1]) * u[1]);
        const k = Math.max(half, Math.min(L - half, raw)), to: P2 = [w.a[0] + u[0] * k + o[0], w.a[1] + u[1] * k + o[1]];
        return { by: [to[0] - c[0], to[1] - c[1]], to, label: '' };
      }
      if (x.kind === 'wall' && !free && !x.bulge) {
        const L = Math.hypot(x.b[0] - x.a[0], x.b[1] - x.a[1]) || 1, n = [-(x.b[1] - x.a[1]) / L, (x.b[0] - x.a[0]) / L], k = r(d[0] * n[0] + d[1] * n[1]);
        d = [n[0] * k, n[1] * k];
      } else d = [r(d[0]), r(d[1])];
      return { by: d, to: h.now, label: `${Math.round(Math.hypot(...d))} mm` };
    }
    if (x.host) {
      const L = Math.hypot(x.b[0] - x.a[0], x.b[1] - x.a[1]) || 1, u = [(x.b[0] - x.a[0]) / L, (x.b[1] - x.a[1]) / L], end = (h.grip === 'left' ? x.a : x.b) as P2;
      const k = r(d[0] * u[0] + d[1] * u[1]);
      return { by: [u[0] * k, u[1] * k], to: [end[0] + u[0] * k, end[1] + u[1] * k], label: `${Math.round(h.grip === 'left' ? L - k : L + k)} mm` };
    }
    const o = this.org(), other = h.grip === 'start' ? x.b as P2 : h.grip === 'end' ? x.a as P2 : null;
    const got = infer.solve([h.now[0] - o[0], h.now[1] - o[1], 0], other ? [other[0] - o[0], other[1] - o[1], 0] : null, 10 / this.eye.k);
    const to: P2 = got.snap ? [got.p[0] + o[0], got.p[1] + o[1]] : [r(h.now[0]), r(h.now[1])];
    return { by: [to[0] - h.from[0], to[1] - h.from[1]], to, label: got.label };
  }

  private free = false;

  private ghost(g: CanvasRenderingContext2D, h: Hold, ink: Inks): void {
    const x = h.item as Json, e = this.eye, k = this.target(h, this.free);
    g.strokeStyle = ink.pick;
    g.fillStyle = ink.pick;
    if (h.grip === 'body') {
      let rings = (x.rings as number[][][]).map((r) => r.map((p) => [p[0] + k.by[0], p[1] + k.by[1]]));
      if (x.host) {
        const o = this.org(), w = infer.wallAt([k.to[0] - o[0], k.to[1] - o[1], 0]);
        if (w) { const L = Math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]) || 1, u = [(w.b[0] - w.a[0]) / L, (w.b[1] - w.a[1]) / L], a = Number(x.width) / 2, b = w.t / 2; rings = [[[-a, -b], [a, -b], [a, b], [-a, b]].map(([s, n]) => [k.to[0] + u[0] * s - u[1] * n, k.to[1] + u[1] * s + u[0] * n])]; }
      }
      ringPath(g, e, rings);
    } else {
      const other = (h.grip === 'start' || h.grip === 'left' ? x.b : h.grip === 'end' || h.grip === 'right' ? x.a : null) as P2 | null;
      if (other) { const L = Math.hypot(k.to[0] - other[0], k.to[1] - other[1]) || 1, T = Number(x.t ?? 200) / 2, n = [(-(k.to[1] - other[1]) / L) * T, ((k.to[0] - other[0]) / L) * T]; ringPath(g, e, [[[other[0] + n[0], other[1] + n[1]], [k.to[0] + n[0], k.to[1] + n[1]], [k.to[0] - n[0], k.to[1] - n[1]], [other[0] - n[0], other[1] - n[1]]]]); } else ringPath(g, e, [(x.rings as number[][][])[0].map((p, i) => (`v${i}` === h.grip ? k.to : p))]);
    }
    g.globalAlpha = 0.25; g.fill(); g.globalAlpha = 1;
    g.lineWidth = 1.5;
    g.stroke();
    if (h.grip === 'body' && this.one()?.id === x.id) this.close(g, ink, k.by);
    if (k.label) this.mark(g, px(e, h.now), k.label, false, ink);
  }

  private rel(e: MouseEvent): P2 { const r = this.top.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
  private spotAt(s: P2): number { for (let i = this.spots.length - 1; i >= 0; i--) { const r = this.spots[i].rect; if (s[0] >= r[0] && s[0] <= r[0] + r[2] && s[1] >= r[1] && s[1] <= r[1] + r[3]) return i; } return -1; }
  private under_(s: P2): Json | null { return hitAt(((this.data?.picks ?? []) as Json[]), world(this.eye, s[0], s[1]), 5 / this.eye.k); }

  private down(e: PointerEvent): void {
    const s = this.rel(e);
    this.top.focus({ preventScroll: true });
    this.fingers.set(e.pointerId, s);
    if (this.fingers.size === 2) { this.pinch = 0; this.hold = null; this.frame = null; this.pan = null; this.draw(); return; }
    this.top.setPointerCapture(e.pointerId);
    if (e.button === 1 || e.button === 2) { this.pan = { x: s[0], y: s[1], cx: this.eye.cx, cy: this.eye.cy }; return; }
    if (e.button !== 0) return;
    this.frame = null;
    const from = world(this.eye, s[0], s[1]);
    if (this.clickHook || this.measuring) { this.hold = { id: '', grip: '', from, now: from, moved: false, item: null }; return; }
    const spot = this.spots[this.spotAt(s)];
    const note = spot?.note ? ((this.data?.dims ?? []) as Json[]).find((n) => n.id === spot.note) : undefined;
    if (spot) { this.hold = { id: '', grip: 'spot', from, now: from, moved: false, item: null, note }; return; }
    const x = this.one(), reach = e.pointerType === 'mouse' ? 9 : 20;
    const grip = x && this.grips(x).find((k) => { const p = px(this.eye, k.at); return Math.hypot(p[0] - s[0], p[1] - s[1]) < reach; });
    if (x && grip) { this.hold = { id: String(x.id), grip: grip.id, from, now: from, moved: false, item: x }; return; }
    const hit = this.under_(s);
    const body = hit && (hit.kind !== 'space' && !['slab', 'roof', 'ceiling'].includes(String(hit.kind)) || hit.id === this.one()?.id && hit.kind !== 'space');
    this.hold = { id: hit ? String(hit.id) : '', grip: body ? 'body' : '', from, now: from, moved: false, item: hit };
    if (hit && !e.shiftKey && !e.ctrlKey && !e.metaKey) void infer.refresh(this.org() as Vec3, this.floor(), true);
  }

  private move(e: PointerEvent): void {
    const s = this.rel(e);
    if (this.fingers.has(e.pointerId)) this.fingers.set(e.pointerId, s);
    if (this.fingers.size === 2) {
      const [a, b] = [...this.fingers.values()], D = Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, m: P2 = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      if (this.pinch) { const was = this.mid; this.eye = { ...this.eye, cx: this.eye.cx - (m[0] - was[0]) / this.eye.k, cy: this.eye.cy + (m[1] - was[1]) / this.eye.k }; this.zoom(D / this.pinch, m[0], m[1]); }
      this.pinch = D;
      this.mid = m;
      return;
    }
    if (this.pan) { this.eye = { ...this.eye, cx: this.pan.cx - (s[0] - this.pan.x) / this.eye.k, cy: this.pan.cy + (s[1] - this.pan.y) / this.eye.k }; this.shut(); this.draw(true); return; }
    if (this.measuring) { this.measureAt(s); return; }
    if (this.moveHook) { this.moveHook(s[0], s[1]); return; }
    const h = this.hold;
    this.free = e.shiftKey;
    if (h) {
      const a = px(this.eye, h.from);
      h.now = world(this.eye, s[0], s[1]);
      if (!h.moved && Math.hypot(s[0] - a[0], s[1] - a[1]) > (e.pointerType === 'mouse' ? 4 : 10)) h.moved = true;
      if (h.moved && !h.note && !['body', 'start', 'end', 'left', 'right'].includes(h.grip) && !h.grip.startsWith('v')) {
        if (e.pointerType === 'mouse') this.frame = [a, s, s[0] < a[0]]; else { this.hold = null; this.pan = { x: s[0], y: s[1], cx: this.eye.cx, cy: this.eye.cy }; }
      }
      this.draw();
      return;
    }
    const hot = this.spotAt(s), over = hot < 0 ? this.under_(s) : null;
    const id = over ? String(over.id) : null;
    if (hot !== this.hot || id !== this.over) { this.hot = hot; this.over = id; this.top.style.cursor = hot >= 0 ? 'text' : id ? 'pointer' : ''; this.tell(over); this.draw(); }
  }

  private mid: P2 = [0, 0];

  private tell(x: Json | null): void {
    const spot = this.spots[this.hot];
    setText(this.hint, spot ? t(spot.locked ? 'Click to type another length. It is locked: the other side follows.' : 'Click to type a length. The wall or opening moves.') : x ? `${x.name}${x.kind === 'space' ? ` · ${Number(x.area).toFixed(2)} m²` : x.width ? ` · ${Math.round(Number(x.width))} mm` : ''}` : '');
  }

  private up(e: PointerEvent): void {
    const s = this.rel(e), many = this.fingers.size > 1;
    this.fingers.delete(e.pointerId);
    if (this.top.hasPointerCapture(e.pointerId)) this.top.releasePointerCapture(e.pointerId);
    if (this.pan) { this.pan = null; return; }
    const h = this.hold, frame = this.frame;
    this.hold = null;
    this.frame = null;
    if (!h || many) return;
    if (this.measuring) { void this.measure(s, e.shiftKey); return; }
    if (this.clickHook) { this.clickHook(s[0], s[1]); return; }
    if (h.moved && h.note) { void change('PATCH', `plan/dims/${enc(String(h.note.id))}`, { at: h.now }); this.draw(); return; }
    if (h.grip === 'spot') { const i = this.spotAt(s); if (i >= 0) this.type(this.spots[i]); return; }
    const add = e.shiftKey || e.ctrlKey || e.metaKey;
    if (frame) { this.window(frame, add); this.draw(); return; }
    if (h.moved && h.item) {
      const k = this.target(h, this.free);
      this.draw();
      if (Math.hypot(...k.by) < 0.5) return;
      if (bim.pick?.guid !== h.id) this.choose(h.item, false);
      const group = h.grip === 'body' && !h.item.host && bim.more.length && bim.picked().includes(h.id);
      if (group) void change('POST', 'move', { elements: bim.picked(), dx: k.by[0], dy: k.by[1], stretch: true });
      else void change('POST', 'plan/drag', { id: h.id, grip: h.grip, ...(h.grip === 'body' && !h.item.host ? { by: k.by } : { to: k.to }), joined: !this.free });
      return;
    }
    this.choose(h.item, add);
  }

  private choose(x: Json | null, add: boolean): void { bim.clicked(x ? { model: NATIVE, id: Number(x.n), guid: String(x.id), cls: String(x.cls) } : null, add); this.draw(); }

  private window(f: [P2, P2, boolean], add: boolean): void {
    const a = world(this.eye, ...f[0]), b = world(this.eye, ...f[1]), x0 = Math.min(a[0], b[0]), x1 = Math.max(a[0], b[0]), y0 = Math.min(a[1], b[1]), y1 = Math.max(a[1], b[1]);
    const found = ((this.data?.picks ?? []) as Json[]).filter((x) => {
      if (x.kind === 'space' && f[2]) return false;
      const pts = (x.rings as number[][][]).flat(), xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
      return f[2] ? Math.max(...xs) >= x0 && Math.min(...xs) <= x1 && Math.max(...ys) >= y0 && Math.min(...ys) <= y1 && !(areaOf((x.rings as number[][][])[0]) > (x1 - x0) * (y1 - y0) * 4 && ['slab', 'roof', 'ceiling'].includes(String(x.kind))) : Math.min(...xs) >= x0 && Math.max(...xs) <= x1 && Math.min(...ys) >= y0 && Math.max(...ys) <= y1;
    });
    if (!add) bim.clicked(null, false);
    const have = new Set(bim.picked());
    for (const x of found) if (!have.has(String(x.id))) this.choose(x, true);
  }

  private type(s: Spot): void {
    const note = s.note ? this.dims().find((n) => n.id === s.note) : undefined;
    const mine = bim.pick?.guid ?? '';
    this.chosen = String(note?.id ?? '');
    this.open([s.rect[0] + s.rect[2] / 2, s.rect[1] + s.rect[3] / 2], String(Math.round(s.value * 10) / 10), t('Length in millimetres. Enter moves the wall or opening.'), (raw) => {
      const v = lengthOf(raw);
      if (v === null || v <= 0) { toast(t('Type a length in millimetres.'), 'error'); return; }
      if (Math.abs(v - s.value) < 0.05) return;
      void (note ? change('POST', `plan/dims/${enc(String(note.id))}/size`, { value: v, part: s.part, move: mine }) : change('POST', 'plan/size', { a: s.a, b: s.b, value: v, move: s.owner ?? '' }));
    }, note);
  }

  private chosen = '';

  private lock(): void {
    const n = this.dims().find((x) => x.id === this.chosen);
    if (n) void change('PATCH', `plan/dims/${enc(this.chosen)}`, { locked: !n.locked });
  }

  private remove(): void {
    const id = this.chosen;
    this.chosen = '';
    if (id) void change('DELETE', `plan/dims/${enc(id)}`);
  }

  private open(s: P2, value: string, label: string, done: (v: string) => void, note?: Json): void {
    for (const c of ['lock', 'drop']) setClass(q(this.card, `[data-c="${c}"]`), 'is-gone', !note);
    if (note) setText(q(this.card, '[data-c="lock"]'), t(note.locked ? 'Unlock' : 'Lock'));
    this.asked = done;
    this.card.style.left = `${Math.max(4, Math.min(this.eye.w - (note ? 270 : 124), s[0] - 60))}px`;
    this.card.style.top = `${Math.max(4, Math.min(this.eye.h - 32, s[1] - 14))}px`;
    this.ask.value = value;
    this.ask.setAttribute('aria-label', label);
    this.ask.title = label;
    setText(this.hint, label);
    setClass(this.card, 'is-off', false);
    this.ask.focus({ preventScroll: true });
    this.ask.select();
  }

  private shut(): void {
    if (this.asked === null) return;
    this.asked = null;
    setClass(this.card, 'is-off', true);
    setText(this.hint, '');
    this.top.focus({ preventScroll: true });
  }

  private twice(e: MouseEvent): void {
    if (this.clickHook || this.measuring) return;
    const x = this.under_(this.rel(e));
    if (x?.kind !== 'space') return;
    this.open(this.rel(e) as P2, String(x.name), t('Name of the room'), (v) => { if (v.trim() && v !== x.name) void change('PATCH', `elements/${enc(String(x.id))}`, { name: v.trim() }); });
  }

  private measureAt(s: P2): void {
    const now = performance.now();
    if (now - this.aimed < 40) return;
    this.aimed = now;
    const n = ++this.aimSeq;
    void this.snap(s).then((r) => { if (n === this.aimSeq && this.measuring) { this.aim = r; this.draw(); } });
  }

  private async snap(s: P2): Promise<{ p: P2; ref: Json; label: string }> {
    const p = world(this.eye, s[0], s[1]);
    const r = this.measuring === 'planrow' ? null : await req<Json>('POST', docUrl(bim.docId, 'building/plan/snap'), { storey: this.floor(), p, tol: 12 / this.eye.k }).catch(() => null);
    return r ? { p: r.p as P2, ref: r.ref as Json, label: String(r.label ?? '') } : { p, ref: { t: 'view', p }, label: '' };
  }

  private async measure(s: P2, place: boolean): Promise<void> {
    const r = await this.snap(s);
    if (!this.measuring) return;
    if (this.measuring === 'plandim' && this.pts.length >= 2 && (place || r.ref.t === 'view')) { this.dimension(r.p); return; }
    if (this.measuring === 'plandim' && r.ref.t === 'view') { toast(t('Click a wall face, a corner, an opening, a column or a grid line.')); return; }
    this.pts.push(r);
    if (this.measuring === 'planrow' && this.pts.length === 2) this.dimension(this.pts[0].p);
    this.draw();
  }

  private dimension(at: P2): void {
    const p = this.pts, row = this.measuring === 'planrow';
    this.pts = [];
    this.aim = null;
    if (p.length >= 2) void change('POST', 'plan/dims', { storey: this.floor(), scale: this.scale, at, ...(row ? { type: 'row', p0: p[0].p, p1: p[1].p } : { refs: p.map((x) => x.ref) }) });
    this.draw();
  }

  measureWith(tool: '' | 'plandim' | 'planrow'): void { if (this.measuring === tool) return; this.measuring = tool; this.pts = []; this.aim = null; this.draw(); }

  /** Keys the plan takes before the tools do. */
  keyed(e: KeyboardEvent): boolean {
    if (!this.shown) return false;
    if (e.key === 'Escape' && (this.hold || this.frame)) { this.hold = null; this.frame = null; this.draw(); return true; }
    if (!this.measuring) {
      if (e.key === 'Delete' && this.chosen && !bim.pick) { this.remove(); return true; }
      return false;
    }
    if (e.key === 'Enter' && this.pts.length >= 2) { this.dimension(this.aim?.p ?? this.pts[0].p); return true; }
    if (e.key === 'Escape' && this.pts.length) { this.pts = []; this.draw(); return true; }
    if (e.key === 'Backspace' && this.pts.length) { this.pts.pop(); this.draw(); return true; }
    return false;
  }

  private dims(): Json[] { return (this.data?.dims ?? []) as Json[]; }
}

export const plan = new PlanView();
