import * as THREE from 'three';
import { MEDIA } from '../canvas/media';
import { t } from '../ui/i18n';
import { BATCH_MODES, BodyBatch } from './body-batch';
import { BodyView } from './body-view';
import { ViewCube } from './cube';
import { ConstructionGrid } from './grid';
import { Highlight, highlightColor } from './highlight';
import type { ViewLayer } from './layer';
import { EDGES_VISIBLE, FACE_VISIBLE, FACES_OCCLUDE, ModeKit, readPalette, type Palette } from './kit';
import { Overlay, resolveInk } from './overlay';
import { Picker, type EdgeHit, type FaceHit } from './pick';
import { RefGeometry, type RefItem } from './refgeo';
import { rayHit, STARTING_PLANE } from './planes';
import { Rig } from './rig';
import type { AngleConvention, CameraSpec, ConstructionPlane, DisplayMode, PickLevel, PlaneSpec, Projection, SceneModel, SelectionState, SnapHit, SnapKind, Vec3, ViewListener } from './types';
import { MODE_LABELS, MODE_ORDER } from './types';
import { directionFor, HOME_DIRECTION, standardView } from './views';
import { ShadeLight } from './shade';

export interface Target { snap: SnapHit | null; edge: EdgeHit | null; face: FaceHit | null }

export interface ViewPage { plane: ConstructionPlane; section: { on: boolean; flip: boolean; offset: number }; camera: CameraSpec }

export interface ViewTool {
  hover?(px: number, py: number): boolean;
  click?(px: number, py: number, e: PointerEvent): boolean;
  key?(e: KeyboardEvent): boolean;
}
type PlaneJob = null | { kind: 'three'; pts: Vec3[] } | { kind: 'face' };

const SLOW_MS = 40;
const SLOW_AFTER = 2;
const EDGE_ROOM = 6;
const DIGIT_MS = 600;
const STANDARD_KEYS = ['front', 'back', 'left', 'right', 'top', 'bottom', 'iso'];
const EMPTY: SelectionState = { bodies: [], faces: [], edges: [] };
const sameSel = (a: SelectionState, b: SelectionState): boolean => JSON.stringify(a) === JSON.stringify(b);

export class Viewport3D {
  readonly canvas = document.createElement('canvas');
  readonly renderer: THREE.WebGLRenderer;
  readonly scene = new THREE.Scene();
  readonly rig: Rig;
  readonly kit: ModeKit;
  readonly overlay = new Overlay();
  mode: DisplayMode = 'shadedEdges';
  level: PickLevel = 'any';
  angle: AngleConvention = 'third';
  snapOn = true;
  snapAllowed: (k: SnapKind) => boolean = () => true;
  gridOn = true;
  gridSnap = false;
  plane: ConstructionPlane = STARTING_PLANE;
  sel: SelectionState = { bodies: [], faces: [], edges: [] };
  model: SceneModel = { rev: 0, bodies: [], snaps: [] };
  frames = 0;
  lastCpuMs = 0;
  onPick: ((s: SelectionState) => void) | null = null;
  onHit: ((hit: SelectionState) => boolean) | null = null;
  tool: ViewTool | null = null;
  ignore: ReadonlySet<number> = new Set();
  batchFrom = 24;
  private focus: Set<number> | null = null;
  private box: { min: Vec3; max: Vec3 } | null = null;
  readonly shade = new ShadeLight();
  private photo: { image: CanvasImageSource; width: number; height: number; camera: { position: Vec3; direction: Vec3; up: Vec3; fov: number } } | null = null;
  private readonly batch: BodyBatch;
  private posed = new Set<number>();
  private stale = true;
  private part: number[] | null = null;
  private readonly near = new THREE.Group();
  private moving = false;
  private restTimer = 0;
  private slow = 0;
  private timing = false;
  private readonly group = new THREE.Group();
  private readonly previewGroup = new THREE.Group();
  private previewViews: BodyView[] = [];
  private bodiesHidden = false;
  private readonly refGeo = new RefGeometry();
  private refItems: RefItem[] = [];
  private readonly layers: ViewLayer[] = [];
  private readonly views = new Map<number, BodyView>();
  private readonly hemi = new THREE.HemisphereLight(MEDIA.skyLight, MEDIA.groundLight, 1.25);
  private readonly key = new THREE.DirectionalLight(MEDIA.keyLight, 2.1);
  private readonly grid: ConstructionGrid;
  private readonly cube: ViewCube;
  private readonly picker: Picker;
  private readonly hoverHL: Highlight;
  private readonly selHL: Highlight;
  private readonly probe: HTMLElement;
  private pal: Palette;
  private w = 1;
  private h = 1;
  private dpr = 1;
  private raf = 0;
  private pickRaf = 0;
  private isActive = false;
  private interacting = false;
  private cubeOnly = false;
  private pointer: { x: number; y: number } | null = null;
  private down: { x: number; y: number; t: number; button: number; cube: boolean } | null = null;
  private hover: Target = { snap: null, edge: null, face: null };
  private hoverSel: SelectionState = EMPTY;
  private cycle = 0;
  private job: PlaneJob = null;
  private section = { on: false, flip: false, offset: 0 };
  private tip = '';
  private readonly ro: ResizeObserver;
  private readonly off: Array<() => void> = [];

