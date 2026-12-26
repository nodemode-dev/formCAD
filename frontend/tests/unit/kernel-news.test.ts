import { describe, expect, it } from 'vitest';
import { isNews, megabytes } from '../../src/ui/guide/kernel-news';

const shelf = (): Pick<Storage, 'getItem' | 'setItem'> => {
  const held = new Map<string, string>();
  return { getItem: (k) => held.get(k) ?? null, setItem: (k, v) => { held.set(k, v); } };
};

describe('news of a kernel release', () => {
  it('is told once, again after a week, and at once for another release', () => {
    const store = shelf(), day = 86400000;
    expect(isNews('', 0, store)).toBe(false);
    expect(isNews('8.0.1-3', 0, store)).toBe(true);
    expect(isNews('8.0.1-3', 6 * day, store)).toBe(false);
    expect(isNews('8.0.1-4', 6 * day, store)).toBe(true);
    expect(isNews('8.0.1-4', 14 * day, store)).toBe(true);
  });

  it('is told when nothing can be stored', () => {
    const closed = { getItem: () => { throw new Error('no'); }, setItem: () => undefined };
    expect(isNews('8.0.1-3', 0, closed)).toBe(true);
  });

  it('names the size only when it is known', () => {
    expect([megabytes(182), megabytes(0), megabytes(undefined)]).toEqual([' (182 MB)', '', '']);
  });
});
