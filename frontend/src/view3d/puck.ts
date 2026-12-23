export interface PuckState { move: [number, number, number]; turn: [number, number, number]; buttons: number }
export interface PuckSpeed { move: number; zoom: number; turn: number; dominant: boolean }
export interface PuckStep { right: number; up: number; zoom: number; pitch: number; yaw: number }

const FULL = 350;
const DEAD = 0.04;
const STEP_MAX = 0.05;

interface HidDevice extends EventTarget { opened: boolean; productName: string; open(): Promise<void>; close(): Promise<void> }
interface HidReport extends Event { reportId: number; data: DataView; device: HidDevice }
interface Hid extends EventTarget { getDevices(): Promise<HidDevice[]>; requestDevice(o: { filters: Array<{ usagePage: number; usage: number }> }): Promise<HidDevice[]> }

export const hidOf = (): Hid | null => (navigator as Navigator & { hid?: Hid }).hid ?? null;
export const padsOffered = (): boolean => typeof navigator.getGamepads === 'function';

const axis = (raw: number): number => Math.max(-1, Math.min(1, raw / FULL));

export function readReport(id: number, data: DataView, last: PuckState): PuckState {
  const at = (i: number): number => axis(data.getInt16(i * 2, true));
  if (id === 1 && data.byteLength >= 12) return { ...last, move: [at(0), at(1), at(2)], turn: [at(3), at(4), at(5)] };
  if (id === 1 && data.byteLength >= 6) return { ...last, move: [at(0), at(1), at(2)] };
  if (id === 2 && data.byteLength >= 6) return { ...last, turn: [at(0), at(1), at(2)] };
  if (id === 3 && data.byteLength >= 1) {
    let bits = 0;
    for (let i = 0; i < Math.min(4, data.byteLength); i++) bits += data.getUint8(i) * 2 ** (8 * i);
    return { ...last, buttons: bits };
  }
  return last;
}

export function readPad(axes: readonly number[], buttons: readonly number[], standard: boolean): PuckState {
  const a = (i: number): number => Math.max(-1, Math.min(1, axes[i] ?? 0));
  const bits = buttons.reduce((sum, v, i) => (v > 0.5 && i < 32 ? sum + 2 ** i : sum), 0);
  if (!standard && axes.length >= 6) return { move: [a(0), a(1), a(2)], turn: [a(3), a(4), a(5)], buttons: bits };
  return { move: [a(0), (buttons[6] ?? 0) - (buttons[7] ?? 0), a(1)], turn: [a(3), 0, a(2)], buttons: bits };
}

const soft = (v: number): number => {
  const m = Math.abs(v);
  return m <= DEAD ? 0 : (Math.sign(v) * (m - DEAD)) / (1 - DEAD);
};

export function puckStep(s: PuckState, speed: PuckSpeed, seconds: number): PuckStep {
  let v = [s.move[0], s.move[1], s.move[2], s.turn[0], s.turn[2]].map(soft);
  if (speed.dominant) {
    const top = v.reduce((best, x, i) => (Math.abs(x) > Math.abs(v[best]) ? i : best), 0);
    v = v.map((x, i) => (i === top ? x : 0));
  }
  const dt = Math.min(STEP_MAX, Math.max(0, seconds));
  const curve = (x: number): number => x * (0.35 + 0.65 * Math.abs(x));
  return {
    right: curve(v[0]) * speed.move * dt,
    zoom: curve(v[1]) * speed.zoom * 1.6 * dt,
    up: -curve(v[2]) * speed.move * dt,
    pitch: curve(v[3]) * speed.turn * 1.8 * dt,
    yaw: curve(v[4]) * speed.turn * 1.8 * dt,
  };
}

const moving = (s: PuckState): boolean => [...s.move, ...s.turn].some((v) => Math.abs(v) > DEAD);
const REST: PuckState = { move: [0, 0, 0], turn: [0, 0, 0], buttons: 0 };

export class Puck {
  name = '';
  private state: PuckState = REST;
  private device: HidDevice | null = null;
  private raf = 0;
  private last = 0;
  private watching = false;

  constructor(private readonly d: { speed: () => PuckSpeed; step: (s: PuckStep) => void; button: (n: number) => void; changed: () => void }) {}

  get connected(): boolean { return this.device !== null || this.pad() !== null; }

  async connect(): Promise<boolean> {
    const hid = hidOf();
    if (hid) {
      const [device] = await hid.requestDevice({ filters: [{ usagePage: 1, usage: 8 }] });
      if (device) return this.use(device);
    }
    return this.watchPads();
  }

  async resume(): Promise<void> {
    const hid = hidOf();
    if (hid) {
      const known = await hid.getDevices().catch(() => []);
      if (known[0] && await this.use(known[0]).catch(() => false)) return;
    }
    this.watchPads();
  }

  async stop(): Promise<void> {
    const device = this.device;
    this.device = null;
    this.state = REST;
    this.watching = false;
    window.removeEventListener('gamepadconnected', this.padSeen);
    device?.removeEventListener('inputreport', this.report as EventListener);
    hidOf()?.removeEventListener('disconnect', this.gone as EventListener);
    if (this.raf) { cancelAnimationFrame(this.raf); this.raf = 0; }
    this.name = '';
    this.d.changed();
    if (device?.opened) await device.close().catch(() => undefined);
  }

  take(next: PuckState): void {
    const pressed = next.buttons - (next.buttons & this.state.buttons);
    this.state = next;
    if (pressed > 0) this.d.button(Math.floor(Math.log2(pressed)));
    if (moving(next)) this.start();
  }

  private async use(device: HidDevice): Promise<boolean> {
    if (!device.opened) await device.open();
    this.device = device;
    this.name = device.productName;
    device.addEventListener('inputreport', this.report as EventListener);
    hidOf()?.addEventListener('disconnect', this.gone as EventListener);
    this.d.changed();
    return true;
  }

  private readonly report = (e: HidReport): void => this.take(readReport(e.reportId, e.data, this.state));

  private readonly gone = (e: Event & { device?: HidDevice }): void => { if (e.device === this.device) void this.stop(); };

  private readonly padSeen = (): void => { this.name = this.pad()?.id ?? ''; this.d.changed(); this.start(); };

  private pad(): Gamepad | null {
    if (!this.watching || !padsOffered()) return null;
    return Array.from(navigator.getGamepads()).find((p): p is Gamepad => !!p && p.connected) ?? null;
  }

  private watchPads(): boolean {
    if (!padsOffered()) return false;
    this.watching = true;
    window.addEventListener('gamepadconnected', this.padSeen);
    if (this.pad()) this.padSeen();
    return this.pad() !== null;
  }

  private start(): void {
    if (this.raf) return;
    this.last = performance.now();
    this.raf = requestAnimationFrame((now) => this.tick(now));
  }

  private tick(now: number): void {
    this.raf = 0;
    const pad = this.device ? null : this.pad();
    if (pad) this.take(readPad(pad.axes, pad.buttons.map((x) => x.value), pad.mapping === 'standard'));
    if (moving(this.state)) this.d.step(puckStep(this.state, this.d.speed(), (now - this.last) / 1000));
    this.last = now;
    if ((moving(this.state) || pad) && !this.raf) this.raf = requestAnimationFrame((t) => this.tick(t));
  }
}
