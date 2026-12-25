import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { engine, jsonResponse, type Sent } from './support';

const doc = (over: object = {}): object => ({ id: 'D1', name: 'part', path: '/w/part.dwg', dirty: true, ...over });
const LOSS = { dropped: { solidbody: 2, sketch: 1 }, types: [{ name: 'solidbody', count: 2 }, { name: 'sketch', count: 1 }], more: 0, agreed: false };

async function start(check: object, savedDirty = false): Promise<{ store: import('../../src/ui/doc-store').DocStore; sent: Sent[]; notices: () => ReadonlyArray<{ text: string; kind: string }> }> {
  vi.resetModules();
  document.body.innerHTML = '<div id="overlay-root"></div>';
  const sent = engine((method, url) => {
    if (url.includes('/save-check/agree')) return jsonResponse(200, { agreed: true });
    if (url.includes('/save-check')) return jsonResponse(200, check);
    if (method === 'POST' && url === '/api/docs/D1/save') return jsonResponse(200, doc({ dirty: savedDirty }));
    if (method === 'POST' && url === '/api/docs/D1/close') return jsonResponse(200, { closed: true });
    return jsonResponse(200, { docs: [], items: [] });
  });
  const { docStore } = await import('../../src/ui/doc-store');
  const toast = await import('../../src/ui/toast');
  docStore.docs = [doc()] as never;
  docStore.activeId = 'D1';
  return { store: docStore, sent, notices: toast.noticeHistory };
}

const shown = async (title: string): Promise<HTMLElement> => vi.waitFor(() => {
  const d = Array.from(document.querySelectorAll<HTMLElement>('.cv-scrim:not([hidden]) .cv-dialog')).find((x) => x.querySelector('.cv-dialog-title')?.textContent === title);
  if (!d) throw new Error(`no dialog ${title}`);
  return d;
});
const press = (d: HTMLElement, label: string): void => { Array.from(d.querySelectorAll('button')).find((b) => b.textContent === label)!.click(); };
const calls = (sent: Sent[]): string[] => sent.filter((s) => s.url.startsWith('/api/docs/D1/')).map((s) => `${s.method} ${s.url.split('?')[0].slice('/api/docs/D1/'.length)}`);

beforeEach(() => { localStorage.clear(); });
afterEach(() => { vi.unstubAllGlobals(); });

describe('saving to a file that cannot hold everything', () => {
  it('names what is left out and offers .fcad first', async () => {
    const { store, sent } = await start(LOSS);
    const saving = store.save();
    const d = await shown('Objects Left Out');
    expect(Array.from(d.querySelectorAll('.cv-dialog-foot button')).map((b) => b.textContent)).toEqual(['Save as .fcad', 'Save anyway', 'Cancel']);
    expect(d.querySelector('.cv-dialog-body')!.textContent).toContain('part.dwg cannot hold everything');
    expect(Array.from(d.querySelectorAll('.cv-dialog-body p')).map((p) => p.textContent)).toEqual(expect.arrayContaining(['Solids and surfaces: 2', 'Sketches: 1']));
    press(d, 'Cancel');
    expect(await saving).toBe(false);
    expect(calls(sent)).toEqual(['GET save-check']);
  });

  it('"Save anyway" agrees for that file before it saves', async () => {
    const { store, sent } = await start(LOSS);
    const saving = store.save();
    press(await shown('Objects Left Out'), 'Save anyway');
    expect(await saving).toBe(true);
    expect(calls(sent)).toEqual(['GET save-check', 'POST save-check/agree', 'POST save']);
    expect(sent.find((s) => s.url.endsWith('/agree'))!.body).toEqual({ path: '/w/part.dwg' });
  });

  it('"Save as .fcad" opens Save As with an .fcad name and does not write the DWG', async () => {
    const { store, sent } = await start(LOSS);
    const saving = store.save();
    press(await shown('Objects Left Out'), 'Save as .fcad');
    const d = await shown('Save As');
    expect(d.querySelector('input')!.value).toBe('/w/part.fcad');
    press(d, 'Save');
    expect(await saving).toBe(true);
    expect(sent.filter((s) => s.url === '/api/docs/D1/save').map((s) => s.body)).toEqual([{ path: '/w/part.fcad' }]);
    expect(calls(sent)).not.toContain('POST save-check/agree');
  });

  it('asks nothing when everything fits, when it was agreed to, or for an .fcad file', async () => {
    for (const check of [{ ...LOSS, dropped: {}, types: [], agreed: true }, { ...LOSS, agreed: true }]) {
      const { store, sent } = await start(check);
      expect(await store.save()).toBe(true);
      expect(calls(sent)).toEqual(['GET save-check', 'POST save']);
      expect(document.querySelector('.cv-scrim:not([hidden])')).toBeNull();
    }
    const { store, sent } = await start(LOSS);
    store.docs = [doc({ path: '/w/part.fcad' })] as never;
    expect(await store.save()).toBe(true);
    expect(calls(sent)).toEqual(['POST save']);
  });

  it('a drawing that could not be written whole is not closed after "Save"', async () => {
    const { store, sent, notices } = await start({ ...LOSS, dropped: {}, types: [], agreed: true }, true);
    const closing = store.close();
    press(await shown('Unsaved Changes'), 'Save');
    expect(await closing).toBe(false);
    expect(calls(sent)).not.toContain('POST close');
    expect(notices().at(-1)).toMatchObject({ kind: 'error', text: 'Some objects are not in the file, so the drawing stays marked as unsaved.' });
  });

  it('an export tells of the loss before anything else', async () => {
    const { notices } = await start(LOSS);
    const { tellNotes } = await import('../../src/ui/output/notes');
    tellNotes('Exported a.dwg.', { notes: ['DXF R2018 written.', 'Saved with the built-in DWG writer (DWG 2018).'], warnings: ['Not in the file: solids and surfaces (2).'], counts: {}, dropped: { solidbody: 2 }, converted: {} });
    expect(notices().at(-1)).toMatchObject({ kind: 'error', text: 'Exported a.dwg. Not in the file: solids and surfaces (2). DXF R2018 written. and 1 more' });
  });
});
