import type { Vec3 } from '../view3d/types';
import { bimStage } from './stage';
import { bim, type Json } from './store';
import { infer, type Inferred } from './infer';

export type Tool = '' | 'wall' | 'slab' | 'space' | 'roof' | 'column' | 'door' | 'window' | 'object' | 'railing' | 'tape';

export const TOOLS: ReadonlyArray<readonly [Tool, string]> = [
  ['wall', 'Wall'], ['slab', 'Slab'], ['roof', 'Roof'], ['space', 'Space'], ['column', 'Column'], ['door', 'Door'], ['window', 'Window'], ['railing', 'Railing'], ['object', 'Object'], ['tape', 'Tape'],
];

const RING = new Set<Tool>(['slab', 'space', 'roof']);

const MULTI = new Set<Tool>(['wall', 'slab', 'space', 'roof', 'railing']);

class Tools {
  tool: Tool = '';
  pts: Vec3[] = [];
  options: Json = { thickness: 200, external: true, object: 'table', roof: 'hip', slope: 30, name: 'Room' };
  private subs = new Set<() => void>();
  private hover: Vec3 | null = null;
  private seen: Inferred | null = null;
  private hit: { point: Vec3; corners: Vec3[] } | null = null;
  private hitAt = 0;
  private screen: [number, number] = [0, 0];
  typed = '';

  constructor() {
    bim.onChange(() => { if (this.tool) void infer.refresh(this.origin(), this.activeStorey(), true); });
  }

  onChange(fn: () => void): void { this.subs.add(fn); }
  private emit(): void { for (const f of this.subs) f(); }

  private origin(): Vec3 { return ((bim.sum?.origin ?? [0, 0, 0]) as Vec3); }

  private storeyZ(): number {
    const sid = this.activeStorey();
    const s = ((bim.building?.storeys ?? []) as Json[]).find((x) => x.id === sid);
    return Number(s?.elevation ?? 0) - this.origin()[2];
  }

  activeStorey(): string {
    return bim.storey || String(((bim.building?.storeys ?? []) as Json[])[0]?.id ?? 'L0');
  }

  private world(p: Vec3): [number, number] { const o = this.origin(); return [Math.round(p[0] + o[0]), Math.round(p[1] + o[1])]; }

  set(t: Tool): void {
    this.tool = this.tool === t ? '' : t;
    this.pts = [];
    this.hover = null;
    this.seen = null;
    this.typed = '';
    infer.reset();
    infer.lock = null;
    if (this.tool) void infer.refresh(this.origin(), this.activeStorey());
    this.paint();
    const layer = bimStage.layer;
    if (layer) {
      layer.clickHook = this.tool ? (x, y) => this.click(x, y) : null;
      layer.moveHook = this.tool ? (x, y) => this.move(x, y) : null;
    }
    this.emit();
  }

  private tolerance(px: number, py: number, at: Vec3): number {
    const q = bimStage.layer?.groundAt(px + 12, py, this.storeyZ());
    return q ? Math.max(1, Math.hypot(q[0] - at[0], q[1] - at[1])) : 100;
  }

  ghost(): Vec3 | null {
    const n = this.pts.length;
    if (RING.has(this.tool) && n === 3) { const [a, b, c] = this.pts; return [a[0] + c[0] - b[0], a[1] + c[1] - b[1], a[2]]; }
    if ((this.tool === 'wall' || RING.has(this.tool)) && n >= 3) return this.pts[0];
    return null;
  }

  private infer(px: number, py: number): Inferred | null {
    const raw = bimStage.layer?.groundAt(px, py, this.storeyZ());
    if (!raw) return null;
    const tol = this.tolerance(px, py, raw);
    const now = performance.now();
    if (now - this.hitAt > 60) { this.hitAt = now; this.hit = bimStage.layer?.surfaceAt(px, py) ?? null; }
    const hit = this.hit;
    const corners = hit ? hit.corners.filter((c) => { const s = bimStage.layer?.screenOf(c); return !!s && Math.hypot(s.x - px, s.y - py) < 12; }).map((c): Vec3 => [c[0], c[1], raw[2]]) : [];
    return infer.solve(raw, this.pts.length ? this.pts[this.pts.length - 1] : null, tol, this.ghost(), corners);
  }

  private move(px: number, py: number): void {
    this.screen = [px, py];
    const r = this.infer(px, py);
    if (!r) return;
    this.seen = r;
    this.hover = this.pts.length && (MULTI.has(this.tool) || this.tool === 'tape') ? this.typedPoint(r.p) : null;
    this.paint();
  }

  private typedPoint(p: Vec3): Vec3 {
    const d = Number(this.typed);
    const last = this.pts[this.pts.length - 1];
    if (!this.typed || !Number.isFinite(d) || d <= 0 || !last) return p;
    const dx = p[0] - last[0], dy = p[1] - last[1];
    const l = Math.hypot(dx, dy) || 1;
    return [last[0] + (dx / l) * d, last[1] + (dy / l) * d, p[2]];
  }

