import { el, setText } from '../ui/dom';
import { Dialog, confirmAction } from '../ui/dialogs';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { req, text } from '../u8/net';
import { button, buttons, reportBox, tip } from './kit';
import { bim, type Json } from './store';
import { askMoney } from './takeoff-currency';
import { section } from './takeoff-fold';
import { editGrid, said } from './takeoff-grid';
import { loadRecipes } from './takeoff-money';
import { amountIn, options, type Part } from './takeoff-sets';

const LISTS: FileKind[] = [{ name: 'Price list', extensions: ['xlsx', 'csv'] }];
const URL = '/api/review/takeoff';
const SHOW = 300;
const enc = encodeURIComponent;
let crews: Json[] = [];
const heard = new Set<() => void>();

export async function loadCrews(): Promise<void> {
  try { crews = (await req<Json>('GET', `${URL}/crews`)).crews as Json[]; } catch { return; }
  for (const f of heard) f();
}
export const crewRows = (): Array<[string, string]> => [...new Set([...crews, ...((bim.review?.takeoff?.crews ?? []) as Json[])].map((c) => String(c.name)))].map((n) => [n, n]);

export class PriceList extends Dialog {
  private units: Array<[string, string]> = [];
  private rows: Json[] = [];
  private blank = 0;
  private seq = 0;
  private readonly find = el<HTMLInputElement>('<input class="cv-input" type="search" spellcheck="false" autocomplete="off">');
  private readonly rep = said();
  private readonly grid = editGrid([
    { key: 'name', head: 'Item', kind: 'text', width: 180 }, { key: 'trade', head: 'Trade', kind: 'text', width: 90 }, { key: 'unit', head: 'Unit', kind: 'pick', width: 66, picks: () => this.units },
    { key: 'unit_cost', head: 'Material price', kind: 'num', width: 74 }, { key: 'labour', head: 'Labour price', kind: 'num', width: 74, off: (r) => !!r.crew && Number(r.output) > 0 }, { key: 'plant', head: 'Equipment price', kind: 'num', width: 74 }, { key: 'sub', head: 'Subcontract price', kind: 'num', width: 74 },
    { key: 'waste', head: 'Waste %', kind: 'num', width: 50 }, { key: 'pack', head: 'Pack', kind: 'num', width: 50 }, { key: 'crew', head: 'Crew', kind: 'pick', width: 100, picks: () => [['', t('No crew')], ...crewRows()] }, { key: 'output', head: 'Output per hour', kind: 'num', width: 62 },
    { key: 'currency', head: 'Currency', kind: 'text', width: 46 }, { key: 'origin', head: 'Converted from', kind: 'said', width: 120 }, { key: 'code', head: 'Code', kind: 'text', width: 70 }, { key: 'supplier', head: 'Supplier', kind: 'text', width: 90 }, { key: 'drop', head: 'Remove', kind: 'act' },
  ], (r, k, v) => void this.change(r, k, v), (r) => void this.drop(r), 'The price list is empty. Add an item, or import a CSV or XLSX file with the columns Item, Unit and Price.');

  constructor() {
    super('Price List', 1240);
    this.find.placeholder = t('Search by name, code, trade or supplier');
    this.find.setAttribute('aria-label', this.find.placeholder);
    this.find.addEventListener('input', () => void this.load());
    const bar = el('<div class="tk-tools"></div>');
    bar.append(this.find, button('Add an item', () => this.fresh(), 'primary'), button('Import...', () => void this.bring()), button('Export...', () => void this.send()), button('Crews...', () => openCrews()));
    this.body.append(bar, this.grid.el, this.rep.el);
    this.button('Update this job...', 'ghost', () => void updateJob((lines, bad) => this.rep.set(lines, bad)));
    this.button('Close', 'primary', () => this.close());
    heard.add(() => { if (this.isOpen) this.paint(); });
  }

