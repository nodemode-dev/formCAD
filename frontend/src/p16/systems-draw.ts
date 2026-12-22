import type { Vec3 } from '../view3d/types';
import { addDraw, box, type Sketch } from './draw';
import { bim, type Json } from './store';
import { tools } from './tools';

tools.usual({ sysId: '', runKind: 'duct', runShape: 'round', runD: 250, runW: 400, runH: 250, runDn: 25, runLevel: 2700, eqKind: 'terminal', eqFixture: 'washbasin', eqFlow: 0, eqLevel: 2400, routeWalls: 'cross', routeClear: 50, routeHigh: 0,
  elKind: 'socket', elLoad: 0, elCircuit: '', elLevel: 300, wayKind: 'conduit', wayD: 20, wayW: 200, wayH: 60, wayLevel: 2700, insThick: 0, insMat: 'mineral wool' });

const opt = (k: string): number => Number(tools.options[k]) || 0;
const elevation = (): number => Number(((bim.building?.storeys ?? []) as Json[]).find((x) => x.id === tools.activeStorey())?.elevation ?? 0);
export const systemId = (): string => {
  const list = (bim.systems?.systems ?? []) as Json[];
  return list.some((s) => s.id === tools.options.sysId) ? String(tools.options.sysId) : String(list[list.length - 1]?.id ?? '');
};
const at = (w: number[], level: number): number[] => [w[0], w[1], elevation() + level];
export const sizeOf = (): Json => {
  const o = tools.options;
  const ins = opt('insThick') > 0 ? { insulation: { thickness: opt('insThick'), material: o.insMat } } : {};
  return o.runKind === 'pipe' ? { kind: 'pipe', dn: opt('runDn') || 25, ...ins } : { kind: 'duct', shape: o.runShape, d: opt('runD') || 250, w: opt('runW') || 400, h: opt('runH') || 250, ...ins };
};
const width = (): number => (tools.options.runKind === 'pipe' ? opt('runDn') + 6 : tools.options.runShape === 'rect' ? opt('runW') : opt('runD'));

export function ribbon(pts: Vec3[], w: number): Vec3[] | null {
  if (pts.length < 2) return null;
  const h = w / 2;
  const side = (i: number, s: number): Vec3 => {
    const a = pts[Math.max(0, i - 1)], b = pts[i], c = pts[Math.min(pts.length - 1, i + 1)];
    const n = (p: Vec3, q: Vec3): [number, number] => { const l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1; return [-(q[1] - p[1]) / l, (q[0] - p[0]) / l]; };
    const u = i ? n(a, b) : n(b, c), v = i < pts.length - 1 ? n(b, c) : n(a, b);
    const m = [u[0] + v[0], u[1] + v[1]];
    const k = (2 * h * s) / Math.max(m[0] * m[0] + m[1] * m[1], 0.5);
    return [b[0] + m[0] * k, b[1] + m[1] * k, b[2]];
  };
  const left = pts.map((_, i) => side(i, 1)), right = pts.map((_, i) => side(i, -1)).reverse();
  return [...left, ...right, left[0]];
}

const EQ: Record<string, [number, number]> = { 'air handler': [2000, 1000], chiller: [2000, 1000], boiler: [2000, 1000], radiator: [1000, 100], sprinkler: [60, 60], valve: [120, 120], damper: [300, 300] };
const FX: Record<string, [number, number]> = { washbasin: [550, 450], shower: [900, 900], bath: [1700, 750], sink: [800, 500], dishwasher: [600, 600], 'washing machine': [600, 600], 'washing machine 12 kg': [700, 800], wc: [370, 650], 'wc 9 l': [370, 650], 'floor drain': [150, 150] };
const DEV: Record<string, [number, number]> = { light: [600, 600], heater: [900, 100], motor: [400, 300], charger: [300, 150], appliance: [120, 60] };
const path = (w: () => number) => (s: Sketch): Vec3[] | null => ribbon(s.hover ? [...s.pts, s.hover] : s.pts, w());
const spot = (size: () => [number, number]) => (s: Sketch): Vec3[] | null => (s.hover ? box(s.hover, [1, 0], ...size()) : null);

