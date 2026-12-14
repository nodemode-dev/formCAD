import '../styles/web.css';

export const WEB = import.meta.env.VITE_FORMCAD_WEB === '1';

type Pending = { ok: (v: any) => void };
type Save = { path: string; mtime: number; handle: any; name: string };

let worker: Worker | null = null;
let seq = 1;
const waiting = new Map<number, Pending>();
const saves: Save[] = [];
let readyResolve: () => void = () => undefined;
const ready = new Promise<void>((ok) => { readyResolve = ok; });
const nativeFetch = window.fetch.bind(window);
const NativeSocket = window.WebSocket;

function call<T>(msg: Record<string, unknown>, transfer: Transferable[] = []): Promise<T> {
  const id = seq++;
  return new Promise<T>((ok) => { waiting.set(id, { ok }); worker!.postMessage({ ...msg, id }, transfer); });
}

function apiPath(input: RequestInfo | URL): URL | null {
  const raw = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
  const u = new URL(raw, location.href);
  return u.origin === location.origin && (u.pathname === '/api' || u.pathname.startsWith('/api/')) ? u : null;
}

async function engineFetch(u: URL, init: RequestInit | undefined, req: Request | null): Promise<Response> {
  await ready;
  const method = (init?.method ?? req?.method ?? 'GET').toUpperCase();
  const h = new Headers(init?.headers ?? req?.headers);
  const headers = JSON.stringify(Object.fromEntries(h.entries()));
  let body: ArrayBuffer | null = null;
  if (init?.body !== undefined && init.body !== null) body = await new Response(init.body as BodyInit).arrayBuffer();
  else if (req && method !== 'GET' && method !== 'HEAD') body = await req.arrayBuffer();
  const r = await call<{ status: number; headers: string; body: ArrayBuffer }>({ t: 'req', method, path: u.pathname, query: u.search.slice(1), headers, body }, body ? [body] : []);
  void flushSaves();
  return new Response(r.status === 204 || r.status === 304 ? null : r.body, { status: r.status, headers: JSON.parse(r.headers) as [string, string][] });
}

class EngineSocket extends EventTarget {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSING = 2;
  static readonly CLOSED = 3;
  readonly js = seq++;
  readyState = 0;
  binaryType: BinaryType = 'blob';
  readonly protocol = '';
  readonly extensions = '';
  onopen: ((e: Event) => void) | null = null;
  onmessage: ((e: MessageEvent) => void) | null = null;
  onclose: ((e: CloseEvent) => void) | null = null;
  onerror: ((e: Event) => void) | null = null;

  constructor(readonly url: string) {
    super();
    const u = new URL(url);
    sockets.set(this.js, this);
    void ready.then(() => {
      if (this.readyState !== 0) return;
      worker!.postMessage({ t: 'ws-open', js: this.js, path: u.pathname, query: u.search.slice(1) });
      this.readyState = 1;
      this.fire(new Event('open'));
    });
  }

  fire(e: Event): void {
    this.dispatchEvent(e);
    const h = (this as unknown as Record<string, ((e: Event) => void) | null>)[`on${e.type}`];
    if (h) h(e);
  }

  send(text: string): void {
    if (this.readyState === 1) worker!.postMessage({ t: 'ws-send', js: this.js, text });
  }

  close(): void {
    if (this.readyState >= 2) return;
    this.readyState = 2;
    worker?.postMessage({ t: 'ws-close-req', js: this.js });
  }

  closed(code: number): void {
    if (this.readyState === 3) return;
    this.readyState = 3;
    sockets.delete(this.js);
    this.fire(new CloseEvent('close', { code, wasClean: code === 1000 }));
  }
}

const sockets = new Map<number, EngineSocket>();

function install(): void {
  window.fetch = ((input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const u = apiPath(input);
    if (!u) return nativeFetch(input, init);
    return engineFetch(u, init, input instanceof Request ? input : null);
  }) as typeof window.fetch;
  const Shim = function (this: unknown, url: string | URL, protocols?: string | string[]) {
    const u = new URL(String(url), location.href);
    if (u.host === location.host && u.pathname.startsWith('/api/')) return new EngineSocket(u.href);
    return new NativeSocket(url, protocols);
  } as unknown as typeof WebSocket;
  Object.assign(Shim, { CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3 });
  window.WebSocket = Shim;
}

