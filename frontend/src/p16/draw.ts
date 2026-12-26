import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import type { Vec3 } from '../view3d/types';
import { bim, type Json } from './store';

export type Mode = 'point' | 'two' | 'three' | 'path' | 'ring';
export interface Sketch { pts: Vec3[]; hover: Vec3 | null; wall: { a: number[]; b: number[]; t: number } | null; options: Json; storey?: string }
export interface Draw {
  id: string;
  label: string;
  area: string;
  mode: Mode;
  hint: string;
  z?: () => number;
  preview?: (s: Sketch) => Vec3[] | null;
  run: (world: number[][], storey: string, options: Json) => void;
}

const list: Draw[] = [];
export const draws = (): readonly Draw[] => list;
export const drawOf = (id: string): Draw | undefined => list.find((d) => d.id === id);
export function addDraw(...d: Draw[]): void { list.push(...d); }

export const typeFor = (kind: string, options: Json): Json => {
  if ((kind === 'beam' || kind === 'column') && options.profile && bim.area === 'steel') return { profile: options.profile, ...(options.grade ? { grade: options.grade } : {}) };
  const id = (options.types as Record<string, string> | undefined)?.[kind];
  return id && ((bim.building?.types ?? []) as Json[]).some((x) => x.id === id) ? { type: id } : {};
};
export const typeOf = (kind: string, options: Json): Json | undefined => {
  const id = typeFor(kind, options).type;
  return id ? ((bim.building?.types ?? []) as Json[]).find((x) => x.id === id) : undefined;
};

export function bulgeOf(a: number[], b: number[], c: number[]): number {
  const chord = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  const side = ((c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])) / chord;
  const along = ((c[0] - a[0]) * (b[0] - a[0]) + (c[1] - a[1]) * (b[1] - a[1])) / chord;
  const h = Math.abs(side), m = along - chord / 2;
  if (h < 1) return 0;
  const cy = (m * m + h * h - (chord * chord) / 4) / (2 * h);
  const sag = cy + Math.hypot(chord / 2, cy);
  return Math.max(-1, Math.min(1, (Math.sign(side) * 2 * sag) / chord));
}

export function arcPoints(a: Vec3, b: Vec3, bulge: number): Vec3[] {
  if (Math.abs(bulge) < 1e-6) return [a, b];
  const theta = 4 * Math.atan(bulge), chord = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  const r = chord / (2 * Math.sin(Math.abs(theta) / 2)), n = [-(b[1] - a[1]) / chord, (b[0] - a[0]) / chord];
  const d = Math.sqrt(Math.max(r * r - (chord / 2) ** 2, 0)) * ((theta > 0) === (Math.abs(theta) < Math.PI) ? 1 : -1);
  const cx = (a[0] + b[0]) / 2 + n[0] * d, cy = (a[1] + b[1]) / 2 + n[1] * d, a0 = Math.atan2(a[1] - cy, a[0] - cx);
  const steps = 24;
  return Array.from({ length: steps + 1 }, (_, k): Vec3 => [cx + r * Math.cos(a0 + (theta * k) / steps), cy + r * Math.sin(a0 + (theta * k) / steps), a[2]]);
}

export function box(at: Vec3, u: number[], w: number, d: number): Vec3[] {
  const n = [-u[1], u[0]];
  const c = (x: number, y: number): Vec3 => [at[0] + u[0] * x + n[0] * y, at[1] + u[1] * x + n[1] * y, at[2]];
  return [c(-w / 2, -d / 2), c(w / 2, -d / 2), c(w / 2, d / 2), c(-w / 2, d / 2), c(-w / 2, -d / 2)];
}

function onWall(kind: string, width: number) {
  return (s: Sketch): Vec3[] | null => {
    const w = s.wall, h = s.hover;
    if (!w || !h) return null;
    const L = Math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]) || 1, u = [(w.b[0] - w.a[0]) / L, (w.b[1] - w.a[1]) / L];
    const wide = Number(typeOf(kind, s.options)?.width ?? s.options[`${kind}Width`] ?? width);
    const k = Math.max(Math.min(wide / 2, L / 2), Math.min(L - Math.min(wide / 2, L / 2), (h[0] - w.a[0]) * u[0] + (h[1] - w.a[1]) * u[1]));
    const at: Vec3 = [w.a[0] + u[0] * k, w.a[1] + u[1] * k, h[2]], ring = box(at, u, wide, w.t);
    if (kind !== 'door') return ring;
    const side = (h[0] - w.a[0]) * -u[1] + (h[1] - w.a[1]) * u[0] < 0 ? -1 : 1, way = s.options.doorSwing === 'right' ? -1 : 1;
    const c = (x: number, y: number): Vec3 => [at[0] + u[0] * x - u[1] * y * side, at[1] + u[1] * x + u[0] * y * side, at[2]];
    const swing = Array.from({ length: 13 }, (_, i) => { const a = (Math.PI / 2) * (1 - i / 12); return c(way * (wide * Math.cos(a) - wide / 2), w.t / 2 + wide * Math.sin(a)); });
    return [...ring, c((-way * wide) / 2, -w.t / 2), c((-way * wide) / 2, w.t / 2), ...swing, c((-way * wide) / 2, w.t / 2)];
  };
}

