import { onShellMounted } from '../app';
import { t } from './i18n';
import { toast } from './toast';

export interface EntryStatus { outcome: string; appimage: boolean; enabled: boolean; path: string }

let known: EntryStatus | null = null;
const watchers = new Set<(s: EntryStatus) => void>();

const inShell = (): boolean => '__TAURI_INTERNALS__' in window;

async function call(cmd: string, args?: Record<string, unknown>): Promise<EntryStatus> {
  const core = await import('@tauri-apps/api/core');
  return core.invoke<EntryStatus>(cmd, args);
}

function note(s: EntryStatus): EntryStatus {
  known = s;
  for (const w of watchers) w(s);
  return s;
}

export const desktopEntry = (): EntryStatus | null => known;

export function onDesktopEntry(fn: (s: EntryStatus) => void): void {
  watchers.add(fn);
  if (known) fn(known);
}

export async function setDesktopEntry(on: boolean): Promise<EntryStatus | null> {
  if (!inShell()) return null;
  try { return note(await call('desktop_entry_set', { on })); } catch { return known; }
}

async function check(): Promise<void> {
  if (!inShell()) return;
  let s: EntryStatus;
  try { s = note(await call('desktop_entry_status')); } catch { return; }
  if (s.outcome !== 'added') return;
  toast(t('FormCAD was added to your applications menu. You can remove it now or turn this off at any time in Settings.'), 'info', {
    ms: 0,
    actions: [{ label: t('Remove'), run: () => { void setDesktopEntry(false); } }],
  });
}

onShellMounted(() => { void check(); });
