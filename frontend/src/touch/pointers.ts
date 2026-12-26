import { drawingCanvas } from '../canvas/mount';
import type { CanvasApi, GripMark } from '../canvas/types';
import type { CommandLineState } from '../io/api';
import { commands } from '../ui/commands';
import { docStore } from '../ui/doc-store';
import { view3d } from '../view3d/mount';
import type { Viewport3D } from '../view3d/viewport';
import { Gestures, ringed, type Actions, type Drag, type Spot } from './gesture';

const LIFT = 52;
const PEN_REST = 500;
const TURN = 0.0075;
const GRIP = 22;

const expects = new Map<string, string>();
let looking = false;
let penAt = -Infinity;
let penDown = false;
let penSeen = false;
let touchedAt = -Infinity;
let grips: GripMark[] = [];
const watchers = new Set<() => void>();

for (const name of ['formcad:command-state', 'formcad:cmdline-applied']) {
  document.addEventListener(name, (e) => {
    const d = (e as CustomEvent<{ doc: string; state: CommandLineState }>).detail;
    expects.set(d.doc, d.state.active ? d.state.expect ?? 'none' : '');
  });
}

const expected = (): string => (docStore.activeId ? expects.get(docStore.activeId) ?? '' : '');

export const lookOnly = (): boolean => looking;
export function setLookOnly(on: boolean): void { looking = on; for (const fn of watchers) fn(); }
export function onLookOnly(fn: () => void): void { watchers.add(fn); }

function send(el: HTMLElement, type: string, p: Spot, button: number, buttons: number, more: PointerEventInit = {}): PointerEvent {
  const e = new PointerEvent(type, { bubbles: true, cancelable: true, composed: true, view: window, clientX: p.x, clientY: p.y, button, buttons, pointerId: 1, pointerType: 'mouse', isPrimary: true, ...more });
  el.dispatchEvent(e);
  return e;
}

function soft(el: HTMLElement): void {
  const had = Object.prototype.hasOwnProperty.call(el, 'setPointerCapture');
  if (had) return;
  el.setPointerCapture = (id) => { try { Element.prototype.setPointerCapture.call(el, id); } catch { return; } };
  el.releasePointerCapture = (id) => { try { Element.prototype.releasePointerCapture.call(el, id); } catch { return; } };
}

const click = (el: HTMLElement, p: Spot, button = 0, more: PointerEventInit = {}): void => {
  send(el, 'pointermove', p, -1, 0, more);
  send(el, 'pointerdown', p, button, button === 2 ? 2 : 1, more);
  send(el, 'pointerup', p, button, 0, more);
};

const twiceOn = (el: HTMLElement, p: Spot): void => { el.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, cancelable: true, view: window, clientX: p.x, clientY: p.y, button: 0, detail: 2 })); };

const buzz = (): void => { try { navigator.vibrate?.(12); } catch { return; } };

function taps(fingers: number): void {
  if (fingers === 2) commands.run('undo');
  else if (fingers === 3) commands.run('redo');
}

const lifted = (at: Spot): Spot => ({ x: at.x, y: at.y - LIFT });

function flat(el: HTMLElement, c: CanvasApi): Actions {
  const rel = (p: Spot): Spot => { const r = el.getBoundingClientRect(); return { x: p.x - r.left, y: p.y - r.top }; };
  const gripNear = (p: Spot): Spot | null => {
    const q = rel(p);
    let best: Spot | null = null, room = GRIP;
    for (const g of grips) {
      const [x, y] = c.screenFromWorld(g.p[0], g.p[1]);
      const d = Math.hypot(x - q.x, y - q.y);
      if (d < room) { room = d; best = { x: x - q.x + p.x, y: y - q.y + p.y }; }
    }
    return best;
  };
  const tool = (): boolean => !!el.closest('.is-draw-tool');
  const target = (p: Spot): Spot => {
    const want = expected();
    if (tool() || (want && want !== 'selection' && want !== 'entity')) return p;
    const g = want ? null : gripNear(p);
    if (g) return g;
    return ringed(p, 16, (x, y) => { const q = rel({ x, y }); return c.pickAt(q.x, q.y).length > 0; });
  };
  let start: Spot = { x: 0, y: 0 };
  return {
    tap: (p, long, twice) => {
      if (long) {
        if (tool()) el.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, view: window, clientX: p.x, clientY: p.y, button: 2 })); else click(el, p, 2);
        return;
      }
      const at = target(p);
      if (!twice || expected() || tool()) { click(el, at); return; }
      const q = rel(at);
      if (c.pickAt(q.x, q.y).length) twiceOn(el, at); else c.zoomExtents();
    },
    held: buzz,
    begin: (p, long): Drag => {
      if (looking) return 'view';
      const want = expected();
      const grip = want || long ? null : gripNear(p);
      if (tool() || grip || want === 'selection' || (long && !want)) {
        start = grip ?? p;
        send(el, 'pointermove', start, -1, 0);
        send(el, 'pointerdown', start, 0, 1);
        return 'press';
      }
      return want && want !== 'none' && want !== 'entity' ? 'aim' : 'view';
    },
    move: (kind, _from, at, d) => {
      if (kind === 'view') c.panBy(d.x, d.y);
      else if (kind === 'press') send(el, 'pointermove', at, -1, 1);
      else if (kind === 'aim') send(el, 'pointermove', lifted(at), -1, 0);
    },
    end: (kind, _from, at, stopped) => {
      if (kind === 'press') send(el, 'pointerup', stopped ? start : at, 0, 0);
      else if (kind === 'aim' && !stopped) click(el, lifted(at));
    },
    pinch: (m) => {
      const v = c.view, q = rel(m);
      const [x, y] = c.worldFromScreen(q.x - m.dx, q.y - m.dy);
      const r = el.getBoundingClientRect();
      const height = v.height / m.scale, per = height / r.height;
      c.setView(x - (q.x - r.width / 2) * per, y + (q.y - r.height / 2) * per, height);
    },
    taps,
  };
}

