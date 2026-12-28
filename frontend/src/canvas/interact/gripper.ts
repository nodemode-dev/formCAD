import { api, ApiError, type GripRequest } from '../../io/api';
import type { DisplayItem, GripMark, Handle, Pt } from '../types';
import type { Ctx } from './ctx';
import { DynBlocks, setDynamic, type DynGrip, type DynProperty } from './dynblock';

export type GripAction = 'stretch' | 'move' | 'rotate' | 'scale' | 'mirror';
export const MODES: GripAction[] = ['stretch', 'move', 'rotate', 'scale', 'mirror'];
const MODE_TEXT: Record<GripAction, string> = {
  stretch: '** STRETCH ** Specify stretch point or [Base point/Copy/Undo/eXit]:',
  move: '** MOVE ** Specify move point or [Base point/Copy/Undo/eXit]:',
  rotate: '** ROTATE ** Specify rotation angle or [Base point/Copy/Undo/Reference/eXit]:',
  scale: '** SCALE ** Specify scale factor or [Base point/Copy/Undo/Reference/eXit]:',
  mirror: '** MIRROR ** Specify second point or [Base point/Copy/Undo/eXit]:',
};
const OPTION_TEXT: Record<string, string> = {
  add_vertex: '** ADD VERTEX ** Specify new vertex:',
  convert_arc: '** CONVERT TO ARC ** Specify point on arc:',
  lengthen: '** LENGTHEN ** Specify new end point:',
  radius: '** RADIUS ** Specify point on new circle:',
};

export interface GripRef { h: Handle; id: string | number; p: Pt; kind: string; geom: string; item: DisplayItem; dyn?: DynGrip; nudge?: number }

const NUDGE_PX = 18;

export interface GripSession {
  grips: GripRef[];
  mode: GripAction;
  option: string | null;
  copies: Pt[];
  drag: boolean;
  base: Pt | null;
  multi: boolean;
  ask: 'base' | 'ref' | null;
  refFrom: Pt | null;
  ref: number | null;
  value: number | null;
  shown: number | null;
}

const MAX_OBJECTS = 200;

export class Gripper {
  hot: GripRef[] = [];
  session: GripSession | null = null;
  hover: GripRef | null = null;
  private seq = 0;
  private busy = false;
  private wanted: Pt | null = null;
  private lastKey = '';
  private cache: GripRef[] = [];
  private cacheItems: DisplayItem[] = [];

  private readonly blocks = new DynBlocks(() => { this.invalidate(); this.cx.schedule(); });

  constructor(private readonly cx: Ctx, private readonly selected: () => Set<Handle>, private readonly setJig: (items: DisplayItem[] | null) => void) {}

  active(): boolean {
    return this.session !== null;
  }

  list(): GripRef[] {
    const s = this.cx.set();
    const sel = this.selected();
    const items: DisplayItem[] = [];
    if (sel.size <= MAX_OBJECTS) {
      for (const h of sel) {
        const it = this.cx.canvas.item(h);
        if (it) items.push(it);
      }
    }
    this.blocks.look(this.cx.doc(), items);
    if (!s.grips || this.cx.state().active || items.length === 0 || (s.gripobjlimit > 0 && sel.size > s.gripobjlimit)) return [];
    if (items.length === this.cacheItems.length && items.every((it, i) => it === this.cacheItems[i])) return this.cache;
    const out: GripRef[] = [];
    for (const it of items) {
      if (!it.grips) continue;
      for (const g of it.grips) out.push({ h: it.h as Handle, id: g.id, p: g.p, kind: g.kind ?? '', geom: it.geom?.type ?? '', item: it });
      for (const g of this.blocks.grips(it.h as Handle)) {
        const nudge = out.filter((o) => o.h === it.h && Math.hypot(o.p[0] - g.p[0], o.p[1] - g.p[1]) < 1e-9).length;
        out.push({ h: it.h as Handle, id: g.id, p: g.p, kind: g.kind, geom: 'insert', item: it, dyn: g, nudge });
      }
    }
    this.cacheItems = items;
    this.cache = out;
    return out;
  }

  invalidate(): void {
    this.cacheItems = [];
  }

