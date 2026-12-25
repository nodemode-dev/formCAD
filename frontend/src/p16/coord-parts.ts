import * as THREE from 'three';
import '../styles/coord.css';
import { req } from '../u8/net';
import { t } from '../ui/i18n';
import { bimStage } from './stage';
import { bim, type Json, type Pick } from './store';

export const FAMILY: Record<string, string[]> = {
  '#structure': ['IfcBeam', 'IfcColumn', 'IfcSlab', 'IfcFooting', 'IfcPile', 'IfcMember', 'IfcPlate'],
  '#services': ['IfcDistributionElement'],
};
const KIND: Record<string, string> = { protrusion: 'Overlap', pierce: 'Overlap', intersection: 'Overlap', clearance: 'Gap', collision: 'Touching' };

let ids = new Map<string, string>();

export async function ownIds(): Promise<void> {
  const id = bim.docId;
  const r = bim.models().some((m) => m.native) ? await req<Json>('GET', bim.url('own-ids')).catch(() => null) : null;
  if (id === bim.docId) ids = new Map(Object.entries((r?.ids ?? {}) as Record<string, string>));
}

export const own = (guid: string): string => ids.get(guid) ?? guid;

export const said = (cls: unknown): string => String(cls).replace(/^Ifc/, '').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/ Standard Case$/, '');

export function pairName(c: Json): string {
  return `${said(c.a_class)} ${c.a_name || c.a} · ${said(c.b_class)} ${c.b_name || c.b}`;
}

export function gapWord(c: Json): string {
  const d = Number(c.distance ?? 0);
  return c.type === 'collision' ? t(KIND.collision) : `${t(KIND[String(c.type)] ?? 'Overlap')} ${d > 0 && d < 10 ? d.toFixed(1) : Math.round(d)} mm`;
}

export function classesOf(model: string): string[] {
  const ids2 = model ? [model] : [...(bimStage.layer?.parts.keys() ?? [])];
  return [...new Set(ids2.flatMap((m) => (bimStage.layer?.parts.get(m)?.elements ?? []).map((x) => x.cls)))].filter((c) => !['IfcSpace', 'IfcSite', 'IfcOpeningElement'].includes(c)).sort();
}

function seek(guid: string, model = ''): Pick | null {
  const want = own(guid);
  const parts = bimStage.layer?.parts;
  if (!parts) return null;
  for (const id of new Set([...(model ? [model] : []), ...parts.keys()])) {
    const e = parts.get(id)?.elements.find((x) => x.guid === want);
    if (e) return { model: id, id: e.id, guid: e.guid, cls: e.cls };
  }
  return null;
}

export function pickAll(guids: string[], models: string[] = []): Pick[] {
  const found = guids.map((g, i) => seek(g, models[i])).filter((p): p is Pick => !!p);
  if (found.length) { bim.more = found.slice(1); bim.setPick(found[0], true); }
  return found;
}

export function focusOn(guid: string): boolean {
  const [p] = pickAll([guid]);
  if (p) bimStage.layer?.focus(p);
  return !!p;
}

export function look(cam: Json, animate = true): void {
  const vp = bimStage.vp;
  if (!vp || !cam?.target) return;
  const at = cam.target as [number, number, number];
  const back = new THREE.Vector3(...(cam.direction as [number, number, number])).normalize().multiplyScalar(-1);
  vp.rig.fitBox([at[0] - 1500, at[1] - 1500, at[2] - 1200], [at[0] + 1500, at[1] + 1500, at[2] + 1200], animate, back);
}

export function paintPairs(rows: Json[]): void {
  const map = new Map<string, string>();
  for (const c of rows) { map.set(own(String(c.a)), '--bim-clash'); if (!map.has(own(String(c.b)))) map.set(own(String(c.b)), '--bim-added'); }
  bimStage.layer?.tint(map.size ? map : null);
}

export function shot(): string {
  const c = bimStage.vp?.snapshot();
  if (!c || !c.width || !c.height) return '';
  const k = Math.min(1, 1280 / Math.max(c.width, c.height));
  const out = document.createElement('canvas');
  out.width = Math.max(1, Math.round(c.width * k));
  out.height = Math.max(1, Math.round(c.height * k));
  out.getContext('2d')?.drawImage(c, 0, 0, out.width, out.height);
  return out.toDataURL('image/png');
}

export const drawn = (): Promise<void> => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r())));

const RED = 0xef4444, GREEN = 0x22c55e;
const ghosts = new Map<string, THREE.Mesh>();
let pair: string[] = [];
let solid: THREE.Mesh[] = [];

function piece(guid: string, colour: number): THREE.Mesh | null {
  const p = seek(guid);
  const part = p && bimStage.layer?.parts.get(p.model);
  if (!p || !part) return null;
  const e = part.elements.findIndex((x) => x.id === p.id);
  if (e < 0) return null;
  const from = part.mesh.geometry.getAttribute('position') as THREE.BufferAttribute;
  const pos = new Float32Array(part.tn[e] * 9);
  for (let i = 0; i < part.tn[e] * 3; i++) { const v = part.idx[part.t0[e] * 3 + i]; pos[i * 3] = from.getX(v); pos[i * 3 + 1] = from.getY(v); pos[i * 3 + 2] = from.getZ(v); }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.computeVertexNormals();
  return new THREE.Mesh(geo, new THREE.MeshLambertMaterial({ color: colour, flatShading: true, side: THREE.DoubleSide }));
}

function clear(): void {
  for (const m of [...solid, ...ghosts.values()]) { m.removeFromParent(); (m.material as THREE.Material).dispose(); }
  for (const m of solid) m.geometry.dispose();
  solid = [];
  ghosts.clear();
  for (const part of bimStage.layer?.parts.values() ?? []) (part.mesh.material as THREE.Material).visible = true;
}

export function spotlight(guids: string[]): void {
  const had = pair.length;
  pair = guids;
  const layer = bimStage.layer;
  if (!layer || (!had && !guids.length)) return;
  clear();
  solid = guids.map((g, i) => piece(g, i ? GREEN : RED)).filter((m): m is THREE.Mesh => !!m);
  if (!solid.length) { pair = []; bimStage.vp?.invalidate(); return; }
  for (const [id, part] of layer.parts) {
    (part.mesh.material as THREE.Material).visible = false;
    const g = new THREE.Mesh(part.mesh.geometry, new THREE.MeshLambertMaterial({ vertexColors: true, flatShading: true, side: THREE.DoubleSide, transparent: true, opacity: 0.14, depthWrite: false }));
    g.visible = part.mesh.visible;
    g.renderOrder = 2;
    ghosts.set(id, g);
    layer.group.add(g);
  }
  layer.group.add(...solid);
  bimStage.vp?.invalidate();
}

bimStage.synced.add(() => { if (pair.length) spotlight(pair); });
bim.onSwitch(() => spotlight([]));
bim.onPick(() => { if (pair.length && !bim.pick) spotlight([]); });
