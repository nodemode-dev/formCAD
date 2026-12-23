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
    return await send({ ...init, signal: stop.signal });
  } catch (e) {
    if (closed.has(id) && !outer?.aborted) return noDocument();
    throw e;
  } finally {
    mine.delete(stop);
    if (!mine.size && waiting.get(id) === mine) waiting.delete(id);
  }
}
