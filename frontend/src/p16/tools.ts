import type { Vec3 } from '../view3d/types';
import { bimStage } from './stage';
import { bim, NATIVE, type Json } from './store';
import { infer, type Inferred } from './infer';
import { box, change, doorPreview, drawOf, sizesFor, typeFor, wallBand, wallRaw, windowPreview, type Draw } from './draw';
import { isLengthKey, oneLength, oneSide, placeOf, placeWords, sidesOf, typedLabel } from './lengths';
import { plan } from './plan-view';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';

export type Tool = '' | 'wall' | 'slab' | 'space' | 'roof' | 'column' | 'door' | 'window' | 'object' | 'railing' | 'tape' | (string & {});

export const TOOLS: ReadonlyArray<readonly [Tool, string]> = [
  ['wall', 'Wall'], ['slab', 'Slab'], ['roof', 'Roof'], ['space', 'Space'], ['column', 'Column'], ['door', 'Door'], ['window', 'Window'], ['railing', 'Railing'], ['object', 'Object'], ['tape', 'Tape'],
];

const HINTS: Readonly<Record<string, string>> = { wall: 'Click where the wall starts, then where it ends. Press Enter to finish.', slab: 'Click the corners of the slab. Enter closes it.', roof: 'Click the corners of the eaves. Enter closes it.',
  space: 'Click the corners of the room. Enter closes it.', column: 'Click where the column stands.', door: 'Click a wall, on the side the door opens to.', window: 'Click a wall to place the window.', railing: 'Click along the edge. Enter finishes.',
  object: 'Click where it stands.', tape: 'Click two points to leave a guide line.' };

/** How a drawing tool of the building is used. */
export const hintOf = (id: string): string => drawOf(id)?.hint ?? HINTS[id] ?? '';

const RING = new Set<Tool>(['slab', 'space', 'roof']);

const MULTI = new Set<Tool>(['wall', 'slab', 'space', 'roof', 'railing']);

const IN_WALL = new Set<Tool>(['door', 'window', 'wallhole']);

interface Face {
  groundAt(x: number, y: number, z: number): Vec3 | null;
  surfaceAt(x: number, y: number): { point: Vec3; corners: Vec3[] } | null;
  screenOf(p: Vec3): { x: number; y: number } | null;
}

class Tools {
  tool: Tool = '';
  pts: Vec3[] = [];
  options: Json = { thickness: 200, external: true, object: 'table', roof: 'hip', slope: 30, name: 'Room', types: {}, roofAt: 'top', through: 'slab', stairShape: 'straight', stairTurn: 'left', stairWidth: 1000, stairWaist: 150, rotation: 0, joined: true, wallSide: 'outer', overhang: 500, wallLine: 'centre', boxLine: 'outer', boxRoom: true, doorSwing: 'left', doorWidth: 900, doorHeight: 2100, windowWidth: 1200, windowHeight: 1200, windowSill: 900, profile: 'HEA200', grade: 'S355' };
  private first: Json = { ...this.options };
  private subs = new Set<() => void>();
  private hover: Vec3 | null = null;
  private seen: Inferred | null = null;
  private hit: { point: Vec3; corners: Vec3[] } | null = null;
  private hitAt = 0;
  private screen: [number, number] = [0, 0];
  private inPlan = false;
  private level = '';
  private chain: string[] = [];
  private queue: Promise<unknown> = Promise.resolve();
  typed = '';

  constructor() {
    bim.onChange(() => { if (this.tool) void infer.refresh(this.origin(), this.activeStorey(), true); if (this.tool === 'beam') void infer.members(this.origin()); });
    bim.onSwitch(() => {
      if (this.tool) this.set(this.tool);
      infer.clearGuides();
      for (const k of Object.keys(this.options)) delete this.options[k];
      Object.assign(this.options, this.first, { types: {} });
    });
  }

  /** New elements of a kind are drawn with this type. For a column or beam it takes the place of the chosen steel profile. */
  useType(kind: string, id: string): void {
    this.options.types = { ...(this.options.types as Json), [kind]: id };
    if (id && (kind === 'column' || kind === 'beam')) this.options.profile = '';
    this.refresh();
  }

  usual(more: Json): void { Object.assign(this.options, more); Object.assign(this.first, more); }
  onChange(fn: () => void): void { this.subs.add(fn); }
  refresh(): void { this.emit(); }
  private emit(): void { for (const f of this.subs) f(); }

