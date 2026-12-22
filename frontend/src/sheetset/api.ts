import { api, call } from '../io/api';
import { failure } from '../ui/dialogs/engine';
import { docStore } from '../ui/doc-store';
import { toast } from '../ui/toast';

export interface SheetRow {
  id: string; group: string; number: string; title: string; file: string; layout: string; publish: boolean;
  props: Record<string, string>; index: number; found: boolean; full: string; doc: string;
}
export interface SheetSet {
  path: string; id: string; rev: number; name: string; description: string; props: Record<string, string>;
  groups: Array<{ id: string; name: string }>; sheets: SheetRow[];
}
export interface SetProblem { kind: string; sheet: string; number: string; file: string; text: string }
export interface Published { path: string; pages: number; sheets: number; notes: string[] }
export interface Packed { path: string; files: number; missing: Array<{ what: string; path: string }>; unsaved: string[]; clashes: string[] }

export const sets = {
  known: (doc: string | null): Promise<{ recent: string[]; here: string }> => call('GET', `/api/sheetsets${doc ? `?doc=${encodeURIComponent(doc)}` : ''}`),
  act: <T = SheetSet>(path: string, action: string, args: Record<string, unknown> = {}): Promise<T> => call('POST', '/api/sheetsets', { path, action, args }),
  layouts: (path: string): Promise<{ layouts: string[] }> => call('POST', '/api/sheetsets/layouts', { path }),
  publish: (path: string, out: string, sheets: string[] | null, index: boolean): Promise<Published> => call('POST', '/api/sheetsets/publish', { path, out, sheets, index }),
  pack: (path: string, out: string): Promise<Packed> => call('POST', '/api/sheetsets/package', { path, out }),
};

export async function typeCommand(command: string, answer: string): Promise<boolean> {
  const id = docStore.activeId;
  if (!id) return false;
  try {
    await api.sendInput(id, command);
    const state = await api.sendInput(id, answer);
    document.dispatchEvent(new CustomEvent('formcad:command-state', { detail: { doc: id, state } }));
    return !state.error;
  } catch (e) {
    toast(failure(e), 'error');
    return false;
  }
}