  /** Grips that share one place stand beside each other, so that each can be picked. */
  private at(g: GripRef): Pt {
    return g.nudge ? [g.p[0] + (g.nudge * NUDGE_PX) / this.cx.canvas.view.scale, g.p[1]] : g.p;
  }

  property(g: GripRef): DynProperty | undefined {
    return g.dyn ? this.blocks.property(g.h, g.dyn.param) : undefined;
  }

  async setProperty(g: GripRef, value: unknown): Promise<void> {
    const id = this.cx.doc();
    if (!id || !g.dyn) return;
    try {
      await setDynamic(id, [g.h], g.dyn.param, value);
    } catch (e) {
      this.cx.toast(e instanceof Error ? e.message : 'The grip edit failed');
    }
  }

  hit(px: number, py: number): GripRef | null {
    const half = Math.max(2, this.cx.set().gripsize) + 3;
    let best: GripRef | null = null;
    let bd = Infinity;
    for (const g of this.list()) {
      const at = this.at(g);
      const [sx, sy] = this.cx.canvas.screenFromWorld(at[0], at[1]);
      const d = Math.max(Math.abs(sx - px), Math.abs(sy - py));
      if (d <= half && d < bd) { best = g; bd = d; }
    }
    return best;
  }

  marks(): GripMark[] {
    const out: GripMark[] = [];
    const hotKeys = new Set(this.hot.map((g) => `${String(g.h)}|${String(g.id)}`));
    const sess = this.session ? new Set(this.session.grips.map((g) => `${String(g.h)}|${String(g.id)}`)) : null;
    for (const g of this.list()) {
      const key = `${String(g.h)}|${String(g.id)}`;
      const hot = hotKeys.has(key) || (sess?.has(key) ?? false);
      const warm = !hot && this.hover !== null && this.hover.h === g.h && this.hover.id === g.id;
      out.push({ p: this.at(g), state: hot ? 'hot' : warm ? 'warm' : 'cold', kind: g.kind === 'segmid' ? 'mid' : g.kind, dyn: !!g.dyn && !hot && !warm });
    }
    return out;
  }

  toggleHot(g: GripRef): void {
    const i = this.hot.findIndex((q) => q.h === g.h && q.id === g.id);
    if (i >= 0) this.hot.splice(i, 1);
    else this.hot.push(g);
    this.cx.schedule();
  }

  begin(g: GripRef, drag: boolean, copy: boolean, option: string | null = null): void {
    const grips = this.hot.length && this.hot.some((q) => q.h === g.h && q.id === g.id) ? [...this.hot] : [g];
    this.session = { grips, mode: 'stretch', option, copies: [], drag, base: null, multi: copy && !drag, ask: null, refFrom: null, ref: null, value: null, shown: null };
    this.lastKey = '';
    document.dispatchEvent(new CustomEvent('formcad:gripping', { detail: true }));
    this.announce();
    this.cx.schedule();
  }

  announce(): void {
    const s = this.session;
    if (!s) {
      document.dispatchEvent(new CustomEvent('formcad:gripping', { detail: false }));
      this.cx.hint('');
      return;
    }
    this.cx.hint(s.option ? OPTION_TEXT[s.option] ?? '' : MODE_TEXT[s.mode]);
  }

  cycle(): void {
    const s = this.session;
    if (!s || s.option) return;
    s.mode = MODES[(MODES.indexOf(s.mode) + 1) % MODES.length];
    this.lastKey = '';
    this.announce();
    this.cx.schedule();
  }

  cancel(): void {
    this.seq++;
    this.session = null;
    this.hot = [];
    this.setJig(null);
    this.announce();
    this.cx.schedule();
  }

