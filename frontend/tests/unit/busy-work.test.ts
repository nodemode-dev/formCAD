import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { engine, jsonResponse } from './support';

beforeEach(() => {
  vi.resetModules();
  document.body.innerHTML = '<div id="toast-root"></div><div id="overlay-root"></div><button id="jobs"></button>';
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const settle = async (): Promise<void> => { for (let i = 0; i < 8; i++) await Promise.resolve(); };

describe('work that keeps a drawing busy', () => {
  it('a refusal because of running work gets a Stop in its notice, and the click asks the engine to stop that drawing', async () => {
    const { whileOpen } = await import('../../src/io/closing');
    const { toast } = await import('../../src/ui/toast');
    const said = 'Fillet is still running in Part1 (12 s). Wait for it or stop it, then try again.';
    const refused = new Response(JSON.stringify({ detail: said }), { status: 423, headers: { 'X-FormCAD-Busy': 'D7' } });
    const res = await whileOpen('/api/docs/D7/save', { method: 'POST' }, async () => refused);
    expect(await res.json()).toEqual({ detail: said });
    const sent = engine(() => jsonResponse(200, { stopping: true }));
    toast('Something else', 'error');
    toast(said, 'error');
    const buttons = document.querySelectorAll<HTMLButtonElement>('.cv-toast-action');
    expect([...buttons].map((b) => b.textContent)).toEqual(['Stop']);
    buttons[0].click();
    expect(sent.map((s) => `${s.method} ${s.url}`)).toEqual(['POST /api/busy/D7/stop']);
  });

  it('a read of a busy drawing gives its connection back and asks again until the drawing is free', async () => {
    vi.useFakeTimers();
    const { whileOpen } = await import('../../src/io/closing');
    let asked = 0;
    const marks: Array<string | null> = [];
    const send = async (init: RequestInit | undefined): Promise<Response> => {
      marks.push(new Headers(init?.headers).get('X-FormCAD-Comes-Back'));
      return ++asked < 4 ? new Response('{"detail":"busy"}', { status: 423 }) : jsonResponse(200, { rev: 3 });
    };
    const got = whileOpen('/api/docs/D7/snapshot', { headers: { a: 'b' } }, send);
    await vi.advanceTimersByTimeAsync(1600);
    expect(await (await got).json()).toEqual({ rev: 3 });
    expect(marks).toEqual(['1', '1', '1', '1']);
    asked = 0;
    expect((await whileOpen('/api/docs/D7/command', { method: 'POST' }, send)).status).toBe(423);
    expect(marks[4]).toBeNull();
  });

  it('the list of jobs shows the busy drawing with a Stop and drops it at the end', async () => {
    const { events } = await import('../../src/io/events');
    const { JobTracker, JobsList } = await import('../../src/ui/jobs-list');
    const tracker = new JobTracker();
    const list = new JobsList(tracker, document.getElementById('jobs')!);
    list.show();
    const sent = engine(() => jsonResponse(200, { stopping: true }));
    events.inject({ type: 'job', id: 'busy-D7', doc: 'D7', stop: true, state: 'running', label: 'Part1: Fillet', message: '' });
    events.inject({ type: 'job', id: 'J2', state: 'running', label: 'Plot', progress: 0.5 });
    const rows = document.querySelectorAll('.cv-jobs-row');
    expect([...rows].map((r) => r.textContent)).toEqual(['Part1: FilletStop', 'Plot50%']);
    rows[0].querySelector<HTMLButtonElement>('button')!.click();
    expect(sent.map((s) => s.url)).toEqual(['/api/busy/D7/stop']);
    events.inject({ type: 'job', id: 'busy-D7', doc: 'D7', state: 'done' });
    expect(tracker.count).toBe(1);
  });

  it('a long command is no failure while the engine says it works on that drawing', async () => {
    vi.useFakeTimers();
    const { api } = await import('../../src/io/api');
    let working = true;
    let answer: (r: Response) => void = () => undefined;
    vi.stubGlobal('fetch', vi.fn((url: string, init: RequestInit) => (url === '/api/busy'
      ? Promise.resolve(jsonResponse(200, { items: working ? [{ id: 'D7' }] : [] }))
      : new Promise<Response>((ok, fail) => { answer = ok; init.signal?.addEventListener('abort', () => fail(new DOMException('aborted', 'AbortError'))); }))));
    const long = api.runCommand('D7', 'rebuild');
    await vi.advanceTimersByTimeAsync(95000);
    answer(jsonResponse(200, { active: false }));
    await expect(long).resolves.toEqual({ active: false });
    const lost = api.runCommand('D7', 'rebuild').catch((e: unknown) => e);
    working = false;
    await vi.advanceTimersByTimeAsync(31000);
    await settle();
    expect(await lost).toMatchObject({ status: 0, message: 'The engine did not answer in time' });
  });
});
