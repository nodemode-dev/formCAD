import { api, type CommandLineState } from '../io/api';
import { docStore } from '../ui/doc-store';
import { setClass } from '../ui/dom';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import type { Viewport3D } from '../view3d/viewport';
import { view3d } from '../view3d/mount';
import type { BodyData, PickLevel } from '../view3d/types';
import { direct, tryOut, type Args, type Made } from './api';
import { Inference3d } from './infer3d';
import { DirectLayer } from './layer';
import { Strip } from './strip';

export interface Tool {
  readonly id: string;
  start?(): void;
  stop?(): void;
  hover(px: number, py: number): boolean;
  press?(px: number, py: number, e: PointerEvent): boolean;
  drag?(px: number, py: number, e: PointerEvent): void;
  release?(px: number, py: number, e: PointerEvent): void;
  click?(px: number, py: number, e: PointerEvent): boolean;
  key?(e: KeyboardEvent): boolean;
  value?(text: string): void;
  typing?(text: string): void;
  chip?(id: string): void;
  cancel?(): boolean;
}

export class DirectTools {
  readonly layer: DirectLayer;
  readonly infer: Inference3d;
  readonly strip: Strip;
  tool: Tool | null = null;
  busy = false;
  frames: number[] = [];
  costs: number[] = [];
  made: (out: Made) => void = () => undefined;
  private readonly makers = new Map<string, () => Tool>();
  private readonly listeners = new Set<() => void>();
  private dragging = 0;
  private pending: { x: number; y: number; e: PointerEvent } | null = null;
  private raf = 0;
  private kept: { level: PickLevel; snap: boolean } | null = null;
  private lastFrame = 0;
  private running = false;

  constructor(readonly vp: Viewport3D) {
    this.layer = new DirectLayer(vp);
    this.infer = new Inference3d(vp);
    vp.addLayer(this.layer);
    this.strip = new Strip(vp.host, () => vp.canvas.focus({ preventScroll: true }));
    this.strip.onValue = (v) => this.tool?.value?.(v);
    this.strip.onTyping = (v) => this.tool?.typing?.(v);
    this.strip.onChip = (id) => this.tool?.chip?.(id);
    this.strip.onEscape = () => this.escape();
    vp.host.addEventListener('pointerdown', (e) => this.down(e), true);
    document.addEventListener('keydown', (e) => this.stray(e), true);
    direct.onChange(() => this.mark());
    let last = docStore.activeId;
    docStore.onChange(() => { if (docStore.activeId !== last) { last = docStore.activeId; this.running = false; this.set(null); } });
    document.addEventListener('formcad:view3d', () => this.set(null));
    document.addEventListener('formcad:part-picks', () => this.set(null));
    for (const name of ['formcad:command-state', 'formcad:cmdline-applied']) {
      document.addEventListener(name, (e) => {
        const d = (e as CustomEvent<{ doc: string; state: CommandLineState }>).detail;
        if (d.doc !== docStore.activeId) return;
        const began = d.state.active && !this.running;
        this.running = d.state.active;
        if (began) this.set(null);
      });
    }
  }

  register(id: string, make: () => Tool): void { this.makers.set(id, make); }
  onChange(fn: () => void): void { this.listeners.add(fn); }

  get current(): string { return this.tool?.id ?? ''; }

  async choose(id: string, keep = false): Promise<void> {
    const doc = docStore.activeId;
    if (doc && this.running) {
      const state = await api.cancelCommand(doc).catch(() => null);
      if (state) document.dispatchEvent(new CustomEvent('formcad:command-state', { detail: { doc, state } }));
    }
    await view3d()?.with3d(() => {
      const came = this.came;
      this.came = '';
      if (this.current !== id) { this.set(id); return; }
      if (came === 'held') { this.set(null); this.set(id); return; }
      if (came === 'next' || keep) { this.vp.canvas.focus({ preventScroll: true }); return; }
      this.set(null);
    });
  }

  private came: '' | 'next' | 'held' = '';

  /** A tool hands over to the one that comes after it, unless another one was chosen meanwhile; a press on that one then keeps it. */
  handOver(from: Tool, id: string): Tool | null {
    if (this.tool !== from) return this.current === id ? this.tool : null;
    this.set(id);
    this.came = 'next';
    return this.tool;
  }

  lend(id: string): Tool | null {
    this.set(id);
    this.came = 'held';
    return this.tool;
  }

  set(id: string | null): void {
    if ((id ?? '') === this.current) return;
    this.came = '';
    this.tool?.stop?.();
    this.layer.clear();
    this.infer.reset();
    this.vp.setProxyBody(null);
    this.vp.light([]);
    this.vp.canvas.style.cursor = '';
    if (this.kept) { this.vp.level = this.kept.level; this.vp.snapOn = this.kept.snap; this.kept = null; }
    this.tool = null;
    this.vp.tool = null;
    const make = id ? this.makers.get(id) : undefined;
    if (make) {
      this.kept = { level: this.vp.level, snap: this.vp.snapOn };
      this.vp.snapOn = true;
      this.tool = make();
      this.vp.setSelection({ bodies: [], faces: [], edges: [] }, true);
      this.vp.tool = {
        hover: (x, y) => (this.dragging ? true : this.tool?.hover(x, y) ?? false),
        click: (x, y, e) => this.tool?.click?.(x, y, e) ?? false,
        key: (e) => this.key(e),
      };
      this.strip.value(null);
      this.strip.set([]);
      this.tool.start?.();
      this.vp.canvas.focus({ preventScroll: true });
    }
    this.strip.show(!!this.tool);
    this.mark();
    this.vp.dropHover();
    for (const fn of this.listeners) fn();
  }