  private origin(): Vec3 { return ((bim.sum?.origin ?? [0, 0, 0]) as Vec3); }

  private storeyZ(): number {
    const sid = this.activeStorey();
    const s = ((bim.building?.storeys ?? []) as Json[]).find((x) => x.id === sid);
    return Number(s?.elevation ?? 0) + (this.extra()?.z?.() ?? 0) - this.origin()[2];
  }

  activeStorey(): string {
    return this.level || plan.floor();
  }

  private get face(): Face | null { return this.inPlan ? plan : bimStage.layer; }

  private world(p: Vec3): [number, number] { const o = this.origin(); return [Math.round((p[0] + o[0]) * 1000) / 1000, Math.round((p[1] + o[1]) * 1000) / 1000]; }

  private whole(r: Inferred, last: Vec3 | null): Inferred {
    const p = r.p;
    if (!r.snap) return { ...r, p: [Math.round(p[0]), Math.round(p[1]), p[2]] };
    if (!last || !/axis|parallel|perpendicular/.test(r.snap)) return r;
    const dx = p[0] - last[0], dy = p[1] - last[1], l = Math.hypot(dx, dy), k = l > 1 ? Math.round(l) / l : 1;
    return { ...r, p: [last[0] + dx * k, last[1] + dy * k, p[2]] };
  }

  set(t: Tool): void {
    this.tool = this.tool === t ? '' : t;
    this.pts = [];
    this.hover = null;
    this.seen = null;
    this.typed = '';
    this.level = '';
    this.chain = [];
    infer.reset();
    infer.lock = null;
    const held = this.tool === 'move' || this.tool === 'copy' ? ((bim.building?.elements ?? []) as Json[]).find((x) => x.id === bim.pick?.guid)?.storey : '';
    if (this.tool) void infer.refresh(this.origin(), String(held || this.activeStorey()));
    if (this.tool === 'beam') void infer.members(this.origin());
    this.paint();
    for (const [face, flat] of [[bimStage.layer, false], [plan, true]] as const) {
      if (!face) continue;
      face.clickHook = this.tool ? (x, y) => { this.inPlan = flat; return this.click(x, y); } : null;
      face.moveHook = this.tool ? (x, y) => { this.inPlan = flat; this.move(x, y); } : null;
    }
    plan.measureWith(this.tool === 'plandim' ? 'plandim' : this.tool === 'planrow' ? 'planrow' : '');
    this.emit();
  }

  private tolerance(px: number, py: number, at: Vec3): number {
    const q = this.face?.groundAt(px + 12, py, this.storeyZ());
    return q ? Math.max(1, Math.hypot(q[0] - at[0], q[1] - at[1])) : 100;
  }

  ghost(): Vec3 | null {
    const n = this.pts.length;
    if (this.isRing() && n === 3) { const [a, b, c] = this.pts; return [a[0] + c[0] - b[0], a[1] + c[1] - b[1], a[2]]; }
    if ((this.tool === 'wall' || this.isRing()) && n >= 3) return this.pts[0];
    return null;
  }

  private isRing(): boolean { return RING.has(this.tool) || this.extra()?.mode === 'ring'; }

  private infer(px: number, py: number): Inferred | null {
    if (this.level && !(this.tool === 'beam' && this.pts.length)) { this.level = ''; if (this.inPlan) void infer.refresh(this.origin(), this.activeStorey()); }
    const member = this.tool === 'beam' && !this.inPlan ? this.onMember(px, py) : null;
    if (member) return member;
    const on = IN_WALL.has(this.tool) && !this.inPlan ? this.onWall(px, py) : null;
    if (on) return { p: on, guides: [], label: '', snap: '' };
    const raw = this.face?.groundAt(px, py, this.storeyZ());
    if (!raw) return null;
    const tol = this.tolerance(px, py, raw);
    const now = performance.now();
    if (now - this.hitAt > 60) { this.hitAt = now; this.hit = this.face?.surfaceAt(px, py) ?? null; }
    const hit = this.hit;
    const corners = hit ? hit.corners.filter((c) => { const s = this.face?.screenOf(c); return !!s && Math.hypot(s.x - px, s.y - py) < 12; }).map((c): Vec3 => [c[0], c[1], raw[2]]) : [];
    const last = this.pts.length ? this.pts[this.pts.length - 1] : null;
    return this.whole(infer.solve(raw, last, tol, this.ghost(), corners), last);
  }

