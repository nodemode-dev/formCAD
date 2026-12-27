import { describe, expect, it, vi } from 'vitest';

vi.mock('../../src/direct/api', () => ({ direct: { state: { mm: 1 } } }));
import { amount } from '../../src/direct/units';

describe('areas and volumes of what is picked', () => {
  it.each<[number, 2 | 3, number, string]>([
    [24000, 3, 1, '24 cm³'],
    [850, 3, 1, '0.85 cm³'],
    [12, 3, 1, '12 mm³'],
    [1.5e11, 3, 1, '150 m³'],
    [0.024, 3, 1000, '24000 cm³'],
    [1200, 2, 1, '12 cm²'],
    [40e6, 2, 1, '40 m²'],
    [3, 3, 25.4, '3 in³'],
    [17280, 3, 25.4, '10 ft³'],
    [2, 2, 304.8, '2 ft²'],
  ])('%d to the power %d with %d mm per unit reads %s', (value, power, mm, text) => {
    expect(amount(value, power, mm)).toBe(text);
  });
});
