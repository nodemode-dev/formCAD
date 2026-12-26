import { describe, expect, it } from 'vitest';
import { hitAt, px, world, type Eye } from '../../src/p16/plan-ink';
import { wallBand } from '../../src/p16/draw';

const square = (x: number, y: number, w: number, h: number): number[][] => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];

describe('the plan', () => {
  const eye: Eye = { cx: 5000, cy: 3000, k: 0.05, w: 800, h: 600 };

  it('puts a place on the screen and back, with y upwards', () => {
    expect(px(eye, [6000, 4000])).toEqual([450, 250]);
    expect(world(eye, 450, 250)).toEqual([6000, 4000]);
  });

  it('picks a door before its wall, a wall before the room and a room before the floor', () => {
    const picks = [
      { id: 'S', kind: 'slab', rings: [square(0, 0, 9000, 6000)] }, { id: 'R', kind: 'space', rings: [square(200, 200, 8600, 5600)], holes: [square(4000, 3000, 500, 500)] },
      { id: 'W', kind: 'wall', rings: [square(0, 0, 9000, 200)] }, { id: 'D', kind: 'door', rings: [square(2000, 0, 900, 200)] },
    ];
    const at = (x: number, y: number): string | undefined => hitAt(picks, [x, y], 20)?.id as string | undefined;
    expect([at(2400, 100), at(5000, 100), at(5000, 215), at(5000, 1000), at(4200, 3200), at(9500, 100)]).toEqual(['D', 'W', 'W', 'R', 'S', undefined]);
  });

  it('shows a wall drawn along its left face to the right of the line', () => {
    const ys = wallBand([0, 0, 0], [5000, 0, 0], { thickness: 300, wallLine: 'left' }).map((p) => p[1]);
    expect([Math.min(...ys), Math.max(...ys)]).toEqual([-300, 0]);
  });
});