  anchor(): Pt | null {
    const s = this.session;
    if (!s) return null;
    const g = s.grips[0];
    if (s.base) return s.base;
    if (s.mode !== 'stretch' || s.grips.length > 1) return g.p;
    if (g.dyn) return g.dyn.from ?? g.p;
    const geom = g.item.geom;
    const id = String(g.id);
    if (geom?.type === 'line') return id === 'start' ? geom.p2 : id === 'end' ? geom.p1 : g.p;
    if (geom?.type === 'poly' && id.startsWith('v')) {
      const i = Number(id.slice(1));
      const v = geom.verts;
      const prev = i > 0 ? v[i - 1] : geom.closed ? v[v.length - 1] : v[1];
      return prev ? [prev[0], prev[1]] : g.p;
    }
    if (geom?.type === 'circle') return geom.c;
    if (geom?.type === 'arc') return geom.c;
    if (geom?.type === 'ellipse') return geom.c;
    return g.p;
  }

  private request(pts: Pt[], preview: boolean, copy: boolean): GripRequest {
    const s = this.session as GripSession;
    const first = s.grips[0];
    const several = s.mode === 'stretch' && !s.option && s.grips.length > 1;
    const body = { handle: first.h, grip: several ? s.grips.map((g) => ({ handle: g.h, grip: g.id })) : first.id, mode: s.mode, to: pts[0], preview } as GripRequest & { ref?: number };
    if (s.option) body.option = s.option;
    if (s.base) body.base = s.base;
    if (s.ref !== null) body.ref = s.ref;
    if (s.value !== null) body.value = s.value;
    if (copy) body.copy = true;
    if (pts.length > 1) body.more = pts.slice(1);
    return body;
  }

  /** True while a length or an angle of a dynamic block is dragged; a typed number is then its value. */
  drivesValue(): boolean {
    const s = this.session;
    const kind = s && s.mode === 'stretch' ? s.grips[0].dyn?.kind : undefined;
    return kind === 'distance' || kind === 'rotation';
  }

  /** The point that a typed value stands for; null when the text is no value for the running mode. */
  typed(text: string, at: Pt): Pt | null {
    const s = this.session;
    if (!s) return null;
    s.value = null;
    if (this.drivesValue()) {
      if (!/^-?(\d+\.?\d*|\.\d+)$/.test(text.trim())) return null;
      s.value = Number(text);
      return at;
    }
    const from = this.anchor() ?? s.grips[0].p;
    const start = s.base ?? s.grips[0].p;
    const m = /^(@?)([-+]?[\d.]+)(?:([,<])([-+]?[\d.]+))?$/.exec(text.trim());
    if (!m) return null;
    const a = Number(m[2]);
    const b = m[4] === undefined ? null : Number(m[4]);
    if (!Number.isFinite(a) || (b !== null && !Number.isFinite(b))) return null;
    if (m[3] === ',' && b !== null) return m[1] ? [start[0] + a, start[1] + b] : [a, b];
    const turn = (deg: number): Pt => [Math.cos((deg * Math.PI) / 180), Math.sin((deg * Math.PI) / 180)];
    if (m[3] === '<' && b !== null) {
      const u = turn(b);
      const o = m[1] ? start : from;
      return [o[0] + u[0] * a, o[1] + u[1] * a];
    }
    const pos = s.grips[0].p;
    const arm = Math.hypot(pos[0] - start[0], pos[1] - start[1]);
    if (s.mode === 'rotate') {
      const zero = s.ref ?? (arm > 1e-10 ? Math.atan2(pos[1] - start[1], pos[0] - start[0]) : 0);
      const u = turn(a + (zero * 180) / Math.PI);
      return [start[0] + u[0], start[1] + u[1]];
    }
    if (s.mode === 'scale') return a > 0 ? [start[0] + a * (s.ref ?? (arm > 1e-10 ? arm : 1)), start[1]] : null;
    const l = Math.hypot(at[0] - from[0], at[1] - from[1]);
    return l > 1e-12 ? [from[0] + ((at[0] - from[0]) / l) * a, from[1] + ((at[1] - from[1]) / l) * a] : null;
  }

  /** Base point, Copy, Undo, Reference and eXit, typed as words or first letters. */
  word(text: string): boolean {
    const s = this.session;
    const w = text.trim().toLowerCase();
    if (!s || s.option || !w) return false;
    const is = (full: string, short: string): boolean => w === short || (w.length >= short.length && full.startsWith(w) && w[0] === full[0]);
    if (is('base', 'b')) s.ask = 'base';
    else if (is('copy', 'c')) s.multi = true;
    else if (is('undo', 'u')) s.copies.pop();
    else if (is('reference', 'r') && (s.mode === 'rotate' || s.mode === 'scale')) { s.ask = 'ref'; s.refFrom = null; }
    else if (w === 'x' || is('exit', 'exit')) { this.cancel(); return true; }
    else return false;
    this.lastKey = '';
    this.announce();
    this.cx.schedule();
    return true;
  }

