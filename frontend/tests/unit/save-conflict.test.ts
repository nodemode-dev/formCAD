import { afterEach, expect, it, vi } from 'vitest';
import { engine, jsonResponse, type Sent } from './support';

afterEach(() => { vi.unstubAllGlobals(); });

async function start(state: string): Promise<{ saving: Promise<boolean>; sent: Sent[]; dialog: () => HTMLElement }> {
  vi.resetModules();
  localStorage.clear();
  document.body.innerHTML = '<div id="overlay-root"></div>';
  const doc = { id: 'D1', name: 'plan', path: '/w/plan.fcad', dirty: true };
  let agreed = false;
  const sent = engine((method, url) => {
    if (url.includes('/save/disk')) return jsonResponse(200, { state, name: 'plan.fcad', modified: '2026-12-25T10:00:00+00:00', by: state === 'changed' ? 'eva' : '', agreed: false });
    if (url.endsWith('/save/replace')) { agreed = true; return jsonResponse(200, { agreed }); }
    if (method === 'POST' && url.endsWith('/save')) return agreed ? jsonResponse(200, { ...doc, dirty: false }) : jsonResponse(409, { detail: 'plan.fcad was changed' });
    return jsonResponse(200, { docs: [], items: [] });
  });
  const { docStore } = await import('../../src/ui/doc-store');
  docStore.docs = [doc] as never;
  docStore.activeId = 'D1';
  const saving = docStore.save();
  const dialog = (): HTMLElement => {
    const d = document.querySelector<HTMLElement>('.cv-scrim:not([hidden]) .cv-dialog');
    if (!d) throw new Error('no dialog');
    return d;
  };
  await vi.waitFor(dialog);
  return { saving, sent, dialog };
}

const press = (d: HTMLElement, label: string): void => { Array.from(d.querySelectorAll('button')).find((b) => b.textContent === label)!.click(); };
const saves = (sent: Sent[]): number => sent.filter((s) => s.method === 'POST' && s.url.endsWith('/save')).length;

it('a file changed by somebody else is told with who and when, and only "Replace" writes it', async () => {
  const { saving, sent, dialog } = await start('changed');
  expect(dialog().querySelector('.cv-dialog-title')!.textContent).toBe('File Changed');
  expect(dialog().textContent).toContain('plan.fcad was changed by eva on Dec 25, 2026');
  expect(Array.from(dialog().querySelectorAll('.cv-dialog-foot button')).map((b) => b.textContent)).toEqual(['Replace', 'Cancel', 'Save As...']);
  press(dialog(), 'Replace');
  expect(await saving).toBe(true);
  expect(saves(sent)).toBe(2);
});

it('"Cancel" writes nothing, and "Save As..." asks for a name', async () => {
  const first = await start('changed');
  press(first.dialog(), 'Cancel');
  expect(await first.saving).toBe(false);
  expect(saves(first.sent)).toBe(1);
  const second = await start('gone');
  expect(second.dialog().querySelector('.cv-dialog-title')!.textContent).toBe('File Missing');
  press(second.dialog(), 'Save As...');
  await vi.waitFor(() => { expect(second.dialog().querySelector('.cv-dialog-title')!.textContent).toBe('Save As'); });
  press(second.dialog(), 'Cancel');
  expect(await second.saving).toBe(false);
  expect(saves(second.sent)).toBe(1);
});
