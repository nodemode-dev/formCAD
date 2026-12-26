import * as THREE from 'three';
import { parseCss } from '../canvas/color';
import { tokenHex } from '../canvas/ink';
import type { ViewLayer } from '../view3d/layer';
import { DEFAULT_BODY_COLOR, type Palette } from '../view3d/kit';
import type { Vec3 } from '../view3d/types';
import type { Viewport3D } from '../view3d/viewport';

export interface PrintRow {
  body: number; name: string; size: number[]; fits: boolean; on_plate: boolean; closed: boolean;
  overhang_area_mm2: number; support_volume_mm3: number; bed_contact_mm2: number; thin_area_mm2: number | null; thinnest_mm: number | null; volume_mm3: number;
}
export interface PrintReport {
  plate: string; bed: number[]; wall_mm: number; angle_deg: number; items: PrintRow[]; overlaps: number[][]; advice: string[];
  overhang_area_mm2: number; support_volume_mm3: number; thin_area_mm2: number | null; fits: boolean; on_plate: boolean;
}
export interface PrintLook { report: PrintReport; bed: [number, number]; positions: Float32Array; kinds: Uint8Array }

export const KIND_TOKENS: ReadonlyArray<readonly [string, string]> = [['', ''], ['--pv-bed', '#22c55e'], ['--pv-support', '#ef4444'], ['--pv-thin', '#fbbf24']];

export function parseLook(buf: ArrayBuffer): PrintLook {
  const dv = new DataView(buf);
  const n = dv.getUint32(0, true);
  const report = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n))) as PrintReport;
  const at = 4 + n;
  if (String.fromCharCode(...new Uint8Array(buf, at, 4)) !== 'FPV1') throw new Error('The print view is not in a known format.');
  const count = dv.getUint32(at + 4, true);
  const start = at + 16;
  return {
    report,
    bed: [dv.getFloat32(at + 8, true), dv.getFloat32(at + 12, true)],
    positions: new Float32Array(buf.slice(start, start + count * 36)),
    kinds: new Uint8Array(buf.slice(start + count * 36, start + count * 37)),
  };
}

/** The parts as they lie on the plate, coloured by what the printer will find hard. */
export class PrintLayer implements ViewLayer {
  readonly group = new THREE.Group();
  private mesh: THREE.Mesh<THREE.BufferGeometry, THREE.MeshLambertMaterial> | null = null;
  private grid: THREE.LineSegments<THREE.BufferGeometry, THREE.LineBasicMaterial> | null = null;
  private marks: THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial> | null = null;
  private rim: THREE.LineLoop<THREE.BufferGeometry, THREE.LineBasicMaterial> | null = null;
  private box: { min: Vec3; max: Vec3 } | null = null;
  private held: PrintLook | null = null;

  constructor(private readonly vp: Viewport3D) { this.group.visible = false; }

  get shown(): boolean { return this.group.visible; }
  get look(): PrintLook | null { return this.held; }
  colorOf(kind: number): string { return `#${this.color(kind).getHexString()}`; }

  private color(kind: number): THREE.Color {
    if (!KIND_TOKENS[kind]?.[0]) return new THREE.Color(DEFAULT_BODY_COLOR);
    const [token, fallback] = KIND_TOKENS[kind] ?? KIND_TOKENS[0];
    return new THREE.Color().setHex(tokenHex(token, parseCss(fallback), document.body));
  }

