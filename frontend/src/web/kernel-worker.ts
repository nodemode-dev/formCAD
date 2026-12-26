export {};
type Py = {
  FS: {
    mkdirTree(p: string): void; writeFile(p: string, d: Uint8Array): void; readFile(p: string): Uint8Array;
    stat(p: string): { mtime: Date | number; size: number }; analyzePath(p: string): { exists: boolean }; unlink(p: string): void;
  };
  loadPackage(names: string[], o?: object): Promise<void>;
  unpackArchive(buf: ArrayBuffer, fmt: string, o?: object): void;
  runPython(code: string): any;
};
type Manifest = { packages: string[]; wheels: string[] };
type Job = { id: string; method: string; params: unknown; files: Array<{ name: string; size: number }> };

const START = `
import sys, json
sys.path[:0] = ["/kernel", "/engine"]
from app.web.kernel_inproc import collections_module
collections_module()
import formcad_kernel
formcad_kernel.load_operations()
def formcad_answer(method, params):
    handler = formcad_kernel.METHODS.get(method)
    if handler is None:
        return json.dumps({"error": "Unknown method %s." % method})
    try:
        return json.dumps({"result": handler(json.loads(params))})
    except Exception as err:
        return json.dumps({"error": str(err) or type(err).__name__})
formcad_answer
`;

const PIECE = 1 << 20;

let py: Py;

async function got(url: string): Promise<ArrayBuffer> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url.split('/').pop()}: ${r.status}`);
  return r.arrayBuffer();
}

async function boot(base: string): Promise<(method: string, params: string) => string> {
  const man = JSON.parse(new TextDecoder().decode(await got(`${base}kernel-manifest.json`))) as Manifest;
  if (typeof WebAssembly !== 'object') throw new Error('This device has no WebAssembly.');
  for (const f of ['pyodide.asm.wasm', 'python_stdlib.zip']) await got(`${base}pyodide/${f}`);
  const mod = await import(/* @vite-ignore */ `${base}pyodide/pyodide.mjs`);
  py = await mod.loadPyodide({ indexURL: `${base}pyodide/`, stdout: () => undefined, stderr: () => undefined }) as Py;
  await py.loadPackage(man.packages, { messageCallback: () => undefined, errorCallback: () => undefined });
  for (const w of man.wheels) py.unpackArchive(await got(`${base}wheels/${w}`), 'wheel');
  py.unpackArchive(await got(`${base}kernel.zip`), 'zip', { extractDir: '/' });
  return py.runPython(START) as (method: string, params: string) => string;
}

const stamp = (p: string): string => {
  if (!py.FS.analyzePath(p).exists) return '';
  const s = py.FS.stat(p);
  return `${Number(s.mtime)}:${s.size}`;
};

class Line {
  private readonly inbox: Array<string | ArrayBuffer> = [];
  private wake: (() => void) | null = null;
  private shut = false;

  constructor(readonly ws: WebSocket) {
    ws.binaryType = 'arraybuffer';
    ws.onmessage = (e: MessageEvent<string | ArrayBuffer>) => { this.inbox.push(e.data); this.wake?.(); };
    ws.onclose = () => { this.shut = true; this.wake?.(); };
  }

  async next(): Promise<string | ArrayBuffer | null> {
    while (!this.inbox.length) {
      if (this.shut) return null;
      await new Promise<void>((ok) => { this.wake = ok; });
      this.wake = null;
    }
    return this.inbox.shift() as string | ArrayBuffer;
  }

  send(d: string | ArrayBuffer): void { this.ws.send(d); }
}

async function serve(line: Line, job: Job, run: (method: string, params: string) => string): Promise<void> {
  const files = job.files.map((f, n) => ({ ...f, n, at: `/carried/${job.id}/${n}/${f.name}`, was: '' }));
  for (const f of files) {
    py.FS.mkdirTree(f.at.slice(0, f.at.lastIndexOf('/')));
    if (f.size >= 0) {
      const whole = new Uint8Array(f.size);
      for (let at = 0; at < f.size;) {
        const piece = new Uint8Array(await line.next() as ArrayBuffer);
        whole.set(piece, at);
        at += piece.length;
      }
      py.FS.writeFile(f.at, whole);
    }
    f.was = stamp(f.at);
  }
  const out = run(job.method, JSON.stringify(job.params));
  for (const f of files) {
    if (!py.FS.analyzePath(f.at).exists) continue;
    if (stamp(f.at) !== f.was) {
      const data = py.FS.readFile(f.at);
      line.send(JSON.stringify({ id: job.id, file: f.n, size: data.length }));
      for (let at = 0; at < data.length; at += PIECE) line.send(data.slice(at, at + PIECE).buffer);
    }
    py.FS.unlink(f.at);
  }
  line.send(`{"id":${JSON.stringify(job.id)},${out.slice(1)}`);
}

async function open(url: string): Promise<Line> {
  const ws = new WebSocket(url);
  await new Promise<void>((ok, no) => { ws.onopen = () => ok(); ws.onerror = () => no(new Error('The engine did not answer.')); });
  return new Line(ws);
}

self.onmessage = async (ev: MessageEvent): Promise<void> => {
  const m = ev.data as { base: string; socket: string };
  let line: Line | null = null;
  try {
    const run = await boot(m.base);
    line = await open(m.socket);
    line.send('{}');
    postMessage({ t: 'ready' });
    for (let said = await line.next(); typeof said === 'string'; said = await line.next()) await serve(line, JSON.parse(said) as Job, run);
    postMessage({ t: 'gone' });
  } catch (e) {
    const said = String((e as Error).message ?? e);
    if (line) line.ws.close();
    else await open(m.socket).then((l) => { l.send(JSON.stringify({ trouble: said })); return Promise.race([l.next(), new Promise((ok) => { setTimeout(ok, 5000); })]); }).catch(() => undefined);
    postMessage({ t: 'broken', error: said });
  }
};
