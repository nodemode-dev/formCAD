import * as THREE from 'three';
import { buffer, docUrl } from '../u8/net';
import type { BodyData } from '../view3d/types';
import type { Appearance } from './net';

export interface FaceMap { k: 'flat' | 'round' | 'box' | 'uv'; m?: number[]; b?: number[]; r?: number; s?: number; o?: [number, number]; pic?: string; uv: [[number, number, number], [number, number, number]] }
export interface PictureSet { size: [number, number]; turn: number; offset: [number, number]; px: [number, number]; name: string }
export interface FaceLook { faces: number[]; run?: [number, number]; material: Appearance; picture: string; map?: FaceMap; rgb?: number[]; set?: PictureSet }

const TAU = Math.PI * 2;
const KEEP = 80;
const pictures = new Map<string, THREE.Texture>();
const places = new Map<string, Float32Array>();
const asked = new Map<string, Promise<boolean>>();

async function fetchOne(doc: string, name: string): Promise<boolean> {
  const data = await buffer(docUrl(doc, `render/pictures/${encodeURIComponent(name)}`)).catch(() => null);
  if (!data) return false;
  if (name.endsWith('.uv')) { places.set(name, new Float32Array(data)); return true; }
  const url = URL.createObjectURL(new Blob([data], { type: name.endsWith('.png') ? 'image/png' : name.endsWith('.webp') ? 'image/webp' : 'image/jpeg' }));
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const tex = new THREE.Texture(img);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    tex.anisotropy = 8;
    tex.needsUpdate = true;
    pictures.set(name, tex);
    return true;
  } catch {
    return false;
  } finally {
    URL.revokeObjectURL(url);
  }
}

const wants = (rows: readonly FaceLook[]): string[] => rows.flatMap((r) => [r.picture, r.map?.pic ?? '']).filter(Boolean);
const have = (name: string): boolean => (name.endsWith('.uv') ? places.has(name) : pictures.has(name));

export const missing = (rows: readonly FaceLook[]): string[] => [...new Set(wants(rows))].filter((n) => !have(n));

export async function loadPictures(doc: string, rows: readonly FaceLook[]): Promise<boolean> {
  const names = missing(rows);
  const got = await Promise.all(names.map((n) => {
    const key = `${doc}:${n}`;
    let job = asked.get(key);
    if (!job) { job = fetchOne(doc, n).then((ok) => { if (!ok) window.setTimeout(() => asked.delete(key), 5000); return ok; }); asked.set(key, job); }
    return job;
  }));
  return got.some(Boolean);
}

export function trim(used: ReadonlySet<string>): void {
  if (pictures.size + places.size <= KEEP) return;
  for (const [n, tex] of pictures) if (!used.has(n)) { tex.dispose(); pictures.delete(n); }
  for (const n of [...places.keys()]) if (!used.has(n)) places.delete(n);
  asked.clear();
}

export const texture = (name: string): THREE.Texture | null => pictures.get(name) ?? null;

const row4 = (m: number[], k: number, x: number, y: number, z: number): number => m[k] * x + m[k + 1] * y + m[k + 2] * z + m[k + 3];

function wayBack(p: Float32Array, m: number[]): Float32Array {
  const out = new Float32Array(p.length);
  for (let i = 0; i < p.length; i += 3) for (let k = 0; k < 3; k++) out[i + k] = row4(m, k * 4, p[i], p[i + 1], p[i + 2]);
  return out;
}