  /** The axis of the column or beam under the pointer, or of the column whose foot or head is near it. A new beam starts on the storey of the first and stays on it. */
  private onMember(px: number, py: number): Inferred | null {
    const layer = bimStage.layer;
    if (!layer) return null;
    const rows = (bim.building?.elements ?? []) as Json[], over = layer.pickAt(px, py), last = this.pts[this.pts.length - 1] ?? null;
    let e = over?.model === NATIVE ? rows.find((x) => x.id === over.guid) : undefined, at: number[] | null = null;
    if (e?.kind === 'beam') {
      const hit = layer.surfaceAt(px, py), side = hit && layer.groundAt(px + 12, py, hit.point[2]), here = hit && layer.groundAt(px, py, hit.point[2]);
      at = hit && infer.onBeam(String(e.id), hit.point, last, side && here ? Math.hypot(side[0] - here[0], side[1] - here[1]) : 100);
    } else if (e?.kind === 'column') at = infer.columns.get(String(e.id)) ?? null;
    if (!at) {
      let best = 12;
      const tall = new Map(((bim.building?.storeys ?? []) as Json[]).map((s) => [s.id, [Number(s.elevation), Number(s.elevation) + Number(s.height)]]));
      for (const x of rows) {
        const p = x.kind === 'column' && (!bim.storey || x.storey === bim.storey) ? infer.columns.get(String(x.id)) : null;
        for (const z of p ? tall.get(x.storey) ?? [] : []) {
          const s = layer.screenOf([p![0], p![1], z - this.origin()[2]]), d = s ? Math.hypot(s.x - px, s.y - py) : best;
          if (p && d < best) { best = d; at = p; e = x; }
        }
      }
    }
    if (!at || !e) return null;
    if (!last) this.level = String(e.storey);
    const word = e.kind === 'beam' ? 'beam axis' : 'column axis', d = last ? [at[0] - last[0], at[1] - last[1]] : null;
    const label = d ? `${Math.round(Math.hypot(d[0], d[1]))} mm · ${(((Math.atan2(d[1], d[0]) * 180) / Math.PI + 360) % 360).toFixed(1)}° · ${word}` : word;
    const top = Number(((bim.building?.storeys ?? []) as Json[]).find((x) => x.id === this.activeStorey())?.height ?? 0);
    return { p: [at[0], at[1], this.storeyZ() + top], guides: [], label, snap: word };
  }

  /** The place on the wall whose face is under the pointer, so that an opening goes into the wall that is seen and not into one behind it. */
  private onWall(px: number, py: number): Vec3 | null {
    const layer = bimStage.layer, hit = layer?.surfaceAt(px, py), over = hit && layer?.pickAt(px, py);
    if (!hit || !over || over.model !== NATIVE) return null;
    const rows = (bim.building?.elements ?? []) as Json[], e = rows.find((x) => x.id === over.guid), w = e?.host ? rows.find((x) => x.id === e.host) : e;
    if (w?.kind !== 'wall') return null;
    this.level = String(w.storey);
    void infer.refresh(this.origin(), this.level);
    return [hit.point[0], hit.point[1], this.storeyZ()];
  }

  private move(px: number, py: number): void {
    this.screen = [px, py];
    const r = this.infer(px, py);
    if (!r) return;
    this.seen = r;
    this.hover = this.pts.length && (MULTI.has(this.tool) || this.tool === 'tape' || !!this.extra()) ? this.typedPoint(r.p) : null;
    this.paint();
  }

  /** Where a move goes: a wall that others meet only goes square to itself, and a typed distance runs along the axis the pointer is near. */
  private steered(p: Vec3): Vec3 {
    const last = this.pts[this.pts.length - 1];
    if (!last || (this.tool !== 'move' && this.tool !== 'copy')) return p;
    const dx = p[0] - last[0], dy = p[1] - last[1], ids = bim.picked();
    const n = this.tool === 'move' && this.options.joined !== false && ids.length === 1 ? infer.square(ids[0]) : null;
    if (n) { const k = dx * n[0] + dy * n[1]; return Math.abs(k) < 0.5 ? p : [last[0] + n[0] * k, last[1] + n[1] * k, p[2]]; }
    const near = Math.tan(Math.PI / 12);
    if (!this.typed) return p;
    return Math.abs(dy) < Math.abs(dx) * near ? [p[0], last[1], p[2]] : Math.abs(dx) < Math.abs(dy) * near ? [last[0], p[1], p[2]] : p;
  }

