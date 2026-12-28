import type { CommandLineState } from '../../io/api';
import { commands } from '../commands';
import { registerInterceptor } from '../dialogs/intercept';
import { docStore } from '../doc-store';
import { stored } from '../dom';
import { t } from '../i18n';
import { toast } from '../toast';
import { RoutineDialog, type DialogPicture } from './routine-dialog';

interface WindowAsk { window: string; turn: number; on?: boolean }

const OTHER: Record<string, string> = { manual: 'help' };
const seen = new Map<string, number>();

const asked = (v: unknown): WindowAsk | null => {
  const a = v as Partial<WindowAsk> | null | undefined;
  return a && typeof a === 'object' && typeof a.window === 'string' && typeof a.turn === 'number' ? a as WindowAsk : null;
};

function isOn(id: string): boolean | null {
  if (id === 'toggle-ucs-icon') {
    try { return (JSON.parse(stored('formCAD.canvasView') ?? '{}') as { ucs?: boolean }).ucs !== false; } catch { return true; }
  }
  const cmd = commands.get(id);
  return cmd?.checked ? commands.checked(cmd) : null;
}

export function openAsked(doc: string, ask: WindowAsk): void {
  if ((seen.get(doc) ?? 0) >= ask.turn) return;
  seen.set(doc, ask.turn);
  const id = commands.get(ask.window) ? ask.window : OTHER[ask.window] ?? ask.window;
  if (ask.on !== undefined && isOn(id) === ask.on) return;
  if (!commands.run(id)) toast(t('This cannot be opened now.'), 'info');
}

let shown: RoutineDialog | null = null;

document.addEventListener('formcad:cmdline-applied', (e) => {
  const { doc, state } = (e as CustomEvent<{ doc: string; state: CommandLineState & { result?: unknown; dialog?: DialogPicture } }>).detail;
  if (doc !== docStore.activeId) return;
  if (state.dialog) {
    shown ??= new RoutineDialog();
    shown.show(doc, state.dialog);
  } else shown?.done(doc);
  const ask = asked(state.result);
  if (ask) openAsked(doc, ask);
});

registerInterceptor(['properties'], () => docStore.activeId !== null && commands.run('open-properties'));
registerInterceptor(['qselect'], () => docStore.activeId !== null && commands.run('open-quick-select'));
registerInterceptor(['dsettings', 'ds', 'se', 'ddrmodes'], () => commands.run('settings', { section: 'Snaps and Tracking' }));
registerInterceptor(['new'], () => commands.run('new'));
