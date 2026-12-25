import { ApiError, call } from '../io/api';
import { Dialog } from './dialogs';
import { el, setText } from './dom';
import { t } from './i18n';

export type ConflictChoice = 'replace' | 'saveas' | 'cancel';
interface OnDisk { state: 'same' | 'changed' | 'gone'; name: string; modified: string; by: string; agreed: boolean }

const when = (iso: string): string => {
  const at = new Date(iso);
  return Number.isNaN(at.getTime()) ? '' : at.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
};

class SaveConflict extends Dialog {
  private readonly what = el('<p class="cv-note"></p>');
  private readonly advice = el('<p class="cv-note"></p>');
  private readonly replace: HTMLButtonElement;
  private readonly other: HTMLButtonElement;
  private resolve: ((v: ConflictChoice) => void) | null = null;

  constructor() {
    super('File Changed', 460);
    this.body.append(this.what, this.advice);
    this.replace = this.button('Replace', 'ghost', () => this.finish('replace'));
    this.replace.classList.add('cv-btn-apart');
    this.button('Cancel', 'ghost', () => this.finish('cancel'));
    this.other = this.button('Save As...', 'primary', () => this.finish('saveas'));
    this.onClose = () => this.finish('cancel');
  }

  ask(found: OnDisk): Promise<ConflictChoice> {
    const gone = found.state === 'gone';
    this.setTitle(gone ? 'File Missing' : 'File Changed');
    const text = gone ? t('{file} is no longer in its folder. It was moved, renamed or deleted since you opened it.')
      : found.by ? t('{file} was changed by {who} on {when}, after you opened it here.') : t('{file} was changed on {when}, after you opened it here.');
    setText(this.what, text.replace('{file}', () => found.name).replace('{who}', () => found.by).replace('{when}', () => when(found.modified)));
    setText(this.advice, gone ? t('Write it there again, or save under another name.') : t('Replacing it loses those changes. Save under another name to keep both.'));
    this.open(this.other);
    setText(this.replace, gone ? t('Write Again') : t('Replace'));
    return new Promise((done) => { this.resolve = done; });
  }

  private finish(v: ConflictChoice): void {
    const done = this.resolve;
    this.resolve = null;
    if (this.isOpen) this.close();
    done?.(v);
  }
}

let dialog: SaveConflict | null = null;

/** After a refused save: asks when the reason is that the file is not the one that was opened. Null where the refusal has another reason. */
export async function askConflict(e: unknown, id: string, path: string): Promise<ConflictChoice | null> {
  if (!(e instanceof ApiError) || e.status !== 409) return null;
  const base = `/api/docs/${encodeURIComponent(id)}/save`;
  let found: OnDisk;
  try {
    found = await call<OnDisk>('GET', `${base}/disk?path=${encodeURIComponent(path)}`);
  } catch {
    return null;
  }
  if (found.state === 'same' || found.agreed) return null;
  const choice = await (dialog ??= new SaveConflict()).ask(found);
  if (choice === 'replace') await call('POST', `${base}/replace`, { path });
  return choice;
}