const nudge = (w: number[][]): void => {
  const p = bim.pick;
  if (!p || (p.model !== 'Y' && p.model !== 'E')) return;
  void bim.docCall('POST', p.model === 'Y' ? 'systems/move' : 'electrical/move', { ids: [p.guid], by: [w[1][0] - w[0][0], w[1][1] - w[0][1], 0] });
};

addDraw(
  { id: 'sysrun', label: 'Duct or pipe', area: 'systems', mode: 'path', hint: 'Click along the run. It joins equipment and runs it ends on. Enter finishes.', z: () => opt('runLevel'), preview: path(width),
    run: (w) => void bim.docCall('POST', 'systems/runs', { ...sizeOf(), system: systemId(), path: w.map((p) => at(p, opt('runLevel'))), meet: true }) },
  { id: 'sysauto', label: 'Route around', area: 'systems', mode: 'two', hint: 'Click where the run starts and where it ends; the way around structure is found.', z: () => opt('runLevel'),
    run: (w) => {
      const inside = (p: number[]): Json | undefined => ((bim.systems?.equipment ?? []) as Json[]).find((e) => Math.abs(p[0] - e.at[0]) <= e.size[0] / 2 + 150 && Math.abs(p[1] - e.at[1]) <= e.size[1] / 2 + 150);
      const end = (p: number[]): unknown => inside(p)?.id ?? at(p, opt('runLevel'));
      void bim.docCall('POST', 'systems/route', { ...sizeOf(), system: systemId(), from: end(w[0]), to: end(w[1]), walls: tools.options.routeWalls, clearance: opt('routeClear'), ...(opt('routeHigh') ? { high: elevation() + opt('routeHigh') } : {}) });
    } },
  { id: 'sysequip', label: 'Equipment', area: 'systems', mode: 'point', hint: 'Click where the equipment stands.', z: () => opt('eqLevel'),
    preview: spot(() => (tools.options.eqKind === 'fixture' ? FX[String(tools.options.eqFixture)] : EQ[String(tools.options.eqKind)]) ?? [600, 600]),
    run: (w) => void bim.docCall('POST', 'systems/equipment', { kind: tools.options.eqKind, system: systemId(), at: at(w[0], opt('eqLevel')), flow: opt('eqFlow'), ...(tools.options.eqKind === 'fixture' ? { fixture: tools.options.eqFixture } : {}) }) },
  { id: 'elpanel', label: 'Panel', area: 'systems', mode: 'point', hint: 'Click where the distribution board hangs.', z: () => 1200, preview: spot(() => [500, 200]),
    run: (w) => void bim.docCall('POST', 'electrical/panels', { at: at(w[0], 1200) }) },
  { id: 'eldevice', label: 'Device', area: 'systems', mode: 'point', hint: 'Click where the device goes; it joins the chosen circuit.', z: () => opt('elLevel'), preview: spot(() => DEV[String(tools.options.elKind)] ?? [86, 40]),
    run: (w) => {
      const known = ((bim.electrical?.circuits ?? []) as Json[]).some((c) => c.id === tools.options.elCircuit);
      void bim.docCall('POST', 'electrical/devices', { kind: tools.options.elKind, at: at(w[0], opt('elLevel')), ...(opt('elLoad') ? { load: opt('elLoad') } : {}), ...(known ? { circuit: tools.options.elCircuit } : {}) });
    } },
  { id: 'elway', label: 'Conduit or tray', area: 'systems', mode: 'path', hint: 'Click along the cable way. Enter finishes.', z: () => opt('wayLevel'), preview: path(() => (tools.options.wayKind === 'tray' ? opt('wayW') : opt('wayD'))),
    run: (w) => void bim.docCall('POST', 'electrical/ways', { kind: tools.options.wayKind, path: w.map((p) => at(p, opt('wayLevel'))), d: opt('wayD') || 20, w: opt('wayW') || 200, h: opt('wayH') || 60, circuits: ((bim.electrical?.circuits ?? []) as Json[]).some((c) => c.id === tools.options.elCircuit) ? [tools.options.elCircuit] : [] }) },
  { id: 'sysmove', label: 'Move services', area: 'systems', mode: 'two', hint: 'Pick a run, device or piece of equipment first, then click where to take hold and where it goes.', z: () => opt('runLevel'), run: nudge },
);
