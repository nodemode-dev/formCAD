type Py = {
  FS: {
    mkdirTree(p: string): void; mount(fs: unknown, o: object, p: string): void; filesystems: Record<string, unknown>;
    syncfs(populate: boolean, cb: (e: unknown) => void): void; writeFile(p: string, d: Uint8Array): void; readFile(p: string): Uint8Array;
    stat(p: string): { mtime: Date | number }; analyzePath(p: string): { exists: boolean };
  };
  loadPackage(names: string[], o?: object): Promise<void>;
  pyimport(name: string): any;
  unpackArchive(buf: ArrayBuffer, fmt: string, o?: object): void;
  runPython(code: string): unknown;
};

type Manifest = { pyodide: string; packages: string[]; wheels: string[]; ifc?: string[] };

const QUIET = 2000;
const LONGEST = 12000;

const [base, wants] = ((self as unknown as { name: string }).name || '/').split('#');
const post = (m: unknown, t: Transferable[] = []): void => (self as unknown as Worker).postMessage(m, t);
let py: Py;
let bridge: any;
const sockets = new Map<number, number>();
let syncTimer: ReturnType<typeof setTimeout> | undefined;
let saveTimer: ReturnType<typeof setTimeout> | undefined;
let unsavedSince = 0;
let saveCost = 0;
let storageSaid = '';

function toDisk(): Promise<void> {
  if (syncTimer) clearTimeout(syncTimer);
  syncTimer = undefined;
  return new Promise((ok) => py.FS.syncfs(false, (e) => {
    const said = e ? String((e as { message?: string }).message ?? e) : '';
    if (said !== storageSaid) { storageSaid = said; post({ t: 'storage', error: said }); }
    ok();
  }));
}

function persist(): void {
  if (syncTimer) clearTimeout(syncTimer);
  syncTimer = setTimeout(() => void toDisk(), 800);
}

async function autosave(): Promise<void> {
  if (saveTimer) clearTimeout(saveTimer);
  saveTimer = undefined;
  if (!bridge || !unsavedSince) return;
  const t0 = performance.now();
  const r = bridge.autosave();
  const out = r.toJs({ dict_converter: Object.fromEntries }) as { saved: number; dirty: number };
  r.destroy();
  saveCost = performance.now() - t0;
  unsavedSince = 0;
  if (out.dirty) changed();
  if (out.saved) { await toDisk(); post({ t: 'autosaved', count: out.saved }); }
}

function changed(): void {
  const now = performance.now();
  if (!unsavedSince) unsavedSince = now;
  if (saveTimer) clearTimeout(saveTimer);
  const quiet = Math.max(QUIET, saveCost * 10);
  const left = Math.max(LONGEST, saveCost * 40) - (now - unsavedSince);
  saveTimer = setTimeout(() => void autosave(), Math.max(50, Math.min(quiet, left)));
}

async function loadIfc(names: string[]): Promise<void> {
  try {
    const got = await Promise.all(names.map(async (w) => {
      const res = await fetch(`${base}wheels/ifc/${w}`);
      if (!res.ok) throw new Error(`${w}: ${res.status}`);
      return res.arrayBuffer();
    }));
    for (const b of got) py.unpackArchive(b, 'wheel');
    if (!py.pyimport('app.web.bim_inproc').warm()) console.warn('The IFC reader did not start.');
  } catch (e) { console.warn('The IFC reader could not be loaded.', e); }
}

