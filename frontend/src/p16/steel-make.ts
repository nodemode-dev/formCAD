import { el, setText } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { req, text } from '../u8/net';
import { barGrips } from './bar-grips';
import { button, buttons, checkCtl, idField, numberCtl, reportBox, section, selectCtl, textField, tip } from './kit';
import { bim, type Json } from './store';
import { fill } from './structure-words';

const BOOK: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }];
type Section = ReturnType<typeof section>;
type Num = ReturnType<typeof numberCtl>;

const at = (tail: string): string => `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/${tail}`;
const picked = (): string => (bim.pick?.model === 'B' ? bim.pick.guid : '');

export function points(s: string): number[][] | null {
  const out = s.split(';').map((p) => p.trim()).filter(Boolean).map((p) => p.split(',').map((x) => Number(x.trim())));
  return out.length && out.every((p) => p.length === 2 && p.every(Number.isFinite)) ? out : null;
}

const FACTORS: [string, string, number][] = [['gM0', 'Steel section, gamma M0', 1], ['gM1', 'Buckling, gamma M1', 1], ['gM2', 'Bolts, welds, net sections, gamma M2', 1.25], ['gC', 'Concrete, gamma C', 1.5],
  ['acc', 'Long-term concrete, alpha cc', 1], ['fck', 'Concrete strength fck (N/mm2)', 30], ['bj', 'Grout, beta j', 0.667], ['spread', 'Load spread in the foundation', 1.5], ['friction', 'Friction under a base plate', 0.2]];

export function factorSets(changed: () => void): { el: HTMLElement; load(): Promise<void>; show(name: string): void } {
  const host = el('<div class="steel-factors"></div>');
  const pick = selectCtl('Factors', [], () => void use());
  const name = textField('Name of your own set', '');
  const grid = el('<div class="steel-factor-grid"></div>');
  const say = reportBox(1);
  const ctl = new Map<string, Num>(FACTORS.map(([k, label, v]) => [k, numberCtl(label, v)]));
  grid.append(...[...ctl.values()].map((c) => c.el));
  let sets: Json[] = [];
  let sig = '';
  let using = '';
  bim.onSwitch(() => { using = ''; });
  const fillIn = (): void => {
    const s = sets.find((x) => x.name === pick.get());
    if (s) for (const [k, c] of ctl) c.set(Math.round(Number((s.values as Json)[k]) * 1000) / 1000);
  };
  const load = async (): Promise<void> => {
    const r = await req<Json>('GET', '/api/steel/connection-factors').catch(() => null);
    if (!r) return;
    sets = r.sets as Json[];
    const now = JSON.stringify(sets);
    if (now === sig) return;
    sig = now;
    (pick.input as HTMLSelectElement).replaceChildren(...sets.map((s) => new Option(s.name === r.recommended ? t(String(s.name)) : String(s.name), String(s.name))));
    if (using) pick.set(using);
    fillIn();
  };
  const show = (n: string): void => { if (n === using) return; using = n; pick.set(n); fillIn(); };
  const use = async (): Promise<void> => {
    fillIn();
    const n = pick.get();
    const r = await bim.build('POST', 'steel/factors', { name: n });
    if (r) { using = n; changed(); }
  };
  const save = async (): Promise<void> => {
    try {
      const r = await req<Json>('PUT', '/api/steel/connection-factors', { name: name.get().trim(), values: Object.fromEntries([...ctl].map(([k, c]) => [k, c.get()])) });
      await load();
      pick.set(String(r.name));
      say.set([fill('{name} kept on this computer and used in this project', { name: r.name })]);
      await use();
    } catch (e) { say.set([text(e)], true); }
  };
  const drop = async (): Promise<void> => {
    try {
      await req('DELETE', `/api/steel/connection-factors?name=${encodeURIComponent(pick.get())}`);
      using = '';
      await load();
      await use();
    } catch (e) { say.set([text(e)], true); }
  };
  host.append(pick.el, grid, name.el, buttons(button('Keep as a set', () => void save()), button('Remove the set', () => void drop())), say.el);
  return { el: host, load, show };
}

