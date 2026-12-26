export interface Spot { x: number; y: number }
export interface Pinch { x: number; y: number; dx: number; dy: number; scale: number; fingers: number }
export type Drag = 'view' | 'press' | 'aim' | 'none';

export interface Actions {
  tap(p: Spot, long: boolean, twice: boolean): void;
  begin(p: Spot, long: boolean): Drag;
  move(kind: Drag, from: Spot, at: Spot, d: Spot): void;
  end(kind: Drag, from: Spot, at: Spot, stopped: boolean): void;
  held(p: Spot): void;
  pinch(m: Pinch): void;
  taps(fingers: number): void;
}

export const SLOP = 9;
export const HOLD_MS = 480;
const SETTLE_MS = 45;
const TAPS_MS = 320;
const TWICE_MS = 320;
const TWICE_PX = 28;

interface Finger { id: number; from: Spot; at: Spot }

const middle = (list: Finger[]): Spot => ({ x: list.reduce((s, f) => s + f.at.x, 0) / list.length, y: list.reduce((s, f) => s + f.at.y, 0) / list.length });
const spread = (list: Finger[]): number => { const c = middle(list); return list.reduce((s, f) => s + Math.hypot(f.at.x - c.x, f.at.y - c.y), 0) / list.length; };

export class Gestures {
  private fingers: Finger[] = [];
  private phase: 'idle' | 'press' | 'drag' | 'multi' | 'done' = 'idle';
  private kind: Drag = 'none';
  private began = 0;
  private long = false;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private most = 0;
  private strayed = false;
  private last = { x: 0, y: 0, spread: 1 };
  private lastTap: { t: number; at: Spot } | null = null;

  constructor(private readonly act: Actions, private readonly now: () => number = () => performance.now()) {}

  get busy(): boolean { return this.fingers.length > 0; }
  get dragging(): boolean { return this.phase === 'drag'; }

  down(id: number, at: Spot): void {
    if (this.fingers.some((f) => f.id === id)) this.fingers = this.fingers.filter((f) => f.id !== id);
    this.fingers.push({ id, from: at, at });
    this.most = Math.max(this.most, this.fingers.length);
    if (this.phase === 'idle') {
      this.phase = 'press';
      this.began = this.now();
      this.long = false;
      this.strayed = false;
      this.timer = setTimeout(() => { if (this.phase === 'press') { this.long = true; this.act.held(this.fingers[0].at); } }, HOLD_MS);
      return;
    }
    if (this.phase === 'drag' && this.kind !== 'press') { this.act.end(this.kind, this.fingers[0].from, this.fingers[0].at, true); this.phase = 'press'; this.strayed = true; }
    if (this.phase === 'press' || this.phase === 'multi') { this.stopTimer(); this.phase = 'multi'; this.mark(); }
  }

  move(id: number, at: Spot): void {
    const f = this.fingers.find((g) => g.id === id);
    if (!f) return;
    const before = f.at;
    f.at = at;
    if (this.phase === 'multi') { this.together(); return; }
    if (f !== this.fingers[0]) return;
    if (this.phase === 'press') {
      if (Math.hypot(at.x - f.from.x, at.y - f.from.y) < SLOP || this.now() - this.began < SETTLE_MS) return;
      this.stopTimer();
      this.phase = 'drag';
      this.kind = this.act.begin(f.from, this.long);
      this.act.move(this.kind, f.from, at, { x: at.x - f.from.x, y: at.y - f.from.y });
    } else if (this.phase === 'drag') this.act.move(this.kind, f.from, at, { x: at.x - before.x, y: at.y - before.y });
  }

  up(id: number, at: Spot, cancelled = false): void {
    const f = this.fingers.find((g) => g.id === id);
    if (!f) return;
    const first = f === this.fingers[0];
    f.at = at;
    this.fingers = this.fingers.filter((g) => g !== f);
    if (this.phase === 'press' && first) this.finish(f, cancelled);
    else if (this.phase === 'drag' && first) { this.act.end(this.kind, f.from, at, cancelled); this.phase = 'done'; }
    else if (this.phase === 'multi') {
      if (cancelled) this.strayed = true;
      if (this.fingers.length > 1) this.mark();
      else if (!this.fingers.length && !this.strayed && this.now() - this.began < TAPS_MS) this.act.taps(this.most);
    }
    if (this.fingers.length) return;
    this.stopTimer();
    this.phase = 'idle';
    this.most = 0;
  }

  private finish(f: Finger, cancelled: boolean): void {
    this.phase = 'done';
    if (cancelled) return;
    const t = this.now();
    const twice = !this.long && !!this.lastTap && t - this.lastTap.t < TWICE_MS && Math.hypot(f.from.x - this.lastTap.at.x, f.from.y - this.lastTap.at.y) < TWICE_PX;
    this.lastTap = twice || this.long ? null : { t, at: f.from };
    this.act.tap(f.from, this.long, twice);
  }

  private mark(): void {
    const c = middle(this.fingers);
    this.last = { ...c, spread: Math.max(1, spread(this.fingers)) };
  }

  private together(): void {
    const c = middle(this.fingers), s = Math.max(1, spread(this.fingers));
    if (!this.strayed) {
      if (this.fingers.every((f) => Math.hypot(f.at.x - f.from.x, f.at.y - f.from.y) < SLOP)) return;
      this.strayed = true;
      this.last = { ...c, spread: s };
      return;
    }
    if (this.fingers.length < 2) return;
    this.act.pinch({ ...c, dx: c.x - this.last.x, dy: c.y - this.last.y, scale: s / this.last.spread, fingers: this.fingers.length });
    this.last = { ...c, spread: s };
  }

  private stopTimer(): void {
    clearTimeout(this.timer);
    this.timer = undefined;
  }
}

export function ringed(p: Spot, reach: number, hit: (x: number, y: number) => boolean): Spot {
  if (hit(p.x, p.y)) return p;
  for (let r = 4; r <= reach; r += 4) {
    for (let i = 0; i < 12; i++) {
      const a = (i * Math.PI) / 6;
      const x = p.x + r * Math.cos(a), y = p.y + r * Math.sin(a);
      if (hit(x, y)) return { x, y };
    }
  }
  return p;
}