  load(look: PrintLook): void {
    this.clear();
    this.held = look;
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(look.positions, 3));
    geo.setAttribute('color', new THREE.BufferAttribute(new Uint8Array(look.kinds.length * 9), 3, true));
    geo.computeVertexNormals();
    this.mesh = new THREE.Mesh(geo, new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide }));
    this.mesh.frustumCulled = false;
    this.group.add(this.mesh);
    const at: number[] = [];
    look.kinds.forEach((k, i) => { if (k >= 2) at.push(i * 3, i * 3 + 1, i * 3 + 2); });
    if (at.length) {
      const seen = new THREE.BufferGeometry();
      seen.setAttribute('position', geo.getAttribute('position'));
      seen.setAttribute('color', geo.getAttribute('color'));
      seen.setIndex(at);
      this.marks = new THREE.Mesh(seen, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide, transparent: true, opacity: 0.45, depthTest: false, depthWrite: false }));
      this.marks.renderOrder = 5;
      this.marks.frustumCulled = false;
      this.group.add(this.marks);
    }
    geo.computeBoundingBox();
    const [w, d] = look.bed;
    const lines: number[] = [];
    const step = Math.max(w, d) > 600 ? 50 : 10;
    for (let x = 0; x < w; x += step) lines.push(x, 0, 0, x, d, 0);
    for (let y = 0; y < d; y += step) lines.push(0, y, 0, w, y, 0);
    lines.push(w, 0, 0, w, d, 0, 0, d, 0, w, d, 0);
    const bed = new THREE.BufferGeometry();
    bed.setAttribute('position', new THREE.Float32BufferAttribute(lines, 3));
    this.grid = new THREE.LineSegments(bed, new THREE.LineBasicMaterial({ transparent: true, opacity: 0.45 }));
    this.grid.position.z = -0.02;
    this.group.add(this.grid);
    const edge = new THREE.BufferGeometry();
    edge.setAttribute('position', new THREE.Float32BufferAttribute([0, 0, 0, w, 0, 0, w, d, 0, 0, d, 0], 3));
    this.rim = new THREE.LineLoop(edge, new THREE.LineBasicMaterial());
    this.group.add(this.rim);
    const b = geo.boundingBox;
    if (b && !b.isEmpty()) {
      const more = Math.max(b.max.x - b.min.x, b.max.y - b.min.y, 20) * 0.35;
      this.box = { min: [b.min.x - more, b.min.y - more, 0], max: [b.max.x + more, b.max.y + more, b.max.z] };
    }
    this.paint();
    this.group.visible = true;
    this.vp.invalidate();
  }

  private paint(): void {
    const look = this.held;
    if (!look || !this.mesh || !this.grid) return;
    const rgb = KIND_TOKENS.map((_, k) => this.color(k).toArray().map((v) => Math.round(v * 255)));
    const attr = this.mesh.geometry.getAttribute('color') as THREE.BufferAttribute;
    const out = attr.array as Uint8Array;
    for (let i = 0; i < look.kinds.length; i++) {
      const c = rgb[look.kinds[i]] ?? rgb[0];
      for (let k = 0; k < 9; k++) out[i * 9 + k] = c[k % 3];
    }
    attr.needsUpdate = true;
    this.rim?.material.color.setHex(tokenHex('--accent-color', parseCss('#9a7bd8'), document.body));
    this.grid.material.color.setHex(tokenHex('--text-muted', parseCss('#6b7280'), document.body));
  }

  setShown(on: boolean): void {
    const next = on && !!this.held;
    if (this.group.visible === next) return;
    this.group.visible = next;
    this.vp.invalidate();
  }

  clear(): void {
    for (const o of [this.mesh, this.marks, this.grid, this.rim]) if (o) { this.group.remove(o); o.geometry.dispose(); o.material.dispose(); }
    this.mesh = null;
    this.marks = null;
    this.grid = null;
    this.rim = null;
    this.box = null;
    this.held = null;
    this.group.visible = false;
    this.vp.invalidate();
  }

  /** Whether these bounds hold what the view was last fitted to. */
  beyond(before: { min: Vec3; max: Vec3 } | null): boolean {
    const b = this.box;
    return !!b && (!before || [0, 1, 2].some((k) => b.min[k] < before.min[k] - 1e-3 || b.max[k] > before.max[k] + 1e-3));
  }

  bounds(): { min: Vec3; max: Vec3 } | null {
    return this.group.visible ? this.box : null;
  }

  palette(_pal: Palette): void { this.paint(); this.vp.invalidate(); }

  dispose(): void { this.clear(); }
}
