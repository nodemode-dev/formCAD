import { onCapabilities } from '../app';
import { token } from '../io/api';
import { events } from '../io/events';
import { socketUrl, windowKey, windowKeyReady } from '../io/window-key';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';

let worker: Worker | null = null;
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
    if (e.data.t === 'ready') { running = true; return; }
    stop();
    window.setTimeout(() => { void look(); }, 1000);
  };
  worker.onerror = () => { stop(); window.setTimeout(() => { void look(); }, 1000); };
  worker.postMessage({ base: new URL(`/${folder}/`, location.href).href, socket: socketUrl(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/kernel/page/socket?token=${encodeURIComponent(token())}`) });
}

async function look(): Promise<void> {
  await windowKeyReady();
  const r = await fetch('/api/kernel/page/state', { headers: headers() }).catch(() => null);
  if (!r?.ok) return;
  const s = await r.json() as { wanted: boolean; asked: boolean; attached: boolean; folder: string };
  if (!s.wanted || !s.asked) return;
  if (running && !s.attached) stop();
  if (worker) return;
  const go = await fetch('/api/kernel/page/begin', { method: 'POST', headers: headers() }).then((b) => b.json() as Promise<{ go: boolean }>).catch(() => ({ go: false }));
  if (!go.go) return;
  toast(t('3D modeling starts on this device. That can take half a minute.'));
  start(s.folder);
}

if (/\bFormCAD-Android\//.test(navigator.userAgent) || (window as unknown as { __FORMCAD_PAGE_KERNEL__?: boolean }).__FORMCAD_PAGE_KERNEL__) {
  onCapabilities(() => { void look(); });
  events.on('kernel', () => { void look(); });
}