export function shopSettings(): HTMLElement[] {
  const camber = numberCtl('Camber of the picked beam (mm)', 0);
  const minus = numberCtl('Length may be short by (mm)', 2);
  const plus = numberCtl('Length may be long by (mm)', 2);
  const mark = selectCtl('Marking of parts', [['punch', 'Punched outline'], ['powder', 'Powder outline'], ['none', 'No outline']]);
  const say = reportBox(1);
  const send = (ids: string[]): void => {
    const body: Json = { ids, tol_minus: minus.get() ?? 0, tol_plus: plus.get() ?? 0, mark: mark.get() };
    if (ids.length && /^B\d/.test(ids[0])) body.camber = camber.get() ?? 0;
    void bim.build('POST', 'steel/fabrication', body).then((r) => { if (r) say.set([ids.length ? fill('Kept on {id}. The NC1 file carries it.', { id: ids[0] }) : t('Kept for every piece of the project.')]); });
  };
  return [tip(t('Tolerance, camber and marking are written into the NC1 files of the pieces.')), camber.el, minus.el, plus.el, mark.el,
    buttons(button('Set on the picked piece', () => { const id = picked(); if (!id) { say.set([t('Pick a member or a connection first.')], true); return; } send([id]); }, 'primary'), button('Set for the project', () => send([]))), say.el];
}

export function projectLists(): HTMLElement[] {
  const say = reportBox(3);
  const paper = selectCtl('Paper', [['A3', 'A3'], ['A2', 'A2'], ['A1', 'A1']]);
  const totals = (s: Json): string => fill('{m} members {mk} kg, {p} plates and angles {pk} kg, {b} bolts', { m: s.members, mk: s.members_kg, p: s.pieces, pk: s.pieces_kg, b: s.bolts });
  const run = (work: Promise<Json>, lines: (r: Json) => string[]): void => void work.then((r) => say.set(lines(r))).catch((e) => say.set([text(e)], true));
  const stock = textField('Stock lengths (mm)', '12000');
  const saw = numberCtl('Saw cut (mm)', 5);
  const number = (again: boolean): void => void bim.build<Json>('POST', 'steel/marks', { again }).then((r) => {
    if (!r) return;
    const x = r.result as Json;
    say.set([fill('{n} pieces of {k} kinds, {m} members in {a} kinds of assembly', { n: x.pieces, k: x.parts, m: x.members, a: x.assemblies }), t('Equal pieces have one mark. NC1 files, drawings and lists use it.')]);
  });
  const cut = (): void => {
    const lengths = stock.get().split(/[;,\s]+/).filter(Boolean).map(Number);
    if (!lengths.length || !lengths.every((v) => Number.isFinite(v) && v > 0)) { say.set([t('Give the stock lengths as numbers, such as 6000, 12000.')], true); return; }
    run(req<Json>('POST', at('cut-list'), { stock: lengths, saw: saw.get() ?? 5 }), (r) => {
      const rows = r.profiles as Json[], long = r.too_long as Json[];
      return [...rows.slice(0, 6).map((p) => fill('{p}: {n} pieces from {b} bars, {w}% left over', { p: p.profile, n: p.pieces, b: p.bars, w: p.waste_percent })), ...(rows.length > 6 ? [fill('and {n} more profiles in the exported lists', { n: rows.length - 6 })] : []),
        ...(long.length ? [`${t('Longer than the stock')}: ${long.map((q) => q.mark).join(', ')}`] : [])];
    });
  };
  return [buttons(button('Number the parts', () => number(false), 'primary'), button('Number again from the start', () => number(true))), stock.el, saw.el, buttons(button('Cut list', cut)), paper.el, buttons(
    button('Draw every part and member', () => void bim.build<Json>('POST', 'steel/part-sheets', { paper: paper.get() }).then((r) => {
      if (!r) return;
      const x = r.result as Json;
      say.set([fill('{p} part drawings and {m} member drawings on {s} sheets', { p: x.pieces, m: x.members, s: (x.sheets as string[]).length }), ...(x.skipped as string[]).slice(0, 2)]);
      bim.schedule(0);
    }), 'primary'),
    button('Project lists', () => run(req<Json>('GET', at('lists')), (r) => [totals(r.totals as Json), fill('Steel {kg} kg in all', { kg: (r.totals as Json).steel_kg }), `${fill('{kg} kg with holes and cuts taken off', { kg: (r.totals as Json).net_kg })}${r.changed ? ` · ${fill('{n} parts changed since they were numbered', { n: r.changed })}` : ''}`])),
    button('Export project lists...', () => void pickPath('save', 'Export Project Lists', 'steel-lists.xlsx', BOOK, 'Export').then((p) => { if (p) run(req<Json>('POST', at('lists/export'), { path: p, stock: stock.get().split(/[;,\s]+/).map(Number).filter((v) => v > 0), saw: saw.get() ?? 5 }), (r) => [totals(r.totals as Json), String(r.path)]); }))), say.el];
}

