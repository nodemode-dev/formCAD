import { onShellMounted } from '../app';
import { commands } from '../ui/commands';
import { docStore } from '../ui/doc-store';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import '../web/kernel-page';

interface Host {
  save(token: string, path: string, name: string, mime: string): void;
  share(token: string, path: string, name: string, mime: string): void;
}

const host = (): Host | null => (window as unknown as { FormcadAndroid?: Host }).FormcadAndroid ?? null;
const waiting = new Map<string, (label: string) => void>();
let serial = 0;

(window as unknown as { __formcadAndroidDone?: (token: string, label: string) => void }).__formcadAndroidDone = (token, label) => {
  const done = waiting.get(token);
  waiting.delete(token);
  done?.(label);
};

const MIME: Record<string, string> = {
  dxf: 'image/vnd.dxf', dwg: 'image/vnd.dwg', svg: 'image/svg+xml', pdf: 'application/pdf', png: 'image/png',
  stl: 'model/stl', obj: 'model/obj', step: 'model/step', stp: 'model/step', '3mf': 'model/3mf',
};

const mimeOf = (name: string): string => MIME[name.split('.').pop()?.toLowerCase() ?? ''] ?? 'application/octet-stream';

function hand(kind: 'save' | 'share', path: string): Promise<string> {
  const h = host();
  if (!h) return Promise.resolve('');
  const token = `a${++serial}`;
  const name = path.split(/[\\/]/).pop() ?? 'drawing';
  return new Promise((resolve) => {
    waiting.set(token, resolve);
    h[kind](token, path, name, mimeOf(name));
  });
}

export const onAndroidShell = (): boolean => host() !== null;

export async function saveToDevice(path: string): Promise<void> {
  const label = await hand('save', path);
  if (label) toast(t('Saved a copy as {name}.').replace('{name}', label));
}

export async function shareFile(path: string): Promise<void> {
  await hand('share', path);
}

onShellMounted(() => {
  if (!onAndroidShell()) return;
  const saved = (): string | null => docStore.current()?.path || null;
  commands.add(
    {
      id: 'android-save-copy',
      label: 'Save a Copy to the Device...',
      group: 'File',
      description: 'Copy the saved drawing out of FormCAD to a folder or cloud drive through Android\'s own save sheet.',
      enabled: () => !!saved(),
      run: () => { const p = saved(); if (p) void saveToDevice(p); },
    },
    {
      id: 'android-share',
      label: 'Share...',
      group: 'File',
      description: 'Send the saved drawing to another app through Android\'s share sheet.',
      enabled: () => !!saved(),
      run: () => { const p = saved(); if (p) void shareFile(p); },
    },
  );
});
