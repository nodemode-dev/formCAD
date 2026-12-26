import type { Vec3 } from '../view3d/types';
import { planeHit, worldPerPixel } from '../u8/geo';
import { docUrl, req } from '../u8/net';
import { docStore } from '../ui/doc-store';
import { direct, type Area, type Args, type Drawing } from './api';
import { flatFace } from './infer3d';
import type { DirectTools, Tool } from './manager';
import { PushTool, unitName } from './push';
import { length, typed } from './units';
import { dist, fmt, niceStep, planeAt, uv, type Plane } from './vec';

type Target = { where: Args; plane: Plane; area: Area | null };
interface Live { target: Target; ring: Vec3[]; d: number; x0: number; y0: number; t0: number; moved: boolean; typed: boolean }

const TWICE = 450;

export class OffsetTool implements Tool {
  readonly id = 'offset';
  private static last: { doc: string; d: number } | null = null;
  private live: Live | null = null;
  private asked: number | null = null;
  private asking = false;

  constructor(private readonly host: DirectTools) {}

  start(): void { this.words(); }
  stop(): void { this.drop(); }

  private get before(): number | null { return OffsetTool.last?.doc === docStore.activeId ? OffsetTool.last.d : null; }

  private words(): void {
    const l = this.live;
    this.host.strip.say(l ? 'Move in or out and click, or type a distance.' : this.before !== null ? 'Click a flat face or a drawn area. Double click repeats the last offset.' : 'Click a flat face or a drawn area to draw its outline again further in or out.');
    this.host.strip.value('Offset', l ? fmt(Math.abs(l.d)) : this.before !== null ? fmt(Math.abs(this.before)) : '', unitName());
    this.host.strip.set([]);
  }

  private find(px: number, py: number): Target | null {
    const vp = this.host.vp;
    const seen = this.host.layer.areaAt(px, py);
    const face = vp.look(px, py).face;
    if (seen && (!face || dist(seen.point, vp.rayAt(px, py).origin) <= face.distance * (1 + 2e-3))) {
      return { where: { sketch: seen.drawing.id, at: seen.area.at }, plane: planeAt(seen.point, seen.drawing.normal), area: seen.area };
    }
    const n = face ? flatFace(vp, face.body.data.id, face.face) : null;
    return face && n ? { where: { body: face.body.data.id, face: face.face, at: face.point }, plane: planeAt(face.point, n), area: null } : null;
  }

  private glow(t: Target | null): void {
    this.host.layer.heat(t?.area ?? null);
    this.host.vp.light(t && !t.area ? [{ body: t.where.body as number, face: t.where.face as number }] : []);
    this.host.vp.canvas.style.cursor = t ? 'pointer' : '';
  }

  private ask(where: Args, distance: number): Promise<Vec3[]> {
    return req<{ points: Vec3[] }>('POST', docUrl(docStore.activeId ?? '', 'direct/offset'), { ...where, distance }).then((r) => r.points);
  }

  hover(px: number, py: number): boolean {
    if (this.live) { if (!this.live.typed) this.track(px, py); return true; }
    this.glow(this.find(px, py));
    return true;
  }

  press(px: number, py: number): boolean {
    if (this.live) return true;
    const t = this.find(px, py);
    if (!t) return false;
    const mine: Live = { target: t, ring: [], d: 0, x0: px, y0: py, t0: performance.now(), moved: false, typed: false };
    this.live = mine;
    this.glow(t);
    this.words();
    void this.ask(t.where, 0).then((ring) => { mine.ring = ring; }, (e: Error) => { if (this.live === mine) { this.drop(); this.words(); this.host.strip.say(e.message); } });
    return true;
  }

  drag(px: number, py: number): void {
    const l = this.live;
    if (l && !l.typed && (l.moved || Math.hypot(px - l.x0, py - l.y0) > 4)) { l.moved = true; this.track(px, py); }
  }

  release(px: number, py: number): void {
    const l = this.live;
    if (!l || l.typed) return;
    if (l.moved) { if (Math.hypot(px - l.x0, py - l.y0) < 4 && this.again()) return; this.track(px, py); void this.commit(); return; }
    l.moved = true;
  }

