import { el, q, setText } from '../ui/dom';
import { Dialog } from '../ui/dialogs';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { docUrl, req, text } from '../u8/net';
import { button, buttons, reportBox, selectCtl, tip } from './kit';
import { bim, type Json } from './store';
import { editGrid, said, type Grid } from './takeoff-grid';
import { section } from './takeoff-fold';
import { money, type Part } from './takeoff-sets';

const enc = encodeURIComponent;
const BASES: Array<[string, string]> = [['direct', 'Direct cost'], ['subtotal', 'All above'], ['material', 'Material'], ['labour', 'Labour'], ['equipment', 'Equipment'], ['subcontract', 'Subcontract']];
const QUOTE: FileKind[] = [{ name: 'Priced list', extensions: ['xlsx', 'csv'] }];
const XLSX: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }];
const LETTER: FileKind[] = [{ name: 'PDF document', extensions: ['pdf'] }, { name: 'Word document', extensions: ['docx'] }];
const take = (): Json => (bim.review?.takeoff ?? {}) as Json;
const number = (v: string | boolean): number => { const n = Number(String(v).replace(/\s/g, '').replace(',', '.')); return Number.isFinite(n) ? n : 0; };

/** Every markup and tax of the bid in its order; Overhead, Profit and Tax cannot be removed. */
export function markups(): { el: HTMLElement; paint(): void } {
  const root = el('<div></div>');
  const lines = (): Json[] => ((take().bid?.lines ?? []) as Json[]).map((x) => ({ ...x }));
  const put = (rows: Json[]): void => void bim.reviewCall('PUT', 'takeoff/bid/lines', { lines: rows }).then((r) => { if (!r) bim.emit(); });
  const fixed = (r: Json): boolean => ['overhead', 'profit', 'tax'].includes(String(r.id));
  const grid: Grid = editGrid([
    { key: 'name', head: 'Markup or tax', kind: 'text', width: 92, off: fixed }, { key: 'percent', head: '%', kind: 'num', width: 40 }, { key: 'fixed', head: 'Amount', kind: 'num', width: 52, off: fixed },
    { key: 'on', head: 'Worked out on', kind: 'pick', width: 84, picks: () => BASES.map(([k, v]) => [k, t(v)]) }, { key: 'up', head: 'Up', kind: 'act' }, { key: 'drop', head: 'Remove', kind: 'act', off: fixed },
  ], (r, k, v) => put(lines().map((x) => (x.id === r.id ? { ...x, [k]: k === 'percent' || k === 'fixed' ? number(v) : v } : x))), (r, k) => {
    const all = lines(), i = all.findIndex((x) => x.id === r.id);
    if (k === 'drop') { if (!fixed(r)) put(all.filter((x) => x.id !== r.id)); return; }
    if (i > 0) { all.splice(i - 1, 0, ...all.splice(i, 1)); put(all); }
  }, 'No markup yet.', 'tk-panel tk-lines');
  const add = (tax: boolean): void => {
    const all = lines(), at = tax ? all.length : Math.max(0, all.findIndex((x) => x.id === 'profit'));
    all.splice(at, 0, { name: t(tax ? 'Sales tax' : 'Contingency'), percent: tax ? 0 : 5, on: tax ? 'material' : 'direct', tax });
    put(all);
  };
  root.append(grid.el, buttons(button('Add a markup', () => add(false)), button('Add a tax', () => add(true))));
  return { el: root, paint: () => grid.set(lines()) };
}

export function alternatesPart(): Part {
  const s = section('Alternates');
  const rep = reportBox(2);
  const grid = editGrid([
    { key: 'accepted', head: 'In the bid', kind: 'tick' }, { key: 'name', head: 'Alternate', kind: 'text', width: 100 }, { key: 'price', head: 'Price', kind: 'said', width: 0, say: (r) => `${Number(r.price) > 0 ? '+' : ''}${money(r.price)}` },
    { key: 'note', head: 'Note', kind: 'text', width: 100 }, { key: 'drop', head: 'Remove', kind: 'act' },
  ], (r, k, v) => void send(String(r.name), { [k]: v }), (r) => void send(String(r.name), { remove: true }).then((x) => { if (x && ((x.result as Json).items as string[]).length) rep.set([`${((x.result as Json).items as string[]).length} ${t('items went with it. Undo brings them back.')}`]); }), 'No alternate yet. Pick an item and type a name under Belongs to alternate.', 'tk-panel');
  const send = (name: string, values: Json): Promise<Json | null> => bim.reviewCall<Json>('PATCH', `takeoff/alternates/${enc(name)}`, { values }).then((r) => { if (!r) bim.emit(); return r; });
  s.body.append(tip(t('An alternate is work the client may choose: it is priced apart from the bid until you tick it. An item can also be left out when an alternate is taken.')), grid.el, rep.el);
  return { root: s.root, paint: () => { grid.set(prices().map((a) => ({ ...a, id: a.name }))); } };
}

