import * as THREE from 'three';
import { LineMaterial } from 'three/examples/jsm/lines/LineMaterial.js';
import { LineSegments2 } from 'three/examples/jsm/lines/LineSegments2.js';
import { LineSegmentsGeometry } from 'three/examples/jsm/lines/LineSegmentsGeometry.js';
import { loadPictures, lookGeometry, missing, texture, trianglesFor, trim, viewMaterial, type FaceLook } from '../render/looks';
import { appearanceKey } from '../render/materials';
import { BodyView } from '../view3d/body-view';
import { FACE_VISIBLE, type Palette } from '../view3d/kit';
import type { Projector, ViewLayer } from '../view3d/layer';
import type { InkColors } from '../view3d/overlay';
import type { BodyData, Vec3 } from '../view3d/types';
import type { Viewport3D } from '../view3d/viewport';
import { hex } from '../u8/geo';
import { t } from '../ui/i18n';
import { direct, type Area, type Drawing } from './api';
import type { Found, GuideLine } from './infer3d';
import { patchOfArea } from './shapes';
import { add, fmt, mul } from './vec';

interface Fill { drawing: Drawing; area: Area; mesh: THREE.Mesh }

const FONT = '11px -apple-system, "Segoe UI", Inter, system-ui, sans-serif';

export class DirectLayer implements ViewLayer {
  readonly group = new THREE.Group();
  readonly work = new THREE.Group();
  found: Found | null = null;
  chain: Vec3[] = [];
  chainClosed = false;
  tag = '';
  tagAt: Vec3 | null = null;
  extraGuides: GuideLine[] = [];
  painter: ((g: CanvasRenderingContext2D, project: Projector, ink: InkColors, pal: Palette) => void) | null = null;
  private readonly fixed = new THREE.Group();
  private readonly paints = new THREE.Group();
  private readonly fillMat = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.16, side: THREE.DoubleSide, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
  private readonly hotMat = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.42, side: THREE.DoubleSide, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3 });
  private readonly lineMat = new LineMaterial({ linewidth: 2.2, worldUnits: false });
  private readonly guideMat = new LineMaterial({ linewidth: 1.4, worldUnits: false, dashed: false });
  private fills: Fill[] = [];
  private owned: Array<{ dispose: () => void }> = [];
  private paintMats: THREE.Material[] = [];
  private shapes = new Map<BodyData, Map<string, THREE.BufferGeometry>>();
  private sig = '';
  private paintSig = '{}';
  private hot: Fill | null = null;
  private stand: BodyView[] = [];

  constructor(private readonly vp: Viewport3D) {
    this.group.add(this.fixed, this.paints, this.work);
    this.lineMat.polygonOffset = true;
    this.lineMat.polygonOffsetFactor = -4;
    this.lineMat.polygonOffsetUnits = -4;
    this.palette(vp.kit.palette);
    direct.onChange(() => this.rebuild());
  }

  palette(p: Palette): void {
    this.fillMat.color.copy(p.accent);
    this.hotMat.color.copy(p.accent);
    this.lineMat.color.copy(p.edgeInk);
    this.guideMat.color.copy(p.snap);
  }

  resolution(w: number, h: number): void {
    this.lineMat.resolution.set(w, h);
    this.guideMat.resolution.set(w, h);
  }

  bounds(): { min: Vec3; max: Vec3 } | null {
    const s = direct.state;
    if (!s || !s.drawings.length) return null;
    const min: Vec3 = [Infinity, Infinity, Infinity], max: Vec3 = [-Infinity, -Infinity, -Infinity];
    for (const d of s.drawings) for (const c of d.curves) for (const p of c.points) for (let k = 0; k < 3; k++) { min[k] = Math.min(min[k], p[k]); max[k] = Math.max(max[k], p[k]); }
    return Number.isFinite(min[0]) ? { min, max } : null;
  }

  private lines(list: Vec3[][], mat: LineMaterial): void {
    const pos: number[] = [];
    for (const c of list) for (let i = 0; i + 1 < c.length; i++) pos.push(...c[i], ...c[i + 1]);
    if (!pos.length) return;
    const g = new LineSegmentsGeometry();
    g.setPositions(pos);
    this.owned.push(g);
    const l = new LineSegments2(g, mat);
    l.renderOrder = 3;
    this.fixed.add(l);
  }

  rebuild(): void {
    const s = direct.state;
    const sig = s ? JSON.stringify([s.drawings, s.guides]) : '';
    const paint = JSON.stringify(s?.looks ?? {});
    const changed = sig !== this.sig || paint !== this.paintSig;
    this.paintSig = paint;
    if (sig !== this.sig) {
      this.sig = sig;
      for (const o of this.owned) o.dispose();
      this.owned = [];
      this.fixed.clear();
      this.fills = [];
      this.hot = null;
      if (s) {
        this.lines(s.drawings.flatMap((d) => d.curves.map((c) => c.points)), this.lineMat);
        this.lines(s.guides.map((g) => [g.from, g.to]), this.guideMat);
        for (const d of s.drawings) for (const a of d.regions) {
          try {
            const p = patchOfArea(a, d.normal);
            const g = new THREE.BufferGeometry();
            const pos = new Float32Array((p.flat.length / 2) * 3);
            for (let i = 0; i < p.flat.length / 2; i++) pos.set(add(p.plane.origin, add(mul(p.plane.x, p.flat[i * 2]), mul(p.plane.y, p.flat[i * 2 + 1]))), i * 3);
            g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
            g.setIndex(new THREE.BufferAttribute(p.index, 1));
            this.owned.push(g);
            const mesh = new THREE.Mesh(g, this.fillMat);
            mesh.renderOrder = 2;
            this.fixed.add(mesh);
            this.fills.push({ drawing: d, area: a, mesh });
          } catch {
            continue;
          }
        }
      }
    }
    this.paint();
    if (changed) this.vp.invalidate();
  }

  sceneChanged(): void { this.paint(); }

  frame(): void {
    const mode = this.vp.mode;
    this.paints.visible = !this.stand.length && FACE_VISIBLE[mode] && mode !== 'hiddenLine' && mode !== 'ghosted' && mode !== 'xray';
    for (const m of this.paints.children) {
      const at = this.vp.bodyViews.get(m.userData.body as number)?.group.matrix;
      if (at && !m.matrix.equals(at)) { m.matrix.copy(at); m.matrixWorldNeedsUpdate = true; }
    }
    const clip = this.vp.kit.clip.length ? this.vp.kit.clip : null;
    const push = mode === 'shaded' ? -0.5 : 0.5;
    for (const m of this.paintMats) {
      if (m.clippingPlanes !== clip || (clip && m.userData.clips !== clip.length)) { m.clippingPlanes = clip; m.userData.clips = clip?.length ?? 0; m.needsUpdate = true; }
      m.polygonOffsetFactor = m.polygonOffsetUnits = push;
    }
  }

  private paint(): void {
    const doc = direct.doc;
    for (const m of this.paintMats) m.dispose();
    this.paintMats = [];
    this.paints.clear();
    const mats = new Map<string, THREE.Material>();
    const kept = new Map<BodyData, Map<string, THREE.BufferGeometry>>();
    const used = new Set<string>();
    const late: FaceLook[] = [];
    for (const [h, rows] of Object.entries(direct.state?.looks ?? {})) {
      for (const r of rows) for (const n of [r.picture, r.map?.pic]) if (n) used.add(n);
      const v = this.vp.bodyViews.get(Number(h));
      if (!v || this.vp.dimmed(Number(h))) continue;
      const mine = new Map<string, THREE.BufferGeometry>();
      kept.set(v.data, mine);
      const before = this.shapes.get(v.data);
      for (const r of rows) {
        if (missing([r]).length) { late.push(r); continue; }
        const key = JSON.stringify([r.faces, r.run, r.map]);
        const geo = before?.get(key) ?? lookGeometry(v.data, trianglesFor(v.data, r), r.map);
        before?.delete(key);
        mine.set(key, geo);
        const look = `${appearanceKey(r.material)}|${r.picture}`;
        let mat = mats.get(look);
        if (!mat) { mat = viewMaterial(r.material, r.picture ? texture(r.picture) : null); mats.set(look, mat); }
        const mesh = new THREE.Mesh(geo, mat);
        mesh.renderOrder = mat.transparent ? 0.6 : 0.5;
        mesh.matrixAutoUpdate = false;
        mesh.userData.body = Number(h);
        this.paints.add(mesh);
      }
    }
    for (const old of this.shapes.values()) for (const g of old.values()) g.dispose();
    this.shapes = kept;
    this.paintMats = [...mats.values()];
    if (late.length) void loadPictures(doc, late).then((got) => { if (got && direct.doc === doc) { this.paint(); this.vp.invalidate(); } });
    else trim(used);
    this.vp.shade.dirty();
  }

  areaAt(px: number, py: number): { drawing: Drawing; area: Area; point: Vec3; depth: number } | null {
    if (!this.fills.length) return null;
    const r = this.vp.rayAt(px, py);
    const cast = new THREE.Raycaster(new THREE.Vector3(...r.origin), new THREE.Vector3(...r.direction));
    const hits = cast.intersectObjects(this.fills.map((f) => f.mesh), false);
    if (!hits.length) return null;
    const near = hits.filter((h) => h.distance < hits[0].distance * (1 + 1e-5) + 1e-9);
    let best: Fill | null = null;
    let at = hits[0];
    for (const h of near) { const f = this.fills.find((x) => x.mesh === h.object); if (f && (!best || f.area.area < best.area.area)) { best = f; at = h; } }
    return best ? { drawing: best.drawing, area: best.area, point: [at.point.x, at.point.y, at.point.z], depth: at.distance } : null;
  }

  heat(area: Area | null): void {
    const f = area ? this.fills.find((x) => x.area === area) ?? null : null;
    if (f === this.hot) return;
    if (this.hot) this.hot.mesh.material = this.fillMat;
    this.hot = f;
    if (f) f.mesh.material = this.hotMat;
    this.vp.invalidate();
  }

  veil(on: boolean): void { this.fixed.visible = !on; this.vp.invalidate(); }

  exact(bodies: BodyData[] | null): void {
    for (const v of this.stand) { this.work.remove(v.group); v.dispose(); }
    this.stand = (bodies ?? []).map((b) => new BodyView(b));
    for (const v of this.stand) { v.apply(this.vp.kit, this.vp.mode); this.work.add(v.group); }
    this.vp.invalidate();
  }

  curveAt(px: number, py: number, reach = 6): number | null {
    const s = direct.state;
    if (!s) return null;
    let best: number | null = null;
    let bd = reach;
    for (const d of s.drawings) for (const c of d.curves) {
      let last: { x: number; y: number } | null = null;
      for (const p of c.points) {
        const q = this.vp.project(p);
        if (q && last) {
          const dx = q.x - last.x, dy = q.y - last.y, l2 = dx * dx + dy * dy;
          const k = l2 ? Math.max(0, Math.min(1, ((px - last.x) * dx + (py - last.y) * dy) / l2)) : 0;
          const g = Math.hypot(px - last.x - dx * k, py - last.y - dy * k);
          if (g < bd) { bd = g; best = c.handle; }
        }
        last = q;
      }
    }
    return best;
  }

  draw(g: CanvasRenderingContext2D, project: Projector, ink: InkColors, pal: Palette): void {
    const colour = (k: GuideLine['kind']): string => hex(k === 'x' ? pal.axisX : k === 'y' ? pal.axisY : k === 'z' ? pal.axisZ : k === 'from' ? pal.snap : pal.accent);
    g.save();
    for (const l of [...this.extraGuides, ...(this.found?.guides ?? [])]) {
      const a = project(l.a), b = project(l.b);
      if (!a || !b) continue;
      g.strokeStyle = colour(l.kind);
      g.lineWidth = 1.4;
      g.setLineDash(l.kind === 'from' ? [3, 4] : []);
      g.beginPath(); g.moveTo(a.x, a.y); g.lineTo(b.x, b.y); g.stroke();
    }
    g.setLineDash([]);
    if (this.chain.length > 1) {
      g.strokeStyle = hex(pal.accent);
      g.lineWidth = 2;
      g.beginPath();
      this.chain.forEach((p, i) => { const q = project(p); if (!q) return; if (i) g.lineTo(q.x, q.y); else g.moveTo(q.x, q.y); });
      if (this.chainClosed) g.closePath();
      g.stroke();
      if (this.chainClosed) { g.globalAlpha = 0.14; g.fillStyle = hex(pal.accent); g.fill(); g.globalAlpha = 1; }
    }
    this.painter?.(g, project, ink, pal);
    const f = this.found;
    if (f && f.mark !== 'none') {
      const q = project(f.p);
      if (q) {
        g.strokeStyle = hex(pal.snap);
        g.lineWidth = 2;
        g.beginPath();
        const r = 5;
        if (f.mark === 'point') g.rect(q.x - r, q.y - r, 2 * r, 2 * r);
        else if (f.mark === 'mid') { g.moveTo(q.x, q.y - r); g.lineTo(q.x + r, q.y + r); g.lineTo(q.x - r, q.y + r); g.closePath(); }
        else if (f.mark === 'edge') { g.moveTo(q.x - r, q.y - r); g.lineTo(q.x + r, q.y + r); g.moveTo(q.x + r, q.y - r); g.lineTo(q.x - r, q.y + r); }
        else g.arc(q.x, q.y, f.mark === 'center' ? r : 2.5, 0, Math.PI * 2);
        g.stroke();
      }
    }
    const text = [this.tag, f?.label ? t(f.label) : ''].filter(Boolean).join(' · ');
    const at = this.tagAt ?? f?.p ?? null;
    if (text && at) {
      const q = project(at);
      if (q) {
        g.font = FONT;
        const w = Math.ceil(g.measureText(text).width) + 12;
        const x = Math.min(Math.max(4, q.x + 14), this.vp.size.w - w - 4), y = Math.min(q.y + 14, this.vp.size.h - 26);
        g.fillStyle = ink.tipBg;
        g.strokeStyle = ink.tipLine;
        g.lineWidth = 1;
        g.beginPath(); g.roundRect(Math.round(x) + 0.5, Math.round(y) + 0.5, w, 20, 4); g.fill(); g.stroke();
        g.fillStyle = ink.tipText;
        g.textBaseline = 'middle';
        g.fillText(text, Math.round(x) + 6, Math.round(y) + 11);
      }
    }
    for (const gl of direct.state?.guides ?? []) {
      const a = project(gl.from), b = project(gl.to);
      if (!a || !b || Math.hypot(a.x - b.x, a.y - b.y) < 40) continue;
      g.font = FONT;
      g.fillStyle = hex(pal.snap);
      g.textBaseline = 'bottom';
      g.fillText(fmt(gl.length), (a.x + b.x) / 2 + 5, (a.y + b.y) / 2 - 3);
    }
    g.restore();
  }

  clear(): void {
    this.found = null;
    this.chain = [];
    this.chainClosed = false;
    this.tag = '';
    this.tagAt = null;
    this.extraGuides = [];
    this.painter = null;
    this.heat(null);
    this.exact(null);
    this.vp.invalidate();
  }

  dispose(): void {
    for (const o of [...this.owned, ...this.paintMats, ...[...this.shapes.values()].flatMap((x) => [...x.values()])]) o.dispose();
    this.fillMat.dispose();
    this.hotMat.dispose();
    this.lineMat.dispose();
    this.guideMat.dispose();
  }
}
