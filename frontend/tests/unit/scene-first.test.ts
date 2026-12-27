import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { sceneFirst } from '../../src/io/scene-first';

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); });

function engine(): { fetch: typeof fetch; asked: string[]; answer: (part: string, fail?: boolean) => void } {
  const asked: string[] = [];
  const open: Array<{ url: string; ok: (r: Response) => void; no: (e: Error) => void }> = [];
  const send = ((url: string) => new Promise<Response>((ok, no) => { asked.push(url); open.push({ url, ok, no }); })) as unknown as typeof fetch;
  return { fetch: sceneFirst(send), asked, answer: (part, fail) => { const o = open.find((x) => x.url.includes(part))!; if (fail) o.no(new Error('gone')); else o.ok(new Response('{}')); } };
}

const later = (ms: number): Promise<unknown> => vi.advanceTimersByTimeAsync(ms);

it('the other reads of an opening drawing leave after its scene, whoever asked first', async () => {
  const e = engine();
  const layers = e.fetch('/api/docs/D1/layers');
  void e.fetch('/api/docs/D1/display');
  void e.fetch('/api/docs/D1/cam/machines');
  void e.fetch('/api/sysvars?doc=D1');
  void e.fetch('/api/docs/D1/command', { method: 'POST' });
  await later(900);
  expect(e.asked).toEqual(['/api/docs/D1/display', '/api/sysvars?doc=D1', '/api/docs/D1/command']);
  e.answer('display');
  await later(0);
  expect(e.asked.slice(3)).toEqual(['/api/docs/D1/layers', '/api/docs/D1/cam/machines']);
  e.answer('layers');
  expect((await layers).ok).toBe(true);
  void e.fetch('/api/docs/D1/display?since=3');
  void e.fetch('/api/docs/D1/selection');
  await later(0);
  expect(e.asked.slice(5)).toEqual(['/api/docs/D1/display?since=3', '/api/docs/D1/selection']);
});

it('no read waits for a scene that nobody asks for, that fails or that takes very long', async () => {
  const e = engine();
  void e.fetch('/api/docs/D2/layers');
  await later(80);
  expect(e.asked).toEqual(['/api/docs/D2/layers']);
  void e.fetch('/api/docs/D3/layers');
  const gone = e.fetch('/api/docs/D3/display').catch((x: Error) => x.message);
  await later(500);
  e.answer('D3/display', true);
  expect(await gone).toBe('gone');
  await later(0);
  expect(e.asked).toContain('/api/docs/D3/layers');
  void e.fetch('/api/docs/D4/display');
  void e.fetch('/api/docs/D4/layers');
  await later(8100);
  expect(e.asked).toContain('/api/docs/D4/layers');
});
