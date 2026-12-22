import { beforeEach, describe, expect, it, vi } from 'vitest';
import { NAV_PRESETS, navAct } from '../../src/view3d/nav';
import { puckStep, readReport, type PuckState } from '../../src/view3d/puck';

const REST: PuckState = { move: [0, 0, 0], turn: [0, 0, 0], buttons: 0 };
const report = (...counts: number[]): DataView => {
  const d = new DataView(new ArrayBuffer(counts.length * 2));
  counts.forEach((n, i) => d.setInt16(i * 2, n, true));
  return d;
};

describe('mouse presets', () => {
  it('lets every preset orbit and pan, and never gives one drag two meanings', () => {
    expect(NAV_PRESETS.length).toBeGreaterThanOrEqual(5);
    for (const p of NAV_PRESETS) {
      const drags = p.bindings.map((b) => `${b.mod}+${b.button}`);
      expect(new Set(drags).size, p.id).toBe(drags.length);
      const acts = p.bindings.map((b) => navAct(p.id, b.button, { shift: b.mod === 'shift', ctrl: b.mod === 'ctrl', alt: b.mod === 'alt' }));
      expect(acts, p.id).toContain('orbit');
      expect(acts, p.id).toContain('pan');
    }
  });
});

describe('3D mouse reports', () => {
  it('move the view by their counts, stand still at rest and follow one axis when asked to', () => {
    const speed = { move: 1, zoom: 1, turn: 1, dominant: false };
    const half = readReport(1, report(175, 0, -350), REST);
    expect(half.move).toEqual([0.5, 0, -1]);
    const both = readReport(2, report(0, 0, 350), half);
    expect(both).toEqual({ move: [0.5, 0, -1], turn: [0, 0, 1], buttons: 0 });
    expect(readReport(1, report(175, 0, -350, 0, 0, 350), REST)).toEqual(both);
    expect(readReport(23, report(1, 2, 3), both)).toEqual(both);
    const still = puckStep({ ...REST, move: [0.03, 0.03, 0.03] }, speed, 0.016);
    expect(Object.values(still).every((v) => v === 0)).toBe(true);
    const mixed: PuckState = { move: [0.9, 0.4, 0], turn: [0, 0, 0.5], buttons: 0 };
    const one = puckStep(mixed, { ...speed, dominant: true }, 0.016);
    expect(one.right).toBeGreaterThan(0);
    expect([one.zoom, one.yaw]).toEqual([0, 0]);
  });
});

describe('the look of the tools', () => {
  beforeEach(() => { localStorage.clear(); vi.resetModules(); });

  it('is named for a first start and the next one, and icons only for a window that already has settings', async () => {
    const first = await import('../../src/ui/prefs');
    expect(first.loadPrefs().toolLook).toBe('labelled');
    first.pinToolLook();
    localStorage.setItem('formCAD.view', '{}');
    vi.resetModules();
    expect((await import('../../src/ui/prefs')).loadPrefs().toolLook).toBe('labelled');
    localStorage.setItem('formCAD.prefs', JSON.stringify({ dockWidth: 400 }));
    vi.resetModules();
    const old = (await import('../../src/ui/prefs')).loadPrefs();
    expect([old.toolLook, old.dockWidth]).toEqual(['compact', 400]);
  });
});