let last: Json | null = null;
bim.onSwitch(() => { last = null; });
const prices = (): Json[] => {
  const known = new Map(((last?.alternates ?? []) as Json[]).map((a) => [String(a.name), a]));
  return ((take().alternates ?? []) as Json[]).map((a) => ({ price: 0, ...known.get(String(a.name)), ...a }));
};
/** The bid as the engine worked it out last; the alternates show their prices from it. */
export function keepBid(b: Json): void { last = b; }

class Quotes extends Dialog {
  private rows: Json[] = [];
  private readonly trade = el<HTMLInputElement>('<input class="cv-input" type="text" spellcheck="false" autocomplete="off" list="tk-trades">');
  private readonly trades = el('<datalist id="tk-trades"></datalist>');
  private readonly rep = said();
  private readonly grid = editGrid([
    { key: 'chosen', head: 'In the bid', kind: 'tick' }, { key: 'trade', head: 'Trade', kind: 'text', width: 110 }, { key: 'bidder', head: 'Bidder', kind: 'text', width: 150 }, { key: 'given', head: 'Amount', kind: 'num', width: 90 }, { key: 'currency', head: 'Currency', kind: 'text', width: 48 },
    { key: 'adjusted', head: 'Adjustment', kind: 'num', width: 80 }, { key: 'level', head: 'Comparable', kind: 'said', width: 0, say: (r) => (r.level === null ? '-' : money(r.level)) }, { key: 'against', head: 'Against own cost', kind: 'said', width: 0, say: (r) => (r.against === null ? '' : `${Number(r.against) > 0 ? '+' : ''}${money(r.against)}`) },
    { key: 'note', head: 'Included, left out', kind: 'text', width: 200 }, { key: 'drop', head: 'Remove', kind: 'act' },
  ], (r, k, v) => void this.change(r, k, v), (r) => void this.send('PATCH', `/${enc(String(r.id))}`, { remove: true }), 'No quote yet. Type a trade, then add the quotes you received for it.');

  constructor() {
    super('Compare Quotes', 1120);
    this.trade.placeholder = t('Trade');
    this.trade.setAttribute('aria-label', t('Trade'));
    const bar = el('<div class="tk-tools"></div>');
    bar.append(this.trade, this.trades, button('Add a quote', () => void this.send('POST', '', { trade: this.trade.value, bidder: t('Bidder'), note: '' }), 'primary'), button('Quote from a file...', () => void this.file()), button('Ask for prices...', () => void this.ask()));
    this.body.append(tip(t('Quotes of one trade stand on the same footing: the amount in the currency of the job, plus what you add for work a bidder left out. Tick one to use it in the bid in place of your own cost for that trade.')), bar, this.grid.el, this.rep.el);
    this.button('Close', 'primary', () => this.close());
  }

  show(): void {
    this.open(this.trade);
    this.trades.replaceChildren(...[...new Set(((take().items ?? []) as Json[]).map((i) => String(i.trade ?? '')).filter(Boolean))].map((x) => new Option(x, x)));
    void this.load();
  }

  async load(): Promise<void> {
    try {
      const r = await req<Json>('GET', docUrl(bim.docId, 'review/takeoff/quotes'));
      this.rows = (r.trades as Json[]).flatMap((g) => [...(g.quotes as Json[])].sort((x, y) => Number(String(x.id).slice(1)) - Number(String(y.id).slice(1))).map((x) => ({ ...x, given: x.amount, bad: x.level === null, own: g.own })));
      this.grid.set(this.rows);
      const lines = (r.trades as Json[]).map((g) => `${g.trade}: ${t('own cost')} ${money(g.own)}${g.spread ? `, ${t('quotes differ by')} ${money(g.spread)}` : ''}`);
      const missing = this.rows.filter((x) => (x.missing as string[]).length || x.level === null).map((x) => `${x.bidder}: ${x.level === null ? t(String(x.why)) : `${t('no price for')} ${(x.missing as string[]).slice(0, 5).join(', ')}`}`);
      this.rep.set([...lines, ...missing], missing.length > 0);
    } catch (e) { this.rep.set([text(e)], true); }
  }

  private async send(method: string, tail: string, values: Json): Promise<void> {
    try {
      const r = await req<Json>(method, docUrl(bim.docId, `review/takeoff/quotes${tail}`), { values });
      bim.own(r.rev);
      bim.schedule(0, true);
      await this.load();
    } catch (e) { this.grid.set(this.rows); this.rep.set([text(e)], true); }
  }

  private change(r: Json, k: string, v: string | boolean): Promise<void> {
    const values: Json = k === 'given' ? { amount: v } : k === 'adjusted' ? { adjust: [{ name: t('Adjustment'), amount: v }] } : { [k]: v };
    return this.send('PATCH', `/${enc(String(r.id))}`, values);
  }

  private async file(): Promise<void> {
    if (!this.trade.value.trim()) { this.rep.set([t('Type the trade first.')], true); this.trade.focus(); return; }
    const path = await pickPath('open', 'Quote From File', '', QUOTE, 'Read');
    if (path) await this.send('POST', '', { trade: this.trade.value, bidder: path.replace(/^.*[\\/]/, '').replace(/\.\w+$/, ''), path });
  }

