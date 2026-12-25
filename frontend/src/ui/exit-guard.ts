import { api } from '../io/api';
import { askSaveChangesAll, confirmAction } from './dialogs';
import { docStore } from './doc-store';
import { t } from './i18n';
import './recovery';
import { voiceWaits } from './voice-guard';

const DROP_LIMIT = 3000;

let asking = false;
let watching = false;

/** The engine keeps a copy of every drawing still open with unsaved work when it ends, so the ones answered with "Don't Save" are closed first. */
export async function review(): Promise<boolean> {
  if (voiceWaits() && !(await confirmAction('Voice note', t('The voice note is not pinned to a sheet yet. Closing now loses it.'), t('Close'), true, t('Cancel')))) return false;
  const dirty = docStore.docs.filter((d) => d.dirty);
  const dropped: string[] = [];
  let all: 'save' | 'discard' | null = null;
  for (const doc of dirty) {
    let choice: 'save' | 'discard' | 'cancel';
    if (all) {
      choice = all;
    } else {
      const answer = await askSaveChangesAll(doc.name, dirty.length > 1);
      choice = answer.choice;
      if (answer.all && choice !== 'cancel') all = choice;
    }
    if (choice === 'cancel') return false;
    if (choice === 'save' && !(await docStore.save(doc.id))) return false;
    if (choice === 'discard') dropped.push(doc.id);
  }
  await Promise.race([Promise.allSettled(dropped.map((id) => api.closeDoc(id, true))), new Promise((done) => { window.setTimeout(done, DROP_LIMIT); })]);
  return true;
}

export async function watchExitRequests(): Promise<void> {
  if (!('__TAURI_INTERNALS__' in window) || watching) return;
  watching = true;
  try {
    const { listen } = await import('@tauri-apps/api/event');
    const { invoke } = await import('@tauri-apps/api/core');
    await listen('formcad://exit-requested', () => {
      const ask = voiceWaits() || docStore.docs.some((d) => d.dirty);
      void invoke('confirm_exit', { cancel: true, ask }).catch(() => undefined);
      if (asking) return;
      asking = true;
      void (async () => {
        let cancel = false;
        try {
          cancel = !(await review());
        } catch {
          cancel = true;
        } finally {
          asking = false;
        }
        await invoke('confirm_exit', { cancel }).catch(() => undefined);
      })();
    });
  } catch {
    return;
  }
}
