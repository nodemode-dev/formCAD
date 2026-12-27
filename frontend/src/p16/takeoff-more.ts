import { el, setClass, setText, setTitle, setValue } from '../ui/dom';
import { t } from '../ui/i18n';
import { promptName } from '../ui/dialogs';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { docUrl, req, text } from '../u8/net';
import { button, buttons, checkCtl, emptyWord, keyedList, numberCtl, reportBox, selectCtl, stacked, textField, tip } from './kit';
import { sendReview } from './review-button';
import { unitWord } from './review-over';
import { bim, type Json } from './store';
import { topts } from './takeoff-draw';
import { askMoney } from './takeoff-currency';
import { section } from './takeoff-fold';
import { editGrid } from './takeoff-grid';
import { crewRows } from './takeoff-prices';
import { money, options, sheetName, table, type Part } from './takeoff-sets';

const FILES: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }, { name: 'PDF with coloured sheets', extensions: ['pdf'] }];
const enc = encodeURIComponent;
export const COLOURS: Array<[string, string]> = [['', 'By item name'], ['1', 'Blue'], ['2', 'Orange'], ['3', 'Green'], ['4', 'Purple'], ['5', 'Cyan'], ['6', 'Red'], ['7', 'Olive'], ['8', 'Brown']];
export const PATTERNS: Array<[string, string]> = [['', 'Filled'], ['lines', 'Hatched'], ['cross', 'Crossed'], ['outline', 'Outline only']];
const UNITS: Array<[string, string]> = [['', 'As the project'], ['m', 'm'], ['ft', 'ft'], ['yd', 'yd'], ['m2', 'm²'], ['ft2', 'ft²'], ['yd2', 'yd²'], ['sq', 'sq (100 ft²)'], ['ha', 'ha'], ['m3', 'm³'], ['ft3', 'ft³'], ['yd3', 'yd³'], ['l', 'l'], ['kg', 'kg'], ['t', 't'], ['lb', 'lb']];
export const ISSUES: Record<string, string> = { scale: 'The sheet has no scale, so this is not counted.', region: 'It lies partly in a region with another scale.', crossed: 'Its outline crosses itself; every part is counted once.',
  holes: 'Its cut-outs overlap or reach outside; they are counted once.', openings: 'Its openings are larger than the wall.', height: 'Type its depth or height; until then it is not counted.', width: 'Type its width; until then it is not counted.', formula: 'A formula of its recipe has no result.', output: 'Type what its crew does in an hour; until then it has no labour cost.' };
export const issueWords = (r: Json): string => ((r.issue ?? []) as string[]).map((i) => t(ISSUES[i] ?? i)).join(' ');
const items = (): Json[] => (bim.review?.takeoff?.items ?? []) as Json[];
const chosen = (): Json | undefined => (bim.rsel?.kind === 'item' ? bim.selected() : undefined);

export function detailsPart(): Part {
  const s = section('Details for new items');
  const trade = textField('Trade', '', (v) => { topts.trade = v; }), storey = textField('Storey', '', (v) => { topts.storey = v; }), zone = textField('Zone', '', (v) => { topts.zone = v; });
  const width = textField('Width or thickness', '', (v) => { topts.width = v; }), sides = selectCtl('Wall faces', [['1', 'One side'], ['2', 'Both sides']], () => { topts.sides = sides.get(); });
  const drop = textField('Length of each drop', '', (v) => { topts.drop = v; }), drops = numberCtl('Number of drops', 1, () => { topts.drops = Number(drops.get() ?? 1); });
  const pack = numberCtl('Sold in packs of', 0, () => { topts.pack = Number(pack.get() ?? 0); }), unit = selectCtl('Unit', UNITS, () => { topts.unit = unit.get(); });
  const colour = selectCtl('Colour', COLOURS, () => { topts.colour = colour.get(); bim.emit(); }), pattern = selectCtl('Pattern', PATTERNS, () => { topts.pattern = pattern.get(); });
  s.body.append(trade.el, storey.el, zone.el, width.el, sides.el, drop.el, drops.el, pack.el, unit.el, colour.el, pattern.el, tip(t('Sizes are in mm, or type the unit: 2.4m, 60cm, 8\'6", 6in.')));
  return { root: s.root, paint: () => undefined };
}

export function openingsText(rows: Json[]): string { return rows.map((o) => `${o.w}x${o.h}${Number(o.n) === 1 ? '' : `x${o.n}`}`).join(', '); }

