import * as THREE from 'three';
import { Strip } from '../direct/strip';
import { docStore } from '../ui/doc-store';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { view3d } from '../view3d/mount';
import type { Vec3 } from '../view3d/types';
import type { Target, Viewport3D } from '../view3d/viewport';
import { asm, isAssembly, topOf, type Poses } from './asm';
import { add, lineParam, mul } from './geo';
import { docUrl, req, text } from './net';

type Mode = '' | 'mate' | 'explode';
interface Ref { comp: string; face?: number; edge?: number }
interface Option { kind: string; label: string; value: number | null }
interface Reply { options: Option[]; choice: number; kind: string; value: number | null; poses: Poses }
type Offsets = Record<string, number[]>;

const AXES: ReadonlyArray<readonly [string, Vec3]> = [['X', [1, 0, 0]], ['Y', [0, 1, 0]], ['Z', [0, 0, 1]]];
const NEAR = 5;

/** Mates made by dragging a face onto a face, and exploded steps made by dragging a component. */
export class AsmTools {
  mode: Mode = '';
  onChange: (() => void) | null = null;
  private readonly strip: Strip;
  private readonly subs = new Set<() => void>();
  private from: Ref | null = null;
  private to: Ref | null = null;
  private lit: { faces: Array<{ body: number; face: number }>; edges: Array<{ body: number; edge: number }> } = { faces: [], edges: [] };
  private reply: Reply | null = null;
  private flip = false;
  private typed: number | null = null;
  private asking = 0;
  private axis = -1;
  private base: Offsets = {};
  private moving: { comps: string[]; at: Vec3; start: { x: number; y: number }; dist: number; dir: Vec3 } | null = null;

