import { expect, test } from 'vitest';
import { covered, read } from '../../src/p16/review-math';

test('an outline that crosses itself counts every part once', () => {
  expect(covered([[0, 0], [100, 100], [100, 0], [0, 100]])).toEqual({ area: 5000, crossed: true });
  const star = [0, 1, 2, 3, 4].map((i) => [100 * Math.sin((i * 4 * Math.PI) / 5), -100 * Math.cos((i * 4 * Math.PI) / 5)]);
  expect(covered(star).area).toBeCloseTo(11225.7, 0);
  expect(covered([[0, 0], [100, 0], [100, 50], [50, 50], [50, 100], [0, 100]])).toEqual({ area: 7500, crossed: false });
  expect(read([[0, 0], [100, 0], [100, 100], [0, 100]], 100)).toMatchObject({ area: 100, crossed: false });
});
