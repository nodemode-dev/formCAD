import { WEB, webEngineGone } from '../web/host';
import { adoptToken, token } from './api';
import { whileOpen } from './closing';

const HEADER = 'X-FormCAD-Window-Key';
const STORE = 'formcad.windowKey';
const HANDOVER = 'formcad.windowHandover';
const WATCH_MS = 1500;
const PATIENCE_MS = 600;
const inPage = typeof window !== 'undefined' && typeof window.fetch === 'function';
const plain: typeof fetch = inPage ? window.fetch.bind(window) : (...args: Parameters<typeof fetch>) => fetch(...args);

let key = '';

function kept(): string {
  try { return sessionStorage.getItem(STORE) ?? ''; } catch { return ''; }
}

function keep(value: string): void {
  try { sessionStorage.setItem(STORE, value); } catch { return; }
}

function tokenHeaders(): Record<string, string> {
  const tok = token();
  return tok ? { 'X-FormCAD-Token': tok } : {};
}

async function works(value: string): Promise<boolean> {
  try {
    const res = await plain('/api/window/key', { headers: { ...tokenHeaders(), [HEADER]: value } });
    return res.ok && ((await res.json()) as { held?: unknown }).held === true;
  } catch { return false; }
}

async function load(): Promise<void> {
  const holder = window as unknown as { __FORMCAD_WINDOW_KEY?: unknown };
  const given = holder.__FORMCAD_WINDOW_KEY;
  delete holder.__FORMCAD_WINDOW_KEY;
  if (typeof given === 'string' && given) { key = given; return; }
  const before = kept();
  if (before && await works(before)) { key = before; return; }
  for (let tries = 0; tries < 3; tries += 1) {
    const got = await claim();
    if (got.key) { key = got.key; return; }
    refused = got.detail;
    if (!got.wait) {
      if (got.wait === 0) { watching = true; window.setTimeout(watch, WATCH_MS); }
      return;
    }
    await new Promise((done) => { window.setTimeout(done, got.wait! * 1000 + 100); });
  }
}

export type Renewal = 'none' | 'same' | 'new';

let away = false;

/** While the engine is gone nothing may change, so a change is refused here before it leaves the page. */
export function engineAway(on: boolean): void { away = on; }

/** After the connection broke: whether the engine answers, and whether it is another one, which needs a new token and key. */
export async function renewKey(): Promise<Renewal> {
  if (WEB) return webEngineGone() ? 'none' : 'same';
  const ctl = new AbortController();
  let timer = window.setTimeout(() => ctl.abort(), 2500);
  try {
    const res = await plain('/api/window/key', { headers: { ...tokenHeaders(), ...(key ? { [HEADER]: key } : {}) }, signal: ctl.signal });
    if (res.ok) {
      const said = await res.json().catch(() => null) as { held?: unknown; packaged?: unknown } | null;
      if (!said || said.packaged === true && said.held !== true) return 'none';
      if (said.held === true) return 'same';
    } else {
      if (res.status !== 401) return 'none';
      // Another engine is there. It gives its page once, so a slow answer is waited for and not thrown away.
      window.clearTimeout(timer);
      timer = window.setTimeout(() => ctl.abort(), 60000);
      const page = new DOMParser().parseFromString(await (await plain('/', { cache: 'no-store', signal: ctl.signal })).text(), 'text/html');
      const served = page.querySelector<HTMLMetaElement>('meta[name="formcad-token"]')?.content;
      if (!served) return 'none';
      adoptToken(served);
    }
    const got = await claim();
    if (!got.key) return 'none';
    key = got.key;
    return 'new';
  } catch { return 'none'; } finally { window.clearTimeout(timer); }
}

interface Claim { key: string; detail: string; wait: number | null }

async function claim(): Promise<Claim> {
  try {
    const hand = heirloom();
    const res = await plain('/api/window/key', { method: 'POST', headers: { ...tokenHeaders(), ...(hand ? { 'X-FormCAD-Handover': hand } : {}) } });
    const body = await res.json().catch(() => ({})) as { key?: unknown; handover?: unknown; token?: unknown; detail?: unknown; wait?: unknown };
    if (res.ok && typeof body.key === 'string' && body.key) {
      keep(body.key);
      if (typeof body.handover === 'string') bequeath(body.handover);
      if (typeof body.token === 'string') adoptToken(body.token);
      return { key: body.key, detail: '', wait: null };
    }
    const said = (res.status === 409 || res.status === 401) && typeof body.detail === 'string' ? body.detail : '';
    return { key: '', detail: said, wait: typeof body.wait === 'number' ? body.wait : null };
  } catch { return { key: '', detail: '', wait: null }; }
}

function heirloom(): string {
  try { return localStorage.getItem(HANDOVER) ?? ''; } catch { return ''; }
}

function bequeath(value: string): void {
  try { localStorage.setItem(HANDOVER, value); } catch { return; }
}

async function watch(): Promise<void> {
  if (!document.hidden && (await claim()).key) { location.reload(); return; }
  window.setTimeout(watch, WATCH_MS);
}

let refused = '';
let watching = false;

const ready: Promise<void> = inPage ? load() : Promise.resolve();

function ours(input: RequestInfo | URL): boolean {
  const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
  try { return new URL(url, location.href).origin === location.origin; } catch { return false; }
}

if (inPage) {
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    if (!ours(input)) return plain(input, init);
    await ready;
    if (away && (init?.method ?? (input instanceof Request ? input.method : 'GET')).toUpperCase() !== 'GET') throw new TypeError('The engine is not reachable');
    const send = (more: RequestInit | undefined): Promise<Response> => {
      if (!key) return plain(input, more);
      const headers = new Headers(more?.headers ?? (input instanceof Request ? input.headers : undefined));
      headers.set(HEADER, key);
      return plain(input, { ...more, headers });
    };
    return input instanceof Request ? send(init) : whileOpen(String(input), init, send);
  };
}

export const windowKeyReady = (): Promise<void> => ready;

export type Lock = '' | 'soon' | 'tab' | 'elsewhere';

/** Why this page cannot start the app: another tab has it, that tab closed just now, or it is open in another browser. */
export async function windowLock(): Promise<Lock> {
  if (WEB) return '';
  const late = (ms: number): Promise<boolean> => Promise.race([ready.then(() => false), new Promise<boolean>((done) => { window.setTimeout(() => done(true), ms); })]);
  if (await late(PATIENCE_MS)) {
    if (refused) return 'soon';
    await late(PATIENCE_MS * 4);
  }
  return !refused || key ? '' : watching ? 'tab' : 'elsewhere';
}

export const windowKey = (): string => key;

export function socketUrl(url: string): string {
  if (!key) return url;
  return url + (url.includes('?') ? '&' : '?') + 'key=' + encodeURIComponent(key);
}
