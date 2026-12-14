import { token } from '../io/api';
import { chooseEncoder, encode } from '../an1/video';
import type { CameraSpec, Vec3 } from '../view3d/types';
import { bimStage } from './stage';

export interface FlyKey { at: number; camera: CameraSpec }

function lerp(a: number, b: number, t: number): number { return a + (b - a) * t; }

function cr(p0: Vec3, p1: Vec3, p2: Vec3, p3: Vec3, t: number): Vec3 {
  const t2 = t * t;
  const t3 = t2 * t;
  return [0, 1, 2].map((i) => 0.5 * ((2 * p1[i]) + (-p0[i] + p2[i]) * t + (2 * p0[i] - 5 * p1[i] + 4 * p2[i] - p3[i]) * t2 + (-p0[i] + 3 * p1[i] - 3 * p2[i] + p3[i]) * t3)) as Vec3;
}

export function cameraAt(keys: FlyKey[], time: number): CameraSpec | null {
  if (!keys.length) return null;
  if (keys.length === 1 || time <= keys[0].at) return keys[0].camera;
  const last = keys[keys.length - 1];
  if (time >= last.at) return last.camera;
  let i = 0;
  while (i < keys.length - 2 && keys[i + 1].at <= time) i++;
  const a = keys[i];
  const b = keys[i + 1];
  const t = b.at > a.at ? (time - a.at) / (b.at - a.at) : 1;
  const k0 = keys[Math.max(0, i - 1)].camera;
  const k3 = keys[Math.min(keys.length - 1, i + 2)].camera;
  return {
    position: cr(k0.position, a.camera.position, b.camera.position, k3.position, t),
    target: cr(k0.target, a.camera.target, b.camera.target, k3.target, t),
    up: a.camera.up,
    projection: a.camera.projection,
    fov: lerp(a.camera.fov, b.camera.fov, t),
    height: lerp(a.camera.height, b.camera.height, t),
  };
}

export function currentCamera(): CameraSpec | null {
  return bimStage.vp ? bimStage.vp.getCamera() : null;
}

export function play(keys: FlyKey[], onDone: () => void): () => void {
  const vp = bimStage.vp;
  if (!vp || keys.length < 2) { onDone(); return () => undefined; }
  const total = keys[keys.length - 1].at;
  const t0 = performance.now();
  let raf = 0;
  const step = (): void => {
    const s = (performance.now() - t0) / 1000;
    const cam = cameraAt(keys, Math.min(s, total));
    if (cam) vp.setCamera(cam, false);
    if (s < total) raf = requestAnimationFrame(step);
    else onDone();
  };
  raf = requestAnimationFrame(step);
  return () => { cancelAnimationFrame(raf); onDone(); };
}

export async function record(docId: string, keys: FlyKey[], path: string, fps: number, progress: (done: number, total: number) => void): Promise<{ path: string; bytes: number; frames: number }> {
  const vp = bimStage.vp;
  if (!vp || keys.length < 2) throw new Error('Add at least two views first.');
  const src = vp.snapshot();
  const width = Math.min(1920, src.width - (src.width % 2));
  const height = Math.round(width * src.height / src.width / 2) * 2;
  const choice = await chooseEncoder(width, height, fps);
  if ('none' in choice) throw new Error(choice.none);
  const out = document.createElement('canvas');
  out.width = width;
  out.height = height;
  const g = out.getContext('2d');
  if (!g) throw new Error('No drawing context for the video.');
  const back = vp.getCamera();
  const total = keys[keys.length - 1].at;
  const frames = Math.max(2, Math.round(total * fps) + 1);
  try {
    const res = await encode({
      width, height, fps, frames, choice, canvas: out, progress,
      async draw(i) {
        const cam = cameraAt(keys, (i / fps));
        if (cam) vp.setCamera(cam, false);
        g.drawImage(vp.snapshot(), 0, 0, width, height);
      },
    });
    const headers: Record<string, string> = { 'Content-Type': 'application/octet-stream' };
    const tok = token();
    if (tok) headers['X-FormCAD-Token'] = tok;
    const target = path.replace(/\.(mp4|webm)$/i, '') + (choice.container === 'mp4' ? '.mp4' : '.webm');
    const r = await fetch(`/api/docs/${encodeURIComponent(docId)}/storyboards/building-flythrough/video?path=${encodeURIComponent(target)}`, { method: 'PUT', headers, body: res.bytes });
    if (!r.ok) {
      let msg = r.statusText;
      try { const j = await r.json() as { detail?: unknown }; if (typeof j.detail === 'string') msg = j.detail; } catch { msg = r.statusText; }
      throw new Error(msg || `The video could not be saved (${r.status}).`);
    }
    const written = await r.json() as { path: string; bytes: number };
    return { ...written, frames };
  } finally {
    vp.setCamera(back, false);
  }
}