export function layOut(p: Float32Array, map: FaceMap): Float32Array {
  const n = p.length / 3;
  const out = new Float32Array(n * 2);
  const [u, v] = map.uv;
  const m = map.m;
  const b = map.b ?? [0, 0, 0, 0, 0, 0];
  const put = (i: number, s: number, t: number): void => { out[i * 2] = u[0] * s + u[1] * t + u[2]; out[i * 2 + 1] = v[0] * s + v[1] * t + v[2]; };
  for (let c = 0; c + 2 < n; c += 3) {
    if (map.k === 'flat' && m) {
      for (let i = c; i < c + 3; i++) put(i, row4(m, 0, p[i * 3], p[i * 3 + 1], p[i * 3 + 2]), row4(m, 4, p[i * 3], p[i * 3 + 1], p[i * 3 + 2]));
      continue;
    }
    if (map.k === 'round' && m) {
      let first = 0;
      for (let i = c; i < c + 3; i++) {
        const x = p[i * 3], y = p[i * 3 + 1], z = p[i * 3 + 2];
        let a = Math.atan2(row4(m, 4, x, y, z), row4(m, 0, x, y, z));
        if (i === c) first = a; else a -= TAU * Math.round((a - first) / TAU);
        put(i, a * (map.r ?? 1) - (map.o?.[0] ?? 0), row4(m, 8, x, y, z) * (map.s ?? 1) - (map.o?.[1] ?? 0));
      }
      continue;
    }
    const q: number[][] = [];
    for (let i = c; i < c + 3; i++) {
      const x = p[i * 3], y = p[i * 3 + 1], z = p[i * 3 + 2];
      q.push(m ? [row4(m, 0, x, y, z), row4(m, 4, x, y, z), row4(m, 8, x, y, z)] : [x, y, z]);
    }
    const e = [0, 1, 2].map((k) => q[1][k] - q[0][k]), f = [0, 1, 2].map((k) => q[2][k] - q[0][k]);
    const nor = [e[1] * f[2] - e[2] * f[1], e[2] * f[0] - e[0] * f[2], e[0] * f[1] - e[1] * f[0]];
    const size = nor.map(Math.abs);
    const k = size[0] >= size[1] && size[0] >= size[2] ? 0 : size[1] >= size[2] ? 1 : 2;
    const up = nor[k] >= 0;
    q.forEach(([x, y, z], i) => {
      const s = k === 0 ? (up ? y - b[1] : b[4] - y) : k === 1 && up ? b[3] - x : x - b[0];
      const t = k < 2 ? z - b[2] : up ? y - b[1] : b[4] - y;
      put(c + i, s, t);
    });
  }
  return out;
}

export function trianglesFor(data: BodyData, look: FaceLook): number[] {
  const out: number[] = [];
  const n = data.triFace.length;
  if (look.run) { for (let t = look.run[0]; t < Math.min(n, look.run[0] + look.run[1]); t++) out.push(t); return out; }
  if (!look.faces.length) { for (let t = 0; t < n; t++) out.push(t); return out; }
  const set = new Set(look.faces);
  for (let t = 0; t < n; t++) if (set.has(data.triFace[t])) out.push(t);
  return out;
}

export function lookGeometry(data: BodyData, tris: readonly number[], map: FaceMap | undefined): THREE.BufferGeometry {
  const pos = new Float32Array(tris.length * 9), nor = new Float32Array(tris.length * 9);
  tris.forEach((t, i) => {
    for (let k = 0; k < 3; k++) {
      const v = data.indices[t * 3 + k] * 3, o = (i * 3 + k) * 3;
      for (let a = 0; a < 3; a++) { pos[o + a] = data.positions[v + a]; nor[o + a] = data.normals[v + a]; }
    }
  });
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
  const own = map?.k === 'uv' ? places.get(map.pic ?? '') : undefined;
  let uv = new Float32Array(tris.length * 6);
  if (own) { const from = tris[0] ?? 0; const whole = own.length >= data.triFace.length * 6; tris.forEach((t, i) => { const o = (whole ? t : t - from) * 6; if (o + 6 <= own.length) uv.set(own.subarray(o, o + 6), i * 6); }); }
  else if (map && map.k !== 'uv') uv = layOut(data.way ? wayBack(pos, data.way) : pos, map) as Float32Array<ArrayBuffer>;
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  return g;
}

export function viewMaterial(a: Appearance, map: THREE.Texture | null): THREE.MeshStandardMaterial {
  const see = Math.min(1, a.opacity * (1 - 0.72 * a.transmission));
  const m = new THREE.MeshStandardMaterial({ color: a.base_color, map, roughness: Math.max(0.28, a.roughness), metalness: Math.min(0.3, a.metallic * 0.3), side: THREE.DoubleSide, transparent: see < 0.999, opacity: see, polygonOffset: true });
  if (a.emissive_intensity > 0) { m.emissive.set(a.emissive); m.emissiveIntensity = Math.min(1, a.emissive_intensity); }
  return m;
}
