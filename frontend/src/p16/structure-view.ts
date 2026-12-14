import * as THREE from 'three';
import { tokenHex, tokenHexCss } from '../canvas/ink';
import type { Rgba } from '../canvas/color';
import { MEDIA } from '../canvas/media';
import { el, q, setHidden, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import type { ViewLayer } from '../view3d/layer';
import { bimStage } from './stage';
import type { Json } from './store';

const MAGIC = 0x4d494246;
const HIDDEN = 31;
const RAMP: ReadonlyArray<readonly [string, Rgba]> = [
  ['--struct-ramp-0', MEDIA.gripCold], ['--struct-ramp-1', MEDIA.gripDynamic], ['--struct-ramp-2', MEDIA.analysisOk], ['--struct-ramp-3', MEDIA.analysisWarn], ['--struct-ramp-4', MEDIA.analysisDanger],
];

export interface Contour { field: string; label: string; unit: string; min: number; max: number; positions: number[]; indices: number[]; values: number[] }

export function decodeMesh(buf: ArrayBuffer): { pos: Float32Array; idx: Uint32Array } | null {
  if (buf.byteLength >= 40) {
    const head = new Uint32Array(buf, 0, 10);
    if (head[0] === MAGIC && head[1] === 1) {
      return { pos: new Float32Array(buf.slice(head[5], head[5] + head[2] * 12)), idx: new Uint32Array(buf.slice(head[6], head[6] + head[3] * 12)) };
    }
  }
  try {
    const j = JSON.parse(new TextDecoder().decode(buf)) as Json;
    const pos = ((j.positions ?? j.verts ?? []) as unknown[]).flat() as number[];
    const idx = ((j.indices ?? j.tris ?? []) as unknown[]).flat() as number[];
    return pos.length && idx.length ? { pos: new Float32Array(pos), idx: new Uint32Array(idx) } : null;
  } catch {
    return null;
  }
}

export const num = (v: number): string => (!Number.isFinite(v) ? '-' : v === 0 ? '0' : Math.abs(v) >= 1e5 || Math.abs(v) < 1e-2 ? v.toExponential(2) : String(Number(v.toPrecision(4))));

class StructureView implements ViewLayer {
  readonly group = new THREE.Group();
  private added = false;
  private readonly mode: THREE.Mesh;
  private readonly field: THREE.Mesh;
  private legend: HTMLElement | null = null;
  private hide = new Set<string>();
  private readonly owners = new Map<string, string[]>();
  private ramp: THREE.Color[] = [];
  private contour: Contour | null = null;

  constructor() {
    this.mode = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshLambertMaterial({ flatShading: true, side: THREE.DoubleSide }));
    this.field = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 }));
    this.mode.visible = this.field.visible = false;
    this.mode.frustumCulled = this.field.frustumCulled = false;
    this.group.add(this.mode, this.field);
  }

  private attach(): boolean {
    const vp = bimStage.vp;
    if (!vp) return false;
    if (!this.added) {
      this.added = true;
      this.legend = el('<div class="u8-legend" hidden><div class="u8-legend-title"></div><div class="u8-legend-body"><div class="u8-legend-bar"></div><div class="u8-legend-ticks"><span data-t="hi"></span><span data-t="mid"></span><span data-t="lo"></span></div></div><div class="u8-legend-foot"></div></div>');
      vp.host.append(this.legend);
      this.palette();
      vp.addLayer(this);
    }
    return true;
  }

  palette(): void {
    this.ramp = RAMP.map(([name, fb]) => new THREE.Color().setHex(tokenHex(name, fb, document.body)));
    (this.mode.material as THREE.MeshLambertMaterial).color.setHex(tokenHex('--bim-select', MEDIA.bimSelect, document.body));
    if (this.contour) this.paintField(this.contour);
    bimStage.vp?.invalidate();
  }

  private colourAt(f: number, out: THREE.Color): void {
    const r = this.ramp;
    const x = Math.max(0, Math.min(1, Number.isFinite(f) ? f : 0)) * (r.length - 1);
    const i = Math.min(r.length - 2, Math.floor(x));
    out.copy(r[i]).lerp(r[i + 1], x - i);
  }

  frame(): void {
    const shown = !!bimStage.layer?.group.visible;
    if (this.group.visible !== shown) this.group.visible = shown;
    if (this.legend) setHidden(this.legend, !(shown && this.contour && this.field.visible));
    for (const [id, p] of bimStage.layer?.parts ?? []) {
      const want = this.hide.has(id) ? 1 << HIDDEN : 1;
      if (p.mesh.layers.mask !== want) p.mesh.layers.mask = want;
    }
  }

  setHidden(owner: string, models: string[]): void {
    const was = (this.owners.get(owner) ?? []).join();
    if (was === models.join()) return;
    this.owners.set(owner, models);
    this.hide = new Set([...this.owners.values()].flat());
    if (this.attach()) bimStage.vp?.invalidate();
  }

  showMode(buf: ArrayBuffer | null): boolean {
    if (!this.attach()) return false;
    const d = buf ? decodeMesh(buf) : null;
    if (!d) { this.mode.visible = false; bimStage.vp?.invalidate(); return false; }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(d.pos, 3));
    geo.setIndex(new THREE.BufferAttribute(d.idx, 1));
    geo.computeVertexNormals();
    this.mode.geometry.dispose();
    this.mode.geometry = geo;
    this.mode.visible = true;
    bimStage.vp?.invalidate();
    return true;
  }

  clearMode(): void {
    if (!this.mode.visible) return;
    this.mode.visible = false;
    bimStage.vp?.invalidate();
  }

  showField(c: Contour | null): void {
    if (!this.attach()) return;
    this.contour = c;
    if (!c || !c.positions.length || !c.indices.length) { this.field.visible = false; bimStage.vp?.invalidate(); return; }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(c.positions), 3));
    geo.setIndex(new THREE.BufferAttribute(new Uint32Array(c.indices), 1));
    geo.setAttribute('color', new THREE.BufferAttribute(new Float32Array(c.positions.length), 3));
    geo.computeVertexNormals();
    this.field.geometry.dispose();
    this.field.geometry = geo;
    this.paintField(c);
    this.field.visible = true;
    bimStage.vp?.invalidate();
  }

  private paintField(c: Contour): void {
    const col = this.field.geometry.getAttribute('color') as THREE.BufferAttribute | undefined;
    if (!col) return;
    const arr = col.array as Float32Array;
    const span = c.max - c.min || 1;
    const tmp = new THREE.Color();
    for (let i = 0; i < c.values.length && i * 3 + 2 < arr.length; i++) {
      this.colourAt((c.values[i] - c.min) / span, tmp);
      arr[i * 3] = tmp.r; arr[i * 3 + 1] = tmp.g; arr[i * 3 + 2] = tmp.b;
    }
    col.needsUpdate = true;
    const lg = this.legend;
    if (!lg) return;
    setText(q(lg, '.u8-legend-title'), c.label);
    const bar = q(lg, '.u8-legend-bar');
    const g = `linear-gradient(to top, ${RAMP.map(([name, fb], i) => `${tokenHexCss(name, fb, document.body)} ${(i / (RAMP.length - 1)) * 100}%`).join(', ')})`;
    if (bar.style.background !== g) bar.style.background = g;
    setText(q(lg, '[data-t="hi"]'), num(c.max));
    setText(q(lg, '[data-t="mid"]'), num((c.min + c.max) / 2));
    setText(q(lg, '[data-t="lo"]'), num(c.min));
    setText(q(lg, '.u8-legend-foot'), `${t('min')} ${num(c.min)} · ${t('max')} ${num(c.max)}${c.unit ? ` ${c.unit}` : ''}`);
  }

  bounds(): null { return null; }

  dispose(): void {
    this.mode.geometry.dispose();
    this.field.geometry.dispose();
    (this.mode.material as THREE.Material).dispose();
    (this.field.material as THREE.Material).dispose();
    this.legend?.remove();
  }
}

export const structureView = new StructureView();
