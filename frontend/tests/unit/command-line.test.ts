import { expect, it } from 'vitest';
import { isExpression } from '../../src/ui/command-line';

it('a space does not send a LISP expression that is still being typed', () => {
  expect(['(', '(+', ' (command "_.LINE"'].every(isExpression)).toBe(true);
  expect(['', 'line', '10,5', "'pan"].some(isExpression)).toBe(false);
});
