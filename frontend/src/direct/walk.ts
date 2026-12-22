import * as THREE from 'three';
import { casts } from '../view3d/shade';
import type { CameraSpec } from '../view3d/types';
import { direct } from './api';
import type { DirectTools, Tool } from './manager';
import { fmt, parse } from './vec';
import { unitName } from './push';

const METRE = 1000;
const FOV = 62;
const PACE = 1.6;
const RUN = 3;
const GIRTH = 0.28;
const STEP = 0.42;
const FALL = 9.81;
const KEYS: Record<string, [number, number]> = { w: [1, 0], arrowup: [1, 0], s: [-1, 0], arrowdown: [-1, 0], a: [0, -1], d: [0, 1] };

export class WalkTool implements Tool {
  readonly id = 'walk';
  static eye = 1.65;
  readonly feet = new THREE.Vector3();
  private yaw = 0;
  private pitch = 0;
  private drop = 0;
  private readonly held = new Set<string>();
  private raf = 0;
  private last = 0;
  private before: CameraSpec | null = null;
  private fov = 38;
  private grab: { x: number; y: number; yaw: number; pitch: number } | null = null;
  private solids: THREE.Object3D[] = [];
  private readonly ray = new THREE.Raycaster();
  private readonly up = (e: KeyboardEvent): void => { this.held.delete(e.key.toLowerCase()); if (e.key === 'Shift') this.held.delete('shift'); };
  private readonly blur = (): void => this.held.clear();

  constructor(private readonly host: DirectTools) {}

  private get m(): number { return METRE / (direct.state?.mm ?? 1); }

  start(): void {
    const vp = this.host.vp;
    this.before = vp.getCamera();
    if (vp.projection === 'parallel') vp.rig.setProjection('perspective');
    this.fov = vp.rig.persp.fov;
    vp.rig.persp.fov = FOV;
    vp.rig.persp.updateProjectionMatrix();
    this.gather();
    const c = vp.getCamera();
    const dir = new THREE.Vector3(...c.target).sub(new THREE.Vector3(...c.position));
    this.yaw = Math.atan2(dir.y, dir.x);
    this.pitch = 0;
    const box = vp.bounds();
    const from = new THREE.Vector3(...c.position);
    const inside = from.x > box.min[0] && from.x < box.max[0] && from.y > box.min[1] && from.y < box.max[1];
    if (!inside) {
      const t = new THREE.Vector3(...c.target);
      const flat = new THREE.Vector3(Math.cos(this.yaw), Math.sin(this.yaw), 0);
      const reach = Math.max(box.max[0] - box.min[0], box.max[1] - box.min[1]) * 0.75 + 2 * this.m;
      from.copy(t).addScaledVector(flat, -reach);
    }
    this.feet.set(from.x, from.y, 0);
    this.feet.z = this.floor(this.feet, inside ? Math.min(from.z, box.max[2]) : 0.5 * this.m) ?? 0;
    window.addEventListener('keyup', this.up, true);
    window.addEventListener('blur', this.blur);
    this.words();
    this.place();
  }

  stop(): void {
    window.removeEventListener('keyup', this.up, true);
    window.removeEventListener('blur', this.blur);
    if (this.raf) cancelAnimationFrame(this.raf);
    this.raf = 0;
    const vp = this.host.vp;
    vp.rig.persp.fov = this.fov;
    vp.rig.persp.updateProjectionMatrix();
    if (this.before) vp.setCamera(this.before, true);
  }

  private words(): void {
    this.host.strip.say('W A S D or the arrows walk, drag to look around, Shift runs, Esc leaves.');
    this.host.strip.value('Eye height', fmt(WalkTool.eye * this.m), unitName());
    this.host.strip.set([]);
  }

  private gather(): void {
    this.solids = [];
    this.host.vp.scene.traverseVisible((o) => { if (casts(o)) this.solids.push(o); });
  }

  private hit(from: THREE.Vector3, dir: THREE.Vector3, far: number): THREE.Intersection | null {
    this.ray.set(from, dir);
    this.ray.near = 0;
    this.ray.far = far;
    return this.ray.intersectObjects(this.solids, false)[0] ?? null;
  }

  private floor(at: THREE.Vector3, above: number): number | null {
    const top = at.z + above;
    const h = this.hit(new THREE.Vector3(at.x, at.y, top), new THREE.Vector3(0, 0, -1), 1e9);
    const z = h ? h.point.z : -Infinity;
    if (z >= 0) return z;
    return top >= 0 ? Math.max(z, 0) : Number.isFinite(z) ? z : 0;
  }

