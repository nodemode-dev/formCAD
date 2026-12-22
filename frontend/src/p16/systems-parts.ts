import { el, q, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { button, buttons, keyedList, note, numberCtl, readout, reportBox, section, selectCtl } from './kit';
import { bim, type Json } from './store';
import { sizeOf, systemId } from './systems-draw';
import { tools } from './tools';

const GEAR: ReadonlyArray<readonly [string, string]> = [['terminal', 'Air terminal'], ['air handler', 'Air handler'], ['fan', 'Fan'], ['damper', 'Damper'], ['fixture', 'Sanitary fixture'], ['outlet', 'Sewer connection'], ['radiator', 'Radiator'], ['pump', 'Pump'], ['boiler', 'Boiler'], ['chiller', 'Chiller'], ['tank', 'Tank'], ['valve', 'Valve'], ['sprinkler', 'Sprinkler']];
const FIXTURES: ReadonlyArray<readonly [string, string]> = [['washbasin', 'Washbasin'], ['wc', 'Toilet'], ['shower', 'Shower'], ['bath', 'Bath'], ['sink', 'Kitchen sink'], ['dishwasher', 'Dishwasher'], ['washing machine', 'Washing machine'], ['floor drain', 'Floor drain']];
const INSULATION: ReadonlyArray<readonly [string, string]> = [['mineral wool', 'Mineral wool'], ['phenolic foam', 'Phenolic foam'], ['nitrile rubber', 'Nitrile rubber'], ['polyurethane', 'Polyurethane']];
const PIPES = ['15', '20', '25', '32', '40', '50', '65', '80', '100', '125', '150', '200', '250', '300'];
const enc = encodeURIComponent;
export interface Part { root: HTMLElement; paint(): void }

export function table(heads: string[]): { el: HTMLElement; body: HTMLElement } {
  const wrap = el('<div class="bim-table-wrap"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
  q(wrap, 'thead tr').replaceChildren(...heads.map((h) => { const th = el('<th></th>'); setText(th, t(h)); return th; }));
  return { el: wrap, body: q(wrap, 'tbody') };
}

export const cells = (n: number): HTMLElement => el(`<tr>${'<td></td>'.repeat(n)}</tr>`);

export function choices(sel: HTMLSelectElement, rows: ReadonlyArray<readonly [string, string]>): void {
  const sig = JSON.stringify(rows);
  if (sel.dataset.sig === sig) return;
  sel.dataset.sig = sig;
  const keep = sel.value;
  sel.replaceChildren(...rows.map(([v, l]) => new Option(l, v)));
  if (rows.some(([v]) => v === keep)) sel.value = keep;
}

export function pickIn(model: string, guid: string): void {
  void import('./stage').then(({ bimStage }) => {
    const hit = (bimStage.layer?.parts.get(model)?.elements ?? []).find((x) => x.guid === guid);
    if (hit) bim.setPick({ model, id: hit.id, guid, cls: hit.cls });
  });
}

export function problemList(model: string): { el: HTMLElement; set(rows: Json[]): void } {
  const box = el('<div class="bim-list" role="list"></div>');
  const set = keyedList<Json>(box, () => {
    const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span></div>');
    r.addEventListener('click', () => pickIn(model, r.dataset.id ?? ''));
    return r;
  }, (r, x) => { r.dataset.id = String(x.id); r.title = String(x.text); setText(q(r, '.bim-name'), String(x.text)); }, (x) => `${x.id}|${x.text}`);
  return { el: box, set };
}

const o = tools.options;
const put = (k: string, v: unknown): void => { o[k] = v; tools.refresh(); };

export function drawPart(): Part {
  const s = section('Draw ducts and pipes');
  const kind = selectCtl('Run', [['duct', 'Duct'], ['pipe', 'Pipe']], () => { put('runKind', kind.get()); paint(); });
  const shape = selectCtl('Duct shape', [['round', 'Round'], ['rect', 'Rectangular']], () => { put('runShape', shape.get()); paint(); });
  const dia = numberCtl('Diameter (mm)', 250, () => put('runD', dia.get() ?? 250));
  const w = numberCtl('Width (mm)', 400, () => put('runW', w.get() ?? 400));
  const h = numberCtl('Height (mm)', 250, () => put('runH', h.get() ?? 250));
  const dn = selectCtl('Pipe size', PIPES.map((x) => [x, `DN${x}`] as const), () => put('runDn', Number(dn.get())));
  dn.set('25');
  const level = numberCtl('Centre above the floor (mm)', 2700, () => put('runLevel', level.get() ?? 2700));
  const ins = numberCtl('Insulation (mm, 0 for none)', 0, () => put('insThick', ins.get() ?? 0));
  const mat = selectCtl('Insulation material', INSULATION, () => put('insMat', mat.get()));
  const walls = selectCtl('Route through walls', [['cross', 'Where they carry nothing'], ['avoid', 'Never']], () => put('routeWalls', walls.get()));
  const clear = numberCtl('Clearance to structure (mm)', 50, () => put('routeClear', clear.get() ?? 50));
  const high = numberCtl('Highest centre for routes (mm, 0 for free)', 0, () => put('routeHigh', high.get() ?? 0));
  const paint = (): void => {
    const pipe = o.runKind === 'pipe', rect = o.runShape === 'rect';
    setClass(shape.el, 'is-gone', pipe); setClass(dia.el, 'is-gone', pipe || rect); setClass(w.el, 'is-gone', pipe || !rect); setClass(h.el, 'is-gone', pipe || !rect); setClass(dn.el, 'is-gone', !pipe);
  };
  s.body.append(kind.el, shape.el, dia.el, w.el, h.el, dn.el, level.el, ins.el, mat.el, buttons(button('Draw a run', () => tools.set('sysrun'), 'primary'), button('Route around', () => tools.set('sysauto'))), walls.el, clear.el, high.el);
  paint();
  return { root: s.root, paint };
}

export function gearPart(): Part {
  const s = section('Place equipment');
  const kind = selectCtl('Kind', GEAR, () => { put('eqKind', kind.get()); paint(); });
  const fix = selectCtl('Fixture', FIXTURES, () => put('eqFixture', fix.get()));
  const flow = numberCtl('Flow (m³/s for air, l/s for water)', 0, () => put('eqFlow', flow.get() ?? 0));
  const level = numberCtl('Bottom above the floor (mm)', 2400, () => put('eqLevel', level.get() ?? 2400));
  const paint = (): void => setClass(fix.el, 'is-gone', kind.get() !== 'fixture');
  s.body.append(kind.el, fix.el, flow.el, level.el, buttons(button('Place in the view', () => tools.set('sysequip'), 'primary')));
  paint();
  return { root: s.root, paint };
}

export function pickedPart(): Part {
  const s = section('Picked run or equipment');
  const what = note(t('Pick a duct, a pipe or equipment in the view.'));
  const loss = readout('Loses');
  const fit = (): boolean => /Fitting$/.test(bim.pick?.cls ?? '');
  const at = (): string => { const p = bim.pick; return p?.model === 'Y' && !fit() ? `systems/${p.guid.startsWith('EQ') ? 'equipment' : 'runs'}/${enc(p.guid)}` : ''; };
  const patch = (values: Json): void => { if (at()) void bim.docCall('PATCH', at(), values).then(() => bim.loadProps()); };
  const flow = numberCtl('Flow (m³/s for air, l/s for water)', 0, () => patch({ flow: flow.get() ?? 0 }));
  const drop = numberCtl('Pressure lost in it (Pa)', 0, () => patch({ drop: drop.get() ?? 0 }));
  const k = numberCtl('Loss coefficient of your own', 0, () => {
    if (bim.pick?.model === 'Y' && fit()) void bim.docCall('PATCH', `systems/systems/${enc(systemId())}`, { k: { [bim.pick.guid]: k.get() } }).then(() => bim.loadProps());
    else patch({ k: k.get() });
  });
  s.body.append(what.el, loss.el, flow.el, drop.el, k.el, buttons(
    button('Give it the size above', () => { const { kind: _kind, ...rest } = sizeOf(); patch({ ...rest, insulation: rest.insulation ?? null }); }), button('Join to the nearest run', () => { const p = bim.pick; if (p?.model === 'Y' && p.guid.startsWith('EQ')) void bim.docCall('POST', 'systems/connect', { ids: [p.guid] }); }), button('Move', () => tools.set('sysmove')),
    button('Delete', () => { if (at()) void bim.docCall('DELETE', at()).then((r) => { if (r) bim.setPick(null); }); }, 'danger')));
  const paint = (): void => {
    const p = bim.pick?.model === 'Y' ? bim.pick : null;
    const x = p ? [...((bim.systems?.runs ?? []) as Json[]), ...((bim.systems?.equipment ?? []) as Json[])].find((e) => e.id === p.guid) : undefined;
    const size = x ? x.name ?? `${x.kind} ${x.dn ? `DN${x.dn}` : x.shape === 'rect' ? `${x.w} x ${x.h}` : x.d}` : t('Fitting');
    what.set(p ? `${p.guid} · ${size}` : t('Pick a duct, a pipe or equipment in the view.'));
    const sets = (p ? bim.props?.psets : undefined) as Json | undefined;
    const f = sets?.Flow as Json | undefined, g = sets?.Fitting as Json | undefined;
    loss.set(f ? `${f.loss_pa} Pa, ${f.velocity_ms} m/s` : g ? Object.entries(g).filter(([n]) => n.startsWith('loss')).map(([, v]) => String(v)).join('; ') : '');
    setClass(flow.el, 'is-gone', !x); setClass(drop.el, 'is-gone', !p?.guid.startsWith('EQ')); setClass(k.el, 'is-gone', !((p && fit()) || x?.kind === 'valve' || x?.kind === 'damper'));
    if (document.activeElement !== flow.input) flow.set(x ? Number(x.flow ?? 0) : null);
    if (document.activeElement !== drop.input) drop.set((x?.drop as number) ?? null);
  };
  bim.onPick(paint);
  paint();
  return { root: s.root, paint };
}

export function flowPart(): Part {
  const s = section('Flow and pressure');
  let net: Json | null = null;
  let seq = 0;
  let sig = '';
  const head = readout('The source must give');
  const crit = readout('Hardest to reach');
  const heat = readout('Heat given off');
  const tab = table(['Terminal', 'Flow', 'Loses Pa', 'To balance Pa']);
  const rows = keyedList<Json>(tab.body, () => { const r = cells(4); r.dataset.sub = '0'; r.addEventListener('click', () => bim.setTint('find', (r.dataset.runs ?? '').split(' '))); return r; }, (tr, x) => {
    tr.dataset.runs = ((x.runs ?? []) as string[]).join(' ');
    setClass(tr, 'is-on', x.id === (net?.critical as Json | undefined)?.id);
    [`${x.name} ${x.id}`, String(x.flow), String(x.pa), String(x.balance_pa)].forEach((v, i) => setText(tr.children[i] as HTMLElement, v));
  }, (x) => String(x.id));
  const problems = problemList('Y');
  const rate = numberCtl('Friction rate (Pa/m)', 1);
  const vmax = numberCtl('Highest pipe velocity (m/s)', 1.5);
  const aspect = numberCtl('Rectangular aspect ratio', 2);
  const rep = note('');
  const slope = numberCtl('Fall of drains (%)', 1);
  const lay = buttons(button('Lay to this fall', () => void bim.docCall<Json>('POST', `systems/network/${enc(systemId())}/fall`, { slope: slope.get() ?? 1 }).then((r) => {
    if (!r) return;
    const c = Object.keys(((r.result as Json).check ?? {}) as Json);
    rep.set(c.length ? `${t('These fixtures no longer meet their pipe')}: ${c.join(', ')}` : t('Laid to the fall, from the outlet up.'));
  })));
  const loose = buttons(button('Join everything that is loose', () => {
    const ids = ((net?.problems ?? []) as Json[]).filter((x) => /is not connected/.test(String(x.text))).map((x) => String(x.id));
    if (ids.length) void bim.docCall('POST', 'systems/connect', { ids });
  }));
  s.body.append(head.el, crit.el, heat.el, tab.el, problems.el, loose, rate.el, vmax.el, aspect.el, buttons(button('Size every run', () => void bim.docCall<Json>('POST', `systems/network/${enc(systemId())}/size`, { rate: rate.get() ?? 1, aspect: aspect.get() ?? 2, vmax: vmax.get() ?? 1.5 }).then((r) => {
    if (!r) return;
    const x = r.result as Json;
    rep.set(`${(x.sized as unknown[]).length} ${t('runs sized')}${x.split ? `, ${x.split} ${t('split at branches')}` : ''}`);
  }), 'primary'), button('Clear colours', () => bim.setTint('', []))), slope.el, lay, rep.el);
  const load = async (): Promise<void> => {
    const id = systemId(), my = ++seq;
    const r = id ? await bim.docCall<Json>('GET', `systems/network/${enc(id)}`, undefined, false) : null;
    if (my !== seq) return;
    net = r;
    const wet = net?.kind === 'drainage';
    const unit = ((bim.systems?.runs ?? []) as Json[]).some((x) => x.system === id && x.kind === 'pipe') ? 'l/s' : 'm³/s';
    head.set(net ? (wet ? `${net.units} ${t('discharge units')}, ${net.total_flow} l/s` : `${net.total_flow} ${unit}, ${net.needed_pa} Pa`) : '');
    const c = net?.critical as Json | undefined;
    crit.set(c ? `${c.name} ${c.id}, ${c.length_m} m` : '');
    heat.set(net ? `${net.heat_w} W` : '');
    rows((net?.terminals ?? []) as Json[]);
    problems.set((net?.problems ?? []) as Json[]);
    for (const e of [slope.el, lay]) setClass(e, 'is-gone', !wet);
    for (const e of [crit.el, tab.el]) setClass(e, 'is-gone', wet);
  };
  const paint = (): void => {
    const y = bim.systems;
    if (!y) return;
    const next = `${bim.docId}|${systemId()}|${JSON.stringify([y.runs, y.equipment, y.systems])}`;
    if (next !== sig) { sig = next; void load(); }
  };
  return { root: s.root, paint };
}

export function clashPart(): Part {
  const s = section('Clashes and openings');
  const rep = reportBox(4);
  const room = numberCtl('Room around the run (mm)', 50);
  s.body.append(buttons(button('Check against the building', () => void bim.docCall<Json>('GET', 'systems/clashes', undefined, false).then((r) => {
    if (!r) return;
    const st = (r.structure ?? []) as Json[], sv = (r.services ?? []) as Json[], wl = (r.walls ?? []) as Json[];
    const both = [...st, ...sv];
    rep.set([`${st.length} ${t('against structure')}, ${sv.length} ${t('against each other')}, ${wl.length} ${t('through walls')}`, ...both.slice(0, 3).map((x) => `${x.a} × ${x.b} · ${x.volume_l} l`)], both.length > 0);
    bim.setTint(both.length ? 'find' : '', both.flatMap((x) => [String(x.a), String(x.b)]));
  }), 'primary')), rep.el, room.el, buttons(button('Cut openings for runs', () => void bim.docCall<Json>('POST', 'systems/holes', { clearance: room.get() ?? 50 }).then((r) => {
    if (r) rep.set([`${((r.result as Json).openings as string[]).length} ${t('openings cut in walls and slabs')}`]);
  }))));
  return { root: s.root, paint: () => undefined };
}
