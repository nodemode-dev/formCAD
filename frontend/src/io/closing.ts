const waiting = new Map<string, Set<AbortController>>();
const closed = new Set<string>();

const DOC = /\/api\/docs\/([^/?#]+)\/([^/?#]*)/;

const noDocument = (): Response => new Response(JSON.stringify({ detail: 'No such document.' }), { status: 404, headers: { 'Content-Type': 'application/json' } });

export function docClosed(id: string): void {
  closed.add(id);
  for (const c of waiting.get(id) ?? []) c.abort();
  waiting.delete(id);
}

export function docStays(id: string): void { closed.delete(id); }

const held = new Map<string, string>();

/** The document a refusal of the engine is about, when that document is busy and its work can be stopped. */
export const busyDoc = (message: string): string | undefined => held.get(message);

async function noteBusy(res: Response): Promise<Response> {
  const id = res.status === 423 ? res.headers.get('X-FormCAD-Busy') : null;
  if (!id) return res;
  try {
    const said = (await res.clone().json() as { detail?: unknown }).detail;
    if (held.size > 20) held.clear();
    if (typeof said === 'string') held.set(said, id);
  } catch { return res; }
  return res;
}

const AGAIN_MS = 500;

/** The browser holds few connections to the engine. A read of a busy drawing gives its connection back and asks again, so that Save and Stop get through. */
const reads = (url: string, init: RequestInit | undefined): boolean => (init?.method ?? 'GET').toUpperCase() === 'GET' || /\/read(\?|$)/.test(url);

const pause = (signal: AbortSignal): Promise<void> => new Promise((done, fail) => {
  const off = (): void => { window.clearTimeout(timer); fail(signal.reason instanceof Error ? signal.reason : new DOMException('aborted', 'AbortError')); };
  const timer = window.setTimeout(() => { signal.removeEventListener('abort', off); done(); }, AGAIN_MS);
  if (signal.aborted) off(); else signal.addEventListener('abort', off, { once: true });
});

export async function whileOpen(url: string, init: RequestInit | undefined, send: (init: RequestInit | undefined) => Promise<Response>): Promise<Response> {
  const hit = DOC.exec(url);
  if (!hit || hit[2] === 'close') return send(init);
  const id = decodeURIComponent(hit[1]);
  if (closed.has(id)) return noDocument();
  const stop = new AbortController();
  const outer = init?.signal;
  const pass = (): void => stop.abort(outer?.reason);
  if (outer?.aborted) pass(); else outer?.addEventListener('abort', pass, { once: true });
  const mine = waiting.get(id) ?? new Set<AbortController>();
  waiting.set(id, mine);
  mine.add(stop);
  try {
    if (!reads(url, init)) return await noteBusy(await send({ ...init, signal: stop.signal }));
    const headers = new Headers(init?.headers);
    headers.set('X-FormCAD-Comes-Back', '1');
    for (;;) {
      const res = await send({ ...init, headers, signal: stop.signal });
      if (res.status !== 423) return res;
      await pause(stop.signal);
    }
  } catch (e) {
    if (closed.has(id) && !outer?.aborted) return noDocument();
    throw e;
  } finally {
    mine.delete(stop);
    if (!mine.size && waiting.get(id) === mine) waiting.delete(id);
  }
}
