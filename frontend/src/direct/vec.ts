import type { Vec3 } from '../view3d/types';
import { add, cross, dot, len, mul, sub } from '../u8/geo';

export { add, cross, dot, len, mul, sub };

export const unit = (a: Vec3): Vec3 => { const n = len(a) || 1; return [a[0] / n, a[1] / n, a[2] / n]; };
export const dist = (a: Vec3, b: Vec3): number => len(sub(a, b));
export const lerp = (a: Vec3, b: Vec3, k: number): Vec3 => add(a, mul(sub(b, a), k));

export interface Plane { origin: Vec3; x: Vec3; y: Vec3; n: Vec3 }

const AXES: Vec3[] = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];

export function planeAt(origin: Vec3, normal: Vec3): Plane {
  const n = unit(normal);
  let best: Vec3 = [1, 0, 0];
  let least = 2;
  for (const a of AXES) { const c = Math.abs(dot(a, n)); if (c < least - 1e-9) { least = c; best = a; } }
  const x = unit(sub(best, mul(n, dot(best, n))));
  return { origin, x, y: cross(n, x), n };
}

export const flatten = (p: Vec3, pl: Plane): Vec3 => sub(p, mul(pl.n, dot(sub(p, pl.origin), pl.n)));
export const uv = (p: Vec3, pl: Plane): [number, number] => { const r = sub(p, pl.origin); return [dot(r, pl.x), dot(r, pl.y)]; };
export const at = (u: number, v: number, pl: Plane): Vec3 => add(pl.origin, add(mul(pl.x, u), mul(pl.y, v)));

export function niceStep(raw: number): number {
  if (!(raw > 0)) return 1;
  const p = 10 ** Math.floor(Math.log10(raw));
  const f = raw / p;
  return (f < 1.5 ? 1 : f < 3.5 ? 2 : f < 7.5 ? 5 : 10) * p;
}

export const STORED = 2.4e-7;
export const AIMED = 2e-6;

export function neat(v: number, error: number, size = Math.abs(v)): number {
  if (!(size > 0)) return v;
  const places = Math.max(0, Math.min(12, -Math.ceil(Math.log10(size * error))));
  return Number(v.toFixed(places)) + 0;
}

export const clean = (p: Vec3, error: number): Vec3 => { const size = Math.max(...p.map(Math.abs)); return [neat(p[0], error, size), neat(p[1], error, size), neat(p[2], error, size)]; };

export function fmt(v: number): string {
  const a = Math.abs(v);
  const d = a >= 100 ? 1 : a >= 1 ? 2 : 4;
  return String(Number(v.toFixed(d)));
}

export function parse(text: string): number | null {
  const s = text.trim().replace(',', '.');
  if (!s) return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}
