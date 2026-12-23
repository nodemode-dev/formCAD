import { VERSION } from '../version';
import { Dialog } from './dialogs';
import { el, q, setText } from './dom';
import { t } from './i18n';

export const REPOSITORY = 'https://github.com/nodemode-dev/formCAD';
const LONGEST = 7000;
const LONGEST_WINDOWS_SHELL = 2000;
const LEFT_OUT = '[left out]';

export interface ReviewTable { heads: string[]; rows: string[][] }
export interface Review { subject: string; inputs: Array<[string, string]>; tables: ReviewTable[]; lines: string[] }

const WORD_COLUMNS = ['Governing check', 'Checks', 'Check', 'Code', 'Material', 'Option', 'Shape', 'Size', 'Kind', 'Unit', 'Phase', 'Part'];
const PLACE_FIELDS = ['Latitude (deg)', 'Longitude (deg, east positive)', 'Postcode', 'Easting', 'Northing', 'Elevation'];
const VALUE = /^[-+−≤≥<>]?\s*\d[\d\s.,'’]*(?:e[-+]?\d+)?\s*[%‰°a-zA-Zµ²³·/ ]{0,12}$/;
const PATH = /(?<![\p{L}\p{N}])(?:[A-Za-z]:)?(?:[\\/][^\\/\s|]+){2,}[\\/]?|~[\\/]\S+|\b[\w-]+\.(?:fcad|dxf|dwg|ifc|xml|xlsx?|csv|epw|pdf|rvt|skp|step|stp|json|txt)\b/giu;
const PLACE = /[([]\s*-?\d+(?:[.,]\d+)?\s*[,;]\s*-?\d+(?:[.,]\d+)?(?:\s*[,;]\s*-?\d+(?:[.,]\d+)?)?\s*[)\]]|\b\d{1,3}\.\d{3,}\s*°\s*[NSEW]?/g;
const MAIL = /\S+@\S+\.\S+/g;
const QUOTED = /"[^"]*"|“[^”]*”|„[^“”]*[“”]|«[^»]*»/g;

const escaped = (s: string): string => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** Takes names, paths, places and addresses out of a line of results. */
export function scrub(text: string, names: readonly string[]): string {
  let out = text.replace(MAIL, LEFT_OUT).replace(QUOTED, LEFT_OUT).replace(PATH, LEFT_OUT).replace(PLACE, LEFT_OUT);
  const known = [...new Set(names.map((n) => n.trim()).filter((n) => n.length > 1 && !/^[\d.,\s]+$/.test(n)))].sort((a, b) => b.length - a.length);
  for (const n of known) out = out.replace(new RegExp(`(?<![\\p{L}\\p{N}])${escaped(n)}(?![\\p{L}\\p{N}])`, 'giu'), LEFT_OUT);
  return out.replace(/\s+/g, ' ').trim();
}

const text = (n: Element | null | undefined): string => (n?.textContent ?? '').replace(/\s+/g, ' ').trim();

function given(control: Element): string | null {
  if (control instanceof HTMLSelectElement) {
    const o = control.selectedOptions[0];
    return o && o.dataset.fixed === '1' ? text(o) : null;
  }
  if (!(control instanceof HTMLInputElement)) return null;
  if (control.type === 'checkbox') return control.checked ? 'yes' : 'no';
  return control.value.trim() && Number.isFinite(Number(control.value.trim().replace(',', '.'))) ? control.value.trim() : null;
}

const hidden = (n: Element, root: Element): boolean => { for (let x: Element | null = n; x && x !== root; x = x.parentElement) if (x.matches('.is-gone, .is-off, [hidden]')) return true; return false; };

