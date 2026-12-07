import type { ConsentChoice, ConsentRequest } from '../dock/adapter';
import { ApiError, token } from './api';

export type AgentsChoice = 'ask' | 'allowed' | 'blocked';
export type AgentsProfile = 'standard' | 'full' | 'restricted';
export type AgentsHeadless = 'allow' | 'refuse';

export interface AgentsState {
  choice: AgentsChoice;
  changedOutside: boolean;
  profile: AgentsProfile;
  headless: AgentsHeadless;
  requests?: ConsentRequest[];
}

export type AgentsPatch = Partial<Pick<AgentsState, 'choice' | 'profile' | 'headless'>>;

const BASE = '/api/automation/agents';
const KEY_STORE = 'formcad.windowKey';
const TIMEOUT_MS = 30000;
let windowKey: string | null = null;
let claiming: Promise<string | null> | null = null;

function storedKey(): string | null {
  try { return sessionStorage.getItem(KEY_STORE); } catch { return null; }
}

async function send<T>(method: string, path: string, body?: unknown, key?: string | null): Promise<T> {
  const headers: Record<string, string> = {};
  const tok = token();
  if (tok) headers['X-FormCAD-Token'] = tok;
  if (key) headers['X-FormCAD-Window'] = key;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const ctl = new AbortController();
  const timer = window.setTimeout(() => ctl.abort(), TIMEOUT_MS);
  let res: Response;
  try {
    res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), signal: ctl.signal });
  } catch (e) {
    throw new ApiError(0, e instanceof DOMException && e.name === 'AbortError' ? 'The engine did not answer in time' : 'The engine is not reachable');
  } finally {
    window.clearTimeout(timer);
  }
  if (!res.ok) {
    let message = res.statusText || `Request failed (${res.status})`;
    try {
      const data = await res.json() as { detail?: unknown };
      if (typeof data.detail === 'string') message = data.detail;
    } catch {
      message = res.statusText || message;
    }
    throw new ApiError(res.status, message);
  }
  return await res.json() as T;
}

async function claim(): Promise<string | null> {
  try {
    const got = await send<{ key: string }>('POST', `${BASE}/window-key`, {});
    try { sessionStorage.setItem(KEY_STORE, got.key); } catch { /* the key still lives in memory */ }
    return got.key;
  } catch (err) {
    if (err instanceof ApiError && err.status === 409) return null;
    throw err;
  }
}

async function key(): Promise<string | null> {
  if (windowKey) return windowKey;
  windowKey = storedKey();
  if (windowKey) return windowKey;
  claiming ??= claim().finally(() => { claiming = null; });
  windowKey = await claiming;
  return windowKey;
}

function forgetKey(): void {
  windowKey = null;
  try { sessionStorage.removeItem(KEY_STORE); } catch { /* nothing kept */ }
}

async function asWindow<T>(run: (k: string | null) => Promise<T>, stale: (out: T) => boolean): Promise<T> {
  const held = await key();
  try {
    const out = await run(held);
    if (!held || !stale(out)) return out;
  } catch (err) {
    if (!held || !(err instanceof ApiError && err.status === 403)) throw err;
  }
  forgetKey();
  return run(await key());
}

export const agentsApi = {
  get: (): Promise<AgentsState> => asWindow((k) => send<AgentsState>('GET', BASE, undefined, k), (out) => out.requests === undefined),
  set: (patch: AgentsPatch): Promise<AgentsState> => asWindow((k) => send<AgentsState>('PUT', BASE, patch, k), () => false),
  answer: async (id: string, answer: ConsentChoice): Promise<void> => {
    try {
      await asWindow((k) => send('POST', `${BASE}/consent/${encodeURIComponent(id)}`, { answer }, k), () => false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) return;
      throw err;
    }
  },
};
