import { afterEach, expect, it, vi } from 'vitest';
import { drawBackground } from '../../src/canvas/background';
import { Camera } from '../../src/canvas/camera';
import type { Theme } from '../../src/canvas/theme';

afterEach(() => { vi.unstubAllGlobals(); });

it('a grid line lies in the same row and column of pixels as an object drawn exactly on it', () => {
  const across: number[] = [];
  const up: number[] = [];
  vi.stubGlobal('Path2D', class {
    private at: [number, number] = [0, 0];

    moveTo(x: number, y: number): void { this.at = [x, y]; }

    lineTo(x: number, y: number): void { if (x === this.at[0]) up.push(x); else across.push(y); }
  });
  const ctx = new Proxy({}, { get: () => () => undefined, set: () => true }) as CanvasRenderingContext2D;
  const rgb = [0, 0, 0, 255];
  const theme = new Proxy({}, { get: () => rgb }) as unknown as Theme;
  const cam = new Camera();
  cam.setSize(912, 603);
  for (const height of [180, 171.3, 97.7]) {
    across.length = up.length = 0;
    cam.set(60.13, 40.29, height);
    drawBackground(ctx, 912, 603, 1, cam, theme, { on: true, unitX: 10, unitY: 10, major: 5, isometric: false, axes: false }, null, null);
    const [x0, y0, x1, y1] = cam.visible();
    const steps = (a: number, b: number): number[] => Array.from({ length: Math.floor(b / 10) - Math.ceil(a / 10) + 1 }, (_, i) => (Math.ceil(a / 10) + i) * 10);
    expect(up).toEqual(steps(x0, x1).map((x) => Math.floor(cam.toScreen(x, 0)[0]) + 0.5));
    expect(across).toEqual(steps(y0, y1).map((y) => Math.floor(cam.toScreen(0, y)[1]) + 0.5));
    expect(up.length).toBeGreaterThan(10);
  }
});
