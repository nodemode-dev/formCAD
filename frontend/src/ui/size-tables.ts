import { req, text as why } from '../u8/net';
import { Dialog } from './dialogs';
import { docStore } from './doc-store';
import { el, q, setClass, setDisabled, setHidden, setText } from './dom';
import { pickPath, type FileKind } from './file-dialogs';
import { t } from './i18n';

export interface OwnSize { kind: string; key: string; name: string; values: Record<string, number>; material: string; source: string; here: boolean; project: boolean }
interface Listing { kinds: Array<{ kind: string; label: string }>; rows: OwnSize[] }
interface Checked { line: number; kind: string; name: string; unit: string; values: Record<string, number>; bad: string[]; odd: string[]; replaces: boolean }
interface Found { rows: Checked[]; good: number; bad: number }

const TABLE: FileKind[] = [{ name: 'Size table', extensions: ['csv', 'xlsx'] }, { name: 'CSV table', extensions: ['csv'] }, { name: 'Excel workbook', extensions: ['xlsx'] }];
const ORDER = ['h', 'b', 'd', 't', 'tw', 'tf', 'r'];
const SHOWN = 400;
const changed = new Set<() => void>();
let list: Listing | null = null;

export const onOwnSizes = (fn: () => void): void => { changed.add(fn); };

export async function ownSizes(kind = ''): Promise<OwnSize[]> {
  const doc = docStore.activeId;
  list = await req<Listing>('GET', `/api/sizes${doc ? `?document=${encodeURIComponent(doc)}` : ''}`);
  return kind ? list.rows.filter((r) => r.kind === kind) : list.rows;
}

/** Keeps a size in the open project, so that it is there on another computer too. */
export async function useOwnSize(kind: string, name: string): Promise<void> {
  const doc = docStore.activeId;
  if (doc) await req('POST', `/api/docs/${encodeURIComponent(doc)}/sizes/use`, { kind, name });
}

const mm = (v: number): string => String(Number(v.toFixed(3)));
const sizeText = (v: Record<string, number>): string => ORDER.filter((n) => v[n] !== undefined).map((n) => `${n} ${mm(v[n] as number)}`).join(' · ');

class SizeTables extends Dialog {
  private readonly own = el(`<div class="st-part"><p class="cv-note st-lead"></p><div class="st-wrap"><table class="st-table"><thead><tr></tr></thead><tbody></tbody></table><p class="cv-note st-none"></p></div></div>`);
  private readonly look = el(`<div class="st-part" hidden><p class="cv-note st-lead"></p><label class="cv-field"><span></span><select class="cv-input"></select></label><div class="st-wrap"><table class="st-table"><thead><tr></tr></thead><tbody></tbody></table></div></div>`);
  private readonly say = el('<p class="cv-note st-say" role="status"></p>');
  private readonly unit = q<HTMLSelectElement>(this.look, 'select');
  private readonly front: HTMLButtonElement[];
  private readonly take: HTMLButtonElement;
  private readonly back: HTMLButtonElement;
  private file = '';

  constructor() {
    super('Your own size tables', 760);
    this.body.append(this.own, this.look, this.say);
    setText(q(this.own, '.st-lead'), t('Sizes you bring from your own table: sheet metal gauges, beams, channels, tees, round tubes, angles and hollow sections. They stay on this computer; a project keeps the ones it uses. FormCAD ships no table of a publisher or supplier.'));
    setText(q(this.own, '.st-none'), t('No sizes yet. Save the template, fill it in with Excel or a text editor, then import it.'));
    setText(q(this.look, '.cv-field span'), t('Unit of rows that name none'));
    for (const [v, n] of [['mm', 'Millimetres'], ['inch', 'Inches']] as const) this.unit.append(new Option(t(n), v));
    this.unit.addEventListener('change', () => void this.check());
    this.head(this.own, ['Type', 'Name', 'Sizes in mm', 'Kept in', '']);
    this.head(this.look, ['Line', 'Type', 'Name', 'Sizes in mm', 'Check']);
    this.front = [
      this.button('Save template...', '', () => void this.save('template', 'size-template.csv', 'Save Template')),
      this.button('Export...', '', () => void this.save('export', 'my-sizes.csv', 'Export Sizes')),
      this.button('Import...', 'primary', () => void this.pick()),
    ];
    this.back = this.button('Back', 'ghost', () => this.flip(false));
    this.take = this.button('Keep these sizes', 'primary', () => void this.keep());
    q(this.own, 'tbody').addEventListener('click', (e) => {
      const b = (e.target as Element).closest<HTMLButtonElement>('button[data-key]');
      if (b) void this.run(req('DELETE', `/api/sizes/${encodeURIComponent(b.dataset.kind ?? '')}/${encodeURIComponent(b.dataset.key ?? '')}`));
    });
  }

  private head(part: HTMLElement, names: string[]): void {
    q(part, 'thead tr').append(...names.map((n) => { const h = el('<th></th>'); setText(h, n ? t(n) : ''); return h; }));
  }