export function steelStairs(): Section {
  const s = section('Steel stairs, ladders and rails');
  const kind = selectCtl('Kind', [['stair', 'Stair'], ['ladder', 'Ladder'], ['handrail', 'Handrail']], () => paint());
  const start = textField('Start (x, y)', '0, 0');
  const path = textField('Line of the rail (x, y; x, y)', '0, 0; 3000, 0');
  const dir = numberCtl('Direction (deg)', 0);
  const rise = numberCtl('Rise (mm)', 3000);
  const width = numberCtl('Width (mm)', 900);
  const risers = numberCtl('Risers', 17);
  const going = numberCtl('Going (mm)', 250);
  const cage = checkCtl('Safety cage', true);
  const rail = numberCtl('Rail height (mm)', 1100);
  const mark = textField('Mark to remove', '');
  const say = reportBox(2);
  const uses: Record<string, HTMLElement[]> = { stair: [start.el, dir.el, rise.el, width.el, risers.el, going.el, rail.el], ladder: [start.el, dir.el, rise.el, width.el, cage.el], handrail: [path.el, rail.el] };
  const all = [...new Set(Object.values(uses).flat())];
  const paint = (): void => {
    for (const n of all) n.hidden = !uses[kind.get()].includes(n);
    if (kind.get() === 'ladder' && (width.get() ?? 0) > 800) width.set(450);
    if (kind.get() === 'stair' && (width.get() ?? 0) < 600) width.set(900);
  };
  const place = (): void => {
    const k = kind.get();
    const body: Json = { kind: k, storey: bim.storey || undefined };
    const pts = points(k === 'handrail' ? path.get() : start.get());
    if (!pts || (k === 'handrail' && pts.length < 2)) { say.set([t('Give the points as x, y; x, y.')], true); return; }
    if (k === 'handrail') Object.assign(body, { path: pts, rail_height: rail.get() });
    else Object.assign(body, { start: pts[0], direction: dir.get() ?? 0, rise: rise.get(), width: width.get() });
    if (k === 'stair') Object.assign(body, { risers: risers.get(), going: going.get(), rail_height: rail.get() });
    if (k === 'ladder') body.cage = cage.get();
    void bim.build<Json>('POST', 'steel/assemblies', body).then((r) => {
      if (!r) return;
      const x = r.result as Json;
      mark.set(String(x.mark));
      say.set([fill('{mark} built from {n} members', { mark: x.mark, n: (x.ids as string[]).length }), ...(x.rise_mm ? [fill('{n} risers of {r} mm, going {g} mm, slope {a} deg', { n: x.risers, r: x.rise_mm, g: x.going_mm, a: x.slope_deg })] : []), ...((x.notes ?? []) as string[]).map((q) => t(q))]);
    });
  };
  const drop = (): void => void bim.build<Json>('DELETE', `steel/assemblies/${encodeURIComponent(mark.get().trim() || '-')}`).then((r) => { if (r) say.set([fill('{n} members removed', { n: (r.result as string[]).length })]); });
  s.body.append(kind.el, ...all, buttons(button('Build', place, 'primary')), mark.el, buttons(button('Remove', drop)), say.el);
  paint();
  return s;
}