  constructor(private readonly vp: Viewport3D) {
    this.strip = new Strip(vp.host, () => vp.canvas.focus({ preventScroll: true }));
    this.strip.onChip = (id) => this.chip(id);
    this.strip.onValue = (v) => this.value(v);
    this.strip.onEscape = () => this.escape();
    vp.host.addEventListener('pointerdown', (e) => this.down(e), true);
    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape' || !this.mode) return;
      e.stopPropagation();
      this.escape();
    }, true);
    let last = docStore.activeId;
    docStore.onChange(() => { if (docStore.activeId !== last) { last = docStore.activeId; this.set(''); } });
  }

  watch(fn: () => void): void { this.subs.add(fn); }

  set(mode: Mode): void {
    if (mode === this.mode) return;
    this.mode = mode;
    this.reset();
    this.strip.show(!!mode);
    this.vp.canvas.style.cursor = mode ? 'grab' : '';
    if (mode === 'explode') void this.openView();
    else asm.showOffsets(null);
    for (const f of this.subs) f();
  }

  private escape(): void {
    if (this.reply || this.from || this.moving) { this.reset(); return; }
    this.set('');
  }

  private reset(): void {
    this.from = this.to = this.reply = null;
    this.flip = false;
    this.typed = null;
    this.moving = null;
    this.asking++;
    this.vp.light([]);
    if (this.mode === 'explode') { this.showBase(); this.paintExplode(0); return; }
    asm.showPoses(null);
    this.strip.value(null);
    this.strip.set([]);
    if (this.mode === 'mate') this.strip.say('Drag a face or an edge of one component onto a face or an edge of another.');
  }

  private rel(e: MouseEvent): { x: number; y: number } {
    const r = this.vp.canvas.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  private refOf(tg: Target): Ref | null {
    const v = tg.edge?.body ?? tg.face?.body;
    const comp = v?.data.instance || v?.data.component || '';
    if (!comp) return null;
    if (tg.edge) return { comp, edge: Math.max(0, tg.edge.edge - 1) };
    return tg.face ? { comp, face: Math.max(0, tg.face.face - 1) } : null;
  }

  private mark(tg: Target | null): void {
    const faces = [...this.lit.faces], edges = [...this.lit.edges];
    if (tg?.edge) edges.push({ body: tg.edge.body.data.id, edge: tg.edge.edge });
    else if (tg?.face) faces.push({ body: tg.face.body.data.id, face: tg.face.face });
    this.vp.light(faces, edges);
  }

  private down(e: PointerEvent): void {
    if (!this.mode || e.button !== 0 || !isAssembly() || e.target !== this.vp.canvas) return;
    const p = this.rel(e);
    const tg = this.vp.look(p.x, p.y, 4);
    const ref = this.refOf(tg);
    if (!ref) return;
    e.stopPropagation();
    e.preventDefault();
    if (this.mode === 'mate') this.startMate(ref, tg);
    else this.startStep(ref, p);
    this.vp.dropHover();
    const move = (ev: PointerEvent): void => { ev.stopPropagation(); if (this.mode === 'mate') this.overMate(this.rel(ev)); else this.pull(this.rel(ev)); };
    const up = (ev: PointerEvent): void => {
      window.removeEventListener('pointermove', move, true);
      window.removeEventListener('pointerup', up, true);
      if (this.mode === 'mate') this.dropMate(this.rel(ev)); else void this.dropStep();
    };
    window.addEventListener('pointermove', move, true);
    window.addEventListener('pointerup', up, true);
  }

  private startMate(ref: Ref, tg: Target): void {
    this.reset();
    this.from = ref;
    this.lit = tg.edge ? { faces: [], edges: [{ body: tg.edge.body.data.id, edge: tg.edge.edge }] } : { faces: tg.face ? [{ body: tg.face.body.data.id, face: tg.face.face }] : [], edges: [] };
    this.mark(null);
    this.strip.say('Let go on the face or edge it belongs to.');
  }

  private overMate(p: { x: number; y: number }): void {
    if (!this.from) return;
    const tg = this.vp.look(p.x, p.y, 4);
    const ref = this.refOf(tg);
    this.mark(ref && ref.comp !== this.from.comp ? tg : null);
  }

  private dropMate(p: { x: number; y: number }): void {
    if (!this.from) return;
    const tg = this.vp.look(p.x, p.y, 4);
    const ref = this.refOf(tg);
    if (!ref || ref.comp === this.from.comp) { this.reset(); return; }
    this.to = ref;
    void this.ask(0);
  }

  private async ask(choice: number): Promise<void> {
    const id = asm.id();
    if (!id || !this.from || !this.to) return;
    const turn = ++this.asking;
    try {
      const r = await req<Reply>('POST', docUrl(id, 'mates/suggest'), { a: this.from, b: this.to, choice, flip: this.flip, value: this.typed });
      if (turn !== this.asking) return;
      this.reply = r;
      asm.showPoses(r.poses);
      this.paintMate();
    } catch (e) {
      if (turn !== this.asking) return;
      toast(text(e), 'error');
      if (!this.reply) this.reset();
    }
  }

  private paintMate(): void {
    const r = this.reply;
    if (!r) return;
    this.strip.say('');
    this.strip.value(r.value === null ? null : r.kind === 'angle' ? 'Angle' : 'Distance', r.value === null ? '' : String(Number(r.value.toFixed(4))));
    this.strip.set([
      ...r.options.map((o, i) => ({ id: `o${i}`, label: o.label, on: i === r.choice })),
      { id: 'flip', label: 'Turn round', title: 'Put the part on the other side', on: this.flip },
      { id: 'ok', label: 'Add mate', on: false },
      { id: 'no', label: 'Cancel', on: false },
    ]);
  }

  private chip(id: string): void {
    if (this.mode === 'explode') {
      if (id === 'done') { this.set(''); return; }
      this.axis = this.axis === Number(id) ? -1 : Number(id);
      this.paintExplode(0);
      return;
    }
    if (!this.reply) return;
    if (id === 'no') this.reset();
    else if (id === 'ok') void this.commit();
    else if (id === 'flip') { this.flip = !this.flip; void this.ask(this.reply.choice); }
    else { this.typed = null; this.flip = false; void this.ask(Number(id.slice(1))); }
  }

  private value(raw: string): void {
    const n = Number(raw.replace(',', '.'));
    if (!raw.trim() || !Number.isFinite(n)) return;
    if (this.mode === 'explode') { void this.fixStep(n); return; }
    if (!this.reply) return;
    this.typed = n;
    void this.ask(this.reply.choice);
  }

  private async commit(): Promise<void> {
    const id = asm.id();
    const r = this.reply;
    if (!id || !r || !this.from || !this.to) return;
    const body = { a: this.from, b: this.to, choice: r.choice, flip: this.flip, value: this.typed ?? r.value, commit: true };
    this.asking++;
    try {
      await req('POST', docUrl(id, 'mates/suggest'), body);
      await view3d()?.refresh();
    } catch (e) {
      toast(text(e), 'error');
    }
    this.reset();
    asm.schedule(0);
  }

  private view = '';

  private async openView(): Promise<void> {
    const id = asm.id();
    if (!id) return;
    try {
      const names = Object.keys(asm.explode.views);
      this.view = names.includes(asm.explode.active) ? asm.explode.active : names[0] ?? '';
      if (!this.view) {
        this.view = 'Exploded';
        await req('POST', docUrl(id, 'mates/explode'), { name: this.view });
        asm.schedule(0);
      }
      await this.loadBase();
    } catch (e) {
      toast(text(e), 'error');
    }
    this.paintExplode(0);
  }

  private url(tail: string): string { return docUrl(asm.id() ?? '', `mates/explode/${encodeURIComponent(this.view)}${tail}`); }

  private async loadBase(): Promise<void> {
    const list = await req<{ views: Record<string, { steps: unknown[] }> }>('GET', docUrl(asm.id() ?? '', 'mates/explode'));
    const n = list.views[this.view]?.steps.length ?? 0;
    this.base = n ? (await req<{ offsets: Offsets }>('GET', this.url(`/pose?t=${n}`))).offsets : {};
    if (this.mode === 'explode') this.showBase();
  }

  private showBase(): void { asm.showOffsets(Object.keys(this.base).length ? this.base : null); }

  private paintExplode(dist: number): void {
    this.strip.say('Drag a component away from the others.');
    this.strip.value('Distance', dist ? String(Number(dist.toFixed(3))) : '');
    this.strip.set([...AXES.map(([n], i) => ({ id: String(i), label: n, title: `Move only along ${n}`, on: this.axis === i })), { id: 'done', label: 'Done', on: false }]);
  }

  private startStep(ref: Ref, p: { x: number; y: number }): void {
    const cid = topOf(ref.comp);
    const picked = new Set(this.vp.sel.bodies.map((b) => asm.componentOfBody(b)).filter(Boolean));
    const comps = picked.has(cid) ? [...picked] : [cid];
    const box = new THREE.Box3();
    for (const id of asm.bodiesOf(comps)) {
      const v = this.vp.bodyViews.get(id);
      if (v) { box.expandByPoint(new THREE.Vector3(...v.min)); box.expandByPoint(new THREE.Vector3(...v.max)); }
    }
    const mid = box.getCenter(new THREE.Vector3()).toArray() as Vec3;
    this.moving = { comps, at: add(mid, (this.base[cid] ?? [0, 0, 0]) as Vec3), start: p, dist: 0, dir: [0, 0, 1] };
  }

  private pull(p: { x: number; y: number }): void {
    const m = this.moving;
    if (!m) return;
    const dx = p.x - m.start.x, dy = p.y - m.start.y;
    if (!m.dist && Math.hypot(dx, dy) < NEAR) return;
    let best = this.axis, score = -1;
    const o = this.vp.project(m.at);
    if (best < 0 && o) {
      AXES.forEach(([, a], i) => {
        const q = this.vp.project(add(m.at, a));
        if (!q) return;
        const ux = q.x - o.x, uy = q.y - o.y, n = Math.hypot(ux, uy);
        const s = n > 1e-9 ? Math.abs(ux * dx + uy * dy) / n : 0;
        if (s > score) { score = s; best = i; }
      });
    }
    if (best < 0) return;
    const axis = AXES[best][1];
    const a = lineParam(this.vp.rayAt(m.start.x, m.start.y), m.at, axis), b = lineParam(this.vp.rayAt(p.x, p.y), m.at, axis);
    if (a === null || b === null) return;
    const d = b - a;
    m.dir = d < 0 ? mul(axis, -1) : axis;
    m.dist = Math.abs(d);
    this.showMoved(m.comps, mul(axis, d));
    this.paintExplode(m.dist);
  }

  private showMoved(comps: string[], by: Vec3): void {
    const out: Offsets = { ...this.base };
    for (const c of comps) out[c] = add((this.base[c] ?? [0, 0, 0]) as Vec3, by);
    asm.showOffsets(out);
  }

  private async dropStep(): Promise<void> {
    const m = this.moving;
    this.moving = null;
    if (!m || m.dist < 1e-6) { this.showBase(); return; }
    const near = 10 ** Math.floor(Math.log10(m.dist) - 1);
    const dist = Math.round(m.dist / near) * near;
    try {
      await req('POST', this.url('/steps'), { comps: m.comps, dir: m.dir, dist, name: `${t('Move')} ${m.comps.length > 1 ? m.comps.length : m.comps[0]}` });
      await this.loadBase();
      this.paintExplode(dist);
      asm.schedule(0);
    } catch (e) {
      toast(text(e), 'error');
      this.showBase();
    }
  }

  private async fixStep(dist: number): Promise<void> {
    const steps = asm.explode.views[this.view]?.steps ?? [];
    const last = steps[steps.length - 1];
    if (!last || dist <= 0) return;
    try {
      await req('PATCH', this.url(`/steps/${last.id}`), { dist });
      await this.loadBase();
      this.paintExplode(dist);
      asm.schedule(0);
    } catch (e) {
      toast(text(e), 'error');
    }
  }
}
