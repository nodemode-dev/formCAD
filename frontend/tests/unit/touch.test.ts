import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { formFor } from '../../src/touch/form';
import { Gestures, HOLD_MS, ringed, type Actions, type Drag } from '../../src/touch/gesture';

function hand(kind: Drag = 'view') {
  let now = 1000;
  const log: string[] = [];
  const act: Actions = {
    tap: (p, long, twice) => log.push(`tap ${p.x},${p.y}${long ? ' long' : ''}${twice ? ' twice' : ''}`),
    begin: (p, long) => { log.push(`begin ${p.x}${long ? ' long' : ''}`); return kind; },
    move: (k, _f, at, d) => log.push(`${k} ${at.x} ${d.x}`),
    end: (k, _f, at, stopped) => log.push(`end ${k} ${at.x}${stopped ? ' stopped' : ''}`),
    held: () => log.push('held'),
    pinch: (m) => log.push(`pinch ${m.fingers} ${m.dx.toFixed(1)} ${m.scale.toFixed(2)}`),
    taps: (n) => log.push(`taps ${n}`),
  };
  const g = new Gestures(act, () => now);
  return { g, log, pass: (ms: number) => { now += ms; vi.advanceTimersByTime(ms); } };
}

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); });

describe('fingers', () => {
  it('tells a tap, a second tap and a long press apart', () => {
    const { g, log, pass } = hand();
    g.down(1, { x: 50, y: 50 }); pass(60); g.move(1, { x: 54, y: 52 }); g.up(1, { x: 54, y: 52 });
    pass(100);
    g.down(2, { x: 55, y: 50 }); pass(60); g.up(2, { x: 55, y: 50 });
    pass(900);
    g.down(3, { x: 55, y: 50 }); pass(HOLD_MS + 1); g.up(3, { x: 55, y: 50 });
    expect(log).toEqual(['tap 50,50', 'tap 55,50 twice', 'held', 'tap 55,50 long']);
  });

  it('drags without losing the first pixels and lets a second finger take over', () => {
    const { g, log, pass } = hand('aim');
    g.down(1, { x: 0, y: 0 }); pass(60);
    g.move(1, { x: 20, y: 0 }); g.move(1, { x: 25, y: 0 });
    g.down(2, { x: 125, y: 0 }); g.move(2, { x: 225, y: 0 });
    g.up(1, { x: 25, y: 0 }); g.up(2, { x: 225, y: 0 });
    expect(log).toEqual(['begin 0', 'aim 20 20', 'aim 25 5', 'end aim 25 stopped', 'pinch 2 50.0 2.00']);
    expect(g.busy).toBe(false);
  });

  it('keeps a held handle when a second finger comes down', () => {
    const { g, log, pass } = hand('press');
    g.down(1, { x: 0, y: 0 }); pass(60); g.move(1, { x: 20, y: 0 });
    g.down(2, { x: 90, y: 0 }); g.move(1, { x: 30, y: 0 }); g.up(2, { x: 90, y: 0 }); g.up(1, { x: 30, y: 0 });
    expect(log).toEqual(['begin 0', 'press 20 20', 'press 30 10', 'end press 30']);
  });

  it('counts the fingers of a short tap and forgets it when they moved', () => {
    const { g, log, pass } = hand();
    g.down(1, { x: 0, y: 0 }); g.down(2, { x: 60, y: 0 }); pass(80); g.up(1, { x: 0, y: 0 }); g.up(2, { x: 60, y: 0 });
    pass(500);
    for (const i of [1, 2, 3]) g.down(i, { x: 40 * i, y: 0 });
    pass(80);
    for (const i of [1, 2, 3]) g.up(i, { x: 40 * i, y: 0 });
    pass(500);
    g.down(1, { x: 0, y: 0 }); g.down(2, { x: 60, y: 0 }); g.move(1, { x: 0, y: 40 }); g.up(1, { x: 0, y: 40 }); g.up(2, { x: 60, y: 0 });
    expect(log.filter((l) => l.startsWith('taps'))).toEqual(['taps 2', 'taps 3']);
  });

  it('finds what lies beside the fingertip and leaves a direct hit alone', () => {
    const line = (_x: number, y: number): boolean => Math.abs(y - 100) < 3;
    expect(ringed({ x: 10, y: 101 }, 16, line)).toEqual({ x: 10, y: 101 });
    expect(Math.abs(ringed({ x: 10, y: 112 }, 16, line).y - 100)).toBeLessThan(3);
    expect(ringed({ x: 10, y: 140 }, 16, line)).toEqual({ x: 10, y: 140 });
  });

  it('knows a phone, a tablet and a desk', () => {
    expect([formFor(390, 844, true), formFor(844, 390, true), formFor(820, 1180, true), formFor(1366, 1024, true), formFor(1440, 900, false), formFor(500, 900, false)])
      .toEqual(['phone', 'phone', 'tablet', 'tablet', 'desktop', 'phone']);
  });
});