/** The band a wall fills when it is drawn from one point to the next along its middle or a face. */
export function wallBand(a: Vec3, b: Vec3, o: Json): Vec3[] {
  const L = Math.hypot(b[0] - a[0], b[1] - a[1]);
  if (L < 1) return [a, b];
  const d = Number(typeOf('wall', o)?.thickness ?? o.thickness) || 200, u = [(b[0] - a[0]) / L, (b[1] - a[1]) / L], k = o.wallLine === 'left' ? -d / 2 : o.wallLine === 'right' ? d / 2 : 0;
  return box([(a[0] + b[0]) / 2 - u[1] * k, (a[1] + b[1]) / 2 + u[0] * k, a[2]], u, L, d);
}

export const wallRaw = (o: Json): Json => ({ thickness: Number(o.thickness) || 200, external: !!o.external, ...typeFor('wall', o) });

export const sizesFor = (kind: string, o: Json): Json => (typeFor(kind, o).type ? {} : kind === 'door' ? { width: Number(o.doorWidth) || 900, height: Number(o.doorHeight) || 2100 } : { width: Number(o.windowWidth) || 1200, height: Number(o.windowHeight) || 1200, sill: Number(o.windowSill ?? 900) });

export async function change(method: string, tail: string, body?: unknown): Promise<Json | null> {
  const r = await bim.build<Json>(method, tail, body);
  for (const line of ((r?.notes ?? []) as string[]).slice(0, 3)) toast(line);
  return r;
}

const post = (body: Json): void => { void change('POST', 'elements', body); };

const roofLift = (storey: string, o: Json): number => (o.roofAt === 'floor' ? 0 : Number(((bim.building?.storeys ?? []) as Json[]).find((x) => x.id === storey)?.height ?? 0));

export function fromWalls(kind: string, storey: string, o: Json, where: Json): Promise<Json | null> {
  const more: Record<string, Json> = { slab: {}, ceiling: Number(o.ceiling) ? { height: Number(o.ceiling) } : {}, roof: { roof: o.roof, slope: o.roof === 'flat' ? 0 : Number(o.slope) || 30, offset: roofLift(storey, o), overhang: Number(o.overhang) || 0 } };
  return change('POST', 'from-walls', { kind, storey, side: kind === 'ceiling' ? 'inner' : o.wallSide ?? 'outer', ...more[kind], ...typeFor(kind, o), ...where });
}

export const doorPreview = onWall('door', 900);
export const windowPreview = onWall('window', 1200);

function stairPreview(s: Sketch): Vec3[] | null {
  const p = s.pts[0], h = s.hover;
  if (!p || !h) return null;
  const o = s.options, ty = typeOf('stair', o);
  const w = Number(ty?.width ?? o.stairWidth ?? 1000), g = Number(ty?.going ?? 250);
  const st = ((bim.building?.storeys ?? []) as Json[]).find((x) => x.id === s.storey) ?? ((bim.building?.storeys ?? []) as Json[])[0];
  const n = Math.max(2, Math.round(Number(st?.height ?? 3000) / 175));
  const a = Math.atan2(h[1] - p[1], h[0] - p[0]), u = [Math.cos(a), Math.sin(a)], v = [-u[1], u[0]];
  const side = o.stairTurn === 'right' ? -1 : 1;
  const c = (x: number, y: number): Vec3 => [p[0] + u[0] * x + v[0] * y * side, p[1] + u[1] * x + v[1] * y * side, p[2]];
  const shape = String(o.stairShape ?? 'straight');
  if (shape === 'straight' || shape === 'spiral') return [c(0, -w / 2), c(n * g, -w / 2), c(n * g, w / 2), c(0, w / 2), c(0, -w / 2)];
  const wind = shape === 'winder' ? 3 : shape === 'uwinder' ? 6 : 0;
  const n1 = Math.floor((n - wind) / 2), n2 = n - wind - n1, L1 = n1 * g, L2 = n2 * g;
  if (shape === 'l' || shape === 'winder') return [c(0, -w / 2), c(L1 + w, -w / 2), c(L1 + w, w / 2 + L2), c(L1, w / 2 + L2), c(L1, w / 2), c(0, w / 2), c(0, -w / 2)];
  return [c(0, -w / 2), c(L1 + w, -w / 2), c(L1 + w, 1.5 * w), c(L1 - L2, 1.5 * w), c(L1 - L2, w / 2), c(0, w / 2), c(0, -w / 2)];
}