  private free(way: THREE.Vector3, dist: number): THREE.Vector3 {
    const dir = way.clone();
    let left = dist;
    const out = new THREE.Vector3();
    for (let turn = 0; turn < 2 && left > 1e-9; turn++) {
      let near: THREE.Intersection | null = null;
      for (const h of [STEP + 0.03, WalkTool.eye * 0.6, WalkTool.eye]) {
        const side = new THREE.Vector3(-dir.y, dir.x, 0).multiplyScalar(GIRTH * 0.8 * this.m);
        for (const s of [-1, 0, 1]) {
          const from = this.feet.clone().add(out).addScaledVector(side, s);
          from.z += h * this.m;
          const got = this.hit(from, dir, left + GIRTH * this.m);
          if (got && (!near || got.distance < near.distance)) near = got;
        }
      }
      if (!near) { out.addScaledVector(dir, left); break; }
      const go = Math.max(0, near.distance - GIRTH * this.m);
      out.addScaledVector(dir, Math.min(go, left));
      left -= go;
      const n = (near.face?.normal.clone() ?? dir.clone().negate()).transformDirection(near.object.matrixWorld);
      n.z = 0;
      if (n.lengthSq() < 1e-6) break;
      n.normalize();
      const slide = dir.clone().addScaledVector(n, -dir.dot(n));
      left *= slide.length();
      if (slide.lengthSq() < 1e-4) break;
      dir.copy(slide.normalize());
    }
    return out;
  }

  private step(now: number): void {
    this.raf = 0;
    const dt = Math.min(0.15,this.last ? (now - this.last) / 1000 : 0.016);
    this.last = now;
    let f = 0, r = 0;
    for (const k of this.held) { const v = KEYS[k]; if (v) { f += v[0]; r += v[1]; } }
    const turn = (this.held.has('arrowleft') ? 1 : 0) - (this.held.has('arrowright') ? 1 : 0);
    this.yaw += turn * dt * 1.8;
    if (f || r) {
      const way = new THREE.Vector3(Math.cos(this.yaw) * f + Math.sin(this.yaw) * r, Math.sin(this.yaw) * f - Math.cos(this.yaw) * r, 0).normalize();
      this.feet.add(this.free(way, PACE * (this.held.has('shift') ? RUN : 1) * dt * this.m));
    }
    const ground = this.floor(this.feet, STEP * this.m) ?? 0;
    if (ground >= this.feet.z - 1e-6) { this.drop = 0; this.feet.z += (ground - this.feet.z) * Math.min(1, dt * 14); if (ground - this.feet.z < 0.002 * this.m) this.feet.z = ground; }
    else { this.drop += FALL * dt; this.feet.z = Math.max(ground, this.feet.z - this.drop * dt * this.m); }
    this.place();
    if (this.held.size || Math.abs(this.feet.z - ground) > 1e-6) this.wake(); else this.last = 0;
  }

  private wake(): void { if (!this.raf) this.raf = requestAnimationFrame((n) => this.step(n)); }

  private place(): void {
    const eye = this.feet.clone();
    eye.z += WalkTool.eye * this.m;
    const c = Math.cos(this.pitch);
    const dir = new THREE.Vector3(Math.cos(this.yaw) * c, Math.sin(this.yaw) * c, Math.sin(this.pitch));
    const to = eye.clone().addScaledVector(dir, this.m);
    this.host.vp.setCamera({ position: [eye.x, eye.y, eye.z], target: [to.x, to.y, to.z], up: [0, 0, 1], projection: 'perspective', fov: FOV, height: 2 * this.m * Math.tan(THREE.MathUtils.degToRad(this.fov) / 2) }, false);
  }

  hover(): boolean { return true; }

  press(px: number, py: number): boolean { this.grab = { x: px, y: py, yaw: this.yaw, pitch: this.pitch }; return true; }

  drag(px: number, py: number): void {
    const g = this.grab;
    if (!g) return;
    const k = THREE.MathUtils.degToRad(FOV) / Math.max(1, this.host.vp.size.h);
    this.yaw = g.yaw + (px - g.x) * k;
    this.pitch = Math.max(-1.4, Math.min(1.4, g.pitch + (py - g.y) * k));
    this.place();
  }

  release(): void { this.grab = null; }
  click(): boolean { return true; }

  key(e: KeyboardEvent): boolean {
    const k = e.key.toLowerCase();
    if (!KEYS[k] && k !== 'arrowleft' && k !== 'arrowright' && k !== 'shift') return false;
    if (!this.held.size) this.gather();
    this.held.add(k);
    this.wake();
    return true;
  }

  value(text: string): void {
    const v = parse(text);
    if (v !== null && v > 0) WalkTool.eye = Math.max(0.2, Math.min(50, v / this.m));
    this.words();
    this.place();
  }
}
