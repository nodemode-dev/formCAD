import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const DAY = { date: '2026-03-02', rates: { EUR: 1, USD: 1.25, CHF: 1 } };
vi.mock('../../src/u8/net', () => ({ req: vi.fn(() => Promise.resolve(DAY)), text: String }));

const inputs = (): HTMLInputElement[] => [...document.querySelectorAll<HTMLInputElement>('.tk-money input')];
const go = (): void => [...document.querySelectorAll<HTMLButtonElement>('button')].find((b) => b.textContent === 'Go on')?.click();

describe('the rates of a currency change', () => {
  beforeEach(() => { document.body.innerHTML = '<div id="overlay-root"></div>'; });
  afterEach(() => { document.body.replaceChildren(); vi.resetModules(); });

  it('keeps the rate of the job before an older one of the bank and says where each rate comes from', async () => {
    const { askMoney } = await import('../../src/p16/takeoff-currency');
    const told = askMoney({ title: 'Prices', to: 'USD', from: ['CHF', 'EUR', 'BRL'], had: { CHF: 1.3 }, ok: 'Go on' });
    await vi.waitFor(() => expect(inputs()[1]?.value).toBe('1.25'));
    expect(inputs()[0]?.value).toBe('1.3');
    const brl = inputs()[2] as HTMLInputElement;
    brl.value = '0.2';
    brl.dispatchEvent(new Event('input'));
    go();
    const got = await told;
    expect(got?.rates).toEqual({ CHF: '1.3', EUR: '1.25', BRL: '0.2' });
    expect(got?.source).toMatch(/^European Central Bank, 2026-03-02 \(EUR\); typed \d{4}-\d\d-\d\d \(CHF, BRL\)$/);
  });

  it('names no bank when every rate was typed', async () => {
    const { askMoney } = await import('../../src/p16/takeoff-currency');
    const told = askMoney({ title: 'Prices', to: 'USD', from: ['CHF'], had: { CHF: 1.3 }, ok: 'Go on' });
    await vi.waitFor(() => expect(document.body.textContent).toContain('2026-03-02'));
    go();
    expect((await told)?.source).toMatch(/^\d{4}-\d\d-\d\d$/);
  });
});