  private typedPoint(at: Vec3): Vec3 {
    const p = this.steered(at);
    const last = this.pts[this.pts.length - 1];
    const two = this.sides ? sidesOf(this.typed) : null;
    if (two && last) return [last[0] + (p[0] < last[0] ? -two[0] : two[0]), last[1] + (p[1] < last[1] ? -two[1] : two[1]), p[2]];
    const d = this.typed ? oneLength(this.typed) : null;
    if (d === null || d <= 0 || !last) return p;
    const dx = p[0] - last[0], dy = p[1] - last[1];
    const l = Math.hypot(dx, dy) || 1;
    return [last[0] + (dx / l) * d, last[1] + (dy / l) * d, p[2]];
  }

  extra(): Draw | undefined { return this.tool ? drawOf(this.tool) : undefined; }

  hint(): string { return this.tool ? hintOf(this.tool) : ''; }

  private roofLift(): number {
    if (this.options.roofAt === 'floor') return 0;
    const s = ((bim.building?.storeys ?? []) as Json[]).find((x) => x.id === this.activeStorey());
    return Number(s?.height ?? 0);
  }

  private shape(): Vec3[] | null {
    const h = this.seen?.p ?? null;
    const s = { pts: this.pts, hover: this.hover ?? h, wall: h ? infer.wallAt(h) : null, options: this.options, storey: this.activeStorey() };
    if (this.tool === 'wall' && this.pts.length && s.hover) return wallBand(this.pts[this.pts.length - 1], s.hover, this.options);
    if (this.tool === 'door') return doorPreview(s);
    if (this.tool === 'window') return windowPreview(s);
    if (this.tool === 'column' && h) return box(h, [1, 0], 300, 300);
    if (this.tool === 'object' && h) {
      const z = { ...(this.options.objectSize as Json), ...(this.options.objectParams as Json) }, a = (Number(this.options.rotation) || 0) * Math.PI / 180;
      const w = Number(z.length ?? z.width ?? 600), d = Number(z.length ? z.width ?? 600 : z.depth ?? (z.width ? z.width : 600));
      return box(h, [Math.cos(a), Math.sin(a)], w, d);
    }
    return this.extra()?.preview?.(s) ?? null;
  }

  private paint(): void {
    const pts = this.hover ? [...this.pts, this.hover] : [...this.pts];
    if (this.isRing() && pts.length > 2) pts.push(pts[0]);
    const shape = this.shape() ?? pts;
    bimStage.layer?.setPreview(shape);
    plan.setPreview(shape);
    const z = this.storeyZ();
    const r = this.tool ? this.seen : null;
    const label = r ? (this.placing ? `${placeWords(this.typed)} · ${t('Enter to place')}` : this.typed ? typedLabel(this.typed, this.sides) : r.label) : '';
    const ghost = this.ghost();
    const extra = ghost && this.hover ? [{ a: this.hover, b: ghost, kind: 'ghost' as const }] : [];
    const lines = this.tool ? [...infer.guideLines(z), ...(r?.guides ?? []), ...extra] : [];
    const cursor = r ? { p: this.hover ?? r.p, label: ghost && !this.typed ? `${label}${label ? ' · ' : ''}Tab to close` : label, snap: r.snap } : null;
    bimStage.layer?.setGuides(lines, cursor);
    plan.setGuides(lines, plan.measuring ? null : cursor);
  }

  private unread(): boolean {
    const bad = !!this.typed && !(this.sides ? sidesOf(this.typed) : (oneLength(this.typed) ?? 0) > 0);
    if (bad) toast(t('This length cannot be read. Type it as 6250, 6.25 m or 20\'6".'), 'error');
    return bad;
  }

  /** Two typed sides of a rectangle of walls. */
  private get sides(): boolean { return this.tool === 'wallbox' && this.pts.length > 0 && this.typed.includes(',') && !this.typed.startsWith('@') && !oneSide(this.typed); }

  /** What is typed is a place, not a length: before the first point, after an @, or two plain numbers with a comma between them. */
  get placing(): boolean { return !!this.typed && (this.typed.startsWith('@') || !this.pts.length || (MULTI.has(this.tool) && /^-?[\d.]+,-?[\d.]*$/.test(this.typed))); }