function bootScreen(): { set: (s: string) => void; done: () => void; fail: (s: string) => void } {
  const el = document.createElement('div');
  el.className = 'web-boot';
  const title = document.createElement('strong');
  title.textContent = 'Starting formCAD in your browser';
  const line = document.createElement('span');
  line.textContent = 'Your files stay on this computer.';
  el.append(title, line);
  document.body.appendChild(el);
  return { set: (s) => { line.textContent = s; }, done: () => el.remove(), fail: (s) => { title.textContent = 'formCAD could not start'; line.textContent = s; } };
}

function start(): void {
  install();
  const screen = bootScreen();
  worker = new Worker(new URL('./engine-worker.ts', import.meta.url), { type: 'module', name: new URL(import.meta.env.BASE_URL, location.href).href });
  worker.onmessage = (ev: MessageEvent): void => {
    const m = ev.data;
    if (m.t === 'res' || m.t === 'done') {
      const p = waiting.get(m.id);
      waiting.delete(m.id);
      p?.ok(m);
    } else if (m.t === 'ws-msg') sockets.get(m.js)?.fire(new MessageEvent('message', { data: m.text }));
    else if (m.t === 'ws-close') sockets.get(m.js)?.closed(m.code);
    else if (m.t === 'progress') screen.set(m.text);
    else if (m.t === 'ready') { screen.done(); readyResolve(); }
    else if (m.t === 'failed') screen.fail(m.error);
  };
}

const safe = (name: string): string => name.replace(/[\\/:*?"<>|]+/g, '_').slice(0, 120) || 'file';

export async function openLocal(extensions: string[]): Promise<string | null> {
  const picker = (window as any).showOpenFilePicker;
  let file: File | null = null;
  if (typeof picker === 'function') {
    try {
      const [h] = await picker({ multiple: false, types: extensions.length ? [{ description: 'Files', accept: { 'application/octet-stream': extensions.map((e) => `.${e}`) } }] : undefined });
      file = await h.getFile();
    } catch { return null; }
  } else {
    file = await new Promise<File | null>((ok) => {
      const input = document.createElement('input');
      input.type = 'file';
      if (extensions.length) input.accept = extensions.map((e) => `.${e}`).join(',');
      input.onchange = () => ok(input.files?.[0] ?? null);
      input.oncancel = () => ok(null);
      input.click();
    });
  }
  if (!file) return null;
  await ready;
  const path = `/files/opened/${Date.now().toString(36)}/${safe(file.name)}`;
  const bytes = await file.arrayBuffer();
  await call({ t: 'put', path, bytes }, [bytes]);
  return path;
}

export async function saveLocal(suggested: string, extensions: string[]): Promise<string | null> {
  const name = safe(suggested.split(/[\\/]/).pop() || `untitled${extensions[0] ? `.${extensions[0]}` : ''}`);
  let handle: any = null;
  const picker = (window as any).showSaveFilePicker;
  if (typeof picker === 'function') {
    try {
      handle = await picker({ suggestedName: name, types: extensions.length ? [{ description: 'Files', accept: { 'application/octet-stream': extensions.map((e) => `.${e}`) } }] : undefined });
    } catch { return null; }
  }
  await ready;
  const final = handle?.name ? safe(handle.name) : name;
  const path = `/files/saved/${Date.now().toString(36)}/${final}`;
  const st = await call<{ mtime: number }>({ t: 'stat', path, mkdir: true });
  saves.push({ path, mtime: st.mtime, handle, name: final });
  return path;
}

async function flushSaves(): Promise<void> {
  for (const s of [...saves]) {
    const st = await call<{ mtime: number }>({ t: 'stat', path: s.path });
    if (st.mtime < 0 || st.mtime === s.mtime) continue;
    saves.splice(saves.indexOf(s), 1);
    const got = await call<{ bytes: ArrayBuffer | null }>({ t: 'get', path: s.path });
    if (!got.bytes) continue;
    if (s.handle) {
      const w = await s.handle.createWritable();
      await w.write(got.bytes);
      await w.close();
    } else {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([got.bytes]));
      a.download = s.name;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    }
  }
}

if (WEB) start();
