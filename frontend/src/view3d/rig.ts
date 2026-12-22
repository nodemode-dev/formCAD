import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { DEFAULT_NAV, navAct, type NavSettings } from './nav';
import type { PuckStep } from './puck';
import type { CameraSpec, Projection, Vec3 } from './types';

const FOV = 38;
const UP = new THREE.Vector3(0, 0, 1);

export class Rig {
  readonly persp = new THREE.PerspectiveCamera(FOV, 1, 0.1, 1000);
  readonly ortho = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 1000);
  readonly target = new THREE.Vector3();
  projection: Projection = 'perspective';
  radius = 100;
  center = new THREE.Vector3();
  onChange: () => void = () => undefined;
  onInteract: (on: boolean) => void = () => undefined;
  onSettled: () => void = () => undefined;
  private readonly ctlP: OrbitControls;
  private readonly ctlO: OrbitControls;
  private w = 1;
  private h = 1;
  private orthoHeight = 100;
  private anim = 0;
  private pinned = false;
  private lastMid = 0;
  private lastMidAt: [number, number] = [0, 0];
  private nav: NavSettings = DEFAULT_NAV;
  private zoomSpeed = 3.2;

  constructor(private readonly dom: HTMLElement) {
    this.persp.up.copy(UP);
    this.ortho.up.copy(UP);
    this.persp.position.set(80, -110, 70);
    this.ortho.position.copy(this.persp.position);
    this.ctlP = this.makeControls(this.persp);
    this.ctlO = this.makeControls(this.ortho);
    this.ctlO.enabled = false;
    this.fit();
    dom.addEventListener('pointerdown', (e) => { this.midDouble(e); this.bindButtons(e); }, true);
    dom.addEventListener('wheel', () => this.wheelSpeed(this.nav.reversed ? -1 : 1), { capture: true, passive: true });
  }

  setNav(nav: NavSettings): void {
    this.nav = nav;
    for (const c of [this.ctlP, this.ctlO]) c.zoomToCursor = nav.toCursor;
  }

  private wheelSpeed(sign: 1 | -1): void {
    this.ctlP.zoomSpeed = this.zoomSpeed * sign;
    this.ctlO.zoomSpeed = this.zoomSpeed * sign;
  }

  private bindButtons(e: PointerEvent): void {
    if (e.pointerType === 'touch') return;
    this.wheelSpeed(1);
    const ctrl = e.ctrlKey || e.metaKey;
    const act = navAct(this.nav.preset, e.button, { shift: e.shiftKey, ctrl, alt: e.altKey });
    const swaps = ctrl || e.shiftKey;
    const mouse = act === 'zoom' ? THREE.MOUSE.DOLLY : act === 'orbit' ? (swaps ? THREE.MOUSE.PAN : THREE.MOUSE.ROTATE) : act === 'pan' ? (swaps ? THREE.MOUSE.ROTATE : THREE.MOUSE.PAN) : null;
    const key = (['LEFT', 'MIDDLE', 'RIGHT'] as const)[e.button];
    if (!key) return;
    for (const c of [this.ctlP, this.ctlO]) c.mouseButtons[key] = mouse;
  }

  drive(s: PuckStep): void {
    this.cancelAnim();
    const cam = this.camera;
    const height = this.visibleHeightAtTarget();
    const right = new THREE.Vector3(1, 0, 0).applyQuaternion(cam.quaternion);
    const up = new THREE.Vector3(0, 1, 0).applyQuaternion(cam.quaternion);
    const target = this.target.clone().addScaledVector(right, -s.right * height).addScaledVector(up, -s.up * height);
    const at = new THREE.Spherical().setFromVector3(new THREE.Vector3(this.direction().x, this.direction().z, -this.direction().y));
    at.theta += s.yaw;
    at.phi = Math.min(Math.PI - 1e-3, Math.max(1e-3, at.phi - s.pitch));
    const d = new THREE.Vector3().setFromSpherical(at);
    this.place(new THREE.Vector3(d.x, -d.z, d.y), target, height * Math.exp(-s.zoom));
  }

  private makeControls(cam: THREE.Camera): OrbitControls {
    const c = new OrbitControls(cam, this.dom);
    c.enableDamping = false;
    c.zoomToCursor = true;
    c.screenSpacePanning = true;
    c.minPolarAngle = 0;
    c.maxPolarAngle = Math.PI;
    c.rotateSpeed = 0.9;
    c.zoomSpeed = 3.2;
    c.minDistance = 1e-3;
    c.mouseButtons = { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.PAN, RIGHT: THREE.MOUSE.PAN };
    c.addEventListener('change', () => {
      if (c.enabled) { this.target.copy(c.target); this.clipRange(); this.onChange(); }
    });
    c.addEventListener('start', () => { this.cancelAnim(); this.onInteract(true); });
    c.addEventListener('end', () => { this.onInteract(false); this.onSettled(); });
    return c;
  }

  get camera(): THREE.PerspectiveCamera | THREE.OrthographicCamera {
    return this.projection === 'perspective' ? this.persp : this.ortho;
  }

  private get controls(): OrbitControls {
    return this.projection === 'perspective' ? this.ctlP : this.ctlO;
  }

  setZoomFactor(zf: number): void {
    const s = (Math.log(1 / Math.pow(1.18, Math.max(3, Math.min(100, zf)) / 60)) / Math.log(0.95));
    this.zoomSpeed = s;
    this.wheelSpeed(1);
  }

  setEnabled(on: boolean): void {
    this.controls.enabled = on;
  }

  size(w: number, h: number): void {
    this.w = Math.max(1, w);
    this.h = Math.max(1, h);
    this.persp.aspect = this.w / this.h;
    this.persp.updateProjectionMatrix();
    this.applyOrtho();
  }

  private applyOrtho(): void {
    const a = this.w / this.h;
    const hh = this.orthoHeight / 2;
    this.ortho.left = -hh * a;
    this.ortho.right = hh * a;
    this.ortho.top = hh;
    this.ortho.bottom = -hh;
    this.ortho.updateProjectionMatrix();
  }

  setBounds(center: Vec3, radius: number): void {
    this.center.set(...center);
    this.radius = Math.max(radius, 1e-3);
    this.clipRange();
  }

  private distance(): number {
    return this.camera.position.distanceTo(this.target);
  }

  clipRange(): void {
    const R = Math.max(this.radius, this.visibleHeightAtTarget());
    const toCenter = this.camera.position.distanceTo(this.center);
    if (this.projection === 'perspective') {
      const far = toCenter + R * 2.2;
      const near = Math.max(far * 2e-5, toCenter - R * 1.6, R * 1e-4);
      if (this.persp.near !== near || this.persp.far !== far) { this.persp.near = near; this.persp.far = far; this.persp.updateProjectionMatrix(); }
    } else {
      const visible = this.orthoHeight / this.ortho.zoom;
      const reach = Math.max(R * 2.2, visible);
      const near = toCenter - reach - R;
      const far = toCenter + reach + R;
      if (this.ortho.near !== near || this.ortho.far !== far) { this.ortho.near = near; this.ortho.far = far; this.ortho.updateProjectionMatrix(); }
    }
  }

  fit(): void {
    this.clipRange();
  }

  visibleHeightAtTarget(): number {
    if (this.projection === 'parallel') return this.orthoHeight / this.ortho.zoom;
    return 2 * this.distance() * Math.tan(THREE.MathUtils.degToRad(FOV) / 2);
  }

  setProjection(p: Projection): void {
    if (p === this.projection) return;
    const dir = this.camera.position.clone().sub(this.target).normalize();
    const visible = this.visibleHeightAtTarget();
    this.cancelAnim();
    this.controls.enabled = false;
    this.projection = p;
    if (p === 'parallel') {
      this.orthoHeight = visible;
      this.ortho.zoom = 1;
      const d = Math.max(this.radius * 3, 1e-3);
      this.ortho.position.copy(this.target).addScaledVector(dir, d);
      this.ortho.up.copy(UP);
      this.ortho.lookAt(this.target);
      this.applyOrtho();
      this.ctlO.target.copy(this.target);
    } else {
      const d = visible / (2 * Math.tan(THREE.MathUtils.degToRad(FOV) / 2));
      this.persp.position.copy(this.target).addScaledVector(dir, d);
      this.persp.up.copy(UP);
      this.persp.lookAt(this.target);
      this.ctlP.target.copy(this.target);
    }
    this.controls.enabled = true;
    this.controls.update();
    this.clipRange();
    this.onChange();
  }

  getSpec(): CameraSpec {
    const c = this.camera;
    return {
      position: [c.position.x, c.position.y, c.position.z],
      target: [this.target.x, this.target.y, this.target.z],
      up: [0, 0, 1],
      projection: this.projection,
      fov: FOV,
      height: this.visibleHeightAtTarget(),
    };
  }

  setSpec(spec: CameraSpec, animate: boolean): void {
    if (spec.projection !== this.projection) this.setProjection(spec.projection);
    const dir = new THREE.Vector3(...spec.position).sub(new THREE.Vector3(...spec.target));
    this.moveTo(dir.normalize(), new THREE.Vector3(...spec.target), spec.height, animate);
  }

  pin(p: { position: Vec3; direction: Vec3; up: Vec3; fov: number }, reach: number): void {
    this.cancelAnim();
    if (this.projection !== 'perspective') this.setProjection('perspective');
    this.pinned = true;
    const c = this.persp, d = new THREE.Vector3(...p.direction);
    c.position.set(...p.position);
    this.target.copy(c.position).addScaledVector(d, Math.max(reach, 1e-3));
    c.quaternion.setFromRotationMatrix(new THREE.Matrix4().lookAt(c.position, this.target, new THREE.Vector3(...p.up)));
    c.fov = p.fov;
    this.ctlP.target.copy(this.target);
    this.clipRange();
    c.updateProjectionMatrix();
    this.onChange();
  }

  unpin(): void {
    if (!this.pinned) return;
    this.pinned = false;
    this.persp.fov = FOV;
    this.persp.up.copy(UP);
    this.persp.updateProjectionMatrix();
    this.controls.update();
  }

  moveTo(dir: THREE.Vector3, target: THREE.Vector3, height: number, animate: boolean): void {
    this.cancelAnim();
    const from = {
      dir: this.camera.position.clone().sub(this.target).normalize(),
      target: this.target.clone(),
      height: this.visibleHeightAtTarget(),
    };
    const to = { dir: dir.clone().normalize(), target: target.clone(), height: Math.max(height, 1e-6) };
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches || document.body.classList.contains('animations-disabled');
    if (!animate || reduce) { this.place(to.dir, to.target, to.height); return; }
    const t0 = performance.now();
    const ms = 220;
    const step = (now: number): void => {
      const k = Math.min(1, (now - t0) / ms);
      const e = k * k * (3 - 2 * k);
      const d = from.dir.clone().lerp(to.dir, e);
      if (d.lengthSq() < 1e-8) d.copy(to.dir);
      const h = Math.exp(Math.log(from.height) + (Math.log(to.height) - Math.log(from.height)) * e);
      this.place(d.normalize(), from.target.clone().lerp(to.target, e), h);
      if (k < 1) this.anim = requestAnimationFrame(step);
      else { this.anim = 0; this.onSettled(); }
    };
    this.anim = requestAnimationFrame(step);
  }

  private place(dir: THREE.Vector3, target: THREE.Vector3, height: number): void {
    const c = this.camera;
    this.target.copy(target);
    if (this.projection === 'perspective') {
      const d = height / (2 * Math.tan(THREE.MathUtils.degToRad(FOV) / 2));
      c.position.copy(target).addScaledVector(dir, d);
    } else {
      this.orthoHeight = height;
      this.ortho.zoom = 1;
      c.position.copy(target).addScaledVector(dir, Math.max(this.radius * 3, 1e-3));
      this.applyOrtho();
    }
    c.up.copy(UP);
    c.lookAt(target);
    this.controls.target.copy(target);
    this.controls.update();
    this.clipRange();
    this.onChange();
  }

  private cancelAnim(): void {
    if (this.anim) { cancelAnimationFrame(this.anim); this.anim = 0; }
  }

  lookFrom(dir: Vec3, animate: boolean): void {
    const d = new THREE.Vector3(...dir).normalize();
    this.moveTo(d, this.target, this.visibleHeightAtTarget(), animate);
  }

  direction(): THREE.Vector3 {
    return this.camera.position.clone().sub(this.target).normalize();
  }

  fitBox(min: Vec3, max: Vec3, animate: boolean, dir?: THREE.Vector3): void {
    const c = new THREE.Vector3((min[0] + max[0]) / 2, (min[1] + max[1]) / 2, (min[2] + max[2]) / 2);
    const d = (dir ?? this.direction()).clone().normalize();
    const z = d.clone();
    const x = new THREE.Vector3().crossVectors(UP, z);
    if (x.lengthSq() < 1e-8) x.set(1, 0, 0);
    if (!dir) x.set(1, 0, 0).applyQuaternion(this.camera.quaternion);
    x.normalize();
    const y = new THREE.Vector3().crossVectors(z, x).normalize();
    const a = this.w / this.h;
    const tanV = Math.tan(THREE.MathUtils.degToRad(FOV) / 2);
    const tanH = tanV * a;
    let dist = 0, half = 0;
    const p = new THREE.Vector3();
    for (let i = 0; i < 8; i++) {
      p.set(i & 1 ? max[0] : min[0], i & 2 ? max[1] : min[1], i & 4 ? max[2] : min[2]).sub(c);
      const px = p.dot(x), py = p.dot(y), pz = p.dot(z);
      dist = Math.max(dist, pz + Math.max(Math.abs(px) / tanH, Math.abs(py) / tanV));
      half = Math.max(half, Math.abs(py), Math.abs(px) / a);
    }
    if (!(dist > 0)) { dist = 100; half = 50; }
    const height = this.projection === 'perspective' ? 2 * (dist * 1.06) * tanV : 2 * half * 1.1;
    this.moveTo(d, c, height, animate);
  }

  ndcToRay(ndcX: number, ndcY: number): THREE.Ray {
    const cam = this.camera;
    const ray = new THREE.Ray();
    cam.updateMatrixWorld();
    if (cam instanceof THREE.PerspectiveCamera) {
      ray.origin.setFromMatrixPosition(cam.matrixWorld);
      ray.direction.set(ndcX, ndcY, 0.5).unproject(cam).sub(ray.origin).normalize();
    } else {
      ray.origin.set(ndcX, ndcY, (cam.near + cam.far) / (cam.near - cam.far)).unproject(cam);
      ray.direction.set(0, 0, -1).transformDirection(cam.matrixWorld);
    }
    return ray;
  }

  private midDouble(e: PointerEvent): void {
    if (e.button !== 1) return;
    const now = performance.now();
    const near = Math.hypot(e.clientX - this.lastMidAt[0], e.clientY - this.lastMidAt[1]) < 6;
    if (near && now - this.lastMid < 380) { this.lastMid = 0; this.dom.dispatchEvent(new CustomEvent('view3d:extents')); }
    else { this.lastMid = now; this.lastMidAt = [e.clientX, e.clientY]; }
  }

  update(): void {
    if (!this.pinned) this.controls.update();
  }

  dispose(): void {
    this.cancelAnim();
    this.ctlP.dispose();
    this.ctlO.dispose();
  }
}
