import { confirmAction, Dialog } from '../ui/dialogs';
import { el, setText } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { docUrl, req, text } from '../u8/net';
import { REMOVAL } from './review-math';
import { grabWords } from './review-words';
import { bim, type Json } from './store';

const PDF: FileKind[] = [{ name: 'PDF', extensions: ['pdf'] }];
const TABLE: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }, { name: 'PDF report', extensions: ['pdf'] }];
const enc = encodeURIComponent;
const tail = (s: Json, what: string): string => docUrl(bim.docId, `review/sets/${enc(String(s.id))}/${what}`);

/** Boxes that only mark a place for removal leave the words readable below them. */
async function uncleared(s: Json): Promise<boolean> {
  const n = ((bim.review?.marks ?? []) as Json[]).filter((m) => m.set === s.id && m.subject === REMOVAL).length;
  return !n || confirmAction(t('Marked places are not removed yet'), `${n} ${t(n === 1 ? 'place is only marked for removal. Its words can still be read in the saved file.' : 'places are only marked for removal. Their words can still be read in the saved file.')} ${t('Use Remove the marked places in the Review panel to take them out for good.')}`, t('Save anyway'), true);
}

async function write(s: Json, path: string, flat: boolean, signed = false): Promise<void> {
  if (!(await uncleared(s))) return;
  try {
    const r = await req<Json>('POST', tail(s, 'annotated'), { path, ...(flat ? { flatten: true } : {}), ...(signed ? { signed: true } : {}) });
    toast(`${r.path} · ${r.annotations} ${t('markups written')}${r.signed_original ? ` · ${t('The signed file stays as it was.')}` : ''}`, 'info');
    const x = r.taken_over as Json | undefined, n = x ? Number(x.added) + Number(x.changed) + Number(x.removed) : 0;
    if (x) toast([`${s.file} ${t('was changed outside FormCAD.')}`, n ? `${n} ${t('changes of others were kept')}` : '', Number(x.conflicts) ? `${x.conflicts} ${t('markups were changed on both sides; both versions are there now')}` : ''].filter(Boolean).join(' · '), 'info');
    bim.schedule(0);
  } catch (e) { toast(text(e), 'error'); }
}

export async function saveSet(flat: boolean): Promise<void> {
  const s = bim.reviewSet();
  if (!s) return;
  const from = String(s.path ?? ''), folder = /^.*[\\/]/.exec(from)?.[0] ?? '';
  const path = await pickPath('save', flat ? 'Save Flattened PDF' : 'Save Annotated PDF', `${folder}${s.name}${flat ? '-flat' : '-reviewed'}.pdf`, PDF, 'Save');
  if (path && path === from && !flat) await saveInto(); else if (path) await write(s, path, flat);
}

const agreed = new Set<string>(), sealedToo = new Set<string>();

/** Puts the markups into the set's own file, where every PDF program sees them. */
export async function saveInto(): Promise<void> {
  const s = bim.reviewSet();
  if (!s) return;
  const key = `${bim.docId}|${s.id}`;
  if (!agreed.has(key)) {
    const got = await req<Json>('GET', tail(s, 'signatures')).catch(() => null), rows = (got?.signatures ?? []) as Json[];
    if (rows.length) {
      const how = await (sealed ??= new Sealed()).ask(rows, String(got?.saving?.markups ?? ''));
      if (how === 'copy') await saveSet(false);
      if (how !== 'here') return;
      agreed.add(key);
      sealedToo.add(key);
      await write(s, String(s.path), false, true);
      return;
    }
  }
  if (!agreed.has(key) && !(await confirmAction(t('Save the markups into the PDF?'), `${s.file} ${t('is changed. Its sheets stay as they are, and other PDF programs then show the markups too.')}`, t('Save')))) return;
  agreed.add(key);
  await write(s, String(s.path), false, sealedToo.has(key));
}

/** Asks before a signed file is changed. The copy is the first choice: it leaves the signed file alone. */
class Sealed extends Dialog {
  private readonly who = el('<p class="rvw-sealed"></p>');
  private readonly what = el('<p class="rvw-sealed"></p>');
  private done: ((v: string) => void) | null = null;

  constructor() {
    super('This PDF is signed', 480);
    this.body.append(this.who, this.what);
    this.button('Cancel', 'ghost', () => this.finish(''));
    this.button('Write into this file', '', () => this.finish('here'));
    this.button('Save a copy...', 'primary', () => this.finish('copy'));
    this.onClose = () => this.finish('');
  }

  ask(rows: Json[], how: string): Promise<string> {
    setText(this.who, `${t('Signed by')} ${rows.map((r) => `${r.name || r.field}${r.when ? `, ${String(r.when).slice(0, 10)}` : ''}`).join(' · ')}`);
    setText(this.what, t(how === 'breaks' ? 'The signature does not allow markups. When they are written into this file, other programs show the signature as invalid.' : 'When markups are written into this file, other programs say that it was changed after signing. The signed version stays inside it.'));
    this.open();
    return new Promise((r) => { this.done = r; });
  }

  private finish(v: string): void {
    const done = this.done;
    this.done = null;
    if (this.isOpen) this.close();
    done?.(v);
  }
}

let sealed: Sealed | null = null;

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
    toast(`${r.added} ${t('added')} · ${r.changed} ${t('changed')} · ${r.removed} ${t('removed')}${Number(r.conflicts) ? ` · ${r.conflicts} ${t('markups were changed on both sides; both versions are there now')}` : ''}`, 'info');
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