async function boot(): Promise<void> {
  post({ t: 'progress', text: 'Loading the engine runtime' });
  const man = (await (await fetch(`${base}web-manifest.json`)).json()) as Manifest;
  const mod = await import(/* @vite-ignore */ `${base}pyodide/pyodide.mjs`);
  py = await mod.loadPyodide({ indexURL: `${base}pyodide/`, stdout: () => undefined, stderr: () => undefined }) as Py;
  post({ t: 'progress', text: 'Loading maths and geometry libraries' });
  await py.loadPackage(man.packages, { messageCallback: () => undefined, errorCallback: () => undefined });
  py.unpackArchive(await (await fetch(`${base}engine.zip`)).arrayBuffer(), 'zip', { extractDir: '/engine' });
  py.runPython('import sys; sys.path.insert(0, "/engine")');
  if (wants === 'ifc') await loadIfc(man.ifc ?? []);
  const mp = py.pyimport('micropip');
  await mp.install(man.wheels.map((w) => `${base}wheels/${w}`), { deps: false });
  for (const dir of ['/data', '/files']) {
    py.FS.mkdirTree(dir);
    py.FS.mount(py.FS.filesystems.IDBFS, {}, dir);
  }
  await new Promise<void>((ok) => py.FS.syncfs(true, () => ok()));
  post({ t: 'progress', text: 'Starting the engine' });
  bridge = py.pyimport('app.web.bridge').BRIDGE;
  const info = (await bridge.start('/data')).toJs({ dict_converter: Object.fromEntries });
  py.pyimport('app.web.reader').install();
  post({ t: 'ready', version: info.version });
}

async function request(m: { id: number; method: string; path: string; query: string; headers: string; body: ArrayBuffer | null }): Promise<void> {
  try {
    const r = await bridge.request(m.method, m.path, m.query, m.headers, new Uint8Array(m.body ?? new ArrayBuffer(0)));
    const [status, headers, body] = r.toJs() as [number, string, Uint8Array];
    r.destroy();
    const copy = body.slice();
    post({ t: 'res', id: m.id, status, headers, body: copy.buffer }, [copy.buffer]);
  } catch (e) {
    if (e instanceof WebAssembly.RuntimeError || /fatally failed/.test(String(e))) { post({ t: 'gone' }); return; }
    const body = new TextEncoder().encode(JSON.stringify({ detail: String(e) }));
    post({ t: 'res', id: m.id, status: 500, headers: '[["content-type","application/json"]]', body: body.buffer }, [body.buffer]);
  }
  if (m.method !== 'GET') { persist(); changed(); }
}

function stat(path: string): number {
  if (!py.FS.analyzePath(path).exists) return -1;
  const t = py.FS.stat(path).mtime;
  return typeof t === 'number' ? t : t.getTime();
}

self.onmessage = (ev: MessageEvent): void => {
  const m = ev.data;
  if (m.t === 'req') void request(m);
  else if (m.t === 'save-now') void autosave().then(() => toDisk()).then(() => post({ t: 'done', id: m.id }));
  else if (m.t === 'ws-open') {
    const sid = bridge.socket_open(m.path, m.query, (text: string) => post({ t: 'ws-msg', js: m.js, text }), (code: number) => { sockets.delete(m.js); post({ t: 'ws-close', js: m.js, code }); }) as number;
    sockets.set(m.js, sid);
  } else if (m.t === 'ws-send') {
    const sid = sockets.get(m.js);
    if (sid !== undefined) bridge.socket_send(sid, m.text);
  } else if (m.t === 'ws-close-req') {
    const sid = sockets.get(m.js);
    if (sid !== undefined) bridge.socket_close(sid);
  } else if (m.t === 'put') {
    py.FS.mkdirTree(m.path.slice(0, m.path.lastIndexOf('/')) || '/');
    py.FS.writeFile(m.path, new Uint8Array(m.bytes));
    persist();
    post({ t: 'done', id: m.id });
  } else if (m.t === 'stat') {
    if (m.mkdir) py.FS.mkdirTree(m.path.slice(0, m.path.lastIndexOf('/')) || '/');
    post({ t: 'done', id: m.id, mtime: stat(m.path) });
  }
  else if (m.t === 'get') {
    const data = stat(m.path) < 0 ? null : py.FS.readFile(m.path).slice();
    post({ t: 'done', id: m.id, bytes: data ? data.buffer : null }, data ? [data.buffer] : []);
  }
};

boot().catch((e) => post({ t: 'failed', error: String(e) }));
