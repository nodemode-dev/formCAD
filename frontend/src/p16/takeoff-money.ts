import { el, q, setText, setValue } from '../ui/dom';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { docUrl, req, text } from '../u8/net';
import { button, buttons, emptyWord, keyedList, note, numberCtl, reportBox, section, selectCtl, stacked, textField, tip } from './kit';
import { toolButtons } from './review-tools';
import { ropts } from './review-view';
import { bim, type Json } from './store';
import { keepBid, markups, openLetter, openQuotes } from './takeoff-bid';
import { topts } from './takeoff-draw';
import { issueWords } from './takeoff-more';
import { money, options, table, type Part } from './takeoff-sets';

const enc = encodeURIComponent;
let recipes: Json[] = [];

export async function loadRecipes(): Promise<Json[]> {
  try { recipes = ((await req<Json>('GET', '/api/review/takeoff/recipes')).recipes ?? []) as Json[]; } catch { recipes = []; }
  return recipes;
}
export const recipeRows = (none: string): Array<[string, string]> => [['', t(none)], ...recipes.map((r): [string, string] => [String(r.name), String(r.name)])];
export const recipeOf = (name: string): Json[] | null => { const r = recipes.find((x) => x.name === name); return r ? (r.formulas as Json[]) : null; };

const chosen = (): Json | undefined => (bim.rsel?.kind === 'item' ? bim.selected() : undefined);
const patch = (b: Json): Promise<Json | null> => { const it = chosen(); return it ? bim.reviewCall<Json>('PATCH', `takeoff/items/${enc(String(it.id))}`, b) : Promise.resolve(null); };