  constructor(readonly host: HTMLElement, private readonly ls: ViewListener) {
    this.canvas.className = 'v3-canvas';
    this.canvas.tabIndex = 0;
    this.canvas.setAttribute('role', 'application');
    this.canvas.setAttribute('aria-label', t('Model view'));
    this.probe = document.createElement('div');
    this.probe.className = 'v3-probe';
    this.probe.setAttribute('aria-hidden', 'true');
    host.append(this.canvas, this.overlay.canvas, this.probe);
    this.pal = readPalette(host);
    this.renderer = new THREE.WebGLRenderer({ canvas: this.canvas, antialias: true, alpha: true, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
    this.renderer.setClearColor(this.pal.bg, 1);
    this.renderer.localClippingEnabled = true;
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.renderer.setPixelRatio(this.dpr);
    this.kit = new ModeKit(this.pal);
    this.rig = new Rig(this.canvas);
    this.batch = new BodyBatch(this.kit);
    this.scene.add(this.group, this.near, this.batch.group,this.previewGroup, this.refGeo.group, this.hemi, this.key, this.key.target);
    this.grid = new ConstructionGrid(this.plane, this.pal);
    this.scene.add(this.grid.mesh);
    this.grid.ask = (a) => (this.ls.askGrid ? this.ls.askGrid(a) : Promise.reject(new Error('No engine')));
    this.grid.onLines = () => this.invalidate();
    this.cube = new ViewCube(this.pal);
    const look = (id: number): BodyView | undefined => this.views.get(id);
    this.hoverHL = new Highlight(look, highlightColor(this.pal, 'hover'), this.kit.resolution);
    this.selHL = new Highlight(look, highlightColor(this.pal, 'select'), this.kit.resolution);
    this.scene.add(this.hoverHL.group, this.selHL.group);
    this.picker = new Picker(this.rig, () => (this.bodiesHidden ? [] : this.focus || this.ignore.size ? [...this.views.values()].filter((v) => (!this.focus || this.focus.has(v.data.id)) && !this.ignore.has(v.data.id)) : [...this.views.values()]), () => (this.snapOn && !this.bodiesHidden ? (this.ignore.size ? this.model.snaps.filter((s) => !this.ignore.has(s.body)) : this.model.snaps) : []));
    this.scene.add(this.shade.group);
    this.overlay.ink = resolveInk(this.probe);
    this.rig.onChange = () => { this.move(); if (!this.interacting) this.schedulePick(); };
    this.rig.onInteract = (on) => { this.interacting = on; if (on) { if (this.photo) this.setPhoto(null); this.clearHover(); } };
    this.rig.onSettled = () => this.schedulePick();
    this.bind();
    this.ro = new ResizeObserver(() => this.resize());
    this.ro.observe(host);
    this.resize();
  }

  get camera(): THREE.PerspectiveCamera | THREE.OrthographicCamera { return this.rig.camera; }
  get active(): boolean { return this.isActive; }
  get projection(): Projection { return this.rig.projection; }
  get hasBodies(): boolean { return this.views.size > 0; }
  get gridStep(): number { return this.grid.step; }
  get pending(): string { return this.job ? (this.job.kind === 'three' ? `three:${this.job.pts.length}` : 'face') : ''; }

  private bind(): void {
    const c = this.canvas;
    const on = <K extends keyof HTMLElementEventMap>(type: K, fn: (e: HTMLElementEventMap[K]) => void, opts?: AddEventListenerOptions): void => {
      c.addEventListener(type, fn as EventListener, opts);
      this.off.push(() => c.removeEventListener(type, fn as EventListener, opts));
    };
    on('pointermove', (e) => this.onMove(e));
    on('pointerleave', () => this.onLeave());
    on('pointerdown', (e) => this.onDown(e), { capture: true });
    on('pointerup', (e) => this.onUp(e));
    on('contextmenu', (e) => e.preventDefault());
    on('keydown', (e) => this.onKey(e));
    on('view3d:extents' as keyof HTMLElementEventMap, () => this.zoomExtents(true));
  }

  private rel(e: MouseEvent): { x: number; y: number } {
    const r = this.canvas.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  private onMove(e: PointerEvent): void {
    const p = this.rel(e);
    this.pointer = p;
    if (this.interacting || (e.buttons & 7) !== 0) return;
    if (this.cube.hover(p.x, p.y, this.w)) this.invalidate();
    this.schedulePick();
  }

  private onLeave(): void {
    this.pointer = null;
    if (this.cube.leave()) this.invalidate();
    this.clearHover();
    this.ls.onCursor?.(null);
  }

  private onDown(e: PointerEvent): void {
    const p = this.rel(e);
    this.canvas.focus({ preventScroll: true });
    this.down = { x: p.x, y: p.y, t: performance.now(), button: e.button, cube: this.cube.contains(p.x, p.y, this.w) };
  }

  private onUp(e: PointerEvent): void {
    const d = this.down;
    this.down = null;
    if (!d || d.button !== 0) return;
    const p = this.rel(e);
    if (Math.hypot(p.x - d.x, p.y - d.y) > 4 || performance.now() - d.t > 700) return;
    if (d.cube) {
      const dir = this.cube.pick(p.x, p.y, this.w);
      if (dir) this.lookFrom(directionFor(dir));
      return;
    }
    if (this.tool?.click?.(p.x, p.y, e)) return;
    this.click(p.x, p.y, e.shiftKey || e.ctrlKey || e.metaKey);
  }

  private onKey(e: KeyboardEvent): void {
    if (this.tool?.key?.(e)) { e.preventDefault(); return; }
    if (e.key === 'Escape') {
      if (this.job) { this.cancelPlaneJob(); e.preventDefault(); return; }
      if (this.commandRuns || this.onHit) return;
      if (this.sel.bodies.length || this.sel.faces.length || this.sel.edges.length) { this.setSelection(EMPTY, true); e.preventDefault(); }
    } else if (e.key === 'Tab' && this.snapOn && this.hover.snap && !e.shiftKey) {
      this.cycle++;
      this.schedulePick();
      e.preventDefault();
    } else if (!e.ctrlKey && !e.metaKey && !e.altKey) {
      if (this.digit(e)) return;
      if (e.key === 'Home') { this.zoomExtents(true); e.preventDefault(); }
      else {
        const x = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
        const y = e.key === 'ArrowUp' ? 1 : e.key === 'ArrowDown' ? -1 : 0;
        const z = e.key === '+' || e.key === '=' ? 0.15 : e.key === '-' ? -0.15 : 0;
        if (!x && !y && !z) return;
        const pan = e.shiftKey;
        this.rig.drive({ right: pan ? x * 0.08 : 0, up: pan ? y * 0.08 : 0, zoom: z, yaw: pan ? 0 : x * 0.13, pitch: pan ? 0 : y * 0.13 });
        e.preventDefault();
      }
    }
  }

  private held: { key: string; timer: number } | null = null;
  onTyped: ((key: string) => boolean) | null = null;
  readonly selected = new Set<() => void>();

  /** One digit alone turns to a standard view; digits that follow each other are a number for the picked face or the command line. */
  private digit(e: KeyboardEvent): boolean {
    const kept = this.held;
    if (kept) {
      window.clearTimeout(kept.timer);
      this.held = null;
      if (/^[\d.,'"/]$/.test(e.key)) window.dispatchEvent(new KeyboardEvent('keydown', { key: kept.key, cancelable: true }));
      else this.turnTo(kept.key);
    }
    if (!/^[\d.,-]$/.test(e.key)) return false;
    if (!kept && !this.commandRuns && this.onTyped?.(e.key)) { e.preventDefault(); return true; }
    if (kept || this.commandRuns) return true;
    if (!/^[1-7]$/.test(e.key)) return e.key !== '-';
    e.preventDefault();
    const key = e.key;
    this.held = { key, timer: window.setTimeout(() => { this.held = null; this.turnTo(key); }, DIGIT_MS) };
    return true;
  }

  private turnTo(key: string): void { this.showStandardView(STANDARD_KEYS[Number(key) - 1]); }

  warm(): void {
    const current = this.mode;
    const rest = MODE_ORDER.filter((m) => m !== current);
    const step = (): void => {
      const m = rest.shift();
      const sample = this.views.values().next().value;
      if (!m || !sample || !this.isActive) return;
      sample.apply(this.kit, m);
      this.renderer.compile(sample.group, this.rig.camera, this.scene);
      sample.apply(this.kit, this.mode);
      const idle = (window as Window & { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number }).requestIdleCallback;
      if (idle) idle(step, { timeout: 4000 }); else window.setTimeout(step, 200);
    };
    step();
  }

  private pickTarget(px: number, py: number): Target {
    this.picker.sync(this.w, this.h);
    const lvl = this.level;
    const occl = FACES_OCCLUDE[this.mode];
    const facesShown = FACE_VISIBLE[this.mode];
    const edgesShown = EDGES_VISIBLE[this.mode];
    const needFace = facesShown && (lvl !== 'edge' || occl || this.snapOn);
    const face = needFace ? this.picker.face(px, py) : null;
    let edge: EdgeHit | null = null;
    if (edgesShown && lvl !== 'face') {
      edge = this.picker.edge(px, py, 7);
      if (edge && occl && face && !this.picker.edgeSeen(edge, face)) edge = null;
    }
    let snap: SnapHit | null = null;
    if (this.snapOn) {
      const list = this.picker.snapCandidates(px, py, 10, this.snapAllowed).filter((s) => this.picker.visibleAt(s, occl));
      if (list.length) snap = list[this.cycle % list.length];
    }
    return { snap, edge, face };
  }

  look(px: number, py: number, reach = 7): Target {
    this.picker.sync(this.w, this.h);
    const occl = FACES_OCCLUDE[this.mode];
    const face = FACE_VISIBLE[this.mode] ? this.picker.face(px, py) : null;
    let edge = EDGES_VISIBLE[this.mode] || reach > 7 ? this.picker.edge(px, py, reach) : null;
    if (edge && occl && face && !this.picker.edgeSeen(edge, face)) edge = null;
    const list = this.snapOn ? this.picker.snapCandidates(px, py, 10, this.snapAllowed).filter((s) => this.picker.visibleAt(s, occl)) : [];
    return { snap: list[0] ?? null, edge, face };
  }

  light(faces: Array<{ body: number; face: number }>, edges: Array<{ body: number; edge: number }> = [], bodies: number[] = []): void {
    const s: SelectionState = { bodies, faces, edges };
    if (sameSel(s, this.hoverSel)) return;
    this.hoverSel = s;
    this.syncHighlights();
    this.invalidate();
  }

  setFocus(ids: number[] | null): void {
    const next = ids ? new Set(ids) : null;
    if (next === this.focus || (next && this.focus && next.size === this.focus.size && [...next].every((i) => this.focus?.has(i)))) return;
    this.focus = next;
    this.applyAll();
    this.invalidate();
  }

  dimmed(id: number): boolean { return !!this.focus && !this.focus.has(id); }

  setClipBox(box:{ min: Vec3; max: Vec3 } | null): void {
    this.box = box;
    this.applySection();
  }

  get clipBox(): { min: Vec3; max: Vec3 } | null { return this.box; }

  private modeOf(id: number): DisplayMode { return this.focus && !this.focus.has(id) ? 'ghosted' : this.mode; }

  private asked = false;
  commandRuns = false;
  /** A command asks for edges: every click adds one or takes it away, without Shift. */
  wantsEdges = false;

  get wantsObject(): boolean { return this.asked && !this.onPick && !this.tool; }

  askObject(on: boolean): void {
    if (this.asked === on) return;
    this.asked = on;
    this.clearHover();
    this.schedulePick();
  }

  giveObject(handle: number, p: Vec3, drop: boolean): void { this.ls.onObject?.(handle, p, drop); }

  private selectionFor(tg: Target): SelectionState {
    const lvl = this.wantsObject ? 'body' : this.level;
    if (lvl === 'edge') return tg.edge ? { bodies: [], faces: [], edges: [{ body: tg.edge.body.data.id, edge: tg.edge.edge }] } : EMPTY;
    if (lvl === 'face') return tg.face ? { bodies: [], faces: [{ body: tg.face.body.data.id, face: tg.face.face }], edges: [] } : EMPTY;
    if (lvl === 'body') {
      const b = tg.edge?.body ?? tg.face?.body;
      return b ? { bodies: [b.data.id], faces: [], edges: [] } : EMPTY;
    }
    if (tg.edge) return { bodies: [], faces: [], edges: [{ body: tg.edge.body.data.id, edge: tg.edge.edge }] };
    if (tg.face) return { bodies: [], faces: [{ body: tg.face.body.data.id, face: tg.face.face }], edges: [] };
    return EMPTY;
  }

  private describe(tg: Target): string {
    if (tg.snap) return t(tg.snap.label);
    if (tg.edge) return `${t('Edge')} ${tg.edge.edge} · ${tg.edge.body.data.name}`;
    if (tg.face) return `${t('Face')} ${tg.face.face} · ${tg.face.body.data.name}`;
    return '';
  }

  private schedulePick(): void {
    if (this.pickRaf || !this.isActive) return;
    this.pickRaf = requestAnimationFrame(() => { this.pickRaf = 0; this.pickNow(); });
  }

  private pickNow(): void {
    const p = this.pointer;
    if (!p || this.interacting) return;
    if (this.cube.contains(p.x, p.y, this.w)) {
      this.setHover({ snap: null, edge: null, face: null }, this.cube.describe(p.x, p.y, this.w));
      return;
    }
    if (this.tool?.hover?.(p.x, p.y)) {
      if (this.hoverSel !== EMPTY || this.tip || this.hover.snap) this.clearHover();
      return;
    }
    const tg = this.pickTarget(p.x, p.y);
    this.setHover(tg, this.describe(tg));
    const pt = this.cursorPoint(tg, p);
    this.ls.onCursor?.(pt);
  }

  private cursorPoint(tg: Target, p: { x: number; y: number }): Vec3 | null {
    if (tg.snap) return tg.snap.p;
    if (tg.edge) return tg.edge.point;
    if (tg.face) return tg.face.point;
    const ray = this.rig.ndcToRay((p.x / this.w) * 2 - 1, -((p.y / this.h) * 2 - 1));
    return rayHit(this.plane, [ray.origin.x, ray.origin.y, ray.origin.z], [ray.direction.x, ray.direction.y, ray.direction.z]);
  }

  private setHover(tg: Target, text: string): void {
    this.hover = tg;
    this.tip = text;
    const s = this.pointer && this.job ? EMPTY : this.selectionFor(tg);
    if (!sameSel(s, this.hoverSel)) {
      this.hoverSel = s;
      this.syncHighlights();
      this.invalidate();
    }
    this.ls.onHover?.(text);
    this.touch();
  }

  private clearHover(): void {
    this.hover = { snap: null, edge: null, face: null };
    this.tip = '';
    if (this.hoverSel !== EMPTY) { this.hoverSel = EMPTY; this.syncHighlights(); this.invalidate(); }
    this.touch();
  }

  private click(px: number, py: number, additive: boolean): void {
    const tg = this.pickTarget(px, py);
    if (this.job) { this.jobClick(tg, px, py); return; }
    const hit = this.selectionFor(tg);
    if (this.wantsObject) {
      const at = this.cursorPoint(tg, { x: px, y: py });
      if (hit.bodies.length) this.giveObject(hit.bodies[0], at ?? [0, 0, 0], additive);
      return;
    }
    if (this.snapOn && tg.snap) {
      const pt = tg.snap.p;
      this.ls.onPoint?.(pt, tg.snap);
    } else {
      const pt = this.cursorPoint(tg, { x: px, y: py });
      if (pt) this.ls.onPoint?.(pt, null);
    }
    const adds = this.commandRuns && this.wantsEdges;
    if (this.commandRuns && !this.onPick && !(adds && hit.edges.length)) return;
    if (this.onHit?.(hit)) return;
    if (!additive && !adds) { this.setSelection(hit, true); return; }
    const next: SelectionState = { bodies: [...this.sel.bodies], faces: [...this.sel.faces], edges: [...this.sel.edges] };
    for (const b of hit.bodies) toggle(next.bodies, b, (x, y) => x === y);
    for (const f of hit.faces) toggle(next.faces, f, (x, y) => x.body === y.body && x.face === y.face);
    for (const e of hit.edges) toggle(next.edges, e, (x, y) => x.body === y.body && x.edge === y.edge);
    this.setSelection(next, true);
  }

  private jobClick(tg: Target, px: number, py: number): void {
    const job = this.job;
    if (!job) return;
    if (job.kind === 'face') {
      if (!tg.face) { this.ls.onHint?.(t('Click a face to put the plane on it.')); return; }
      this.job = null;
      this.requestPlane({ face: { point: tg.face.point, normal: tg.face.normal } });
      this.ls.onHint?.('');
      return;
    }
    const pt = tg.snap?.p ?? tg.edge?.point ?? tg.face?.point ?? this.cursorPoint(tg, { x: px, y: py });
    if (!pt) return;
    job.pts.push(pt);
    if (job.pts.length < 3) {
      this.ls.onHint?.(t(job.pts.length === 1 ? 'Plane by three points: click the point on the X direction.' : 'Plane by three points: click a point on the plane, off the line.'));
      this.invalidate();
      return;
    }
    const pts = [job.pts[0], job.pts[1], job.pts[2]];
    this.job = null;
    this.ls.onHint?.('');
    this.requestPlane({ points: pts }, t('The three points are on one line. Try again.'));
    this.invalidate();
  }

  private requestPlane(spec: PlaneSpec, failHint?: string): void {
    if (!this.ls.askPlane) return;
    this.ls.askPlane(spec).then((p) => this.setPlane(p)).catch((e: unknown) => {
      this.ls.onHint?.(failHint ?? (e instanceof Error ? e.message : t('The plane could not be made.')));
    });
  }

  setSelection(s: SelectionState, notify: boolean): void {
    if (sameSel(s, this.sel)) return;
    this.sel = { bodies: [...s.bodies], faces: [...s.faces], edges: [...s.edges] };
    for (const fn of this.selected) fn();
    this.syncHighlights();
    this.invalidate();
    if (notify) {
      if (this.onPick) this.onPick(this.sel);
      else this.ls.onSelection?.(this.sel);
    }
  }

  setPreview(model: SceneModel | null): void {
    const next = (model?.bodies ?? []).map((b) => new BodyView(b));
    for (const v of next) { v.apply(this.kit, this.mode); this.previewGroup.add(v.group); }
    for (const v of this.previewViews) { this.previewGroup.remove(v.group); v.dispose(); }
    this.previewViews = next;
    this.arrange();
    this.invalidate();
  }

  setBodiesHidden(hidden: boolean): void {
    if (hidden === this.bodiesHidden) return;
    this.bodiesHidden = hidden;
    this.arrange();
    this.invalidate();
  }

  private arrange(): void {
    const shown = this.previewViews.length === 0 && !this.bodiesHidden;
    const apart = new Set<number>(this.posed);
    for (const [id, v] of this.views) if (v.painted) apart.add(id);
    if (this.proxied !== null) apart.add(this.proxied);
    const joined = !this.focus && !this.shade.on && this.views.size >= this.batchFrom && BATCH_MODES.has(this.mode) && apart.size <= this.views.size / 2;
    if (joined) this.batch.build([...this.views.values()], apart); else this.batch.clear();
    this.batch.group.visible = shown && joined;
    this.group.visible = shown;
    for (const [id, v] of this.views) {
      const own = id !== this.proxied && (!joined || apart.has(id));
      if (own === (v.group.parent === this.group)) continue;
      if (own) this.group.add(v.group);
      else { this.group.remove(v.group); v.group.updateMatrixWorld(true); }
    }
  }

  get previewing(): boolean { return this.previewViews.length > 0; }

  setReference(items: RefItem[]): void {
    this.refItems = items;
    this.refGeo.set(items, Math.max(this.rig.radius * 0.7, 1), this.pal);
    this.invalidate();
  }

  get referenceCount(): number { return this.refItems.length; }

  addLayer(layer: ViewLayer): void {
    this.layers.push(layer);
    this.scene.add(layer.group);
    layer.resolution?.(this.w, this.h);
    this.invalidate();
  }

  project(p: Vec3): { x: number; y: number } | null {
    this.picker.sync(this.w, this.h);
    return this.picker.project(p);
  }

  rayAt(px: number, py: number): { origin: Vec3; direction: Vec3 } {
    const ray = this.rig.ndcToRay((px / this.w) * 2 - 1, -((py / this.h) * 2 - 1));
    return { origin: [ray.origin.x, ray.origin.y, ray.origin.z], direction: [ray.direction.x, ray.direction.y, ray.direction.z] };
  }

  get size(): { w: number; h: number } { return { w: this.w, h: this.h }; }

  get bodyViews(): ReadonlyMap<number, BodyView> { return this.views; }

  private paintMat: THREE.Material | null = null;

  private clipPaint(planes: THREE.Plane[]): void {
    if (!this.paintMat) return;
    this.paintMat.clippingPlanes = planes.length ? planes : null;
    this.paintMat.needsUpdate = true;
  }

  setPaint(map: Map<number, Float32Array | null>, mat: THREE.Material | null): void {
    this.paintMat = mat;
    this.clipPaint(this.kit.clip);
    for (const [id, vals] of map) this.views.get(id)?.setPaint(vals, mat);
    this.applyAll();
    this.invalidate();
  }

  setPoses(map: Map<number, THREE.Matrix4 | null> | null): void {
    const before = this.posed;
    this.posed = new Set();
    const still = new THREE.Matrix4();
    for (const [id, v] of this.views) {
      const m = map?.get(id) ?? null;
      if (m) this.posed.add(id);
      if (!m && !before.has(id)) continue;
      const same = v.group.matrix.equals(m ?? still);
      if (!same) this.invalidateBox(v.min, v.max, v.group.matrix);
      v.setPose(m);
      if (!same) this.invalidateBox(v.min, v.max, v.group.matrix);
    }
    if (before.size !== this.posed.size || [...before].some((id) => !this.posed.has(id))) this.arrange();
  }

  fitLayers(): void {
    this.updateBounds();
    this.zoomExtents(false);
  }

  setBodySelection(ids: number[]): void {
    const keep = ids.filter((i) => this.views.has(i));
    this.setSelection({ bodies: keep, faces: [], edges: [] }, false);
  }

  dropHover(): void {
    this.pointer = null;
    this.clearHover();
  }

  private proxied: number | null = null;

  get proxyBody(): number | null { return this.proxied; }

  setProxyBody(id: number | null): void {
    if (id === this.proxied) return;
    this.proxied = id;
    this.arrange();
    this.syncHighlights();
    this.invalidate();
  }

  private syncHighlights(): void {
    const faces = FACE_VISIBLE[this.mode], lines = EDGES_VISIBLE[this.mode];
    const skip = this.proxied;
    const shown = (s: SelectionState): SelectionState => (skip === null ? s : { bodies: s.bodies.filter((b) => b !== skip), faces: s.faces.filter((f) => f.body !== skip), edges: s.edges.filter((e) => e.body !== skip) });
    this.selHL.show(shown(this.sel), faces, lines);
    this.hoverHL.show(shown(this.hoverSel), faces, lines);
  }

  startPlaneByThreePoints(): void {
    this.job = { kind: 'three', pts: [] };
    this.ls.onHint?.(t('Plane by three points: click the origin.'));
    this.invalidate();
  }

  startPlaneOnFace(): void {
    if (this.sel.faces.length === 1) {
      const f = this.sel.faces[0];
      const v = this.views.get(f.body);
      if (v) {
        const info = this.faceFrame(v, f.face);
        if (info) { this.requestPlane({ face: { point: info.point, normal: info.normal } }); return; }
      }
    }
    this.job = { kind: 'face' };
    this.ls.onHint?.(t('Click a face to put the plane on it.'));
  }

  private faceFrame(v: BodyView, face: number): { point: Vec3; normal: Vec3 } | null {
    const tris = v.trianglesOf(face);
    if (!tris.length) return null;
    const n = v.data.normals;
    const a = v.data.indices[tris[0] * 3] * 3;
    return { point: v.faceCentroid(face), normal: [n[a], n[a + 1], n[a + 2]] };
  }

  cancelPlaneJob(): void {
    if (!this.job) return;
    this.job = null;
    this.ls.onHint?.('');
    this.invalidate();
  }

  setPlane(p: ConstructionPlane): void {
    this.plane = p;
    this.grid.setPlane(p);
    this.applySection();
    this.ls.onPlane?.(p, this.gridOn);
    this.invalidate();
  }

  setWorldPlane(id: string): void {
    this.requestPlane({ world: id });
  }

  setGrid(on: boolean): void {
    this.gridOn = on;
    this.grid.mesh.visible = on;
    this.ls.onPlane?.(this.plane, on);
    this.invalidate();
  }

  lookAtPlane(animate = true): void {
    const z = this.plane.z;
    this.lookFrom(directionFor([z[0], z[1], z[2]]), animate);
  }

  setSection(on: boolean, flip = this.section.flip, offset = this.section.offset): void {
    this.section = { on, flip, offset };
    this.applySection();
  }

  get sectionState(): { on: boolean; flip: boolean; offset: number } { return { ...this.section }; }

  private applySection(): void {
    const planes: THREE.Plane[] = [];
    if (this.section.on) {
      const n = new THREE.Vector3(...this.plane.z).multiplyScalar(this.section.flip ? -1 : 1);
      const o = new THREE.Vector3(...this.plane.origin).addScaledVector(new THREE.Vector3(...this.plane.z), this.section.offset);
      planes.push(new THREE.Plane().setFromNormalAndCoplanarPoint(n, o));
    }
    if (this.box) {
      for (let k = 0; k < 3; k++) {
        const n = new THREE.Vector3(k === 0 ? 1 : 0, k === 1 ? 1 : 0, k === 2 ? 1 : 0);
        planes.push(new THREE.Plane(n.clone(), -this.box.min[k]), new THREE.Plane(n.clone().negate(), this.box.max[k]));
      }
    }
    this.kit.applyClip(planes);
    this.clipPaint(planes);
    this.selHL.setClip(planes);
    this.hoverHL.setClip(planes);
    this.applyAll();
    this.invalidate();
  }

  get page(): ViewPage { return { plane: this.plane, section: { ...this.section }, camera: this.getCamera() }; }

  openPage(page: ViewPage | null): void {
    this.job = null;
    this.onPick = null;
    this.onHit = null;
    this.pointer = null;
    this.cycle = 0;
    this.setPhoto(null);
    this.setPoses(null);
    this.setPreview(null);
    this.setFocus(null);
    this.sel = EMPTY;
    this.clearHover();
    this.syncHighlights();
    this.box = null;
    this.section = page ? { ...page.section } : { on: false, flip: false, offset: 0 };
    this.setPlane(page?.plane ?? STARTING_PLANE);
    if (page) this.setCamera(page.camera, false); else this.rig.lookFrom(HOME_DIRECTION, false);
  }

  setScene(model: SceneModel, keepView: boolean): void {
    const old = new Map(this.views);
    const moved = this.posed.size > 0 || this.hoverSel !== EMPTY || !keepView || this.shade.on;
    const changed = moved || model.bodies.length !== old.size || model.bodies.some((b) => old.get(b.id)?.data !== b) || [...old.values()].some((v) => v.painted);
    this.views.clear();
    this.posed = new Set();
    if (model.bodies.length < old.size / 2) this.slow = 0;
    this.model = model;
    for (const b of model.bodies) {
      const had = old.get(b.id);
      if (had?.data !== b) { this.views.set(b.id, new BodyView(b)); continue; }
      old.delete(b.id);
      had.setPose(null);
      had.setPaint(null, null);
      this.views.set(b.id, had);
    }
    for (const v of old.values()) { this.group.remove(v.group); v.dispose(); }
    const keep = (s: SelectionState): SelectionState => ({
      bodies: s.bodies.filter((i) => this.views.has(i)),
      faces: s.faces.filter((f) => this.views.get(f.body)?.faceIds.includes(f.face)),
      edges: s.edges.filter((e) => this.views.get(e.body)?.edgeIds.includes(e.edge)),
    });
    this.sel = keep(this.sel);
    this.hoverSel = EMPTY;
    this.hover = { snap: null, edge: null, face: null };
    this.updateBounds();
    this.applyAll();
    this.selHL.refresh();
    this.hoverHL.refresh();
    this.syncHighlights();
    if (!keepView) this.zoomExtents(false);
    for (const l of this.layers) l.sceneChanged?.();
    if (changed) this.invalidate(); else this.touch();
  }

  bounds(): { min: Vec3; max: Vec3 } {
    const min: Vec3 = [Infinity, Infinity, Infinity], max: Vec3 = [-Infinity, -Infinity, -Infinity];
    if (!this.bodiesHidden) for (const v of this.views.values()) for (let k = 0; k < 3; k++) { min[k] = Math.min(min[k], v.min[k]); max[k] = Math.max(max[k], v.max[k]); }
    for (const l of this.layers) {
      const b = l.bounds?.();
      if (b) for (let k = 0; k < 3; k++) { min[k] = Math.min(min[k], b.min[k]); max[k] = Math.max(max[k], b.max[k]); }
    }
    if (!Number.isFinite(min[0])) return { min: [-100, -100, -50], max: [100, 100, 50] };
    return { min, max };
  }

  updateBounds(): void {
    const { min, max } = this.bounds();
    const c: Vec3 = [(min[0] + max[0]) / 2, (min[1] + max[1]) / 2, (min[2] + max[2]) / 2];
    const r = Math.hypot(max[0] - min[0], max[1] - min[1], max[2] - min[2]) / 2;
    this.rig.setBounds(c, r);
  }

  private applyAll(): void {
    for (const [id, v] of this.views) v.apply(this.kit, this.modeOf(id));
    for (const v of this.previewViews) v.apply(this.kit, this.mode);
    this.batch.apply(this.mode);
    this.arrange();
    this.shade.dirty();
  }

  setSun(on: boolean, direction: Vec3): void {
    const was = this.shade.on;
    this.shade.set(on, direction, this.pal.dark);
    this.renderer.shadowMap.enabled = this.shade.on;
    this.key.intensity = this.shade.on ? 0.55 : 2.1;
    if (was !== this.shade.on) this.applyAll();
    if (was || this.shade.on) this.invalidate();
  }

  setMode(m: DisplayMode): void {
    if (m === this.mode) return;
    this.mode = m;
    this.applyAll();
    this.selHL.refresh();
    this.hoverHL.refresh();
    this.syncHighlights();
    this.ls.onMode?.(m);
    this.renderNow();
    this.invalidate();
  }

  setProjection(p: Projection): void {
    if (p === this.rig.projection) return;
    this.rig.setProjection(p);
    this.ls.onProjection?.(p);
    this.renderNow();
  }

  setLevel(l: PickLevel): void {
    this.level = l;
    this.clearHover();
    this.ls.onLevel?.(l);
  }

  setCubeVisible(on: boolean): void {
    this.cube.visible = on;
    this.invalidate();
  }

  setCubeOnly(on: boolean): void {
    if (this.cubeOnly === on) return;
    this.cubeOnly = on;
    this.invalidate();
  }

  cubeRect(): { x: number; y: number; size: number } {
    return this.cube.rect(this.w);
  }

  setTopInset(px: number): void {
    if (this.cube.top === px) return;
    this.cube.top = px;
    this.invalidate();
  }

  zoomExtents(animate: boolean): void {
    const { min, max } = this.bounds();
    this.rig.fitBox(min, max, animate);
  }

  zoomToSelection(): void {
    const min: Vec3 = [Infinity, Infinity, Infinity], max: Vec3 = [-Infinity, -Infinity, -Infinity];
    const add = (p: Vec3): void => { for (let k = 0; k < 3; k++) { min[k] = Math.min(min[k], p[k]); max[k] = Math.max(max[k], p[k]); } };
    for (const id of this.sel.bodies) { const v = this.views.get(id); if (v) { add(v.min); add(v.max); } }
    for (const f of this.sel.faces) {
      const v = this.views.get(f.body);
      if (!v) continue;
      for (const tri of v.trianglesOf(f.face)) for (let k = 0; k < 3; k++) { const i = v.data.indices[tri * 3 + k] * 3; add([v.data.positions[i], v.data.positions[i + 1], v.data.positions[i + 2]]); }
    }
    for (const e of this.sel.edges) {
      const v = this.views.get(e.body);
      const r = v?.segmentsOf(e.edge);
      if (!v || !r) continue;
      const pos = v.data.edges.positions;
      for (let s = r[0]; s < r[0] + r[1]; s++) { add([pos[s * 6], pos[s * 6 + 1], pos[s * 6 + 2]]); add([pos[s * 6 + 3], pos[s * 6 + 4], pos[s * 6 + 5]]); }
    }
    if (!Number.isFinite(min[0])) { this.zoomExtents(true); return; }
    this.rig.fitBox(min, max, true);
  }

  lookFrom(dir: Vec3, animate = true): void {
    this.rig.lookFrom(dir, animate);
  }

  showStandardView(id: string): void {
    const v = standardView(id, this.angle);
    this.rig.lookFrom(v.dir, true);
    if (id.startsWith('iso') && this.rig.projection !== 'parallel') this.setProjection('parallel');
  }

  home(): void {
    const { min, max } = this.bounds();
    this.rig.fitBox(min, max, true, new THREE.Vector3(...HOME_DIRECTION));
  }

  getCamera(): CameraSpec { return this.rig.getSpec(); }
  setCamera(spec: CameraSpec, animate = true): void { this.rig.setSpec(spec, animate); }

  setPhoto(p: { image: CanvasImageSource; width: number; height: number; camera: { position: Vec3; direction: Vec3; up: Vec3; fov: number } } | null): void {
    this.photo = p;
    this.layPhoto();
    if (!p) this.rig.unpin();
    this.invalidate();
  }

  photoBox(): { x: number; y: number; scale: number } | null {
    const p = this.photo;
    if (!p) return null;
    const scale = Math.min(this.w / p.width, this.h / p.height);
    return { x: (this.w - p.width * scale) / 2, y: (this.h - p.height * scale) / 2, scale };
  }

  private layPhoto(): void {
    const p = this.photo, box = this.photoBox();
    (this.scene.background as THREE.Texture | null)?.dispose?.();
    this.scene.background = null;
    if (!p || !box) return;
    const c = document.createElement('canvas');
    c.width = Math.round(this.w * this.dpr);
    c.height = Math.round(this.h * this.dpr);
    const g = c.getContext('2d');
    if (!g) return;
    g.fillStyle = `#${this.pal.bg.getHexString()}`;
    g.fillRect(0, 0, c.width, c.height);
    g.drawImage(p.image, box.x * this.dpr, box.y * this.dpr, p.width * box.scale * this.dpr, p.height * box.scale * this.dpr);
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    this.scene.background = tex;
    const tan = Math.tan(THREE.MathUtils.degToRad(p.camera.fov) / 2) * (this.h / (p.height * box.scale));
    const far = Math.hypot(...p.camera.position);
    this.rig.pin({ ...p.camera, fov: THREE.MathUtils.radToDeg(2 * Math.atan(tan)) }, far);
  }

  refreshTheme(): void {
    this.pal = readPalette(this.host);
    this.renderer.setClearColor(this.pal.bg, 1);
    this.kit.setPalette(this.pal);
    this.grid.setPalette(this.pal);
    this.cube.setPalette(this.pal);
    this.selHL.setColor(highlightColor(this.pal, 'select'));
    this.hoverHL.setColor(highlightColor(this.pal, 'hover'));
    this.overlay.ink = resolveInk(this.probe);
    for (const l of this.layers) l.palette?.(this.pal);
    this.shade.tone(this.pal.dark);
    this.applyAll();
    this.invalidate();
  }

  setActive(on: boolean): void {
    this.isActive = on;
    this.rig.setEnabled(on);
    if (on) { this.resize(); this.invalidate(); }
    else if (this.raf) { cancelAnimationFrame(this.raf); this.raf = 0; }
  }

  private resize(): void {
    const w = Math.round(this.host.clientWidth), h = Math.round(this.host.clientHeight);
    if (w < 2 || h < 2) return;
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (w === this.w && h === this.h && this.renderer.getPixelRatio() === this.dpr) return;
    this.w = w; this.h = h;
    this.renderer.setPixelRatio(this.dpr);
    this.renderer.setSize(w, h, false);
    this.rig.size(w, h);
    this.kit.setResolution(w, h);
    this.selHL.setResolution(w, h);
    this.hoverHL.setResolution(w, h);
    this.overlay.size(w, h, this.dpr);
    for (const l of this.layers) l.resolution?.(w, h);
    if (this.photo) this.layPhoto();
    this.renderNow(true);
  }

  invalidate(): void {
    this.stale = true;
    this.touch();
  }

  invalidateBox(min: Vec3, max: Vec3, pose: THREE.Matrix4 | null = null): void {
    if (this.stale) { this.touch(); return; }
    const whole = !this.isActive || this.moving || this.shade.on || this.photo !== null || this.cubeOnly || this.renderer.getPixelRatio() !== this.dpr;
    const at = whole ? null : this.screenBox(min, max, pose);
    if (!at) { this.invalidate(); return; }
    const p = this.part, r = p ? [Math.min(p[0], at[0]), Math.min(p[1], at[1]), Math.max(p[2], at[2]), Math.max(p[3], at[3])] : at;
    const c = this.cube.visible ? this.cube.rect(this.w) : null;
    if ((r[2] - r[0]) * (r[3] - r[1]) > this.w * this.h * 0.6 || (c && r[0] < c.x + c.size && r[2] > c.x && r[1] < c.y + c.size && r[3] > c.y)) { this.invalidate(); return; }
    this.part = r;
    this.touch();
  }

  private toScreen(): THREE.Matrix4 {
    const cam = this.rig.camera;
    return new THREE.Matrix4().multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse);
  }

  private screenBox(min: Vec3, max: Vec3, pose: THREE.Matrix4 | null = null, base = this.toScreen()): number[] | null {
    const e = (pose ? base.clone().multiply(pose) : base).elements;
    const out = [Infinity, Infinity, -Infinity, -Infinity];
    for (let k = 0; k < 8; k++) {
      const x = k & 1 ? max[0] : min[0], y = k & 2 ? max[1] : min[1], z = k & 4 ? max[2] : min[2];
      const w = e[3] * x + e[7] * y + e[11] * z + e[15];
      if (!(w > 1e-9)) return null;
      const sx = (((e[0] * x + e[4] * y + e[8] * z + e[12]) / w + 1) / 2) * this.w, sy = ((1 - (e[1] * x + e[5] * y + e[9] * z + e[13]) / w) / 2) * this.h;
      out[0] = Math.min(out[0], sx);
      out[1] = Math.min(out[1], sy);
      out[2] = Math.max(out[2], sx);
      out[3] = Math.max(out[3], sy);
    }
    return [Math.max(0, Math.floor(out[0] - EDGE_ROOM)), Math.max(0, Math.floor(out[1] - EDGE_ROOM)), Math.min(this.w, Math.ceil(out[2] + EDGE_ROOM)), Math.min(this.h, Math.ceil(out[3] + EDGE_ROOM))];
  }

  private touch(): void {
    if (this.raf || !this.isActive) return;
    this.raf = requestAnimationFrame(() => {
      this.raf = 0;
      if (this.stale) this.renderNow(); else if (this.part) this.renderPart(this.part); else this.drawOverlay();
    });
  }

  private renderPart(r: number[]): void {
    this.part = null;
    const t0 = performance.now();
    if (r[2] <= r[0] || r[3] <= r[1]) { this.drawOverlay(); return; }
    const base = this.toScreen();
    const hit = (min: Vec3, max: Vec3, pose: THREE.Matrix4 | null = null): boolean => {
      const b = this.screenBox(min, max, pose, base);
      return !b || (b[0] < r[2] && b[2] > r[0] && b[1] < r[3] && b[3] > r[1]);
    };
    for (const l of this.layers) l.frame?.();
    const joined = this.batch.group.visible;
    const away: BodyView[] = [];
    if (joined) {
      for (const [v, lined] of this.batch.pick((b) => hit(b.min, b.max))) {
        if (!lined) v.lines.visible = false;
        this.near.add(v.group);
      }
      this.batch.group.visible = false;
    }
    if (this.group.visible) for (const v of this.views.values()) {
      if (v.group.parent !== this.group || hit(v.min, v.max, v.group.matrix)) continue;
      v.group.visible = false;
      away.push(v);
    }
    for (const l of this.layers) l.only?.(hit);
    this.renderer.setScissorTest(true);
    this.renderer.setScissor(r[0], this.h - r[3], r[2] - r[0], r[3] - r[1]);
    this.renderer.render(this.scene, this.rig.camera);
    this.renderer.setScissorTest(false);
    for (const l of this.layers) l.only?.(null);
    for (const v of away) v.group.visible = true;
    if (joined) {
      this.batch.group.visible = true;
      for (const v of this.views.values()) if (v.group.parent === this.near) v.apply(this.kit, this.modeOf(v.data.id));
      this.near.clear();
    }
    this.drawOverlay();
    this.frames++;
    this.lastCpuMs = performance.now() - t0;
  }

  private move(): void {
    this.moving = true;
    window.clearTimeout(this.restTimer);
    this.restTimer = window.setTimeout(() => { this.moving = false; if (this.slow >= SLOW_AFTER) this.invalidate(); }, 180);
    this.invalidate();
  }

  private setSharpness(ratio: number): void {
    if (this.renderer.getPixelRatio() !== ratio) this.renderer.setPixelRatio(ratio);
  }

  private timeFrame(from: number): void {
    if (this.timing || !this.batch.group.visible) return;
    this.timing = true;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      this.timing = false;
      const ms = performance.now() - from;
      if (ms > 2 * SLOW_MS) this.slow = Math.min(2 * SLOW_AFTER, this.slow + 1);
      else if (this.slow < SLOW_AFTER) this.slow = 0;
    }));
  }

  snapshot(): HTMLCanvasElement {
    this.renderNow(true);
    return this.canvas;
  }

  bodiesFrom(cam: THREE.OrthographicCamera): HTMLCanvasElement {
    const away = [this.grid.mesh, this.refGeo.group, this.hoverHL.group, this.selHL.group, this.previewGroup, ...this.layers.map((l) => l.group)].filter((o) => o.visible);
    for (const o of away) o.visible = false;
    this.setSharpness(this.dpr);
    cam.updateMatrixWorld();
    const d = (cam.top - cam.bottom) || 1;
    this.key.position.copy(cam.position).addScaledVector(new THREE.Vector3(0, 1, 0).applyQuaternion(cam.quaternion), d * 0.5).addScaledVector(new THREE.Vector3(1, 0, 0).applyQuaternion(cam.quaternion), -d * 0.35);
    this.key.target.position.copy(cam.position).addScaledVector(new THREE.Vector3(0, 0, -1).applyQuaternion(cam.quaternion), d);
    this.renderer.setViewport(0, 0, this.w, this.h);
    this.batch.frame(cam, this.h, false);
    this.renderer.setClearAlpha(0);
    this.renderer.render(this.scene, cam);
    this.renderer.setClearAlpha(1);
    for (const o of away) o.visible = true;
    this.stale = true;
    return this.canvas;
  }

  flush(): void {
    this.move();
    if (this.raf) { cancelAnimationFrame(this.raf); this.raf = 0; }
    this.renderNow();
  }

  renderNow(force = false): void {
    if (!this.isActive && !force) return;
    this.stale = false;
    this.part = null;
    const t0 = performance.now();
    const hurry = this.moving && this.slow >= SLOW_AFTER;
    this.setSharpness(hurry && this.slow >= 2 * SLOW_AFTER ? this.dpr * 0.5 : this.dpr);
    for (const l of this.layers) l.frame?.();
    const cam = this.rig.camera;
    cam.updateMatrixWorld();
    if (this.gridOn) this.grid.fit(this.rig.target, this.rig.visibleHeightAtTarget(), this.rig.radius);
    const d = cam.position.distanceTo(this.rig.target);
    const up = new THREE.Vector3(0, 0, 1).applyQuaternion(cam.quaternion);
    const right = new THREE.Vector3(1, 0, 0).applyQuaternion(cam.quaternion);
    this.key.position.copy(cam.position).addScaledVector(up, d * 0.5).addScaledVector(right, -d * 0.35);
    this.key.target.position.copy(this.rig.target);
    this.shade.frame(this.renderer, this.scene, this.bounds());
    this.renderer.setViewport(0, 0, this.w, this.h);
    this.batch.frame(cam, this.h, hurry);
    if (this.moving) this.timeFrame(t0);
    if (this.cubeOnly) this.renderer.clear();
    else this.renderer.render(this.scene, cam);
    this.cube.render(this.renderer, this.rig.direction(), this.w, this.h);
    this.drawOverlay();
    this.frames++;
    this.lastCpuMs = performance.now() - t0;
  }

  private drawOverlay(): void {
    const g = this.overlay.begin();
    this.overlay.triad(g, this.rig.camera.quaternion, this.pal);
    if (this.refGeo.count) {
      this.picker.sync(this.w, this.h);
      this.refGeo.drawLabels(g, (p) => this.picker.project(p), this.overlay.ink.text);
    }
    if (this.layers.length) {
      this.picker.sync(this.w, this.h);
      for (const l of this.layers) l.draw?.(g, (p) => this.picker.project(p), this.overlay.ink, this.pal);
    }
    const snapColor = `#${this.pal.snap.getHexString()}`;
    if (this.job?.kind === 'three') {
      this.picker.sync(this.w, this.h);
      const pts: Array<[number, number]> = [];
      for (const p of this.job.pts) { const q = this.picker.project(p); if (q) pts.push([q.x, q.y]); }
      this.overlay.points(g, pts, snapColor);
    }
    const p = this.pointer;
    if (!p || this.interacting) return;
    const s = this.hover.snap;
    if (s) this.overlay.marker(g, s.kind, s.sx, s.sy, snapColor);
    if (this.tip) this.overlay.tip(g, this.tip, s ? s.sx : p.x, s ? s.sy : p.y);
  }

  frameTimes(frames: number, step = 0.012): Promise<number[]> {
    return new Promise((resolve) => {
      const out: number[] = [];
      const turn = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), step);
      let last = performance.now();
      let n = 0;
      const tick = (now: number): void => {
        if (n > 0) out.push(now - last);
        last = now;
        if (n++ >= frames) { resolve(out); return; }
        const cam = this.rig.camera;
        const offset = cam.position.clone().sub(this.rig.target).applyQuaternion(turn);
        cam.position.copy(this.rig.target).add(offset);
        cam.lookAt(this.rig.target);
        this.rig.update();
        this.move();
        if (this.raf) { cancelAnimationFrame(this.raf); this.raf = 0; }
        this.renderNow(true);
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });
  }

  dispose(): void {
    this.ro.disconnect();
    for (const o of this.off) o();
    if (this.raf) cancelAnimationFrame(this.raf);
    if (this.pickRaf) cancelAnimationFrame(this.pickRaf);
    window.clearTimeout(this.restTimer);
    this.batch.clear();
    for (const v of this.views.values()) v.dispose();
    for (const v of this.previewViews) v.dispose();
    this.refGeo.dispose();
    for (const l of this.layers) l.dispose();
    this.rig.dispose();
    this.kit.dispose();
    this.grid.dispose();
    this.cube.dispose();
    this.selHL.dispose();
    this.hoverHL.dispose();
    this.renderer.dispose();
  }

  modeLabel(): string { return t(MODE_LABELS[this.mode]); }
}

function toggle<T>(list: T[], item: T, same: (a: T, b: T) => boolean): void {
  const i = list.findIndex((x) => same(x, item));
  if (i >= 0) list.splice(i, 1); else list.push(item);
}
