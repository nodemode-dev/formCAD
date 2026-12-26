import '../styles/recovery.css';
import { ApiError, call, type DocSummary } from '../io/api';
import { events } from '../io/events';
import { WEB } from '../web/host';
import './lifeline';
import { commands } from './commands';
import { confirmAction, Dialog } from './dialogs';
import { docStore } from './doc-store';
import { el, patchList, q, setClass, setDisabled, setText, setTitle } from './dom';
import { t } from './i18n';
import { icon } from './icons';
import { toast } from './toast';

export interface RecoveryItem { file: string; title: string; modified: string; size: number; path: string; kind: string; objects: number | null; damaged: boolean; changed: boolean }

const SEEN = 'formCAD.recoveryLater';
const KIND_ICON: Record<string, string> = { part: 'part', assembly: 'assembly', surface: 'surface', form: 'cube', graph: 'graph', bim: 'bim' };

const said = (e: unknown): string => (e instanceof ApiError || e instanceof Error ? e.message : t('The engine did not answer'));

export function whenOf(modified: string): string {
  const at = new Date(modified);
  return Number.isNaN(at.getTime()) ? '' : at.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}

export function lineOf(item: RecoveryItem): string {
  const parts = [whenOf(item.modified), item.path || t('Never saved')];
  if (item.damaged) parts.push(t('This copy is damaged'));
  else if (item.changed) parts.push(t('The file was changed after this copy was made'));
  return parts.filter(Boolean).join(' · ');
}

class RecoveryDialog extends Dialog {
  private readonly list = el('<div class="rc-list" role="list"></div>');
  private readonly openAll: HTMLButtonElement;
  private readonly dropAll: HTMLButtonElement;
  private items: RecoveryItem[] = [];
  private readonly faults = new Map<string, string>();
  private busy = false;
  private session = '';

  constructor() {
    super('Recover Drawings', 640);
    const note = el('<p class="cv-note"></p>');
    setText(note, t('FormCAD did not close normally. These drawings have unsaved work.'));
    this.body.append(note, this.list);
    this.dropAll = this.button('Discard All', 'ghost', () => { void this.discard(this.items); });
    this.dropAll.classList.add('cv-btn-apart');
    this.button('Later', 'ghost', () => this.close());
    this.openAll = this.button('Open All', 'primary', () => { void this.bring(this.items); });
    this.onClose = () => { try { sessionStorage.setItem(SEEN, this.mark()); } catch { return; } };
    this.list.addEventListener('click', (e) => {
      const b = (e.target as Element).closest<HTMLElement>('[data-act]');
      const item = this.items.find((i) => i.file === b?.closest<HTMLElement>('.rc-row')?.dataset.key);
      if (b && item) void (b.dataset.act === 'open' ? this.bring([item]) : this.discard([item]));
    });
  }

  private mark(): string { return JSON.stringify([this.session, ...this.items.map((i) => i.file).sort()]); }

  async show(asked: boolean): Promise<void> {
    let got: { items: RecoveryItem[]; session?: string };
    try {
      got = await call('GET', '/api/docs/recovery');
    } catch (e) {
      if (asked) toast(said(e), 'error');
      return;
    }
    this.session = got.session ?? '';
    this.set(got.items);
    if (this.isOpen) return;
    if (!this.items.length) {
      if (asked) toast(t('No unsaved work is waiting.'));
      return;
    }
    let seen = '';
    try { seen = sessionStorage.getItem(SEEN) ?? ''; } catch { seen = ''; }
    if (asked || seen !== this.mark()) this.open(this.openAll);
  }

  private set(items: RecoveryItem[]): void {
    this.items = [...items].sort((a, b) => b.modified.localeCompare(a.modified));
    this.paint();
  }

  private paint(): void {
    patchList(this.list, this.items, {
      key: (i) => i.file,
      create: (i) => {
        const row = el(`<div class="rc-row" role="listitem"><span class="rc-kind" aria-hidden="true">${icon(KIND_ICON[i.kind] ?? 'drawing', 18)}</span><span class="rc-text"><span class="rc-name" translate="no"></span><span class="rc-meta"></span></span><button class="cv-btn cv-btn-ghost" type="button" data-act="discard"></button><button class="cv-btn" type="button" data-act="open"></button></div>`);
        setText(q(row, '[data-act="discard"]'), t('Discard'));
        setText(q(row, '[data-act="open"]'), t('Open'));
        return row;
      },
      update: (row, i) => {
        const fault = this.faults.get(i.file);
        const meta = q(row, '.rc-meta');
        setText(q(row, '.rc-name'), i.title);
        setText(meta, fault ?? lineOf(i));
        setTitle(meta, fault ?? lineOf(i));
        setClass(meta, 'is-bad', !!fault);
        for (const b of Array.from(row.querySelectorAll<HTMLButtonElement>('button'))) {
          setDisabled(b, this.busy);
          b.setAttribute('aria-label', `${b.textContent ?? ''} ${i.title}`);
        }
      },
    });
    for (const b of [this.openAll, this.dropAll]) {
      setDisabled(b, this.busy);
      if (b.hidden !== this.items.length < 2) b.hidden = this.items.length < 2;
    }
  }

  private async work(items: RecoveryItem[], step: (i: RecoveryItem) => Promise<void>): Promise<void> {
    if (this.busy) return;
    this.busy = true;
    this.paint();
    for (const item of [...items]) {
      try {
        await step(item);
        this.faults.delete(item.file);
        this.items = this.items.filter((i) => i.file !== item.file);
      } catch (e) {
        this.faults.set(item.file, said(e));
      }
      this.paint();
    }
    this.busy = false;
    this.paint();
    if (!this.items.length && this.isOpen) this.close();
  }

  private bring(items: RecoveryItem[]): Promise<void> {
    return this.work([...items].reverse(), async (item) => {
      const doc = await call<DocSummary & { recovery_notes?: string[] }>('POST', '/api/docs/recovery/open', { file: item.file });
      docStore.take(doc);
      for (const note of doc.recovery_notes ?? []) toast(`${doc.name}: ${note}`);
    });
  }

  private async discard(items: RecoveryItem[]): Promise<void> {
    if (this.busy) return;
    const text = items.length === 1
      ? t('Discard the unsaved work in {name}? It cannot be brought back.').replace('{name}', items[0].title)
      : t('Discard the unsaved work in all {n} drawings? It cannot be brought back.').replace('{n}', String(items.length));
    if (!(await confirmAction('Discard unsaved work', text, t('Discard'), true, t('Keep')))) return;
    await this.work(items, async (item) => {
      const done = await call<{ discarded: boolean }>('POST', '/api/docs/recovery/discard', { file: item.file });
      if (!done.discarded) throw new Error(t('This copy could not be removed.'));
    });
  }
}

let dialog: RecoveryDialog | null = null;

export function offerRecovery(asked = false): Promise<void> {
  dialog ??= new RecoveryDialog();
  return dialog.show(asked);
}

/** The web version brings its drawings back by itself (web/host.ts). */
export function watchRecovery(): void {
  events.on('docs', (e) => {
    if (e.reason === 'autosave-failed') toast(t('No recovery copy of {name} could be written: {reason}').replace('{name}', String(e.name ?? '')).replace('{reason}', String(e.message ?? '')), 'error');
    else if (e.reason === 'recovery' && !WEB) void offerRecovery();
  });
  if (!WEB) events.onState((s) => { if (s === 'open') void offerRecovery(); });
}

commands.add({ id: 'x:drawingrecovery', label: 'Drawing Recovery Manager...', group: 'File', run: () => { void offerRecovery(true); } });
watchRecovery();