/** Reads what a panel section shows: numbers, fixed choices and results. Free text and names of the project never come along. */
export function readSections(subject: string, roots: readonly HTMLElement[], names: readonly string[]): Review {
  const places = new Set(PLACE_FIELDS.map((p) => t(p)));
  const words = new Set(WORD_COLUMNS.map((c) => t(c)));
  const out: Review = { subject, inputs: [], tables: [], lines: [] };
  for (const root of roots) {
    for (const field of root.querySelectorAll('.cv-field')) {
      const label = text(field.querySelector('span'));
      const control = field.querySelector('input, select');
      if (!label || !control || places.has(label) || hidden(field, root)) continue;
      const value = given(control);
      if (value !== null) out.inputs.push([scrub(label, names), value]);
    }
    for (const table of root.querySelectorAll('table')) {
      if (hidden(table, root)) continue;
      const heads = Array.from(table.querySelectorAll('thead th')).map(text);
      const rows = Array.from(table.querySelectorAll('tbody tr')).map((tr, n) => Array.from(tr.children).map((td, i) => {
        const control = td.querySelector('input, select');
        if (control) return given(control) ?? (i ? '' : String(n + 1));
        const v = text(td);
        if (words.has(heads[i] ?? '')) return scrub(v, names);
        if (i === 0 && !(tr.children.length === 2 && !heads.length)) return VALUE.test(v) ? v : String(n + 1);
        return VALUE.test(v) || (i === 0 && !heads.length) ? scrub(v, names) : v ? LEFT_OUT : '';
      }));
      const keep = (heads.length ? heads : rows[0] ?? []).map((_, i) => i).filter((i) => heads[i] || rows.some((r) => r[i]));
      if (rows.length && keep.length) out.tables.push({ heads: keep.map((i) => heads[i] ?? ''), rows: rows.map((r) => keep.map((i) => r[i] ?? '')) });
    }
    for (const line of root.querySelectorAll('.u8-read output, .xw-line')) {
      if (text(line).search(PATH) >= 0) continue;
      const v = scrub(text(line), names);
      if (v && /\d/.test(v) && !hidden(line, root)) out.lines.push(v);
    }
  }
  return out;
}

export function system(): string {
  const a = navigator.userAgent;
  const os = /Android/.test(a) ? 'Android' : /Windows/.test(a) ? 'Windows' : /Mac OS X|Macintosh/.test(a) ? 'macOS' : /Linux|X11/.test(a) ? 'Linux' : 'another system';
  return `${os}, ${'__TAURI_INTERNALS__' in window ? 'desktop app' : /FormCAD-Android/.test(a) ? 'Android app' : 'browser'}`;
}

const cell = (s: string): string => s.replace(/\|/g, '/').replace(/[\r\n]+/g, ' ');
const row = (cells: readonly string[]): string => `| ${cells.map(cell).join(' | ')} |`;
const table = (heads: readonly string[], rows: readonly string[][]): string[] => [row(heads.map((h) => h || ' ')), row(heads.map(() => '---')), ...rows.map(row)];

export function reviewText(r: Review): string {
  const out = ['## What is reviewed', '', r.subject, '', `formCAD ${VERSION}, ${system()}`, ''];
  if (r.inputs.length) out.push('## Inputs', '', ...table(['Input', 'Value'], r.inputs), '');
  if (r.tables.length || r.lines.length) {
    out.push('## Results', '');
    for (const x of r.tables) out.push(...table(x.heads, x.rows), '');
    if (r.lines.length) out.push(...r.lines.map((l) => `- ${l}`), '');
  }
  out.push('## Remarks and source', '', '(What should be different, and the standard, book or worked example it comes from.)', '',
    "An engineer's correction is welcome. formCAD does not replace the check of a qualified engineer.");
  return out.join('\n');
}

export function faultText(): string {
  return ['## What happened', '', '', '## What should have happened', '', '', '## Steps', '', '1. ', '', `formCAD ${VERSION}, ${system()}`].join('\n');
}

export const longest = (): number => ('__TAURI_INTERNALS__' in window && /Windows/.test(navigator.userAgent) ? LONGEST_WINDOWS_SHELL : LONGEST);

const address = (title: string, body: string): string => `${REPOSITORY}/issues/new?title=${encodeURIComponent(title)}&body=${encodeURIComponent(body)}`;

/** The address of a new issue. Rows of the tables are left out from the end until it fits. */
export function issueAddress(title: string, body: string, limit = longest()): { url: string; shortened: boolean } {
  const whole = address(title, body);
  if (whole.length <= limit) return { url: whole, shortened: false };
  const lines = body.split('\n');
  const isRow = (i: number): boolean => /^\|/.test(lines[i] ?? '') && /^\|/.test(lines[i - 1] ?? '') && /^\|/.test(lines[i - 2] ?? '');
  const size = (s: string): number => encodeURIComponent(s).length;
  const note = (n: number): string => `(${n} more rows were left out here because the address was too long.)`;
  const gone = new Set<number>();
  let over = whole.length - limit + size(`${note(lines.length)}\n\n`);
  for (let i = lines.length - 1; i > 1 && over > 0; i -= 1) {
    if (!isRow(i)) continue;
    gone.add(i);
    over -= size(`${lines[i]}\n`);
  }
  const kept = lines.filter((_, i) => !gone.has(i));
  if (gone.size) {
    const n = kept.indexOf('## Remarks and source');
    kept.splice(n < 0 ? kept.length : n, 0, note(gone.size), '');
  }
  const rest = kept.join('\n');
  const url = address(title, rest);
  if (url.length <= limit) return { url, shortened: true };
  const end = '\n\n(shortened)';
  let room = limit - address(title, end).length, cut = '';
  for (const c of rest) {
    room -= size(c);
    if (room < 0) break;
    cut += c;
  }
  return { url: address(title, cut + end), shortened: true };
}

