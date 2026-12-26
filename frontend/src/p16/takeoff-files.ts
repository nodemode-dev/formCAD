import { el, setText } from '../ui/dom';
import { Dialog } from '../ui/dialogs';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { docUrl, req, text } from '../u8/net';
import { button } from './kit';
import { unitWord } from './review-over';
import { bim, type Json } from './store';
import { editGrid, said } from './takeoff-grid';

const KINDS: FileKind[] = [{ name: 'Drawings and models', extensions: ['dxf', 'dwg', 'ifc', 'ifczip'] }];
const LOTS = 400;

class FromFile extends Dialog {
  private rows: Json[] = [];
  private path = '';
  private readonly find = el<HTMLInputElement>('<input class="cv-input" type="search" spellcheck="false" autocomplete="off">');
  private readonly rep = said();
  private readonly go: HTMLButtonElement;
  private readonly grid = editGrid([{ key: 'keep', head: 'Take', kind: 'tick' }, { key: 'name', head: 'Quantity', kind: 'said' }, { key: 'storey', head: 'Storey', kind: 'said' },
    { key: 'n', head: 'Objects', kind: 'said', width: 0 }, { key: 'value', head: 'Amount', kind: 'said', width: 0, say: (r) => `${Number((r.values as Json)[String(r.unit)]).toFixed(r.unit === 'each' ? 0 : 2)} ${unitWord(r.unit)}` }],
  (r, _k, v) => { r.keep = v; this.paint(); }, () => undefined, 'Reading the file...');

  constructor() {
    super('Quantities From File', 760);
    this.find.placeholder = t('Search by layer, block or type');
    this.find.setAttribute('aria-label', this.find.placeholder);
    this.find.addEventListener('input', () => this.paint());
    const bar = el('<div class="tk-tools"></div>');
    bar.append(this.find, button('Tick these', () => this.tick(true)), button('Clear these', () => this.tick(false)));
    this.body.append(bar, this.grid.el, this.rep.el);
    this.button('Cancel', 'ghost', () => this.close());
    this.go = this.button('Add to the takeoff', 'primary', () => void this.add());
  }

  private seen(): Json[] { const w = this.find.value.trim().toLowerCase(); return this.rows.filter((r) => !w || `${r.name} ${r.storey}`.toLowerCase().includes(w)); }
  private tick(on: boolean): void { for (const r of this.seen()) r.keep = on; this.paint(); }

  private paint(): void {
    const all = this.seen(), n = this.rows.filter((r) => r.keep).length;
    this.grid.set(all.slice(0, LOTS));
    this.go.disabled = !n;
    setText(this.go, n ? `${t('Add to the takeoff')} (${n})` : t('Add to the takeoff'));
  }

  async show(path: string): Promise<void> {
    this.path = path; this.rows = []; this.find.value = '';
    this.rep.set([path]);
    this.paint();
    this.open(this.find);
    try {
      const r = await req<Json>('POST', '/api/review/takeoff/file', { path });
      if (path !== this.path) return;
      this.rows = (r.groups as Json[]).map((g) => ({ ...g, id: g.key, keep: false }));
      this.rep.set([`${r.file}: ${this.rows.length} ${t('quantities. Tick those you want; each becomes an item you can price.')}`, ...(r.notes as string[]).map((n) => t(n))]);
      this.paint();
    } catch (e) { this.rep.set([text(e)], true); }
  }

  private async add(): Promise<void> {
    try {
      const r = await req<Json>('POST', docUrl(bim.docId, 'review/takeoff/file'), { path: this.path, keys: this.rows.filter((x) => x.keep).map((x) => x.key) });
      bim.own(r.rev);
      bim.schedule(0, true);
      this.close();
    } catch (e) { this.rep.set([text(e)], true); }
  }
}

let box: FromFile | null = null;
export async function quantitiesFromFile(): Promise<void> {
  const path = await pickPath('open', 'Choose a Drawing or Model', '', KINDS, 'Read');
  if (path) await (box ??= new FromFile()).show(path);
}

export async function readFilesAgain(tell: (lines: string[], bad?: boolean) => void): Promise<void> {
  const files = [...new Set(((bim.review?.takeoff?.items ?? []) as Json[]).map((i) => String(i.file ?? '')).filter(Boolean))];
  if (!files.length) { tell([t('No item comes from a file yet.')]); return; }
  const lines: string[] = [];
  let odd = false;
  for (const file of files) {
    try {
      const r = await req<Json>('POST', docUrl(bim.docId, 'review/takeoff/file/again'), { file });
      bim.own(r.rev);
      const x = r.result as Json, gone = x.gone as string[], changed = x.changed as Json[];
      odd ||= changed.length + gone.length > 0;
      lines.push(`${file}: ${changed.length} ${t('changed')}, ${x.same} ${t('the same')}, ${gone.length} ${t('gone')}${(x.fresh as string[]).length ? `, ${(x.fresh as string[]).length} ${t('not taken')}` : ''}`,
        ...changed.slice(0, 4).map((c) => `${c.name} ${Number(c.was).toFixed(2)} > ${Number(c.now).toFixed(2)} ${unitWord(c.unit)}`));
    } catch (e) { lines.push(`${file}: ${text(e)}`); odd = true; }
  }
  bim.schedule(0, true);
  tell(lines, odd);
}
