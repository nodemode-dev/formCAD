import * as THREE from 'three';
import { MEDIA } from '../canvas/media';
import type { Vec3 } from './types';

const MAP = 2048;

export const casts = (o: THREE.Object3D): o is THREE.Mesh => {
  const m = o as THREE.Mesh;
  if (!m.isMesh || o.userData.noShade) return false;
  const mat = (Array.isArray(m.material) ? m.material[0] : m.material) as THREE.Material | undefined;
  if (!mat || !m.geometry?.getAttribute('normal')) return false;
  return !(mat as { isLineMaterial?: boolean }).isLineMaterial && mat.type !== 'MeshBasicMaterial' && mat.type !== 'ShaderMaterial' && !(mat.transparent && mat.opacity < 0.35);
};

export class ShadeLight {
  readonly group = new THREE.Group();
  on = false;
  private readonly sun = new THREE.DirectionalLight(MEDIA.keyLight, 2.4);
  private readonly ground: THREE.Mesh;
  private direction = new THREE.Vector3(0.4, -0.6, 0.7);
  private stale = true;
  private span = '';

  constructor() {
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(MAP, MAP);
    this.sun.shadow.autoUpdate = false;
    this.sun.shadow.radius = 2;
    this.ground = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShadowMaterial({ opacity: 0.32 }));
    this.ground.receiveShadow = true;
    this.ground.userData.noShade = true;
    this.ground.renderOrder = -1;
    this.group.add(this.sun, this.sun.target, this.ground);
    this.group.visible = false;
  }

  set(on: boolean, direction: Vec3): void {
    this.on = on && direction[2] > 0.01;
    this.direction.set(...direction).normalize();
    this.group.visible = this.on;
    this.stale = true;
  }

  dirty(): void { this.stale = true; }

  frame(renderer: THREE.WebGLRenderer, scene: THREE.Scene, box: { min: Vec3; max: Vec3 }): void {
    if (!this.on) return;
    const key = `${box.min.join()}|${box.max.join()}`;
    if (!this.stale && key === this.span) return;
    this.span = key;
    this.stale = false;
    scene.traverse((o) => {
      if (o === this.ground) return;
      const yes = casts(o);
      if ((o as THREE.Mesh).isMesh && !(o as { isLineSegments2?: boolean }).isLineSegments2) { o.castShadow = yes; o.receiveShadow = yes; }
    });
    const lo = new THREE.Vector3(...box.min), hi = new THREE.Vector3(...box.max);
    const c = lo.clone().add(hi).multiplyScalar(0.5);
    const r = Math.max(lo.distanceTo(hi) / 2, 1e-3);
    this.sun.target.position.copy(c);
    this.sun.position.copy(c).addScaledVector(this.direction, r * 3);
    const cam = this.sun.shadow.camera;
    cam.left = cam.bottom = -r * 1.05;
    cam.right = cam.top = r * 1.05;
    cam.near = r * 0.5;
    cam.far = r * 6;
    cam.updateProjectionMatrix();
    this.sun.shadow.normalBias = (r * 2.1) / MAP * 3;
    this.sun.shadow.bias = -0.0004;
    this.sun.shadow.needsUpdate = true;
    const reach = r * 2 + (hi.z - lo.z) / Math.max(this.direction.z, 0.08) * 1.2;
    this.ground.scale.set(reach * 2, reach * 2, 1);
    this.ground.position.set(c.x, c.y, Math.min(lo.z, 0) - r * 2e-4);
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  }
}