  show(): void { this.open(this.find); this.rep.set([t('Prices are per unit. What you type in a job goes into this list by itself; a price you change here stays until you change it here again.')]); void loadCrews(); void this.load(); }

  private paint(): void { this.grid.set(this.rows); }

  private async load(): Promise<void> {
    const mine = ++this.seq;
    try {
      const r = await req<Json>('GET', `${URL}/prices?q=${enc(this.find.value)}&most=${SHOW}`);
      if (mine !== this.seq) return;
      this.units = [['', '-'], ...(r.units as string[]).map((u): [string, string] => [u, u])];
      this.rows = [...this.rows.filter((x) => x.blank), ...(r.rows as Json[]).map((x) => ({ ...x, id: `p|${x.name}` }))];
      this.paint();
      if (Number(r.found) > SHOW) this.rep.set([`${SHOW} / ${r.found} ${t('shown. Type in the search to narrow the list.')}`]);
    } catch (e) { this.rep.set([text(e)], true); }
  }

  private fresh(): void {
    this.rows = [{ id: `n|${++this.blank}`, blank: true, name: '', unit: 'm2', currency: String(bim.review?.takeoff?.currency ?? '') }, ...this.rows];
    this.paint();
    this.grid.el.querySelector<HTMLInputElement>('tbody input')?.focus();
  }

  private async change(r: Json, key: string, v: string | boolean): Promise<void> {
    if (r.blank) {
      r[key] = v;
      if (!r.name) { this.rep.set([t('Type the name of the item first.')], true); return; }
    }
    const { id, blank, name, when, own, ...rest } = r;
    const values = blank ? { ...rest, new: true } : key === 'name' ? {} : { [key]: v };
    try {
      const out = (await req<Json>('PUT', `${URL}/prices`, { was: blank ? '' : name, name: key === 'name' ? v : name, values })).row as Json;
      if (blank) { r.blank = false; r.id = id; }
      Object.assign(r, out);
      this.paint();
      this.rep.set([`${t('Saved')} ${out.name}`]);
    } catch (e) { this.rep.set([text(e)], true); this.paint(); }
  }

  private async drop(r: Json): Promise<void> {
    try {
      if (!r.blank) await req<Json>('POST', `${URL}/prices/remove`, { names: [r.name] });
      this.rows = this.rows.filter((x) => x !== r);
      this.paint();
    } catch (e) { this.rep.set([text(e)], true); }
  }

  private async bring(): Promise<void> {
    const path = await pickPath('open', 'Import Prices', '', LISTS, 'Import');
    if (!path) return;
    const mine = String(bim.review?.takeoff?.currency ?? 'USD');
    let body: Json = { path, currency: mine };
    try {
      let look = await req<Json>('POST', `${URL}/prices/import`, { ...body, dry: true });
      const from = (look.money as Json[]).map((m) => String(m.currency)).filter((c) => c !== mine), signs = look.asked as Json[];
      if (from.length || signs.length) {
        const told = await askMoney({ title: t('Currency of the prices'), to: mine, from, signs, plain: Number(look.plain), had: (bim.review?.takeoff?.exchange ?? {}) as Json, ok: 'Go on' });
        if (!told) return;
        body = { ...body, ...told };
        look = await req<Json>('POST', `${URL}/prices/import`, { ...body, dry: true });
      }
      const turned = (look.rows as Json[]).filter((r) => r.origin).slice(0, 3).map((r) => `${r.name}: ${r.origin} > ${amountIn(r.unit_cost || r.labour || r.plant || r.sub, String(r.currency))} ${r.currency}`);
      const said = (w: Json): string => `${t('Line')} ${w.line}: ${w.name}${w.name ? ', ' : ''}${t(String(w.why))}`;
      const left = look.wrong as Json[], open = (look.unsure ?? []) as Json[];
      const wrong = [...left.slice(0, 6).map((w) => `${t('Left out')}, ${said(w)}`), Number(look.bad) > 6 ? `${Number(look.bad) - 6} ${t('more left out')}` : '', ...open.slice(0, 6).map((w) => `${t('Please check')}, ${said(w)}`), open.length > 6 ? `${open.length - 6} ${t('more to check')}` : ''].filter(Boolean);
      const ok = Number(look.read) > 0 && await confirmAction(t('Import Prices'), `${look.read} ${t('prices read')}: ${look.new} ${t('new')}, ${look.changed} ${t('changed')}, ${look.bad} ${t('left out')}. ${(look.columns as string[]).map((c) => t(c)).join(', ')}.${turned.length ? ` ${turned.join('; ')}.` : ''}${wrong.length ? ` ${wrong.slice(0, 3).join('; ')}${wrong.length > 3 ? '; ...' : '.'}` : ''}`, 'Import');
      if (!ok) { this.rep.set(wrong, wrong.length > 0); return; }
      const r = await req<Json>('POST', `${URL}/prices/import`, body);
      await Promise.all([loadCrews(), loadRecipes()]);
      await this.load();
      this.rep.set([`${r.read} ${t('prices imported')}${Number(r.assemblies) ? ` · ${r.assemblies} ${t('assemblies')}` : ''}${Number(r.crews) ? ` · ${r.crews} ${t('crews')}` : ''}`, ...wrong], wrong.length > 0);
      bim.emit();
    } catch (e) { this.rep.set([text(e)], true); }
  }