export function itemPart(changed: () => void): Part {
  const s = section('Picked item');
  const state = note('');
  const name = textField('Name', '', (v) => void patch({ name: v }));
  const group = textField('Assembly for the bid', '', (v) => void patch({ assembly: v }));
  const cost = numberCtl('Unit cost', 0, () => void patch({ unit_cost: cost.get() ?? 0 }));
  const work = numberCtl('Labour per unit', 0, () => void patch({ labour: work.get() ?? 0 }));
  const waste = numberCtl('Waste %', 0, () => void patch({ waste: waste.get() ?? 0 }));
  const depth = textField('Depth or height', '0', (v) => void patch({ depth: v || '0' }));
  const slope = textField('Slope (25%, 30° or 4:12)', '0', (v) => void patch({ slope: v || '0' }));
  const row = el('<div class="bim-toolrow"></div>');
  const paintHole = toolButtons(row, [['hole', 'Cut a hole out of the area']]);
  const pick = stacked(selectCtl('Recipe', []));
  const tb = table(['Material', 'Formula', 'Unit', 'Unit cost', 'Labour', 'Quantity', 'Total', ''], 'take-formulas');
  emptyWord(tb.el, t('No recipe. The item counts with its own unit cost.'));
  const save = textField('Name for this recipe', '');
  const rep = reportBox(2);
  const keys = ['name', 'expr', 'unit', 'unit_cost', 'labour'];
  const lines = (): Json[] => ((chosen()?.formulas ?? []) as Json[]).map((f) => ({ ...f }));
  const render = keyedList<Json>(tb.body, (f) => {
    const tr = el(`<tr>${keys.map((k) => `<td><input class="bim-cell" type="text" spellcheck="false" autocomplete="off" data-k="${k}"></td>`).join('')}<td class="take-num"></td><td class="take-num"></td><td><button class="bim-mini" type="button"></button></td></tr>`);
    const i = Number(f.i);
    ['Material', 'Formula', 'Unit', 'Unit cost', 'Labour', 'Quantity', 'Total'].forEach((h, k) => { (tr.children[k] as HTMLElement).dataset.h = t(h); });
    setText(q(tr, 'button'), t('Remove'));
    tr.querySelectorAll<HTMLInputElement>('input').forEach((inp) => {
      inp.setAttribute('aria-label', t(inp.dataset.k === 'expr' ? 'Formula' : inp.dataset.k === 'name' ? 'Material' : inp.dataset.k === 'unit' ? 'Unit' : inp.dataset.k === 'labour' ? 'Labour' : 'Unit cost'));
      inp.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') inp.blur(); });
      inp.addEventListener('change', () => { const all = lines(); const k = inp.dataset.k ?? ''; all[i][k] = k === 'unit_cost' || k === 'labour' ? Number(inp.value.replace(',', '.')) || 0 : inp.value; if (k === 'labour') { delete all[i].crew; delete all[i].output; } void patch({ formulas: all }).then((r) => { if (!r) bim.emit(); }); });
    });
    q(tr, 'button').addEventListener('click', () => void patch({ formulas: lines().filter((_x, k) => k !== i) }));
    return tr;
  }, (tr, f) => {
    const m = f.m as Json | undefined;
    tr.querySelectorAll<HTMLInputElement>('input').forEach((inp) => setValue(inp, String(f[inp.dataset.k ?? ''] ?? '')));
    setText(tr.children[5], m ? `${Number(m.quantity).toFixed(2)}` : '');
    setText(tr.children[6], m ? money(m.total) : '');
  }, (f) => `${f.item}|${f.i}`);
  const gone = button('Remove it', () => { const it = chosen(); if (it) { bim.select(null); void bim.reviewCall('DELETE', `takeoff/items/${enc(String(it.id))}`); } else toast(t('Pick an item first.'), 'info'); });
  s.body.append(state.el, name.el, group.el, cost.el, work.el, waste.el, buttons(gone), depth.el, slope.el, row, pick.el, buttons(button('Use the recipe', () => { const f = recipeOf(pick.get()); if (f) void patch({ formulas: f }); }, 'primary'),
    button('Add a line', () => void patch({ formulas: [...lines(), { name: t('Material'), expr: 'q', unit: String(chosen()?.unit ?? ''), unit_cost: 0, labour: 0 }] }))),
  tip(t('A formula turns the measurement into a material: q is the quantity, a the area, p the outline length, h the length around cut-outs, d the depth in metres, l the length, v the volume, t the width, o the openings, w the waste as a factor, and lf, sf and cy the length, area and volume in feet and yards. Repeats are multiplied after it. Example: ceil(a*1.1/11.52).')), tb.el, save.el,
  buttons(button('Save as my recipe', () => {
    const it = chosen();
    if (!it || !lines().length || !save.get()) { rep.set([t('Pick an item that has a recipe, and type a name for it.')], true); return; }
    void req<Json>('PUT', '/api/review/takeoff/recipes', { name: save.get(), kind: it.kind, formulas: lines() }).then(async () => { await loadRecipes(); rep.set([`${t('Saved')} ${save.get()}`]); changed(); }).catch((e) => rep.set([text(e)], true));
  }), button('Forget my recipe', () => { if (pick.get()) void req<Json>('DELETE', `/api/review/takeoff/recipes/${enc(pick.get())}`).then(async () => { await loadRecipes(); changed(); }).catch((e) => toast(text(e), 'error')); }),
  button('It is right now', () => void patch({ flag: '' }))), rep.el);
  return {
    root: s.root,
    paint() {
      const it = chosen();
      const free = !!it;
      state.set(!it ? t('Click an item in the list or on the sheet. Drag its corners to change it; double-click a corner to remove it.') : ((it.issue ?? []) as string[]).length ? issueWords(it) : it.flag ? `${t(it.flag === 'check' ? 'Check this one' : 'Followed the drawing')}: ${it.flag_note ?? ''}` : `${it.id} · ${t('drag its corners on the sheet to change it')}`, it?.flag === 'check' || !!((it?.issue ?? []) as string[]).length);
      setValue(name.input as HTMLInputElement, String(it?.name ?? ''));
      setValue(group.input as HTMLInputElement, String(it?.assembly ?? ''));
      setValue(cost.input as HTMLInputElement, String(Number(Number(it?.unit_cost ?? 0).toFixed(4))));
      setValue(work.input as HTMLInputElement, String(Number(Number(it?.labour ?? 0).toFixed(4))));
      setValue(waste.input as HTMLInputElement, String(it?.waste ?? 0));
      setValue(depth.input as HTMLInputElement, String(it?.depth ?? 0));
      setValue(slope.input as HTMLInputElement, it?.slope ? `${Number(Number(it.slope).toFixed(3))}%` : '0');
      options(pick.input as HTMLSelectElement, recipeRows('Choose a recipe'));
      const mats = (it?.materials ?? []) as Json[];
      render(free ? ((it.formulas ?? []) as Json[]).map((f, i) => ({ ...f, i, item: it.id, m: mats[i] })) : []);
      paintHole();
    },
  };
}