  private flip(checking: boolean): void {
    setHidden(this.own, checking);
    setHidden(this.look, !checking);
    for (const b of this.front) setHidden(b, checking);
    setHidden(this.back, !checking);
    setHidden(this.take, !checking);
    if (!checking) setText(this.say, '');
  }

  show(): void {
    this.flip(false);
    void this.paint();
    this.open(this.front[2]);
  }

  private tell(message: string, bad = false): void { setText(this.say, message); setClass(this.say, 'is-bad', bad); }

  private async run(work: Promise<unknown>): Promise<void> {
    try { await work; this.tell(''); } catch (e) { this.tell(why(e), true); return; }
    await this.paint();
    for (const f of changed) f();
  }

  private async paint(): Promise<void> {
    let rows: OwnSize[];
    try { rows = await ownSizes(); } catch (e) { this.tell(why(e), true); return; }
    const label = new Map((list?.kinds ?? []).map((k) => [k.kind, k.label]));
    q(this.own, 'tbody').replaceChildren(...rows.map((r) => {
      const tr = el('<tr><td></td><td></td><td></td><td></td><td></td></tr>');
      const cells = [t(label.get(r.kind) ?? r.kind), r.name, sizeText(r.values), [r.here ? t('this computer') : '', r.project ? t('this project') : ''].filter(Boolean).join(', ')];
      cells.forEach((c, i) => setText(tr.children[i] as HTMLElement, c));
      if (r.source) (tr.children[1] as HTMLElement).title = r.source;
      if (r.here) {
        const b = el<HTMLButtonElement>('<button class="cv-btn st-x" type="button"></button>');
        setText(b, t('Remove'));
        b.dataset.kind = r.kind;
        b.dataset.key = r.key;
        tr.children[4]?.append(b);
      }
      return tr;
    }));
    setHidden(q(this.own, '.st-none'), rows.length > 0);
    setDisabled(this.front[1] as HTMLButtonElement, !rows.length);
  }

  private async save(what: 'template' | 'export', name: string, title: string): Promise<void> {
    const path = await pickPath('save', title, name, TABLE, 'Save');
    if (!path) return;
    try {
      const r = await req<{ path: string }>('POST', `/api/sizes/${what}`, { path, ...(what === 'export' && docStore.activeId ? { document: docStore.activeId } : {}) });
      this.tell(`${t('Saved')}: ${r.path}`);
    } catch (e) { this.tell(why(e), true); }
  }

  private async pick(): Promise<void> {
    const path = await pickPath('open', 'Import a Size Table', '', TABLE, 'Check');
    if (!path) return;
    this.file = path;
    await this.check();
  }

  private async check(): Promise<void> {
    let found: Found;
    try { found = await req<Found>('POST', '/api/sizes/preview', { path: this.file, unit: this.unit.value }); } catch (e) { this.tell(why(e), true); return; }
    this.flip(true);
    setText(q(this.look, '.st-lead'), t('{good} sizes can be kept, {bad} cannot. Nothing is kept until you press the button.').replace('{good}', String(found.good)).replace('{bad}', String(found.bad)));
    const first = [...found.rows].sort((a, b) => Number(b.bad.length > 0) - Number(a.bad.length > 0) || Number(b.odd.length > 0) - Number(a.odd.length > 0) || a.line - b.line);
    q(this.look, 'tbody').replaceChildren(...first.slice(0, SHOWN).map((r) => {
      const tr = el('<tr><td></td><td></td><td></td><td></td><td></td></tr>');
      const verdict = r.bad.length ? `${t('Left out')}: ${r.bad.map((x) => t(x)).join('; ')}` : r.odd.length ? `${t('Look at this')}: ${r.odd.map((x) => t(x)).join('; ')}` : r.replaces ? t('Replaces the one kept now') : t('Good');
      [String(r.line), t(r.kind), r.name, sizeText(r.values), verdict].forEach((c, i) => setText(tr.children[i] as HTMLElement, c));
      setClass(tr, 'is-bad', r.bad.length > 0);
      setClass(tr, 'is-odd', !r.bad.length && r.odd.length > 0);
      return tr;
    }));
    this.tell(found.rows.length > SHOWN ? t('Only the first {n} rows are shown; those with a remark come first.').replace('{n}', String(SHOWN)) : '');
    setDisabled(this.take, !found.good);
  }

  private async keep(): Promise<void> {
    setDisabled(this.take, true);
    let r: { taken: number; left_out: number };
    try { r = await req('POST', '/api/sizes/import', { path: this.file, unit: this.unit.value }); } catch (e) { this.tell(why(e), true); return; } finally { setDisabled(this.take, false); }
    this.flip(false);
    await this.paint();
    this.tell(t('{n} sizes are kept on this computer.').replace('{n}', String(r.taken)));
    for (const f of changed) f();
  }
}

let dialog: SizeTables | null = null;

export function showSizeTables(): void {
  dialog ??= new SizeTables();
  dialog.show();
}