  private mark(): void { setClass(this.vp.host, 'dx-live', !!this.tool || !!direct.state?.drawings.length); }

  private rel(e: PointerEvent): { x: number; y: number } {
    const r = this.vp.canvas.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  private down(e: PointerEvent): void {
    if (!this.tool || e.button !== 0 || e.altKey || this.busy || e.target !== this.vp.canvas) return;
    const p = this.rel(e);
    const c = this.vp.cubeRect();
    if (p.x >= c.x && p.x <= c.x + c.size && p.y >= c.y && p.y <= c.y + c.size) return;
    this.grab(e);
  }

  grab(e: PointerEvent): void {
    const p = this.rel(e);
    if (!this.tool?.press?.(p.x, p.y, e)) return;
    e.stopPropagation();
    e.preventDefault();
    this.vp.canvas.focus({ preventScroll: true });
    this.dragging = e.pointerId || 1;
    this.frames = [];
    this.costs = [];
    this.lastFrame = 0;
    const move = (ev: PointerEvent): void => {
      const q = this.rel(ev);
      this.pending = { x: q.x, y: q.y, e: ev };
      if (!this.raf) this.raf = requestAnimationFrame((now) => this.step(now));
    };
    const up = (ev: PointerEvent): void => {
      window.removeEventListener('pointermove', move, true);
      window.removeEventListener('pointerup', up, true);
      window.removeEventListener('pointercancel', up, true);
      if (this.raf) { cancelAnimationFrame(this.raf); this.raf = 0; }
      const q = this.rel(ev);
      if (this.pending) { this.tool?.drag?.(q.x, q.y, ev); this.pending = null; }
      this.dragging = 0;
      this.tool?.release?.(q.x, q.y, ev);
    };
    window.addEventListener('pointermove', move, true);
    window.addEventListener('pointerup', up, true);
    window.addEventListener('pointercancel', up, true);
  }

  private step(now: number): void {
    this.raf = 0;
    if (this.lastFrame) this.frames.push(now - this.lastFrame);
    this.lastFrame = now;
    const p = this.pending;
    this.pending = null;
    if (!p || !this.dragging) return;
    const t0 = performance.now();
    this.tool?.drag?.(p.x, p.y, p.e);
    this.costs.push(performance.now() - t0);
    this.vp.flush();
  }

  private key(e: KeyboardEvent): boolean {
    if (!this.tool) return false;
    if (e.key === 'Escape') { this.escape(); return true; }
    if (this.tool.key?.(e)) return true;
    if (!e.ctrlKey && !e.metaKey && !e.altKey && /^[0-9.,-]$/.test(e.key) && this.tool.value) { this.strip.take(e.key); return true; }
    return false;
  }

  private stray(e: KeyboardEvent): void {
    const at = e.target as HTMLElement | null;
    if (!this.tool || !view3d()?.on || !at || at === this.vp.canvas || at.closest('input, textarea, select, [contenteditable="true"], [role="dialog"], [role="menu"], [role="menubar"]')) return;
    if (e.key === 'Enter' || e.key === ' ' || e.key === 'Tab') return;
    if (this.key(e)) { e.preventDefault(); e.stopPropagation(); if (document.activeElement === at) this.vp.canvas.focus({ preventScroll: true }); }
  }

  escape(): void {
    if (this.tool?.cancel?.()) return;
    this.set(null);
  }

  run(command: string, args: Args): Promise<Made | null> { return this.guard(() => direct.run(command, args)); }

  async guard(fn: () => Promise<Made>, tell: (text: string) => void = (text) => toast(text, 'error')): Promise<Made | null> {
    if (this.busy) return null;
    this.busy = true;
    try {
      const out = await fn();
      this.made(out);
      return out;
    } catch (e) {
      tell(e instanceof Error ? t(e.message) : t('The engine did not answer'));
      return null;
    } finally {
      this.busy = false;
    }
  }
}

export class Trial {
  private ctl: AbortController | null = null;
  private timer = 0;
  private want: { what: string; args: Args } | null = null;
  private live = false;

  constructor(private readonly tools: DirectTools, private readonly apply: (bodies: BodyData[], changed: number[]) => void, private readonly fail: (text: string) => void = () => undefined) {}

  ask(what: string, args: Args, delay = 30): void {
    this.want = { what, args };
    if (this.live || this.timer) return;
    this.timer = window.setTimeout(() => { this.timer = 0; void this.pump(); }, delay);
  }

  private async pump(): Promise<void> {
    this.live = true;
    while (this.want) {
      const w = this.want;
      this.want = null;
      this.ctl = new AbortController();
      const mine = this.ctl;
      try {
        const r = await tryOut(w.what, w.args, mine.signal);
        if (!mine.signal.aborted) this.apply(r.bodies, r.changed);
      } catch (e) {
        if (!mine.signal.aborted) this.fail(e instanceof Error ? e.message : '');
      }
    }
    this.live = false;
  }

  stop(): void {
    this.want = null;
    window.clearTimeout(this.timer);
    this.timer = 0;
    this.ctl?.abort();
    this.tools.vp.invalidate();
  }
}