export function readOpenings(v: string): Json[] | null {
  const out: Json[] = [];
  for (const one of v.split(/[,;]\s+|;|,(?=\s*\d+(?:\.\d+)?\s*(?:mm|cm|m|ft|in|'|")?\s*x)/i).map((x) => x.trim()).filter(Boolean)) {
    const [w, h, n, more] = one.split(/\s*[x×]\s*/i);
    if (!w || !h || more !== undefined || (n !== undefined && !(Number(n) >= 0))) return null;
    out.push({ w, h, n: n === undefined ? 1 : Number(n) });
  }
  return out;
}

export function morePart(): Part {
  const s = section('More about the picked item');
  const all = checkCtl('Change every item with this name', false);
  const patch = (b: Json): void => {
    const it = chosen();
    if (!it) return;
    const ids = all.get() ? items().filter((x) => x.name === it.name && x.kind === it.kind && !x.superseded).map((x) => x.id) : [it.id];
    void bim.reviewCall('PATCH', 'takeoff/items', { ids, values: b }).then((r) => { if (!r) bim.emit(); });
  };
  const word = (label: string, key: string): ReturnType<typeof textField> => textField(label, '', (v) => patch({ [key]: v }));
  const size = (label: string, key: string): ReturnType<typeof textField> => textField(label, '0', (v) => patch({ [key]: v || '0' }));
  const gives = selectCtl('It gives', [['', 'What was drawn'], ['length', 'Length'], ['area', 'Area'], ['volume', 'Volume'], ['perimeter', 'Perimeter'], ['weight', 'Weight']], () => patch({ gives: gives.get() }));
  const times = size('Times (repeats)', 'times'), width = size('Width or thickness', 'width'), drop = size('Length of each drop', 'drop'), drops = size('Number of drops', 'drops'), pack = size('Sold in packs of', 'pack');
  const sides = selectCtl('Wall faces', [['1', 'One side'], ['2', 'Both sides']], () => patch({ sides: Number(sides.get()) }));
  const rep = reportBox(1);
  const holes = stacked(textField('Openings to deduct (width x height x number)', '', (v) => { const rows = readOpenings(v); if (!rows) { rep.set([t('Type openings as 900x2100x2, 1200x1200.')], true); return; } rep.set([]); patch({ openings: rows }); }));
  const trade = word('Trade', 'trade'), storey = word('Storey', 'storey'), zone = word('Zone', 'zone');
  const unit = selectCtl('Unit', UNITS, () => patch({ unit: unit.get() })), colour = selectCtl('Colour', COLOURS, () => patch({ colour: colour.get() })), pattern = selectCtl('Pattern', PATTERNS, () => patch({ pattern: pattern.get() }));
  const gang = selectCtl('Crew', [], () => patch({ crew: gang.get() })), output = size('What the crew does in an hour', 'output'), plant = size('Equipment per unit', 'plant'), sub = size('Subcontract per unit', 'sub');
  const alt = word('Belongs to alternate', 'alternate'), without = word('Left out when this alternate is taken', 'omitted_by');
  const more = button('Add more points to this count', () => { const it = chosen(); if (it?.kind !== 'count' || it.source === 'model') { rep.set([t('Pick a counted item first.')], true); return; } bim.setTool(''); bim.setTool('count'); topts.addTo = String(it.id); });
  const to = stacked(selectCtl('Copy to', []));
  const what = selectCtl('Copy', [['one', 'The picked item'], ['sheet', 'Everything on this sheet']]);
  const as = textField('Storey of the copies', '');
  const copy = async (): Promise<void> => {
    const it = chosen();
    const ids = what.get() === 'sheet' ? items().filter((x) => x.set === bim.rset && Number(x.page) === bim.rpage).map((x) => x.id) : it && it.source !== 'model' ? [it.id] : [];
    if (!ids.length || !to.get()) { rep.set([t('Pick an item on the sheet and choose where to copy it.')], true); return; }
    const from = what.get() === 'sheet' ? { set: bim.rset, page: bim.rpage } : { set: String(it?.set), page: Number(it?.page) };
    const [set, page] = to.get().split('|');
    const at = page === '*' ? (((bim.review?.sets ?? []) as Json[]).find((x) => x.id === set)?.pages as Json[]).filter((p) => set !== from.set || Number(p.n) !== from.page).map((p) => ({ set, page: Number(p.n) })) : [{ set, page: Number(page) }];
    const r = await bim.reviewCall<Json>('POST', 'takeoff/copy', { ids, to: at, values: as.get() ? { storey: as.get() } : {} });
    if (!r) return;
    const out = r.result as Json, bare = out.unscaled as string[];
    rep.set([bare.length ? `${t('These sheets have no scale yet:')} ${bare.join(', ')}` : `${(out.items as string[]).length} ${t('copied')}`], bare.length > 0);
  };
  s.body.append(all.el, gives.el, times.el, width.el, sides.el, holes.el, drop.el, drops.el, pack.el, unit.el, gang.el, output.el, plant.el, sub.el, trade.el, storey.el, zone.el, stacked(alt).el, stacked(without).el, colour.el, pattern.el, buttons(more), what.el, to.el, as.el, buttons(button('Copy', () => void copy(), 'primary')), rep.el);
  const put = (f: { input: HTMLInputElement | HTMLSelectElement | HTMLButtonElement }, v: unknown): void => { if (document.activeElement !== f.input) setValue(f.input as HTMLInputElement, String(v ?? '')); };
  return {
    root: s.root,
    paint() {
      const it = chosen();
      put(gives, it?.gives ?? ''); put(times, it?.times ?? 1); put(width, it?.width ?? 0); put(drop, it?.drop ?? 0); put(drops, it?.drops ?? 1); put(pack, it?.pack ? Number(Number(it.pack).toFixed(4)) : 0); put(sides, it?.sides ?? 1);
      put(holes, openingsText((it?.openings ?? []) as Json[])); put(trade, it?.trade); put(storey, it?.storey); put(zone, it?.zone); put(unit, it?.show ?? ''); put(colour, it?.colour ?? ''); put(pattern, it?.pattern ?? '');
      const four = (v: unknown): number => Number(Number(v ?? 0).toFixed(4));
      options(gang.input as HTMLSelectElement, [['', t('No crew')], ...crewRows()]);
      put(gang, it?.crew ?? ''); put(output, four(it?.output)); put(plant, four(it?.plant)); put(sub, four(it?.sub)); put(alt, it?.alternate); put(without, it?.omitted_by);
      const rows: Array<[string, string]> = [];
      for (const x of (bim.review?.sets ?? []) as Json[]) {
        const pages = (x.pages ?? []) as Json[];
        if (pages.length > 1) rows.push([`${x.id}|*`, `${x.name} · ${t('every other sheet')}`]);
        for (const p of pages) if (x.id !== bim.rset || Number(p.n) !== bim.rpage) rows.push([`${x.id}|${p.n}`, `${x.name} · ${sheetName(p)}`]);
      }
      options(to.input as HTMLSelectElement, rows);
    },
  };
}

export function summaryPart(): Part {
  const s = section('Summary');
  const by = selectCtl('Group by', [['trade', 'Trade'], ['storey', 'Storey'], ['zone', 'Zone'], ['assembly', 'Assembly'], ['name', 'Item'], ['sheet', 'Sheet']], () => paint());
  const units = selectCtl('Units', [['metric', 'Metric'], ['imperial', 'Feet and yards']], () => void bim.reviewCall('PUT', 'takeoff/units', { units: units.get() }));
  const cur = textField('Currency', 'USD', (v) => void changeCurrency(v));
  const changeCurrency = async (v: string): Promise<void> => {
    const old = String(bim.review?.takeoff?.currency ?? 'USD'), now = v.trim().toUpperCase();
    if (now === old) return;
    // Somebody else may have typed a price that has not arrived here yet, and it must not change its currency without its amount.
    const job = await req<Json>('GET', docUrl(bim.docId, 'review')).then((r) => (r.takeoff as Json).items as Json[]).catch(() => items());
    const priced = job.some((i) => Number(i.line_total) > 0);
    const known = Number((bim.review?.takeoff?.exchange as Json | undefined)?.[now]);
    const told = priced && /^[A-Z]{3}$/.test(now) ? await askMoney({ title: t('Exchange rate'), to: now, from: [old], had: known > 0 ? { [old]: 1 / known } : {}, ok: 'Change the prices', fixed: true }) : null;
    if (priced && !told && /^[A-Z]{3}$/.test(now)) { cur.set(old); return; }
    const rate = told ? told.rates[old] : null;
    if (!await bim.reviewCall('PUT', 'takeoff/units', { units: units.get(), currency: v, ...(rate === null ? {} : { rate }) })) bim.emit();
  };
  const rates = (): Json => ({ ...((bim.review?.takeoff?.exchange ?? {}) as Json) });
  const setRates = (r: Json): void => void bim.reviewCall('PUT', 'takeoff/exchange', { rates: r }).then((x) => { if (!x) bim.emit(); });
  const other = editGrid([{ key: 'id', head: 'Other currency', kind: 'said' }, { key: 'rate', head: 'One is worth', kind: 'num', width: 80 }, { key: 'drop', head: 'Remove', kind: 'act' }],
    (r, _k, v) => setRates({ ...rates(), [String(r.id)]: v }), (r) => { const all = rates(); delete all[String(r.id)]; setRates(all); }, 'No exchange rate. Prices and quotes in another currency need one.', 'tk-panel');
  const addRate = button('Add an exchange rate', () => void promptName(t('Currency and rate, such as EUR 1.08'), '', 'Add').then(async (v) => {
    const m = /^\s*([A-Za-z]{3})\s*(?:[=:]?\s*([\d.,]+))?\s*$/.exec(v ?? ''), one = m?.[1].toUpperCase() ?? '';
    if (m && !m[2]) {
      const told = await askMoney({ title: t('Exchange rate'), to: String(bim.review?.takeoff?.currency ?? 'USD'), from: [one], ok: 'Add', fixed: true });
      if (told?.rates[one]) setRates({ ...rates(), [one]: told.rates[one] });
    } else if (m) setRates({ ...rates(), [one]: m[2] }); else if (v) rep.set([t('Type three letters and a number, such as EUR 1.08.')], true);
  }));
  const work = table(['Labour hours', 'Hours', 'Total'], 'take-order');
  emptyWord(work.el, t('No item has a crew yet.'));
  const tb = table(['Group', 'Quantity', 'Total'], 'take-groups');
  emptyWord(tb.el, t('Nothing measured yet.'));
  const buy = table(['To order', 'Quantity', 'Total'], 'take-order');
  emptyWord(buy.el, t('Nothing to order yet.'));
  const rep = reportBox(2), sent = reportBox(2);
  const line = (n: number): HTMLElement => el(`<tr><td></td>${'<td class="take-num"></td>'.repeat(n)}</tr>`);
  const rows = keyedList<Json>(tb.body, () => line(2), (tr, r) => { setClass(tr, 'is-group', !!r.group); [r.name, r.said, money(r.total)].forEach((v, i) => setText(tr.children[i], String(v))); }, (r) => String(r.key));
  const order = keyedList<Json>(buy.body, () => line(2), (tr, r) => { [r.name, qty(r.order, r.unit), money(r.total)].forEach((v, i) => setText(tr.children[i], String(v))); setTitle(tr, `${t('Needed with waste')} ${qty(r.need, r.unit)}${Number(r.pack) ? ` · ${t('Sold in packs of')} ${Number(Number(r.pack).toFixed(4))}` : ''}`); }, (r) => `${r.name}|${r.unit}`);
  let sig = '', seq = 0;
  const save = button('Export...', () => void pickPath('save', 'Export Takeoff', 'takeoff.xlsx', FILES, 'Export').then(async (p) => {
    if (!p) return;
    try { const r = await req<Json>('POST', docUrl(bim.docId, 'review/takeoff/book/export'), { path: p }); sent.set([String(r.path), `${r.items} ${t('items')}${r.sheets ? ` · ${r.sheets} ${t('coloured sheets')}` : ''}`]); } catch (e) { sent.set([text(e)], true); }
  }), 'primary');
  const pay = keyedList<Json>(work.body, () => line(2), (tr, r) => { setClass(tr, 'is-group', !!r.group); [r.name, Number(r.hours).toFixed(1), money(r.cost)].forEach((v, i) => setText(tr.children[i], String(v))); }, (r) => String(r.key));
  s.body.append(by.el, units.el, cur.el, tb.el, rep.el, buy.el, work.el, buttons(save), sent.el, other.el, buttons(addRate), sendReview('Takeoff', () => [s.root]));
  const paint = (): void => {
    const tk = (bim.review?.takeoff ?? {}) as Json;
    units.set(String(tk.units ?? 'metric')); cur.set(String(tk.currency ?? 'USD'));
    other.set(Object.entries(rates()).map(([id, rate]) => ({ id, rate })));
    const now = `${bim.docId}|${by.get()}|${tk.total}|${tk.currency}|${tk.units}|${items().map((i) => [i.id, i.name, i.trade, i.storey, i.zone, i.assembly, i.quantity, i.line_total, i.superseded, i.pack, i.state, i.hours, i.crew].join()).join(';')}|${JSON.stringify(tk.crews)}`;
    if (now === sig || !bim.docId || !bim.review) return;
    sig = now;
    const mine = ++seq;
    void req<Json>('GET', docUrl(bim.docId, `review/takeoff/summary?by=${enc(by.get())}`)).then((r) => {
      if (mine !== seq) return;
      rows(((r.groups ?? []) as Json[]).flatMap((g) => [{ key: `g|${g.name}`, group: true, name: g.name === 'Not set' ? t('Not set') : g.name, said: '', total: g.total },
        ...((g.lines ?? []) as Json[]).map((n) => ({ key: `n|${g.name}|${n.name}|${n.unit}`, name: n.name, said: qty(n.quantity, n.unit), total: n.total }))]));
      order((r.order ?? []) as Json[]);
      pay([...((r.labour_hours?.crews ?? []) as Json[]).map((c) => ({ ...c, group: true, key: `c|${c.name}` })), ...((r.labour_hours?.roles ?? []) as Json[]).map((c) => ({ ...c, key: `r|${c.name}` }))]);
      rep.set([`${t('Total')} ${money(r.total)} ${r.currency}`, Number(r.uncounted) ? `${r.uncounted} ${t('not counted: no scale or a size is missing')}` : ''], Number(r.uncounted) > 0);
    }).catch((e) => { sig = ''; rep.set([text(e)], true); });
  };
  return { root: s.root, paint };
}

const qty = (v: unknown, unit: unknown): string => `${Number(v ?? 0).toFixed(unit === 'each' && Number.isInteger(Number(v)) ? 0 : 2)} ${unitWord(unit)}`;

export function comparePart(): Part {
  const s = section('Drawings against the building');
  const match = stacked(selectCtl('The picked item is', [], () => { const it = chosen(); if (it) void bim.reviewCall('PATCH', `takeoff/items/${enc(String(it.id))}`, { match: match.get() }); }));
  const tb = table(['Item', 'Building', 'Measured', 'Off by']);
  emptyWord(tb.el, t('Take the quantities from the building first.'));
  const rep = reportBox(2);
  const rows = keyedList<Json>(tb.body, () => el('<tr><td></td><td class="take-num"></td><td class="take-num"></td><td class="take-num"></td></tr>'), (tr, r) => {
    [r.name, qty(r.model, r.unit), r.items ? qty(r.measured, r.unit) : t('not measured'), r.items && r.percent !== null ? `${Number(r.percent) > 0 ? '+' : ''}${Number(r.percent).toFixed(1)}%` : ''].forEach((v, i) => setText(tr.children[i], String(v)));
    setClass(tr, 'is-over', !!r.items && !r.ok);
  }, (r) => String(r.name));
  let sig = '';
  s.body.append(tip(t('Pick a measured item and say which quantity of the building it should agree with. Items with the same name are matched by themselves.')), match.el, tb.el, rep.el);
  return {
    root: s.root,
    paint() {
      const it = chosen(), model = [...new Set(items().filter((x) => x.source === 'model').map((x) => String(x.name)))];
      options(match.input as HTMLSelectElement, [['', t('Matched by its name')], ...model.map((n): [string, string] => [n, n])]);
      if (document.activeElement !== match.input) setValue(match.input as HTMLSelectElement, String(it?.match ?? ''));
      const now = `${bim.docId}|${items().map((i) => [i.id, i.name, i.match, i.quantity, i.unit, i.superseded].join()).join(';')}`;
      if (now === sig || !bim.docId) return;
      sig = now;
      if (!model.length) { rows([]); rep.set([]); return; }
      void req<Json>('GET', docUrl(bim.docId, 'review/takeoff/compare')).then((r) => {
        rows((r.rows ?? []) as Json[]);
        const odd = (r.unlike ?? []) as Json[];
        rep.set(odd.map((o) => `${o.name}: ${unitWord(o.unit)} ${t('cannot be compared with')} ${unitWord(o.model_unit)}`), odd.length > 0);
      }).catch((e) => { sig = ''; rep.set([text(e)], true); });
    },
  };
}
