import type { Vec3 } from '../view3d/types';
import { bimStage } from './stage';
import { bim, type Json } from './store';

export type Tool = '' | 'wall' | 'slab' | 'space' | 'roof' | 'column' | 'door' | 'window' | 'object' | 'railing';

export const TOOLS: ReadonlyArray<readonly [Tool, string]> = [
  ['wall', 'Wall'], ['slab', 'Slab'], ['roof', 'Roof'], ['space', 'Space'], ['column', 'Column'], ['door', 'Door'], ['window', 'Window'], ['railing', 'Railing'], ['object', 'Object'],
];

const MULTI = new Set<Tool>(['wall', 'slab', 'space', 'roof', 'railing']);

class Tools {
  tool: Tool = '';
  pts: Vec3[] = [];
  options: Json = { thickness: 200, external: true, object: 'table', roof: 'hip', slope: 30, name: 'Room' };
  private subs = new Set<() => void>();
  private hover: Vec3 | null = null;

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
    this.paint();
    const layer = bimStage.layer;
    if (layer) {
      layer.clickHook = this.tool ? (x, y) => this.click(x, y) : null;
      layer.moveHook = this.tool && MULTI.has(this.tool) ? (x, y) => this.move(x, y) : null;
    }
    this.emit();
  }

  private move(px: number, py: number): void {
    const hit = bimStage.layer?.groundAt(px, py, this.storeyZ());
    if (!hit || !this.pts.length) return;
    this.hover = hit;
    this.paint();
  }

  private paint(): void {
    const pts = this.hover ? [...this.pts, this.hover] : [...this.pts];
    if (this.tool !== 'wall' && this.tool !== 'railing' && pts.length > 2) pts.push(pts[0]);
    bimStage.layer?.setPreview(pts);
  }

  private click(px: number, py: number): boolean {
    const layer = bimStage.layer;
    if (!layer || !this.tool) return false;
    const p = layer.groundAt(px, py, this.storeyZ());
    if (!p) return true;
    const storey = this.activeStorey();
    if (this.tool === 'column') { void bim.build('POST', 'elements', { kind: 'column', storey, at: this.world(p) }); return true; }
    if (this.tool === 'object') { void bim.build('POST', 'elements', { kind: 'object', storey, definition: this.options.object, at: this.world(p) }); return true; }
    if (this.tool === 'door' || this.tool === 'window') { void bim.build('POST', 'elements', { kind: this.tool, storey, near: this.world(p) }); return true; }
    if (this.tool === 'wall' && this.pts.length) {
      const a = this.world(this.pts[this.pts.length - 1]);
      void bim.build('POST', 'elements', { kind: 'wall', storey, start: a, end: this.world(p), thickness: Number(this.options.thickness) || 200, external: !!this.options.external });
    }
    this.pts.push(p);
    this.paint();
    return true;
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
    this.paint();
  }

  cancel(): void { if (this.tool) this.set(this.tool); }
}

export const tools = new Tools();

document.addEventListener('keydown', (e) => {
  if (!tools.tool || (e.target as HTMLElement)?.closest?.('input, textarea, select')) return;
  if (e.key === 'Enter') { e.preventDefault(); tools.finish(); }
  else if (e.key === 'Escape') { e.preventDefault(); if (tools.pts.length) tools.finish(); else tools.cancel(); }
});
