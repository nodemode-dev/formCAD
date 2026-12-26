import { onCapabilities } from '../app';
import { token } from '../io/api';
import { events } from '../io/events';
import { socketUrl, windowKey, windowKeyReady } from '../io/window-key';

let worker: Worker | null = null;
let tries = 0;
let running = false;

const headers = (): Record<string, string> => ({ 'X-FormCAD-Token': token(), 'X-FormCAD-Window-Key': windowKey() });

function stop(): void {
  worker?.terminate();
  worker = null;
  running = false;
}

function start(folder: string): void {
  if (worker) return;
  worker = new Worker(new URL('./kernel-worker.ts', import.meta.url), { type: 'module' });
  worker.onmessage = (e: MessageEvent<{ t: string }>): void => {
    if (e.data.t === 'ready') { tries = 0; running = true; return; }
    stop();
    if (++tries < 3) window.setTimeout(() => { void look(); }, 1000 * tries);
  };
  worker.onerror = () => { stop(); };
  worker.postMessage({ base: new URL(`/${folder}/`, location.href).href, socket: socketUrl(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/kernel/page/socket?token=${encodeURIComponent(token())}`) });
}

async function look(): Promise<void> {
  await windowKeyReady();
  const r = await fetch('/api/kernel/page/state', { headers: headers() }).catch(() => null);
  if (!r?.ok) return;
  const s = await r.json() as { wanted: boolean; asked: boolean; attached: boolean; folder: string };
  if (!s.wanted || !s.asked) return;
  if (running && !s.attached) stop();
  start(s.folder);
}

if (/\bFormCAD-Android\//.test(navigator.userAgent) || (window as unknown as { __FORMCAD_PAGE_KERNEL__?: boolean }).__FORMCAD_PAGE_KERNEL__) {
  onCapabilities(() => { void look(); });
  events.on('kernel', () => { void look(); });
}
