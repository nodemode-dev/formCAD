import { api, call, type DocSummary } from '../io/api';
import { WEB } from '../web/host';
import { docStore } from './doc-store';
import { stored, store } from './dom';
import { t } from './i18n';
import { out } from './output/output-api';
import { loadPrefs } from './prefs';
import { toast } from './toast';

const KEY = 'formCAD.session';
const MOST = 20;

export interface Session { open: string[]; active: string }

interface Kept extends Session { engine: string }

export function readSession(): Kept {
  try {
    const v = JSON.parse(stored(KEY) ?? '{}') as Partial<Kept> | null;
    const open = Array.isArray(v?.open) ? v.open.filter((p): p is string => typeof p === 'string' && p.length > 0) : [];
    return { open: [...new Set(open)].slice(0, MOST), active: typeof v?.active === 'string' ? v.active : '', engine: typeof v?.engine === 'string' ? v.engine : '' };
  } catch {
    return { open: [], active: '', engine: '' };
  }
}

export function sessionOf(docs: readonly DocSummary[], activeId: string | null): Session {
  const kept = docs.filter((d) => d.path).slice(-MOST);
  return { open: kept.map((d) => d.path as string), active: kept.find((d) => d.id === activeId)?.path ?? '' };
}

let watching = false;
let last = '';
let engine = '';

function keep(): void {
  if (watching) return;
  watching = true;
  const note = (): void => {
    const now = JSON.stringify({ ...sessionOf(docStore.docs, docStore.activeId), engine });
    if (now === last) return;
    last = now;
    store(KEY, now);
  };
  docStore.onChange(note);
  note();
}

const tail = (p: string): string => p.split(/[\\/]/).pop() ?? p;

/** Opens the files of the last session again when the engine is a new one. In the engine that held them they are open still, or somebody closed them. Work that waits for recovery is left to the recovery window. */
export async function restoreSession(): Promise<void> {
  if (watching || WEB) return;
  const before = readSession();
  try {
    const rescue = await call<{ items: Array<{ path?: string }>; session?: string }>('GET', '/api/docs/recovery');
    engine = rescue.session ?? '';
    if (!loadPrefs().restoreSession || !before.open.length || before.engine === engine || (await api.docs()).docs.length) return;
    const waiting = new Set(rescue.items.map((i) => i.path ?? ''));
    const missed: string[] = [];
    let front = '';
    for (const path of before.open) {
      if (waiting.has(path)) continue;
      try {
        const foreign = !/\.(fcad|ifc|ifczip|ifcxml)$/i.test(path);
        const doc = foreign ? await out.openForeign(path, false) : await api.openDoc(path);
        docStore.take(doc);
        if (path === before.active) front = doc.id;
      } catch {
        missed.push(tail(path));
      }
    }
    if (front) docStore.switchTo(front);
    if (missed.length) toast(`${t('Not opened again from the last session:')} ${missed.join(', ')}`, 'error');
  } catch {
    return;
  } finally {
    keep();
  }
}