  click(): boolean { return true; }

  private again(): boolean {
    const l = this.live;
    if (!l || this.before === null || performance.now() - l.t0 > TWICE) return false;
    l.d = this.before;
    void this.commit();
    return true;
  }

  private track(px: number, py: number): void {
    const l = this.live;
    if (!l?.ring.length) return;
    const vp = this.host.vp, pl = l.target.plane;
    const snap = vp.look(px, py).snap;
    const p = snap && Math.abs(uvw(snap.p, pl)) < 1e-6 * Math.max(1, dist(snap.p, [0, 0, 0])) ? snap.p : planeHit(vp.rayAt(px, py), pl.origin, pl.n);
    if (!p) return;
    const [x, y] = uv(p, pl);
    const flat = l.ring.map((q) => uv(q, pl));
    let near = Infinity, inside = false;
    for (let i = 0, j = flat.length - 1; i < flat.length; j = i++) {
      const [ax, ay] = flat[j], [bx, by] = flat[i];
      const dx = bx - ax, dy = by - ay, n = dx * dx + dy * dy;
      const k = n ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / n)) : 0;
      near = Math.min(near, Math.hypot(x - ax - dx * k, y - ay - dy * k));
      if (ay > y !== by > y && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) inside = !inside;
    }
    const step = niceStep(worldPerPixel(vp, p) * 4);
    this.show((inside ? -1 : 1) * (p === snap?.p ? near : Math.round(near / step) * step));
  }

  private show(d: number): void {
    const l = this.live;
    if (!l) return;
    l.d = d;
    this.host.strip.value('Offset', fmt(Math.abs(d)), unitName());
    this.asked = d;
    if (!this.asking) void this.pump(l);
  }

  private async pump(l: Live): Promise<void> {
    this.asking = true;
    while (this.asked !== null && this.live === l) {
      const d = this.asked;
      this.asked = null;
      const ring = await this.ask(l.target.where, d).catch(() => []);
      if (this.live !== l) break;
      const layer = this.host.layer;
      layer.chain = ring;
      layer.tag = ring.length ? `${fmt(Math.abs(d))} ${unitName()}`.trim() : '';
      layer.tagAt = ring[0] ?? null;
      this.host.vp.invalidate();
    }
    this.asking = false;
  }

  private async commit(): Promise<void> {
    const l = this.live;
    if (!l) return;
    const { where } = l.target, d = l.d;
    this.drop();
    this.words();
    if (Math.abs(d) < 1e-9) return;
    const made = await this.host.run('faceoffset', { ...where, distance: d });
    if (!made) return;
    OffsetTool.last = { doc: docStore.activeId ?? '', d };
    const at = made.at as Vec3 | null;
    const got = (direct.state?.drawings ?? []).filter((x) => x.id === made.id).flatMap((x: Drawing) => x.regions.map((a) => ({ x, a })));
    const next = at ? got.sort((p, q) => dist(p.a.at, at) - dist(q.a.at, at))[0] : undefined;
    if (!next) { if (this.host.tool === this) this.words(); return; }
    const push = this.host.handOver(this, 'push');
    if (push instanceof PushTool) push.aim(next.a, next.x);
  }

  private drop(): void {
    this.live = null;
    this.asked = null;
    this.host.layer.clear();
    this.glow(null);
  }

  typing(text: string): void {
    const l = this.live, v = length(text);
    if (!l) return;
    l.typed = true;
    if (v !== null) this.show(text.trim().startsWith('-') ? v : (l.d > 0 ? 1 : -1) * v);
  }

  value(text: string): void {
    const l = this.live, v = typed(text);
    if (!l) return;
    if (v === null) { l.typed = false; return; }
    l.d = text.trim().startsWith('-') ? v : (l.d > 0 ? 1 : -1) * Math.abs(v);
    void this.commit();
  }

  cancel(): boolean { if (!this.live) return false; this.drop(); this.words(); return true; }
}

const uvw = (p: Vec3, pl: Plane): number => (p[0] - pl.origin[0]) * pl.n[0] + (p[1] - pl.origin[1]) * pl.n[1] + (p[2] - pl.origin[2]) * pl.n[2];
