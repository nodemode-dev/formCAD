import { expect, it } from 'vitest';
import { Strip } from '../../src/direct/strip';

const press = (n: HTMLElement): void => { n.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true })); };

it('the click that enters the field of the strip selects both sizes, the next one sets the caret', () => {
  const strip = new Strip(document.body, () => undefined), f = strip.input;
  strip.value('Sizes', '0 x 0', 'mm');
  press(f); f.focus(); f.setSelectionRange(5, 5); f.click();
  expect([f.selectionStart, f.selectionEnd]).toEqual([0, 5]);
  press(f); f.setSelectionRange(2, 2); f.click();
  expect([f.selectionStart, f.selectionEnd]).toEqual([2, 2]);
});
