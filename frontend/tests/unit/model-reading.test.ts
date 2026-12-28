import { afterEach, describe, expect, it, vi } from 'vitest';
import { ModelReading, type Progress } from '../../src/p16/model-reading';

const URL_A = '/api/docs/d1/bim/models/M1';

function engine(steps: Array<Progress | null>): { asked: () => number } {
  let n = 0;
  vi.stubGlobal('fetch', vi.fn(async (path: string) => {
    expect(path).toContain(`${URL_A}/read`);
    const reading = steps[Math.min(n++, steps.length - 1)];
    await new Promise((r) => setTimeout(r, 5));
    return new Response(JSON.stringify({ reading }), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
  return { asked: () => n };
}

const settled = (check: () => boolean): Promise<void> => vi.waitFor(() => { if (!check()) throw new Error('not yet'); }, 2000);

afterEach(() => { vi.unstubAllGlobals(); });

describe('reading a large model on', () => {
  it('asks step by step and loads the model once more when it is whole', async () => {
    const e = engine([{ done: 5, total: 9 }, { done: 8, total: 9 }, null]);
    const r = new ModelReading(), reload = vi.fn(async () => undefined);
    r.heard(URL_A, 'Tower', { done: 2, total: 9 }, reload);
    expect(r.of(URL_A)?.done).toBe(2);
    await settled(() => r.of(URL_A) === null);
    expect(e.asked()).toBe(3);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('stops when asked, shows what it has and goes on later', async () => {
    let done = 2;
    vi.stubGlobal('fetch', vi.fn(async () => { await new Promise((r) => setTimeout(r, 5)); done += 1; return new Response(JSON.stringify({ reading: done < 40 ? { done, total: 40 } : null }), { status: 200, headers: { 'Content-Type': 'application/json' } }); }));
    const r = new ModelReading(), reload = vi.fn(async () => undefined);
    r.heard(URL_A, 'Tower', { done: 2, total: 40 }, reload);
    await settled(() => done > 5);
    r.hold(URL_A);
    await settled(() => reload.mock.calls.length === 1);
    const at = done;
    await new Promise((x) => setTimeout(x, 60));
    expect(done).toBe(at);
    expect(r.of(URL_A)).toMatchObject({ done: at, total: 40, held: true });
    r.goOn(URL_A);
    await settled(() => r.of(URL_A) === null);
    expect(done).toBe(40);
  });

  it('forgets a model of a drawing that is no longer shown', async () => {
    const e = engine([{ done: 3, total: 9 }]);
    const r = new ModelReading(), reload = vi.fn(async () => undefined);
    r.heard(URL_A, 'Tower', { done: 2, total: 9 }, reload);
    r.only(new Set());
    await new Promise((x) => setTimeout(x, 40));
    expect(r.of(URL_A)).toBeNull();
    expect(e.asked()).toBeLessThan(2);
    expect(reload).not.toHaveBeenCalled();
  });
});