export function barSet(): HTMLElement {
  const s = section('Picked bar set');
  const what = tip(t('Pick a bar set in the view. Drag its middle to move it, the rows at its ends to spread it, the ends of its bars to change their length. It stops at the cover.'));
  const gap = numberCtl('Spacing (mm)', 200, () => change({ spacing: gap.get() }));
  const dia = numberCtl('Bar diameter (mm)', 12, () => change({ diameter: dia.get() }));
  const line = reportBox(2);
  const change = (body: Json): void => {
    const id = barGrips.set?.id;
    if (!id || Object.values(body).some((v) => v === null)) return;
    void bim.build<Json>('PATCH', `steel/rebar/sets/${encodeURIComponent(id)}`, body).then((r) => {
      if (!r) return;
      const x = r.result as Json, bad = ((x.cover ?? []) as Json[]).length > 0;
      line.set([fill('{n} bars in the set', { n: x.bars }), bad ? t('These bars no longer keep the cover.') : ''], bad);
    });
  };
  let last = '';
  s.body.append(what, gap.el, dia.el, line.el);
  barGrips.watch((said, bad) => {
    const x = barGrips.set;
    for (const c of [gap, dia]) (c.input as HTMLInputElement).disabled = !x;
    if (!x) { line.set([]); return; }
    if (document.activeElement !== gap.input) gap.set(x.spacing || null);
    if (document.activeElement !== dia.input) dia.set(x.diameter);
    line.set([`${x.mark}: ${fill('{n} bars H{d} in {m}, {r} rows', { n: x.bars, d: x.diameter, m: x.host, r: x.rows })}`, said || last], bad);
    last = said;
  });
  for (const c of [gap, dia]) (c.input as HTMLInputElement).disabled = true;
  return s.root;
}