function solid(el: HTMLElement, vp: Viewport3D): Actions {
  const rel = (p: Spot): Spot => { const r = el.getBoundingClientRect(); return { x: p.x - r.left, y: p.y - r.top }; };
  let reached = false;
  el.addEventListener('pointerdown', () => { reached = true; });
  const target = (p: Spot): Spot => {
    if (vp.tool || vp.level === 'face' || vp.level === 'body' || !vp.hasBodies) return p;
    const q = rel(p);
    if (vp.level === 'any' && vp.look(q.x, q.y).edge) return p;
    return ringed(p, vp.level === 'edge' ? 16 : 8, (x, y) => { const s = rel({ x, y }); return !!vp.look(s.x, s.y).edge; });
  };
  const turn = (d: Spot): void => vp.rig.drive({ right: 0, up: 0, zoom: 0, yaw: -d.x * TURN, pitch: -d.y * TURN });
  return {
    tap: (p, long, twice) => {
      if (long) return;
      if (twice && !vp.tool) { twiceOn(el, p); vp.zoomExtents(true); return; }
      click(el, target(p));
    },
    held: (p) => { if (looking || vp.tool) return; buzz(); click(el, target(p), 0, { shiftKey: true }); },
    begin: (p): Drag => {
      if (looking || penSeen) return 'view';
      reached = false;
      send(el, 'pointermove', p, -1, 0);
      const e = send(el, 'pointerdown', p, 0, 1);
      if (e.defaultPrevented || !reached) return 'press';
      send(el, 'pointercancel', p, 0, 0);
      return 'view';
    },
    move: (kind, _from, at, d) => {
      if (kind === 'view') turn(d);
      else if (kind === 'press') send(el, 'pointermove', at, -1, 1);
    },
    end: (kind, _from, at) => { if (kind === 'press') send(el, 'pointerup', at, 0, 0); else vp.dropHover(); },
    pinch: (m) => {
      if (m.fingers > 2) { turn({ x: m.dx, y: m.dy }); return; }
      const r = el.getBoundingClientRect(), q = rel(m);
      const ox = (q.x - r.width / 2) / r.height, oy = (r.height / 2 - q.y) / r.height;
      const k = 1 - 1 / m.scale;
      vp.rig.drive({ right: m.dx / r.height, up: -m.dy / r.height, zoom: 0, yaw: 0, pitch: 0 });
      vp.rig.drive({ right: -ox * k, up: -oy * k, zoom: 0, yaw: 0, pitch: 0 });
      vp.rig.drive({ right: 0, up: 0, zoom: Math.log(m.scale), yaw: 0, pitch: 0 });
    },
    taps,
  };
}

const known = new Map<HTMLElement, Gestures>();
const owner = new Map<number, HTMLElement>();

function surface(t: EventTarget | null): HTMLElement | null {
  const el = t instanceof HTMLElement ? t : null;
  if (!el || el.tagName !== 'CANVAS') return null;
  if (known.has(el)) return el;
  const c = drawingCanvas();
  if (c && el.closest('.cv-canvas-host')) {
    const set = c.setOverlay.bind(c);
    c.setOverlay = (name, items) => { if (name === 'grips') grips = (items ?? []) as GripMark[]; set(name, items); };
    soft(el);
    known.set(el, new Gestures(flat(el, c)));
    return el;
  }
  const vp = view3d()?.vp;
  if (vp && el === vp.canvas) {
    soft(el);
    known.set(el, new Gestures(solid(el, vp)));
    return el;
  }
  return null;
}

function take(e: PointerEvent): void {
  if (!e.isTrusted) return;
  if (e.pointerType === 'pen') {
    penSeen = true;
    penAt = performance.now();
    if (e.type === 'pointerdown') penDown = true;
    if (e.type === 'pointerup' || e.type === 'pointercancel') penDown = false;
    return;
  }
  if (e.pointerType !== 'touch') return;
  const el = owner.get(e.pointerId) ?? (e.type === 'pointerdown' ? surface(e.target) : null);
  if (!el) return;
  touchedAt = performance.now();
  e.stopImmediatePropagation();
  e.preventDefault();
  const g = known.get(el);
  if (!g) return;
  const at = { x: e.clientX, y: e.clientY };
  if (e.type === 'pointerdown') {
    if (penDown || performance.now() - penAt < PEN_REST) return;
    owner.set(e.pointerId, el);
    try { Element.prototype.setPointerCapture.call(el, e.pointerId); } catch { return; }
    if (document.activeElement instanceof HTMLElement && /^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName)) document.activeElement.blur();
    g.down(e.pointerId, at);
  } else if (e.type === 'pointermove') g.move(e.pointerId, at);
  else { owner.delete(e.pointerId); g.up(e.pointerId, at, e.type === 'pointercancel'); }
}

function quiet(e: Event): void {
  if (e.isTrusted && performance.now() - touchedAt < 900 && e.target instanceof HTMLElement && known.has(e.target)) { e.stopImmediatePropagation(); e.preventDefault(); }
}

export function startPointers(): void {
  for (const type of ['pointerdown', 'pointermove', 'pointerup', 'pointercancel'] as const) window.addEventListener(type, take, { capture: true, passive: false });
  for (const type of ['mousedown', 'mousemove', 'mouseup', 'click', 'dblclick', 'contextmenu']) window.addEventListener(type, quiet, true);
}
