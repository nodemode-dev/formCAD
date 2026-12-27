import type { Vec3 } from '../view3d/types';
import { addDraw, change, type Sketch } from './draw';
import { bim, type Json } from './store';
import { tools } from './tools';

tools.usual({ rampWidth: 1200, rampSlope: 12, rampShape: 'straight', rampTurn: 'left', rampRise: 0 });

const rise = (storey: string): number => Number(tools.options.rampRise) || Number(((bim.building?.storeys ?? []) as Json[]).find((x) => x.id === storey)?.height ?? 3000);

/** The first flight and landing of the ramp that a click would make, drawn along the pointer. */
function rampPreview(s: Sketch): Vec3[] | null {
  const p = s.pts[0], h = s.hover;
  if (!p || !h) return null;
  const w = Number(s.options.rampWidth) || 1200, up = rise(tools.activeStorey());
  const n = Math.max(Math.ceil(up / 750), s.options.rampShape === 'straight' ? 1 : 2);
  const flight = (up / n) * (Number(s.options.rampSlope) || 12), land = Math.max(1525, w);
  const L = s.options.rampShape === 'straight' ? n * flight + (n - 1) * land : flight + land;
  const a = Math.atan2(h[1] - p[1], h[0] - p[0]), u = [Math.cos(a), Math.sin(a)], v = [-u[1], u[0]];
  const c = (x: number, y: number): Vec3 => [p[0] + u[0] * x + v[0] * y, p[1] + u[1] * x + v[1] * y, p[2]];
  return [c(0, -w / 2), c(L, -w / 2), c(L, w / 2), c(0, w / 2), c(0, -w / 2)];
}

addDraw(
  { id: 'ramp', label: 'Ramp', area: 'model', mode: 'two', hint: 'Click the foot of the ramp, then the way it goes up. Landings are put in where they are needed.', preview: rampPreview,
    run: (w, storey, o) => void change('POST', 'elements', { kind: 'ramp', storey, start: w[0], direction: (Math.atan2(w[1][1] - w[0][1], w[1][0] - w[0][0]) * 180) / Math.PI, width: Number(o.rampWidth) || 1200,
      slope: 100 / (Number(o.rampSlope) || 12), shape: o.rampShape ?? 'straight', turn: o.rampTurn ?? 'left', rise: rise(storey) }) },
  { id: 'separator', label: 'Room separator', area: 'model', mode: 'two', hint: 'Click from wall to wall where one room ends and the next begins.',
    run: (w, storey) => void change('POST', 'elements', { kind: 'separator', storey, start: w[0], end: w[1] }) },
);