  private async send(): Promise<void> {
    const path = await pickPath('save', 'Export Prices', 'prices.xlsx', LISTS, 'Export');
    if (!path) return;
    try { const r = await req<Json>('POST', `${URL}/prices/export`, { path }); this.rep.set([`${r.prices} ${t('prices')} · ${r.path}`]); } catch (e) { this.rep.set([text(e)], true); }
  }
}

export async function updateJob(tell: (lines: string[], bad?: boolean) => void): Promise<void> {
  const dry = await bim.reviewCall<Json>('POST', 'takeoff/prices', { dry: true });
  if (!dry) return;
  const r = dry.result as Json, rows = r.rows as Json[], odd = (r.odd ?? []) as string[];
  if (!rows.length) { tell([t('Every price of this job is that of the list, or the list does not have it.'), ...odd.slice(0, 3)], odd.length > 0); return; }
  const names = [...new Set(rows.map((x) => `${x.name} ${Number(x.was).toFixed(2)} > ${Number(x.now).toFixed(2)}`))];
  if (!await confirmAction(t('Update Prices'), `${rows.length} ${t('prices change')}: ${names.slice(0, 6).join('; ')}${names.length > 6 ? '; ...' : ''}. ${t('Direct cost')} ${Number(r.before).toFixed(2)} > ${Number(r.after).toFixed(2)}.`, 'Update')) return;
  if (await bim.reviewCall('POST', 'takeoff/prices', {})) tell([`${rows.length} ${t('prices updated')}`, ...odd.slice(0, 3)], odd.length > 0);
}

export class Crews extends Dialog {
  private now: Json = { name: '', members: [] };
  private readonly pick = el<HTMLSelectElement>('<select class="cv-input"></select>');
  private readonly name = el<HTMLInputElement>('<input class="cv-input" type="text" spellcheck="false" autocomplete="off">');
  private readonly rep = said();
  private readonly grid = editGrid([{ key: 'role', head: 'Role', kind: 'text', width: 180 }, { key: 'count', head: 'People', kind: 'num', width: 70 }, { key: 'rate', head: 'Rate per hour', kind: 'num', width: 90 }, { key: 'drop', head: 'Remove', kind: 'act' }],
    (r, k, v) => { (this.now.members as Json[])[Number(r.id)][k] = k === 'role' ? v : String(v); this.paint(); },
    (r) => { this.now.members = (this.now.members as Json[]).filter((_m, i) => i !== Number(r.id)); this.paint(); }, 'Add the people of the crew.', 'tk-grid is-short');