  /** Takes the point as base point or reference; false when the point belongs to the edit itself. */
  answer(p: Pt): boolean {
    const s = this.session;
    if (!s || !s.ask) return false;
    if (s.ask === 'base') { s.base = p; s.ask = null; }
    else if (!s.refFrom) s.refFrom = p;
    else {
      const d: Pt = [p[0] - s.refFrom[0], p[1] - s.refFrom[1]];
      s.ref = s.mode === 'rotate' ? Math.atan2(d[1], d[0]) : Math.hypot(d[0], d[1]) || null;
      s.ask = null;
    }
    this.lastKey = '';
    this.announce();
    this.cx.schedule();
    return true;
  }

  reference(text: string): boolean {
    const s = this.session;
    const v = Number(text);
    if (!s || s.ask !== 'ref' || text.trim() === '' || !Number.isFinite(v)) return false;
    s.ref = s.mode === 'rotate' ? (v * Math.PI) / 180 : v > 0 ? v : null;
    s.ask = null;
    this.lastKey = '';
    this.announce();
    this.cx.schedule();
    return true;
  }

  preview(to: Pt): void {
    const s = this.session;
    const id = this.cx.doc();
    if (!s || !id) return;
    if (s.ask) {
      this.lastKey = '';
      this.setJig(null);
      return;
    }
    const key = `${to[0].toFixed(9)}|${to[1].toFixed(9)}|${s.mode}|${s.copies.length}|${s.option ?? ''}|${s.value ?? ''}`;
    if (key === this.lastKey) return;
    this.lastKey = key;
    if (this.busy) {
      this.wanted = to;
      return;
    }
    void this.runPreview(id, to);
  }

  private async runPreview(id: string, to: Pt): Promise<void> {
    const s = this.session;
    if (!s) return;
    this.busy = true;
    const seq = ++this.seq;
    try {
      const copy = s.multi || s.copies.length > 0;
      const res = await api.grip(id, this.request([...s.copies, to], true, copy));
      if (seq === this.seq && this.session && !this.session.ask) {
        this.setJig(res.items ?? []);
        const v = (res as { value?: unknown }).value;
        const shown = typeof v === 'number' ? v : null;
        if (shown !== s.shown) { s.shown = shown; this.cx.schedule(); }
      }
    } catch {
      if (seq === this.seq) this.setJig(null);
    } finally {
      this.busy = false;
      const next = this.wanted;
      this.wanted = null;
      if (next && this.session) {
        this.lastKey = '';
        this.preview(next);
      }
    }
  }

  async commit(to: Pt, copy: boolean): Promise<void> {
    const s = this.session;
    const id = this.cx.doc();
    if (!s || !id) return;
    try {
      await api.grip(id, this.request([...s.copies, to], false, copy || s.copies.length > 0));
    } catch (e) {
      this.cx.toast(e instanceof ApiError || e instanceof Error ? e.message : 'The grip edit failed');
    }
    this.end();
  }

  addCopy(to: Pt): void {
    const s = this.session;
    if (!s) return;
    s.copies.push(to);
    this.lastKey = '';
    this.cx.schedule();
  }

  async finishCopies(): Promise<void> {
    const s = this.session;
    const id = this.cx.doc();
    if (!s || !id || !s.copies.length) {
      this.cancel();
      return;
    }
    try {
      await api.grip(id, this.request(s.copies, false, true));
    } catch (e) {
      this.cx.toast(e instanceof ApiError || e instanceof Error ? e.message : 'The grip edit failed');
    }
    this.end();
  }

  end(): void {
    this.seq++;
    this.session = null;
    this.hot = [];
    this.setJig(null);
    this.invalidate();
    this.announce();
    this.cx.schedule();
  }
}