  private typedPlace(): boolean {
    const v = placeOf(this.typed), last = this.pts[this.pts.length - 1], o = this.origin();
    if (!v || (v.by && !last)) { toast(t('This place cannot be read. Type it as 8000,6000, or as @8000,0 from the last point.'), 'error'); return false; }
    this.put(v.by ? [last[0] + v.x, last[1] + v.y, last[2]] : [v.x - o[0], v.y - o[1], this.storeyZ()]);
    return true;
  }

  place(): void {
    if (this.placing) { if (this.typedPlace()) { this.typed = ''; this.retype(); } return; }
    if (this.unread()) return;
    if (this.hover) this.put(this.hover);
    this.typed = '';
    this.paint();
  }

  acceptGhost(): void {
    const g = this.ghost();
    if (!g) return;
    const closing = g === this.pts[0];
    if (!(closing && this.isRing())) this.put(g);
    if (closing || this.isRing()) this.finish();
  }

  axis(a: 'x' | 'y'): void {
    infer.lock = infer.lock === a ? null : a;
    this.move(this.screen[0], this.screen[1]);
  }

  clearGuides(): void { infer.clearGuides(); this.paint(); }

  retype(): void { this.move(this.screen[0], this.screen[1]); this.emit(); }

  private click(px: number, py: number): boolean {
    if (!this.face || !this.tool) return false;
    const r = this.infer(px, py);
    if (this.placing) this.typed = '';
    if (!r || plan.measuring || this.unread()) return true;
    this.put(this.pts.length ? this.typedPoint(r.p) : r.p);
    this.typed = '';
    this.paint();
    return true;
  }

  private put(p: Vec3): void {
    const storey = this.activeStorey();
    if (this.tool === 'tape') {
      if (!this.pts.length) { this.pts = [p]; return; }
      infer.addGuide(this.pts[0], p);
      this.pts = [];
      this.hover = null;
      return;
    }
    if (this.tool === 'column') { void bim.build('POST', 'elements', { kind: 'column', storey, at: this.world(p), ...typeFor('column', this.options) }); return; }
    if (this.tool === 'object') { void bim.build('POST', 'elements', { kind: 'object', storey, definition: this.options.object, at: this.world(p), rotation: Number(this.options.rotation) || 0, params: this.options.objectParams ?? {} }); return; }
    if (this.tool === 'door' || this.tool === 'window') { void bim.build('POST', 'elements', { kind: this.tool, storey, near: this.world(p), ...sizesFor(this.tool, this.options), ...(this.tool === 'door' ? { swing: this.options.doorSwing } : {}), ...typeFor(this.tool, this.options) }); return; }
    if (this.tool === 'wall' && this.pts.length) this.wall(this.pts[this.pts.length - 1], p, storey);
    const x = this.extra();
    const need = x?.mode === 'point' ? 1 : x?.mode === 'two' ? 2 : x?.mode === 'three' ? 3 : 0;
    this.pts.push(p);
    if (x && need && this.pts.length >= need) {
      x.run(this.pts.map((q) => this.world(q)), storey, this.options);
      this.pts = [];
      this.hover = null;
      infer.reset();
    }
  }

  private wall(a: Vec3, b: Vec3, storey: string): void {
    const chain = this.chain, first = this.pts[0], line = String(this.options.wallLine), closes = this.pts.length > 2 && Math.hypot(b[0] - first[0], b[1] - first[1]) < 0.5;
    const raw = { kind: 'wall', storey, start: this.world(a), end: this.world(b), ...wallRaw(this.options) };
    if (Math.hypot(b[0] - a[0], b[1] - a[1]) < 1) return;
    this.queue = this.queue.then(async () => {
      const r = line === 'centre' ? await bim.build<Json>('POST', 'elements', raw) : await change('POST', 'plan/wall', { ...raw, line, prev: chain[chain.length - 1], first: closes ? chain[0] : undefined });
      if (r) chain.push(String((r.result as Json).id));
    });
  }

  flip(): void {
    if (this.tool === 'door') this.options.doorSwing = this.options.doorSwing === 'right' ? 'left' : 'right';
    else if (this.tool === 'wall' && this.options.wallLine !== 'centre') this.options.wallLine = this.options.wallLine === 'left' ? 'right' : 'left';
    else return;
    this.retype();
    this.emit();
  }