export function bidPart(alts: Part): Part {
  const s = section('Bid');
  const set = (k: string, v: number | null): void => void bim.reviewCall('PUT', 'takeoff/bid', { [k]: v ?? 0 });
  const over = numberCtl('Overhead (%)', 10, () => set('overhead', over.get()));
  const prof = numberCtl('Profit (%)', 8, () => set('profit', prof.get()));
  const tax = numberCtl('Tax (%)', 0, () => set('tax', tax.get()));
  const tb = table(['Assembly', 'Material', 'Labour', 'Total']);
  const rep = reportBox(2);
  const render = keyedList<Json>(tb.body, () => el('<tr><td></td><td class="take-num"></td><td class="take-num"></td><td class="take-num"></td></tr>'), (tr, r) => {
    [r.name, r.material === '' ? '' : money(r.material), r.labour === '' ? '' : money(r.labour), money(r.total)].forEach((v, i) => setText(tr.children[i], String(v)));
  }, (r) => String(r.key));
  let sig = '';
  const more = markups();
  s.body.append(over.el, prof.el, tax.el, more.el, tb.el, rep.el, buttons(button('Bid letter...', () => openLetter(), 'primary'), button('Compare quotes...', () => openQuotes())));
  return {
    root: s.root,
    paint() {
      const tk = (bim.review?.takeoff ?? {}) as Json;
      const use = (tk.bid ?? {}) as Json;
      over.set(Number(use.overhead ?? 10)); prof.set(Number(use.profit ?? 8)); tax.set(Number(use.tax ?? 0));
      more.paint();
      const now = `${bim.docId}|${bim.review?.rev}|${tk.total}|${JSON.stringify([use, tk.alternates, tk.exchange, tk.quotes])}|${((tk.items ?? []) as Json[]).map((i) => `${i.name}${i.assembly}${i.line_total}${i.superseded}${i.state}`).join()}`;
      if (now === sig || !bim.docId) return;
      sig = now;
      const asked = bim.docId;
      void req<Json>('GET', docUrl(asked, 'review/takeoff/bid')).then((b) => {
        if (asked !== bim.docId) return;
        keepBid(b);
        const own = new Set(['overhead', 'profit', 'tax']);
        render([...((b.groups ?? []) as Json[]).map((g) => ({ ...g, key: `g${g.name}` })), { key: 'direct', name: t('Direct cost'), material: '', labour: '', total: b.direct },
          ...((b.lines ?? []) as Json[]).map((x) => ({ key: x.id, name: own.has(String(x.id)) ? t(String(x.name)) : x.name, material: '', labour: '', total: x.value }))]);
        rep.set([`${t('Bid')} ${money(b.total)} ${b.currency}`, ((b.exchange ?? []) as Json[]).map((x) => `${money(x.total)} ${x.currency}`).join(' · ')]);
        alts.paint();
      }).catch((e) => { sig = ''; rep.set([text(e)], true); });
    },
  };
}

export function measureExtras(body: HTMLElement): () => void {
  const group = textField('Assembly for the bid', '', (v) => { ropts.assembly = v; });
  const gives = stacked(selectCtl('What to work out', [['', 'What I draw'], ['area', 'Area: a wall from its length and height'], ['volume', 'Volume: with the depth or width'], ['perimeter', 'Perimeter of an area']], () => { topts.gives = gives.get(); }));
  const depth = textField('Depth or height', '', (v) => { topts.depth = v; });
  const slope = textField('Slope (25%, 30° or 4:12)', '', (v) => { topts.slope = v; });
  const times = numberCtl('Times (repeats)', 1, () => { topts.times = Number(times.get() ?? 1); });
  const pick = selectCtl('Recipe for new items', [], () => { ropts.recipe = recipeOf(pick.get()); });
  body.append(gives.el, depth.el, slope.el, times.el, group.el, pick.el);
  return () => options(pick.input as HTMLSelectElement, recipeRows('No recipe'));
}