const shift = (copy: boolean) => (w: number[][], _storey: string, o: Json): void => {
  const p = bim.pick;
  if (p?.model !== 'B') { toast(t('Pick an element first, then choose Move or Copy.')); return; }
  void change('POST', 'move', { elements: bim.picked(), dx: w[1][0] - w[0][0], dy: w[1][1] - w[0][1], copy, stretch: o.joined !== false });
};
const cut = (both: boolean) => (w: number[][], storey: string): void => { void change('POST', 'walls/trim', { storey, near: w[0], near2: w[1], both }); };

addDraw(
  { id: 'wallbox', label: 'Walls around', area: 'model', mode: 'two', hint: 'Click two opposite corners. Four walls and the room in them are made in one step.',
    preview: (s) => (s.pts[0] && s.hover ? [s.pts[0], [s.hover[0], s.pts[0][1], s.pts[0][2]], [s.hover[0], s.hover[1], s.pts[0][2]], [s.pts[0][0], s.hover[1], s.pts[0][2]], s.pts[0]] : null),
    run: (w, storey, o) => void change('POST', 'plan/box', { storey, a: w[0], b: w[1], line: o.boxLine, ...wallRaw(o), ...(o.boxRoom ? { room: o.name === 'Room' ? '' : o.name } : {}) }) },
  { id: 'plandim', label: 'Dimension', area: 'model', mode: 'path', hint: 'In the plan, click two wall faces, corners, openings or grid lines or more, then click beside them to place the line.', run: () => undefined },
  { id: 'planrow', label: 'Dimension a row', area: 'model', mode: 'path', hint: 'In the plan, click twice to draw a line across walls. Every wall face it crosses is dimensioned.', run: () => undefined },
  { id: 'move', label: 'Move', area: 'model', mode: 'two', hint: 'Pick an element first, then click where to take hold and where it goes.', run: shift(false) },
  { id: 'copy', label: 'Copy', area: 'model', mode: 'two', hint: 'Pick an element first, then click where to take hold and where the copy goes.', run: shift(true) },
  { id: 'arcwall', label: 'Curved wall', area: 'model', mode: 'three', hint: 'Click the start, the end, then a point the wall bends through.',
    preview: (s) => (s.pts.length === 2 && s.hover ? arcPoints(s.pts[0], s.pts[1], bulgeOf(s.pts[0], s.pts[1], s.hover)) : null),
    run: (w, storey, o) => post({ kind: 'wall', storey, start: w[0], end: w[1], bulge: bulgeOf(w[0], w[1], w[2]), thickness: Number(o.thickness) || 200, external: !!o.external, ...typeFor('wall', o) }) },
  { id: 'curtain', label: 'Curtain wall', area: 'model', mode: 'two', hint: 'Click where the curtain wall starts and ends.', run: (w, storey, o) => post({ kind: 'curtain', storey, start: w[0], end: w[1], ...typeFor('curtain', o) }) },
  { id: 'beam', label: 'Beam', area: 'model', mode: 'two', hint: 'Click where the beam starts and ends; it sits at the top of the storey.', run: (w, storey, o) => post({ kind: 'beam', storey, start: w[0], end: w[1], ...typeFor('beam', o) }) },
  { id: 'stair', label: 'Stair', area: 'model', mode: 'two', hint: 'Click the foot of the stair, then the way it goes up.', preview: stairPreview,
    run: (w, storey, o) => post({ kind: 'stair', storey, start: w[0], direction: (Math.atan2(w[1][1] - w[0][1], w[1][0] - w[0][0]) * 180) / Math.PI, shape: o.stairShape ?? 'straight', turn: o.stairTurn ?? 'left', width: Number(o.stairWidth) || 1000, waist: Number(o.stairWaist) || 0, ...typeFor('stair', o) }) },
  { id: 'stairrail', label: 'Stair railing', area: 'model', mode: 'point', hint: 'Click near the side of a stair.', run: (w, storey, o) => post({ kind: 'railing', storey, near: w[0], ...typeFor('railing', o) }) },
  { id: 'ceiling', label: 'Ceiling', area: 'model', mode: 'ring', hint: 'Click the corners of the ceiling. Enter closes it.', run: (w, storey, o) => post({ kind: 'ceiling', storey, outline: w, ...(Number(o.ceiling) ? { height: Number(o.ceiling) } : {}), ...typeFor('ceiling', o) }) },
  { id: 'room', label: 'Room', area: 'model', mode: 'point', hint: 'Click inside walls that close; the room follows them.', run: (w, storey, o) => void bim.build('POST', 'rooms/at', { storey, at: w[0], name: o.name === 'Room' ? '' : o.name }) },
  { id: 'hole', label: 'Opening', area: 'model', mode: 'ring', hint: 'Click the corners of the hole. Enter closes it.', run: (w, storey, o) => post({ kind: 'opening', storey, outline: w, ...(o.through === 'shaft' ? { top: { storey: ((bim.building?.storeys ?? []) as Json[]).slice(-1)[0]?.id } } : { through: o.through ?? 'slab' }) }) },
  { id: 'wallhole', label: 'Wall opening', area: 'model', mode: 'point', hint: 'Click a wall to cut an opening without a door or window.', preview: onWall('opening', 1000), run: (w, storey, o) => post({ kind: 'opening', storey, near: w[0], width: 1000, height: 2100, sill: 0, form: o.form ?? 'rect' }) },
  { id: 'dormer', label: 'Dormer', area: 'model', mode: 'point', hint: 'Click on a sloping roof where the front of the dormer stands.', run: (w, storey, o) => post({ kind: 'dormer', storey, near: w[0], width: Number(o.dormerWidth) || 1800, height: Number(o.dormerHeight) || 1500, roof: o.dormerRoof ?? 'gable' }) },
  { id: 'gridline', label: 'Grid line', area: 'model', mode: 'two', hint: 'Click where the grid line starts and ends.',
    run: (w) => {
      const [a, b] = w;
      const names = new Set(((bim.building?.grids ?? []) as Json[]).map((g) => String(g.name)));
      const upright = Math.abs(a[0] - b[0]) < Math.abs(a[1] - b[1]);
      const next = (from: string[]): string => from.find((x) => !names.has(x)) ?? String(names.size + 1);
      const name = upright ? next(Array.from({ length: 200 }, (_, i) => String(i + 1))) : next([...'ABCDEFGHJKLMNPQRSTUVWXYZ']);
      if (Math.abs(a[0] - b[0]) < 1) void bim.build('POST', 'grids', { axis: 'x', name, offset: a[0], start: Math.min(a[1], b[1]), end: Math.max(a[1], b[1]) });
      else if (Math.abs(a[1] - b[1]) < 1) void bim.build('POST', 'grids', { axis: 'y', name, offset: a[1], start: Math.min(a[0], b[0]), end: Math.max(a[0], b[0]) });
      else void bim.build('POST', 'grids/free', { kind: 'line', name, start: a, end: b });
    } },
  { id: 'splitwall', label: 'Split wall', area: 'model', mode: 'point', hint: 'Click a wall where it is to become two.', run: (w, storey) => void change('POST', 'walls/split', { storey, at: w[0] }) },
  { id: 'trimwalls', label: 'Trim to corner', area: 'model', mode: 'two', hint: 'Click two walls, each on the part that stays. They are cut or lengthened to meet.', run: cut(true) },
  { id: 'extendwall', label: 'Extend to wall', area: 'model', mode: 'two', hint: 'Click the wall to lengthen or cut on the part that stays, then the wall it runs to.', run: cut(false) },
  { id: 'wallfloor', label: 'Floor from walls', area: 'model', mode: 'point', hint: 'Click inside a room. The floor follows the walls around it.', run: (w, storey, o) => void fromWalls('slab', storey, o, { at: w[0] }) },
  { id: 'wallceiling', label: 'Ceiling from walls', area: 'model', mode: 'point', hint: 'Click inside a room. The ceiling follows the walls around it.', run: (w, storey, o) => void fromWalls('ceiling', storey, o, { at: w[0] }) },
);
