import { beforeEach, describe, expect, it } from 'vitest';
import { enhanceSelect } from '../../src/ui/dropdown';

const entry = (text: string, value: string): HTMLOptionElement => { const o = document.createElement('option'); o.value = value; o.textContent = text; return o; };
const later = (): Promise<void> => new Promise((r) => setTimeout(r, 0));
const shown = (): string[] => Array.from(document.querySelectorAll<HTMLElement>('.cv-dd-pop:not([hidden]) .cv-dd-item:not([hidden])')).map((i) => i.textContent ?? '');

describe('A drop-down list', () => {
  let select: HTMLSelectElement;
  beforeEach(() => {
    document.body.innerHTML = '<label><span>Structure</span><select><option value="">Add a structure first</option></select></label>';
    select = document.querySelector('select') as HTMLSelectElement;
    enhanceSelect(select);
    document.querySelector<HTMLElement>('.cv-dd-btn')?.click();
  });

  it('takes entries that arrive while it is open, and one of them can be chosen', async () => {
    expect(shown()).toEqual(['Add a structure first']);
    select.replaceChildren(entry('MH1', 'a'), entry('MH2', 'b'));
    await later();
    expect(shown()).toEqual(['MH1', 'MH2']);
    document.querySelectorAll<HTMLElement>('.cv-dd-item')[1].click();
    expect(select.value).toBe('b');
    expect(shown()).toEqual([]);
  });

  it('keeps the entry that the arrow keys had reached', async () => {
    select.replaceChildren(entry('MH1', 'a'), entry('MH2', 'b'));
    await later();
    document.querySelector('.cv-dd-pop')?.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
    select.append(entry('MH3', 'c'));
    await later();
    expect(document.querySelector('.cv-dd-item.is-picked')?.textContent).toBe('MH2');
  });

  it('stays closed when entries arrive while it is closed', async () => {
    document.querySelector<HTMLElement>('.cv-dd-btn')?.click();
    select.append(entry('MH1', 'a'));
    await later();
    expect(shown()).toEqual([]);
  });
});
