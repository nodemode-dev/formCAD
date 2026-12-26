import { describe, expect, it } from 'vitest';
import { readAmount } from '../../src/p16/takeoff-number';

describe('an amount typed into the takeoff', () => {
  it.each([['1,234.50', 1234.5], ['1.234,50', 1234.5], ['1 234,50 €', 1234.5], ['$12', 12], ['12,5', 12.5], ['0,850', 0.85], ['1,234', 1234], ['1.234', 1.234], ['1.234.567', 1234567], ['.5', 0.5], ['12,', 12], ['', 0], ['0', 0]])('reads %s', (said, worth) => {
    expect(readAmount(said)).toBeCloseTo(worth, 9);
  });
  it.each(['abc', '12abc', '12.03.2026', '1,2,3', '-5', '.', '1.234.50'])('does not take %s for a number', (said) => {
    expect(readAmount(said)).toBeNull();
  });
});
