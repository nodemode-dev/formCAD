import * as THREE from 'three';
import { tokenHex, tokenHexCss } from '../../canvas/ink';
import { MEDIA } from '../../canvas/media';
import { bimStage } from '../../p16/stage';
import { bim, type Json } from '../../p16/store';
import type { Projector, ViewLayer } from '../../view3d/layer';
import type { InkColors } from '../../view3d/overlay';
import type { Vec3 } from '../../view3d/types';
import type { Viewport3D } from '../../view3d/viewport';
import { linePoints } from './grid-points';

const SHOWN = new Set(['steel', 'model']);

/** The grid lines of the building with their names, at the level that is drawn on. */
export class GridLines implements ViewLayer {
  readonly group = new THREE.Group();
  private readonly lines = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ transparent: true, opacity: 0.8 }));
  private names: Array<{ p: Vec3; to: Vec3; name: string }> = [];
  private box: { min: Vec3; max: Vec3 } | null = null;
  private stamp = '';

  constructor(private readonly vp: Viewport3D) {
    this.lines.frustumCulled = false;
    this.group.add(this.lines);
    this.group.visible = false;
    this.palette();
    bim.onChange(() => this.sync());
    bimStage.synced.add(() => this.sync());
    this.sync();
  }

  palette(): void { (this.lines.material as THREE.LineBasicMaterial).color.setHex(tokenHex('--accent-color', MEDIA.bimSelect, document.body)); }

  bounds(): { min: Vec3; max: Vec3 } | null { return this.group.visible ? this.box : null; }

  frame(): void { if (this.group.visible && !bimStage.isOpen()) this.group.visible = false; }

  private sync(): void {
    const grids = (bim.building?.grids ?? []) as Json[];
    const on = bimStage.isOpen() && bim.isBim() && SHOWN.has(bim.area) && grids.length > 0;
    if (this.group.visible !== on) { this.group.visible = on; this.vp.invalidate(); }
    if (!on) return;
    const o = (bim.sum?.origin ?? [0, 0, 0]) as number[];
    const storeys = (bim.building?.storeys ?? []) as Json[];
    const at = storeys.find((s) => s.id === bim.storey) ?? storeys[0];
    const z = Number(at?.elevation ?? 0) - o[2];
    const stamp = JSON.stringify([bim.docId, grids, z, o]);
    if (stamp === this.stamp) return;
    this.stamp = stamp;
    const pos: number[] = [];
    const lo: Vec3 = [Infinity, Infinity, z], hi: Vec3 = [-Infinity, -Infinity, z + Number(at?.height ?? 3000)];
    this.names = [];
    for (const g of grids) {
      const p = linePoints(g).map((q): Vec3 => [q[0] - o[0], q[1] - o[1], z]);
      for (let i = 1; i < p.length; i++) pos.push(...p[i - 1], ...p[i]);
      for (const q of p) for (const a of [0, 1]) { lo[a] = Math.min(lo[a], q[a]); hi[a] = Math.max(hi[a], q[a]); }
      this.names.push({ p: p[0], to: p[1], name: String(g.name) });
    }
    this.box = { min: lo, max: hi };
    this.lines.geometry.dispose();
    this.lines.geometry = new THREE.BufferGeometry();
    this.lines.geometry.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    this.vp.updateBounds();
    this.vp.invalidate();
  }

  draw(g: CanvasRenderingContext2D, project: Projector, ink: InkColors): void {
    if (!this.group.visible) return;
    const line = tokenHexCss('--accent-color', MEDIA.bimSelect, document.body);
    g.save();
    g.font = '600 11px Inter, system-ui, sans-serif';
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    g.lineWidth = 1.2;
    for (const n of this.names) {
      const a = project(n.p), b = project(n.to);
      if (!a) continue;
      const r = Math.max(10, g.measureText(n.name).width / 2 + 5);
      const l = b ? Math.hypot(a.x - b.x, a.y - b.y) || 1 : 1;
      const x = b ? a.x + ((a.x - b.x) / l) * r : a.x, y = b ? a.y + ((a.y - b.y) / l) * r : a.y;
      g.beginPath();
      g.arc(x, y, r, 0, Math.PI * 2);
      g.fillStyle = ink.tipBg;
      g.strokeStyle = line;
      g.fill();
      g.stroke();
      g.fillStyle = ink.tipText;
      g.fillText(n.name, x, y + 0.5);
    }
    g.restore();
  }

  dispose(): void { this.lines.geometry.dispose(); (this.lines.material as THREE.Material).dispose(); }
}
