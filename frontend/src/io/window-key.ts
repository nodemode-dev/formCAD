import { WEB } from '../web/host';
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
