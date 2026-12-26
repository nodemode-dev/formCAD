/** A drawing that opens is asked for some thirty things at once, over few connections and one lock. What a person waits
 * for is the drawing itself, so the other reads of a document stay back until its first scene has come. */

const DOC = /^(?:https?:\/\/[^/]+)?\/api\/docs\/([^/?#]+)\/([^/?#]+)/;
const NO_SCENE_MS = 60;
const PATIENCE_MS = 8000;

interface Gate { open: Promise<void>; release: () => void; timer: ReturnType<typeof setTimeout> }

export function sceneFirst(send: typeof fetch): typeof fetch {
  const gates = new Map<string, Gate>();
  const seen = new Set<string>();

  const gateOf = (id: string): Gate => {
    let g = gates.get(id);
    if (g) return g;
    let done = (): void => undefined;
    const open = new Promise<void>((r) => { done = r; });
    const release = (): void => {
      window.clearTimeout(gates.get(id)?.timer);
      gates.delete(id);
      seen.add(id);
      done();
    };
    g = { open, release, timer: window.setTimeout(release, NO_SCENE_MS) as unknown as Gate['timer'] };
    gates.set(id, g);
    return g;
  };

  return async (input, init) => {
    const hit = typeof input === 'string' && (init?.method ?? 'GET').toUpperCase() === 'GET' ? DOC.exec(input) : null;
    if (!hit || seen.has(hit[1])) return send(input, init);
    const gate = gateOf(hit[1]);
    if (hit[2] !== 'display') {
      await gate.open;
      return send(input, init);
    }
    window.clearTimeout(gate.timer);
    gate.timer = window.setTimeout(gate.release, PATIENCE_MS) as unknown as Gate['timer'];
    try {
      return await send(input, init);
    } finally {
      gate.release();
    }
  };
}