  finish(): void {
    this.chain = [];
    const storey = this.activeStorey();
    const ring = this.pts.map((p) => this.world(p));
    if (this.tool === 'slab' && ring.length >= 3) void bim.build('POST', 'elements', { kind: 'slab', storey, outline: ring, ...typeFor('slab', this.options) });
    if (this.tool === 'space' && ring.length >= 3) void bim.build('POST', 'elements', { kind: 'space', storey, outline: ring, name: String(this.options.name || 'Room') });
    if (this.tool === 'roof' && ring.length >= 3) void bim.build('POST', 'elements', { kind: 'roof', storey, outline: ring, roof: this.options.roof, slope: this.options.roof === 'flat' ? 0 : Number(this.options.slope) || 30, offset: this.roofLift(), ...typeFor('roof', this.options) });
    if (this.tool === 'railing' && ring.length >= 2) void bim.build('POST', 'elements', { kind: 'railing', storey, path: ring, ...typeFor('railing', this.options) });
    const x = this.extra();
    if (x && ((x.mode === 'ring' && ring.length >= 3) || (x.mode === 'path' && ring.length >= 2))) x.run(ring, storey, this.options);
    this.pts = [];
    this.hover = null;
    infer.reset();
    this.paint();
  }

  cancel(): void { if (this.tool) this.set(this.tool); }
}

export const tools = new Tools();

document.addEventListener('keydown', (e) => {
  const typing = !!(e.target as HTMLElement)?.closest?.('input, textarea, select');
  if (!typing && bimStage.isOpen() && bim.area === 'model') {
    const turns = e.key === ' ' && !tools.tool && !(e.target as HTMLElement)?.closest?.('button, [role="button"]') && bim.pick?.model === NATIVE && /^Ifc(Door|Wall)$/.test(bim.pick.cls);
    if (turns) void change('POST', 'plan/flip', { ids: bim.picked() });
    if (turns || plan.keyed(e)) { e.preventDefault(); e.stopPropagation(); return; }
  }
  if (!tools.tool && e.key === 'Delete' && bimStage.isOpen() && bim.area === 'model' && bim.pick?.model === 'B' && !(e.target as HTMLElement)?.closest?.('input, textarea, select')) {
    e.preventDefault();
    e.stopPropagation();
    void change('POST', 'elements/delete', { ids: bim.picked() }).then((r) => { if (r) bim.setPick(null); });
    return;
  }
  if (!tools.tool || (e.target as HTMLElement)?.closest?.('input, textarea, select')) return;
  if (e.key === 'Enter') { e.preventDefault(); if (tools.typed) tools.place(); else tools.finish(); }
  else if (e.key.length === 1 && (e.key === '@' || (!e.ctrlKey && !e.altKey)) && !e.metaKey && !plan.measuring && (tools.typed ? tools.placing : e.key === '@' ? tools.pts.length > 0 : !tools.pts.length && /^[\d.-]$/.test(e.key))) {
    e.preventDefault();
    if (e.key === '@' ? !tools.typed : isLengthKey(e.key, 'x')) { tools.typed += e.key; tools.retype(); }
  }
  else if (e.key === 'Escape') { e.preventDefault(); if (tools.typed) { tools.typed = ''; tools.retype(); } else if (tools.pts.length) tools.finish(); else tools.cancel(); }
  else if (tools.pts.length && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey && (tools.typed || isLengthKey(e.key, ''))) {
    e.preventDefault();
    if (isLengthKey(e.key, tools.typed)) { tools.typed += e.key; tools.retype(); }
  }
  else if (e.key === ' ' && (tools.tool === 'door' || tools.tool === 'wall')) { e.preventDefault(); tools.flip(); }
  else if (e.key === 'Tab' && tools.ghost()) { e.preventDefault(); tools.acceptGhost(); }
  else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); tools.axis('x'); }
  else if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { e.preventDefault(); tools.axis('y'); }
  else if (e.key === 'Backspace' && tools.typed) { e.preventDefault(); tools.typed = tools.typed.slice(0, -1); tools.retype(); }
  else if (e.key.toLowerCase() === 'g' && tools.tool === 'tape' && e.shiftKey) { e.preventDefault(); tools.clearGuides(); }
  if (e.defaultPrevented) e.stopPropagation();
}, true);