  private paint(): void {
    const pts = this.hover ? [...this.pts, this.hover] : [...this.pts];
    if (RING.has(this.tool) && pts.length > 2) pts.push(pts[0]);
    bimStage.layer?.setPreview(pts);
    const z = this.storeyZ();
    const r = this.tool ? this.seen : null;
    const label = r ? (this.typed ? `${this.typed} mm typed · Enter to place` : r.label) : '';
    const ghost = this.ghost();
    const extra = ghost && this.hover ? [{ a: this.hover, b: ghost, kind: 'ghost' as const }] : [];
    bimStage.layer?.setGuides(this.tool ? [...infer.guideLines(z), ...(r?.guides ?? []), ...extra] : [], r ? { p: this.hover ?? r.p, label: ghost && !this.typed ? `${label}${label ? ' · ' : ''}Tab to close` : label, snap: r.snap } : null);
  }

  place(): void {
    if (this.hover) this.put(this.hover);
    this.typed = '';
    this.paint();
  }

  acceptGhost(): void {
    const g = this.ghost();
    if (!g) return;
    const closing = g === this.pts[0];
    if (!(closing && RING.has(this.tool))) this.put(g);
    if (closing || RING.has(this.tool)) this.finish();
  }

  axis(a: 'x' | 'y'): void {
    infer.lock = infer.lock === a ? null : a;
    this.move(this.screen[0], this.screen[1]);
  }

  clearGuides(): void { infer.clearGuides(); this.paint(); }

  retype(): void { this.move(this.screen[0], this.screen[1]); }

  private click(px: number, py: number): boolean {
    const layer = bimStage.layer;
    if (!layer || !this.tool) return false;
    const r = this.infer(px, py);
    if (!r) return true;
    this.put(this.pts.length ? this.typedPoint(r.p) : r.p);
    this.typed = '';
    this.paint();
    return true;
  }

  private put(p: Vec3): void {
    const storey = this.activeStorey();
    if (this.tool === 'tape') {
      if (!this.pts.length) { this.pts = [p]; return; }
      infer.addGuide(this.pts[0], p);
      this.pts = [];
      this.hover = null;
      return;
    }
    if (this.tool === 'column') { void bim.build('POST', 'elements', { kind: 'column', storey, at: this.world(p) }); return; }
    if (this.tool === 'object') { void bim.build('POST', 'elements', { kind: 'object', storey, definition: this.options.object, at: this.world(p) }); return; }
    if (this.tool === 'door' || this.tool === 'window') { void bim.build('POST', 'elements', { kind: this.tool, storey, near: this.world(p) }); return; }
    if (this.tool === 'wall' && this.pts.length) {
      const a = this.world(this.pts[this.pts.length - 1]);
      void bim.build('POST', 'elements', { kind: 'wall', storey, start: a, end: this.world(p), thickness: Number(this.options.thickness) || 200, external: !!this.options.external });
    }
    this.pts.push(p);
  }

  finish(): void {
    const storey = this.activeStorey();
    const ring = this.pts.map((p) => this.world(p));
    if (this.tool === 'slab' && ring.length >= 3) void bim.build('POST', 'elements', { kind: 'slab', storey, outline: ring });
    if (this.tool === 'space' && ring.length >= 3) void bim.build('POST', 'elements', { kind: 'space', storey, outline: ring, name: String(this.options.name || 'Room') });
    if (this.tool === 'roof' && ring.length >= 3) void bim.build('POST', 'elements', { kind: 'roof', storey, outline: ring, roof: this.options.roof, slope: this.options.roof === 'flat' ? 0 : Number(this.options.slope) || 30 });
    if (this.tool === 'railing' && ring.length >= 2) void bim.build('POST', 'elements', { kind: 'railing', storey, path: ring });
    this.pts = [];
    this.hover = null;
    infer.reset();
    this.paint();
  }

  cancel(): void { if (this.tool) this.set(this.tool); }
}

export const tools = new Tools();

document.addEventListener('keydown', (e) => {
  if (!tools.tool || (e.target as HTMLElement)?.closest?.('input, textarea, select')) return;
  if (e.key === 'Enter') { e.preventDefault(); if (tools.typed) tools.place(); else tools.finish(); }
  else if (e.key === 'Escape') { e.preventDefault(); if (tools.typed) { tools.typed = ''; tools.retype(); } else if (tools.pts.length) tools.finish(); else tools.cancel(); }
  else if (e.key === 'Tab' && tools.ghost()) { e.preventDefault(); tools.acceptGhost(); }
  else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); tools.axis('x'); }
  else if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { e.preventDefault(); tools.axis('y'); }
  else if (tools.pts.length && /^[0-9.]$/.test(e.key)) { e.preventDefault(); tools.typed += e.key; tools.retype(); }
  else if (e.key === 'Backspace' && tools.typed) { e.preventDefault(); tools.typed = tools.typed.slice(0, -1); tools.retype(); }
  else if (e.key.toLowerCase() === 'g' && tools.tool === 'tape' && e.shiftKey) { e.preventDefault(); tools.clearGuides(); }
  if (e.defaultPrevented) e.stopPropagation();
}, true);
