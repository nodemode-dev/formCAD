import { expect, test } from 'vitest';
import { materialItems } from '../../src/part/material-list';
import type { MaterialRow } from '../../src/part/api';

const row = (name: string, grade: string, category: string): MaterialRow => ({ name, grade, category, density: 1, youngs_modulus: 1, poissons_ratio: 0.3, provenance: '', origin: 'shipped' });
const ROWS = [row('Structural steel S235', 'S235JR, 1.0038', 'Structural steel'), row('Structural steel S355', 'S355J2', 'Structural steel'), row('Oak', 'Quercus', 'Wood')];
const names = (find: string): string[] => materialItems(ROWS, find).map((i) => (i.kind === 'head' ? `# ${i.name}` : i.row.name));

test('materials stand under a heading for each family', () => {
  expect(names('')).toEqual(['# Structural steel', 'Structural steel S235', 'Structural steel S355', '# Wood', 'Oak']);
});

test('a grade, a number or a family finds a material, and every word must fit', () => {
  expect(names('1.0038')).toEqual(['# Structural steel', 'Structural steel S235']);
  expect(names('wood')).toEqual(['# Wood', 'Oak']);
  expect(names('steel 355')).toEqual(['# Structural steel', 'Structural steel S355']);
  expect(names('steel oak')).toEqual([]);
});