export function moreBars(done: (sets: string[], host: string) => void): { section: Section; pick(id: string): void; load(): Promise<void> } {
  const s = section('Bars for stairs, corbels, corners and caps');
  const what = selectCtl('Bars for', [['stair', 'Stair'], ['opening', 'Round a door, window or opening'], ['corner', 'Wall corner or junction'], ['starters', 'Column starters in a footing'], ['corbel', 'Corbel on a column'], ['pilecap', 'Pile cap']], () => paint());
  const host = idField('Host', ['stair', 'door', 'window', 'opening', 'wall', 'slab', 'column']);
  const other = idField('Other wall or column', ['wall', 'column']);
  const bar = numberCtl('Bar diameter (mm)', 12);
  const sp = numberCtl('Spacing (mm)', 150);
  const cover = numberCtl('Cover (mm)', 30);
  const waist = numberCtl('Waist of the stair (mm)', 160);
  const load = numberCtl('Load (kN)', 300);
  const reach = numberCtl('Reach (mm)', 300);
  const depth = numberCtl('Depth at the column (mm)', 400);
  const top = numberCtl('Top above the column foot (mm)', 2400);
  const side = selectCtl('Face of the column', [['0', 'Right'], ['1', 'Back'], ['2', 'Left'], ['3', 'Front']]);
  const piles = textField('Piles (x, y; x, y)', '');
  const pile = numberCtl('Pile diameter (mm)', 450);
  const say = reportBox(2);
  const uses: Record<string, HTMLElement[]> = {
    stair: [bar.el, sp.el, cover.el, waist.el], opening: [bar.el, cover.el], corner: [other.el, bar.el, sp.el, cover.el], starters: [other.el, bar.el, cover.el],
    corbel: [load.el, reach.el, depth.el, top.el, side.el, cover.el], pilecap: [piles.el, pile.el, load.el, bar.el, cover.el],
  };
  const all = [other.el, bar.el, sp.el, cover.el, waist.el, load.el, reach.el, depth.el, top.el, side.el, piles.el, pile.el];
  const paint = (): void => { for (const n of all) n.hidden = !uses[what.get()].includes(n); };
  const place = (): void => {
    const k = what.get();
    const body: Json = { host: host.get().trim(), cover: cover.get() };
    if (k !== 'stair' && k !== 'opening') body.what = k;
    if (k !== 'corbel') body.bar_d = bar.get();
    if (k === 'stair' || k === 'corner') body.spacing = sp.get();
    if (k === 'stair') body.waist = waist.get();
    if (k === 'corner' || k === 'starters') body.other = other.get().trim();
    if (k === 'corbel') Object.assign(body, { load: load.get(), reach: reach.get(), depth: depth.get(), top: top.get(), side: Number(side.get()) });
    if (k === 'pilecap') {
      const pts = points(piles.get());
      if (!pts) { say.set([t('Give the points as x, y; x, y.')], true); return; }
      Object.assign(body, { piles: pts, pile: pile.get(), load: load.get() });
    }
    void bim.build<Json>('POST', 'steel/rebar/place', body).then((r) => { if (r) { const ids = r.result as string[]; say.set([fill('{n} bar sets placed in {host}', { n: ids.length, host: body.host })]); done(ids, String(body.host)); } });
  };
  const splice = selectCtl('Join long bars with', [['lap', 'Laps'], ['coupler', 'Couplers']]);
  const from = numberCtl('Couplers from diameter (mm)', 20);
  const lap = numberCtl('Lap (bar diameters)', 50);
  const stock = numberCtl('Longest bar from the yard (mm)', 12000);
  const hook = selectCtl('Ends of links', [['135', 'Hooked by 135 degrees'], ['90', 'Turned along the sides']]);
  const rules = (): void => void bim.build('PUT', 'steel/rebar/rules', { splice: splice.get(), coupler_from: from.get(), lap: lap.get(), stock: stock.get(), hook: Number(hook.get()) }).then((r) => { if (r) say.set([t('Kept. Bars placed from now on follow it.')]); });
  s.body.append(what.el, host.el, ...all, buttons(button('Place the bars', place, 'primary')), splice.el, from.el, lap.el, stock.el, hook.el, buttons(button('Keep the bar rules', rules)), say.el);
  paint();
  let seen = '';
  return {
    section: s,
    pick(id: string): void {
      if (document.activeElement === host.input || document.activeElement === other.input) return;
      const two = what.get() === 'corner' || what.get() === 'starters';
      if (two && host.get() && host.get() !== id && !other.get()) other.set(id);
      else { host.set(id); other.set(''); }
    },
    async load(): Promise<void> {
      if (!bim.docId || seen === bim.docId || !bim.isBim()) return;
      seen = bim.docId;
      const r = await req<Json>('GET', at('rebar/rules')).catch(() => null);
      if (!r) return;
      splice.set(String(r.splice ?? 'lap'));
      from.set(Number(r.coupler_from ?? 20));
      hook.set(String(r.hook ?? 135));
      lap.set(Number(r.lap));
      stock.set(Number(r.stock));
    },
  };
}

export function strengthNotes(host: HTMLElement): (rows: Json[]) => void {
  let sig = '';
  return (rows) => {
    const now = JSON.stringify(rows);
    if (now === sig) return;
    sig = now;
    host.replaceChildren(...rows.map((r) => { const n = el('<div class="bim-note is-long"></div>'); setText(n, `${t(String(r.label))}: ${fill('not checked: {what}', { what: (r.not_checked as string[]).map((x) => t(x)).join('; ') })}`); return n; }));
  };
}
