import { describe, expect, it } from 'vitest';
import { pointed } from '../../src/part/fields';

describe('a comma before decimals in the form of a feature', () => {
  it('counts as a point, and never where it could mean something else', () => {
    expect(['1,5', '0,75 in', '2*1,5+3', '1.234,5', 'max(1,5)', 'width', '12.5'].map(pointed)).toEqual(['1.5', '0.75 in', '2*1.5+3', '1.234,5', 'max(1,5)', 'width', '12.5']);
  });
});