export async function openAddress(url: string): Promise<void> {
  if ('__TAURI_INTERNALS__' in window) {
    const { invoke } = await import('@tauri-apps/api/core');
    await invoke('plugin:shell|open', { path: url });
    return;
  }
  window.open(url, '_blank', 'noopener,noreferrer');
}

class IssueDialog extends Dialog {
  private readonly what = el<HTMLSelectElement>('<select class="cv-input"></select>');
  private readonly name = el<HTMLInputElement>('<input class="cv-input" type="text" spellcheck="true" autocomplete="off" maxlength="200">');
  private readonly text = el<HTMLTextAreaElement>('<textarea class="cv-input ri-text" spellcheck="true"></textarea>');
  private readonly say = el('<p class="cv-note ri-say" role="status"></p>');
  private readonly kind: HTMLElement;
  private made = '';

  constructor() {
    super('Report or review', 680);
    this.body.classList.add('ri');
    this.body.append(el('<p class="cv-note"></p>'));
    setText(q(this.body, '.cv-note'), t('This text goes into a new issue on the public page of formCAD on GitHub. FormCAD sends nothing itself: your browser opens with the text filled in, and you send it there. Names, files and places of your project are left out; check the text and change what you like.'));
    for (const [v, label] of [['fault', 'Something does not work'], ['review', 'Review of an engineering result']] as const) this.what.append(new Option(t(label), v));
    this.what.addEventListener('change', () => { if (this.text.value === this.made) this.fill(); });
    this.kind = this.field(t('About'), this.what);
    this.field(t('Title'), this.name);
    this.text.setAttribute('aria-label', t('Text of the issue'));
    this.body.append(this.text, this.say);
    this.text.addEventListener('input', () => this.measure());
    this.name.addEventListener('input', () => this.measure());
    this.button('Cancel', 'ghost', () => this.close());
    this.button('Copy the full text', '', () => void this.copy());
    this.button('Open on GitHub', 'primary', () => void this.go());
  }

  private fill(): void {
    const review = this.what.value === 'review';
    this.name.value = review ? 'Review: ' : 'Fault: ';
    this.put(review ? reviewText({ subject: '(The panel and the result)', inputs: [], tables: [], lines: [] }) : faultText());
  }

  private put(body: string): void {
    this.made = body;
    this.text.value = body;
    this.text.scrollTop = 0;
    this.measure();
  }

  private measure(): void {
    setText(this.say, issueAddress(this.name.value, this.text.value).shortened ? t('The text is too long for an address, so rows of the tables are left out there. Copy the full text and paste it over the text on GitHub.') : '');
  }

  show(review?: Review): void {
    this.kind.hidden = !!review;
    if (review) { this.name.value = `Review: ${review.subject}`; this.put(reviewText(review)); } else this.fill();
    this.open(this.name);
  }

  private async copy(): Promise<boolean> {
    try {
      await navigator.clipboard.writeText(this.text.value);
      setText(this.say, `${t('Copied. A new issue is written at')} ${REPOSITORY}/issues/new`);
      return true;
    } catch {
      this.text.focus();
      this.text.select();
      setText(this.say, t('The clipboard is not available here. The text is selected; copy it with the keyboard.'));
      return false;
    }
  }

  private async go(): Promise<void> {
    if (navigator.onLine === false) {
      if (await this.copy()) setText(this.say, `${t('This computer is offline. The text is copied; paste it later into a new issue at')} ${REPOSITORY}/issues/new`);
      return;
    }
    try {
      await openAddress(issueAddress(this.name.value.trim() || 'Review', this.text.value).url);
      setText(this.say, t('Your browser opens with the text filled in. Nothing is sent until you press the button there.'));
    } catch {
      if (await this.copy()) setText(this.say, `${t('The browser could not be opened. The text is copied; paste it into a new issue at')} ${REPOSITORY}/issues/new`);
    }
  }
}

let dialog: IssueDialog | null = null;

export function showIssue(review?: Review): void {
  dialog ??= new IssueDialog();
  dialog.show(review);
}
