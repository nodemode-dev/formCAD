import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { engine, jsonResponse } from './support';

const item = { file: 'House_1-a_1.sv$', title: 'House', modified: '2026-12-25T10:00:00+00:00', size: 10, path: '/home/House.fcad', kind: 'drawing', objects: 2, damaged: false, changed: false };

beforeEach(() => {
  vi.resetModules();
  sessionStorage.clear();
  document.body.innerHTML = '<div id="overlay-root"></div><div id="toast-root"></div>';
});
afterEach(() => { vi.unstubAllGlobals(); });

const settle = async (): Promise<void> => { for (let i = 0; i < 20; i++) await Promise.resolve(); await new Promise((r) => { setTimeout(r, 0); }); };
const button = (text: string): HTMLButtonElement => Array.from(document.querySelectorAll<HTMLButtonElement>('.cv-scrim:not([hidden]) button')).filter((b) => b.textContent === text && !b.hidden).pop()!;
const shown = (): string[] => Array.from(document.querySelectorAll('.rc-name')).map((n) => n.textContent ?? '');

it('unsaved work is offered with its name, place and time, kept after "Later" and offered again by the next engine', async () => {
  let session = 'one';
  engine(() => jsonResponse(200, { items: [item, { ...item, file: 'b', title: 'Never', path: '' }], session }));
  const { offerRecovery } = await import('../../src/ui/recovery');
  await offerRecovery();
  expect(shown()).toEqual(['House', 'Never']);
  expect(document.querySelectorAll('.rc-meta')[0].textContent).toContain('/home/House.fcad');
  expect(document.querySelectorAll('.rc-meta')[1].textContent).toContain('Never saved');
  button('Later').click();
  await offerRecovery();
  expect(document.querySelector('.cv-scrim:not([hidden])')).toBeNull();
  session = 'two';
  await offerRecovery();
  expect(document.querySelector('.cv-scrim:not([hidden]) .rc-list')).not.toBeNull();
});

it('a copy that cannot be opened stays in the list with the reason, and discarding asks first', async () => {
  const sent = engine((_m, url) => {
    if (url.endsWith('/open')) return jsonResponse(400, { detail: 'This recovery copy is damaged.' });
    if (url.endsWith('/discard')) return jsonResponse(200, { discarded: true });
    return jsonResponse(200, { items: [item], session: 's' });
  });
  const { offerRecovery } = await import('../../src/ui/recovery');
  await offerRecovery();
  button('Open').click();
  await settle();
  expect(shown()).toEqual(['House']);
  expect(document.querySelector('.rc-meta.is-bad')?.textContent).toBe('This recovery copy is damaged.');
  button('Discard').click();
  await settle();
  button('Keep').click();
  await settle();
  expect(sent.filter((s) => s.url.endsWith('/discard'))).toHaveLength(0);
  button('Discard').click();
  await settle();
  button('Discard').click();
  await settle();
  expect(sent.filter((s) => s.url.endsWith('/discard'))).toHaveLength(1);
  expect(document.querySelector('.cv-scrim:not([hidden])')).toBeNull();
});

it('leaving with "Don\'t Save" closes the drawing, so that no copy of it is offered later', async () => {
  const sent = engine(() => jsonResponse(200, { closed: true }));
  const { docStore } = await import('../../src/ui/doc-store');
  const { review } = await import('../../src/ui/exit-guard');
  docStore.docs = [{ id: 'D1', name: 'A', dirty: true }, { id: 'D2', name: 'B', dirty: false }] as typeof docStore.docs;
  const leaving = review();
  await settle();
  button('Don’t Save').click();
  expect(await leaving).toBe(true);
  expect(sent.map((s) => s.url).filter((u) => u.startsWith('/api/docs'))).toEqual(['/api/docs/D1/close']);
});
