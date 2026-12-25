import { confirmAction, Dialog } from '../ui/dialogs';
import { el } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { docUrl, req, text } from '../u8/net';
import { grabWords } from './review-words';
import { bim, type Json } from './store';

const PDF: FileKind[] = [{ name: 'PDF', extensions: ['pdf'] }];
const TABLE: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }, { name: 'PDF report', extensions: ['pdf'] }];
const enc = encodeURIComponent;
const tail = (s: Json, what: string): string => docUrl(bim.docId, `review/sets/${enc(String(s.id))}/${what}`);

async function write(s: Json, path: string, flat: boolean): Promise<void> {
  try {
    const r = await req<Json>('POST', tail(s, 'annotated'), { path, ...(flat ? { flatten: true } : {}) });
    toast(`${r.path} · ${r.annotations} ${t('markups written')}`, 'info');
    bim.schedule(0);
  } catch (e) { toast(text(e), 'error'); }
}

export async function saveSet(flat: boolean): Promise<void> {
  const s = bim.reviewSet();
  if (!s) return;
  const path = await pickPath('save', flat ? 'Save Flattened PDF' : 'Save Annotated PDF', `${s.name}${flat ? '-flat' : '-reviewed'}.pdf`, PDF, 'Save');
  if (path) await write(s, path, flat);
}

const agreed = new Set<string>();

/** Puts the markups into the set's own file, where every PDF program sees them. */
export async function saveInto(): Promise<void> {
  const s = bim.reviewSet();
  if (!s) return;
  const key = `${bim.docId}|${s.id}`;
  if (!agreed.has(key) && !(await confirmAction(t('Save the markups into the PDF?'), `${s.file} ${t('is changed. Its sheets stay as they are, and other PDF programs then show the markups too.')}`, t('Save')))) return;
  agreed.add(key);
  await write(s, String(s.path), false);
}

export async function exportList(filter: Json): Promise<void> {
  const path = await pickPath('save', 'Export Markup List', 'markups.xlsx', TABLE, 'Export');
  if (!path) return;
  try {
    const r = await req<Json>('POST', docUrl(bim.docId, 'review/marks/export'), { path, filter });
    toast(`${r.path} · ${r.markups} ${t('markups')}`, 'info');
  } catch (e) { toast(text(e), 'error'); }
}

export async function takeOver(): Promise<void> {
  const s = bim.reviewSet();
  if (!s) return;
  try {
    const r = (await req<{ result: Json }>('POST', tail(s, 'sync'))).result;
    toast(`${r.added} ${t('added')} · ${r.changed} ${t('changed')} · ${r.removed} ${t('removed')}`, 'info');
    bim.schedule(0);
  } catch (e) { toast(text(e), 'error'); }
}

class Password extends Dialog {
  private readonly box = el<HTMLInputElement>('<input class="cv-input" type="password" autocomplete="off" spellcheck="false">');
  private done: ((v: string | null) => void) | null = null;

  constructor() {
    super('This PDF needs a password', 400);
    this.field('Password', this.box);
    this.button('Cancel', 'ghost', () => this.finish(null));
    const ok = this.button('Open', 'primary', () => this.finish(this.box.value || null));
    this.box.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); ok.click(); } });
    this.onClose = () => this.finish(null);
  }

  ask(): Promise<string | null> { this.box.value = ''; this.open(this.box); return new Promise((r) => { this.done = r; }); }

  private finish(v: string | null): void {
    const done = this.done;
    this.done = null;
    this.box.value = '';
    if (this.isOpen) this.close();
    done?.(v);
  }
}

let password: Password | null = null;
export const askPassword = (): Promise<string | null> => (password ??= new Password()).ask();

/** Opens a set whose PDF is locked; the password is kept only while the engine runs. */
export async function unlockSet(s: Json): Promise<boolean> {
  const word = await askPassword();
  if (!word) return false;
  try { await req('POST', tail(s, 'unlock'), { password: word }); return true; } catch (e) { toast(text(e), 'error'); return false; }
}

class PrintSheets extends Dialog {
  private readonly to = el<HTMLSelectElement>('<select class="cv-input"></select>');
  private readonly pages = el<HTMLInputElement>('<input class="cv-input" type="text" spellcheck="false" autocomplete="off">');
  private readonly copies = el<HTMLInputElement>('<input class="cv-input" type="text" inputmode="numeric" value="1" autocomplete="off">');
  private readonly marks = el<HTMLInputElement>('<input type="checkbox" checked>');
  private set: Json | null = null;

  constructor() {
    super('Print the sheets', 420);
    this.field('Printer', this.to);
    this.field('Sheets, for example 1-3, 7', this.pages);
    this.field('Copies', this.copies);
    this.field('With the markups', this.marks);
    this.button('Cancel', 'ghost', () => this.close());
    this.button('Print', 'primary', () => void this.go());
  }

  async show(s: Json): Promise<void> {
    this.set = s;
    this.pages.value = String(bim.rpage);
    this.open(this.pages);
    try {
      const list = ((await req<Json>('GET', '/api/plot/printers')).printers ?? []) as Json[];
      if (list.length) grabWords(this.to, list.map((p) => [String(p.name), String(p.name)]), String(list.find((p) => p.default)?.name ?? list[0].name));
      else grabWords(this.to, [['', t('No printer on this computer')]], '');
    } catch (e) { toast(text(e), 'error'); }
  }

  private async go(): Promise<void> {
    if (!this.set) return;
    if (!this.to.value) { toast(t('Choose a printer first.'), 'info'); return; }
    try {
      const r = await req<Json>('POST', tail(this.set, 'print'), { printer: this.to.value, pages: this.pages.value.trim(), copies: Math.max(1, Math.round(Number(this.copies.value) || 1)), markups: this.marks.checked });
      this.close();
      toast(`${t('Sent to the printer.')} ${r.pages} ${t('sheets')}`, 'info');
    } catch (e) { toast(text(e), 'error'); }
  }
}

let printing: PrintSheets | null = null;
export async function printSet(): Promise<void> { const s = bim.reviewSet(); if (s) await (printing ??= new PrintSheets()).show(s); }
