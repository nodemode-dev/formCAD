import { expect, it } from 'vitest';
import { stillLines } from '../../src/p16/review-remove';

it('names each word that can still be read, the ones outside the sheets first', () => {
  const rows = [
    { where: 'page', page: 2, text: 'Scale Date', pages: 40 },
    { where: 'page', page: 3, text: 'Scale Date', pages: 40 },
    { where: 'attached files', page: 0, text: '' },
    { where: 'layer names', page: 0, text: 'Ann Boson' },
    { where: 'page', page: 7, text: 'Ann Boson', pages: 1 },
  ];
  expect(stillLines(rows)).toEqual(['attached files', 'Ann Boson: layer names, page 7', 'Scale Date: page 2, 3, ... (40 sheets)']);
});