  constructor() {
    super('Crews', 560);
    this.pick.setAttribute('aria-label', t('Crew'));
    this.pick.addEventListener('change', () => this.take(this.pick.value));
    this.name.addEventListener('input', () => { this.now.name = this.name.value; });
    const bar = el('<div class="tk-tools"></div>');
    bar.append(this.pick, button('New crew', () => { this.pick.value = ''; this.take(''); this.name.focus(); }), button('Remove', () => void this.drop()));
    this.body.append(bar);
    this.field(t('Name'), this.name);
    this.body.append(this.grid.el, buttons(button('Add a person', () => { (this.now.members as Json[]).push({ role: '', count: 1, rate: 0 }); this.paint(); const all = this.grid.el.querySelectorAll<HTMLInputElement>('tbody tr:last-child input'); all[0]?.focus(); })), this.rep.el);
    this.button('Close', 'ghost', () => this.close());
    this.button('Save', 'primary', () => void this.save());
    heard.add(() => { if (this.isOpen) this.list(); });
  }

  show(): void { this.open(this.pick); this.rep.set([t('Give an item a crew and what the crew does in an hour. The labour price is the pay of the crew divided by that.')]); void loadCrews().then(() => { if (!this.now.name) this.take(String(crews[0]?.name ?? '')); }); }

  private list(): void { options(this.pick, [['', t('New crew')], ...crewRows()]); if (this.now.name) this.pick.value = String(this.now.name); }

  private take(name: string): void {
    const c = [...crews, ...((bim.review?.takeoff?.crews ?? []) as Json[])].find((x) => x.name === name);
    this.now = { name, members: ((c?.members ?? [{ role: '', count: 1, rate: 0 }]) as Json[]).map((m) => ({ ...m })) };
    this.name.value = name;
    this.list();
    this.paint();
  }

  private paint(): void {
    this.grid.set((this.now.members as Json[]).map((m, i) => ({ ...m, id: i })));
    const pay = (this.now.members as Json[]).reduce((n, m) => n + (Number(String(m.count).replace(',', '.')) || 0) * (Number(String(m.rate).replace(',', '.')) || 0), 0);
    this.rep.set([`${t('The crew costs')} ${pay.toFixed(2)} ${t('per hour')}`]);
  }

  private async save(): Promise<void> {
    try {
      if (bim.docId && bim.isBim()) {
        const r = await req<Json>('PUT', `/api/docs/${enc(bim.docId)}/review/takeoff/crews`, { values: this.now });
        bim.own(r.rev);
        bim.schedule(0, true);
      } else await req<Json>('PUT', `${URL}/crews`, { values: this.now });
      await loadCrews();
      this.rep.set([`${t('Saved')} ${this.now.name}`]);
    } catch (e) { this.rep.set([text(e)], true); }
  }

  private async drop(): Promise<void> {
    if (!this.pick.value) return;
    try { await req<Json>('DELETE', `${URL}/crews/${enc(this.pick.value)}`); this.now = { name: '', members: [] }; await loadCrews(); this.take(String(crews[0]?.name ?? '')); } catch (e) { this.rep.set([text(e)], true); }
  }
}

let list: PriceList | null = null, gang: Crews | null = null;
export function openPrices(): void { (list ??= new PriceList()).show(); }
export function openCrews(): void { (gang ??= new Crews()).show(); }

export function pricesPart(): Part {
  const s = section('Prices and crews');
  const rep = reportBox(2);
  const note = tip('');
  s.body.append(note, buttons(button('Price list...', () => openPrices(), 'primary'), button('Crews...', () => openCrews()), button('Update this job from the list', () => void updateJob((l, bad) => rep.set(l, bad)))), rep.el);
  setText(note, t('A new item takes its price, waste, pack and crew from the list when its name is there.'));
  void loadCrews();
  return { root: s.root, paint: () => undefined };
}