  private async ask(): Promise<void> {
    if (!this.trade.value.trim()) { this.rep.set([t('Type the trade first.')], true); this.trade.focus(); return; }
    const path = await pickPath('save', 'Ask for Prices', `${this.trade.value.trim()}.xlsx`, XLSX, 'Save');
    if (!path) return;
    try { const r = await req<Json>('POST', docUrl(bim.docId, 'review/takeoff/quotes/ask'), { trade: this.trade.value, path }); this.rep.set([`${r.items} ${t('items')} · ${r.path}`, t('The bidder fills in the Price column. Read it back with Quote from a file.')]); } catch (e) { this.rep.set([text(e)], true); }
  }
}

const ASKED: Array<[string, string, 'line' | 'text' | 'wide']> = [['from_company', 'Your company', 'line'], ['to_company', 'Client', 'line'], ['from_address', 'Your address', 'text'], ['to_address', 'Address of the client', 'text'], ['from_contact', 'Your phone and e-mail', 'text'], ['to_name', 'Person', 'line'],
  ['project', 'Project', 'line'], ['site', 'Site', 'line'], ['number', 'Bid number', 'line'], ['date', 'Date (year-month-day, empty for today)', 'line'], ['valid_days', 'Valid for (days)', 'line'], ['signed_by', 'Signed by', 'line'],
  ['intro', 'Opening words (empty for the usual ones)', 'wide'], ['inclusions', 'Included, one per line', 'text'], ['exclusions', 'Not included, one per line', 'text'], ['schedule', 'Schedule', 'text'], ['terms', 'Terms', 'text']];

class Letter extends Dialog {
  private readonly boxes = new Map<string, HTMLInputElement | HTMLTextAreaElement>();
  private readonly by = selectCtl('Show the price', [['trade', 'By trade'], ['zone', 'By zone'], ['storey', 'By storey'], ['assembly', 'By assembly'], ['none', 'As one sum']]);
  private readonly kind = selectCtl('Write', [['letter', 'A bid letter'], ['proposal', 'A proposal with quantities and a place to sign']]);
  private readonly rep = said();

  constructor() {
    super('Bid Letter', 820);
    const form = el('<div class="tk-form"></div>');
    for (const [key, label, how] of ASKED) {
      const row = el(`<label class="cv-field${how === 'wide' ? ' is-wide' : ''}"><span></span>${how === 'line' ? '<input class="cv-input" type="text" autocomplete="off">' : '<textarea class="cv-input" rows="2"></textarea>'}</label>`);
      setText(q(row, 'span'), t(label));
      this.boxes.set(key, q<HTMLInputElement>(row, '.cv-input'));
      form.append(row);
    }
    form.append(this.by.el, this.kind.el);
    this.body.append(form, this.rep.el);
    this.button('Close', 'ghost', () => void this.keep().then((ok) => { if (ok) this.close(); }));
    this.button('Save as PDF or Word...', 'primary', () => void this.write());
  }

  async show(): Promise<void> {
    try {
      const f = (await req<Json>('GET', docUrl(bim.docId, 'review/takeoff/letter'))).fields as Json;
      for (const [k, box] of this.boxes) box.value = String(f[k] ?? '');
      this.by.set(String(f.breakdown));
      const n = Number(take().uncounted ?? 0);
      this.rep.set([`${t('Bid')} ${money(last?.total)} ${take().currency ?? ''}. ${t('The letter shows prices with your markups inside them; overhead and profit are not named.')}`, n ? `${n} ${t('not counted: no scale or a size is missing')}` : ''], n > 0);
      this.open(this.boxes.get('to_company') ?? null);
    } catch (e) { this.rep.set([text(e)], true); this.open(); }
  }

  private async keep(): Promise<boolean> {
    try {
      const r = await req<Json>('PUT', docUrl(bim.docId, 'review/takeoff/letter'), { values: { ...Object.fromEntries([...this.boxes].map(([k, b]) => [k, b.value])), breakdown: this.by.get() } });
      bim.own(r.rev);
      bim.schedule(0, true);
      return true;
    } catch (e) { this.rep.set([text(e)], true); return false; }
  }

  private async write(): Promise<void> {
    if (!await this.keep()) return;
    const path = await pickPath('save', 'Save Bid Letter', this.kind.get() === 'letter' ? 'bid.pdf' : 'proposal.pdf', LETTER, 'Save');
    if (!path) return;
    try { const r = await req<Json>('POST', docUrl(bim.docId, 'review/takeoff/letter/export'), { path, kind: this.kind.get() }); this.rep.set([`${t('Saved')} ${r.path}`, `${money(r.total)} ${r.currency}`]); } catch (e) { this.rep.set([text(e)], true); }
  }
}

let quotes: Quotes | null = null, letter: Letter | null = null;
export function openQuotes(): void { (quotes ??= new Quotes()).show(); }
export function openLetter(): void { void (letter ??= new Letter()).show(); }
