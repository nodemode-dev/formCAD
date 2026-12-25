import { setClass } from '../ui/dom';
import { t } from '../ui/i18n';
import { button, buttons, note, numberCtl, reportBox, selectCtl, stacked, starts, textField } from './kit';
import { ask, chart, choice, gridTable, m, numbers, pair, pick, rows, section, shapeCtl, site, thingList, type Section } from './site-forms';
import { sendReview } from './review-button';
import { bim, type Json } from './store';

export const yearsOf = (): Array<[string, string]> => Object.keys(((bim.site?.idf as Json | null)?.curves ?? {}) as Json).map((y) => [y, `${y} ${t('years')}`]);
const structures = (): Array<[string, string]> => rows('structures').map((s) => [String(s.id), String(s.name)]);

function rainfall(): Section {
  const s = section('Rainfall curves');
  const help = note(t('Rainfall intensity for each duration, one line for each return period.'));
  const dur = stacked(textField('Durations (minutes)', '5, 10, 15, 30, 60, 120'));
  const grid = gridTable([{ key: 'y', label: 'Years', kind: 'number', width: '48px' }, { key: 'i', label: 'Intensities mm/h', width: '142px' }]);
  grid.start([{ y: 10, i: '' }]);
  const eq = gridTable([{ key: 'y', label: 'Years', kind: 'number', width: '48px' }, { key: 'a', label: 'a', kind: 'number' }, { key: 'b', label: 'b', kind: 'number' }, { key: 'c', label: 'c', kind: 'number' }]);
  const how = selectCtl('Enter the rainfall as', [['table', 'A table of durations'], ['equation', 'A curve a / (t + b)^c']], () => { setClass(eq.el, 'is-gone', how.get() !== 'equation'); setClass(grid.el, 'is-gone', how.get() === 'equation'); setClass(dur.el, 'is-gone', how.get() === 'equation'); });
  setClass(eq.el, 'is-gone', true);
  const rep = reportBox(3);
  const fig = chart('Rainfall intensity', 130);
  const year = choice('Read the curve for', yearsOf, 'No curve yet'), mins = numberCtl('at (minutes)', 10);
  const draw = (): void => {
    const c = Object.values((((bim.site?.idf as Json | null)?.curves ?? {}) as Record<string, Json>));
    fig.set(c.map((k) => ({ cls: 'sc-design', pts: Array.from({ length: 60 }, (_, i) => { const x = 5 + i * 2; return [x, Number(k.a) / (x + Number(k.b)) ** Number(k.c)]; }) })), { unitX: t('minutes'), unitY: 'mm/h' });
  };
  s.body.append(how.el, help.el, dur.el, grid.el, eq.el, buttons(button('Add a return period', () => (how.get() === 'equation' ? eq : grid).add({})), button('Use this rainfall', () => {
    const v: Json = how.get() === 'equation' ? { equation: Object.fromEntries(eq.get().filter((r) => r.y !== null).map((r) => [String(r.y), { a: r.a, b: r.b ?? 0, c: r.c }])) }
      : { table: { minutes: numbers(dur.get()), years: Object.fromEntries(grid.get().filter((r) => r.y !== null && String(r.i).trim()).map((r) => [String(r.y), numbers(String(r.i))])) } };
    void site('idf', v).then((r) => { if (r) rep.set(Object.entries(r.curves as Record<string, Json>).slice(0, 3).map(([y, c]) => `${y}: i = ${c.a} / (t + ${c.b})^${c.c}${c.worst_percent === undefined ? '' : ` · ${t('within')} ${c.worst_percent} %`}`)); });
  }, 'primary')), rep.el, fig.el, pair(year.el, mins.el), buttons(button('Read', () => void ask('intensity', { years: year.get(), minutes: mins.get() ?? 10 }).then((r) => { if (r) rep.set([`${r.mm_h} mm/h`]); }))));
  let sig = '';
  return { root: s.root, body: s.body, paint: () => {
    year.paint();
    const n = JSON.stringify(bim.site?.idf ?? null);
    if (n === sig) return;
    sig = n;
    const c = ((bim.site?.idf as Json | null)?.curves ?? {}) as Record<string, Json>;
    const first = Object.values(c)[0];
    if (first?.minutes) { dur.set((first.minutes as number[]).join(', ')); grid.set(Object.entries(c).map(([y, k]) => ({ y, i: ((k.mm_h ?? []) as number[]).join(', ') }))); }
    else if (first) { how.set('equation'); eq.set(Object.entries(c).map(([y, k]) => ({ y, a: k.a, b: k.b, c: k.c }))); setClass(eq.el, 'is-gone', false); setClass(grid.el, 'is-gone', true); setClass(dur.el, 'is-gone', true); }
    draw();
  } };
}

let lastTc = 0;

function timeOf(): Section {
  const s = section('Time of concentration');
  const g = gridTable([{ key: 'type', label: 'Flow', kind: 'select', width: '92px', options: [['sheet', 'Sheet'], ['shallow', 'Shallow'], ['channel', 'Channel'], ['kirpich', 'Kirpich'], ['overland', 'Overland (C)'], ['wave', 'Kinematic wave']] }, { key: 'length_m', label: 'Length m', kind: 'number' }, { key: 'slope_percent', label: 'Slope %', kind: 'number' }, { key: 'n', label: 'n or C', kind: 'number' }]);
  g.start([{ type: 'sheet', length_m: 30, slope_percent: 2, n: 0.15 }, { type: 'shallow', length_m: 120, slope_percent: 2, n: '' }]);
  const p2 = numberCtl('2-year 24-hour rain (mm)', 50), least = numberCtl('No shorter than (minutes)', 5), rad = numberCtl('Hydraulic radius of the channel (m)', 0.3);
  const rep = reportBox(2);
  s.body.append(g.el, buttons(button('Add a stretch', () => g.add({ type: 'channel', length_m: 100, slope_percent: 1, n: 0.03 }))), pair(p2.el, rad.el), least.el, buttons(button('Work out the time', () => {
    void ask('tc', { path: g.get().map((r) => ({ ...r, c: r.type === 'overland' ? r.n : undefined, p2_mm: p2.get() ?? 50, radius_m: rad.get() ?? 0.3 })), least_min: least.get() ?? 5, years: yearsOf()[0]?.[0] }).then((r) => { if (r) { lastTc = Number(r.tc_min); rep.set([`${t('Time of concentration')} ${r.tc_min} ${t('minutes')}`, (r.minutes as number[]).map((x) => x.toFixed(1)).join(' + ')]); } });
  }, 'primary')), rep.el);
  return { root: s.root, body: s.body };
}

function pipes(): Section {
  const s = section('Catchments, inlets and pipes');
  const st = choice('Structure', structures, 'Add a structure first', () => fill());
  const area = numberCtl('Catchment (ha)', 0.2), c = numberCtl('Runoff coefficient', 0.7), tc = numberCtl('Time of concentration (min)', 10);
  const kind = selectCtl('Inlet', [['', 'None'], ['curb', 'Curb opening'], ['grate', 'Grate'], ['combination', 'Curb opening and grate'], ['slot', 'Slot']], () => show());
  const place = selectCtl('Stands', [['grade', 'On a slope'], ['sag', 'In a low point']]);
  const L = numberCtl('Inlet length (m)', 1.5), W = numberCtl('Inlet width (m)', 0.6), sx = numberCtl('Cross slope (percent)', 2), sl = numberCtl('Street slope (percent)', 1), n = numberCtl('Gutter roughness n', 0.016), dep = numberCtl('Local depression (mm)', 0);
  const next = choice('Water that passes goes to', () => structures().filter(([k]) => k !== st.get()), 'Nowhere', undefined, false);
  const box = [place.el, pair(L.el, W.el), pair(sx.el, sl.el), pair(n.el, dep.el), next.el];
  const show = (): void => { for (const e of box) setClass(e, 'is-gone', !kind.get()); };
  const fill = (): void => {
    const r = rows('structures').find((x) => x.id === st.get());
    const k = r?.catchment as Json | undefined, i = r?.inlet as Json | undefined;
    base.set(Number(k?.flow_l_s ?? 0));
    if (k) { area.set(Number(k.area_ha)); c.set(Number(k.c)); if (k.tc_min) tc.set(Number(k.tc_min)); }
    kind.set(String(i?.type ?? ''));
    if (i) { place.set(String(i.place)); L.set(Number(i.length_m)); W.set(Number(i.width_m)); sx.set(Number(i.sx_percent)); sl.set(Number(i.sl_percent)); n.set(Number(i.n)); dep.set(Number(i.depression_mm ?? 0)); next.paint(); next.set(String(i.bypass_to ?? '')); }
    show();
  };
  const year = choice('Design storm', yearsOf, 'Typed intensity'), i = numberCtl('Intensity (mm/h)', 50);
  const net = selectCtl('Network', [['', 'All'], ['storm', 'Storm'], ['sanitary', 'Sanitary']]);
  const rep = reportBox(3);
  const inl = gridTable([{ key: 's', label: 'Inlet' }, { key: 'q', label: 'Flow l/s' }, { key: 'c', label: 'Caught l/s' }, { key: 'p', label: 'Passed l/s' }, { key: 'w', label: 'Spread m' }], undefined, true);
  const pip = gridTable([{ key: 's', label: 'Pipe' }, { key: 't', label: 'Time min' }, { key: 'q', label: 'Flow l/s' }, { key: 'd', label: 'Size mm' }, { key: 'v', label: 'm/s' }], undefined, true);
  const lay = gridTable([{ key: 's', label: 'Pipe', width: '44px' }, { key: 'f', label: 'Full %', width: '34px' }, { key: 'g', label: 'Slope %', width: '36px' }, { key: 'a', label: 'Upper m' }, { key: 'b', label: 'Lower m' }, { key: 'h', label: 'Water m' }], undefined, true);
  const base = numberCtl('Steady flow, such as sewage (l/s)', 0), tail = numberCtl('Water level at the outfall (m)', 0);
  starts(tail);
  const told = (x: Json[]): void => {
    pip.set(x.map((v) => ({ s: v.pipe, t: v.tc_min, q: v.flow_l_s, d: v.diameter, v: v.flow_velocity_m_s })));
    lay.set(x.map((v) => ({ s: v.pipe, f: v.depth_percent, g: v.slope_percent, a: m(v.invert_out), b: m(v.invert_in), h: m(v.hgl_up) })));
    const bad = x.flatMap((v) => (v.notes as string[]).map((k) => `${v.pipe}: ${k}`));
    rep.set(bad.length ? bad.slice(0, 3) : [t('Every pipe carries its flow.')], bad.length > 0);
  };
  const storm = (): Json => (year.get() ? { years: year.get(), intensity: null } : { intensity: i.get() ?? 50 });
  const named = (id: unknown): string => String(rows('structures').find((x) => x.id === id)?.name ?? id);
  s.body.append(st.el, pair(area.el, c.el), pair(tc.el, base.el), buttons(button('Use the time worked out above', () => { if (lastTc) tc.set(lastTc); })), kind.el, ...box, buttons(button('Save for this structure', () => {
    if (!st.get()) { rep.set([t('Add a structure first.')], true); return; }
    void site('catchment', { structure: st.get(), area_ha: area.get() ?? 0, c: c.get() ?? 0.7, tc_min: tc.get(), flow_l_s: base.get() ?? 0, inlet: kind.get() ? { type: kind.get(), place: place.get(), length_m: L.get(), width_m: W.get(), sx_percent: sx.get(), sl_percent: sl.get(), n: n.get(), depression_mm: dep.get() ?? 0, bypass_to: next.get() } : {} }).then((r) => { if (r) rep.set([`${r.name}: ${t('saved')}`]); });
  }, 'primary')), year.el, pair(i.el, net.el), tail.el, buttons(button('Check the inlets', () => void ask('inlets', storm()).then((r) => {
    if (!r) return;
    const x = r.inlets as Json[];
    inl.set(x.map((v) => ({ s: named(v.structure), q: v.flow_l_s, c: v.caught_l_s, p: v.passed_l_s, w: v.spread_m })));
    const bad = x.flatMap((v) => (v.notes as string[]).map((k) => `${named(v.structure)}: ${t(k)}`));
    rep.set(bad.length ? bad.slice(0, 3) : [t('Every inlet takes its water or passes it on.')], bad.length > 0);
  })), button('Check the pipes as laid', () => void ask('network_flow', { ...storm(), network: net.get(), tail_m: tail.get() }).then((r) => { if (r) told(r.pipes as Json[]); })), button('Design the pipes', () => void bim.siteCall<Json>('POST', 'network/design', { ...storm(), network: net.get(), tail_m: tail.get() }).then((r) => { if (r) told((r.result as Json).pipes as Json[]); }), 'primary')), rep.el, inl.el, pip.el, lay.el, sendReview('Drainage and inlets', () => [s.root]));
  show();
  return { root: s.root, body: s.body, paint: () => { st.paint(); next.paint(); year.paint(); } };
}

function stormRun(): Section {
  const s = section('Storm on the ground');
  const year = choice('Design storm', yearsOf, 'Typed intensity'), i = numberCtl('Intensity (mm/h)', 50), d = numberCtl('Lasts (minutes)', 60), cell = numberCtl('Grid cell (m)', 2);
  const loss = selectCtl('Water lost to the ground', [['cn', 'By curve number'], ['constant', 'At a constant rate'], ['horton', 'Horton: falling rate'], ['coefficient', 'By runoff coefficient'], ['none', 'None']], () => show());
  const cn = numberCtl('Curve number', 80), rate = numberCtl('Rate (mm/h)', 10), f0 = numberCtl('First rate (mm/h)', 75), fc = numberCtl('Final rate (mm/h)', 10), k = numberCtl('Decay (per hour)', 4), c = numberCtl('Runoff coefficient', 0.5);
  const by: Record<string, HTMLElement[]> = { cn: [cn.el], constant: [rate.el], horton: [f0.el, fc.el, k.el], coefficient: [c.el], none: [] };
  const show = (): void => { for (const [key, e] of Object.entries(by)) for (const x of e) setClass(x, 'is-gone', key !== loss.get()); };
  const rep = reportBox(4);
  s.body.append(year.el, pair(i.el, d.el), loss.el, ...Object.values(by).flat(), cell.el, buttons(button('Run the storm', () => void site('storm', { ...(year.get() ? { years: year.get() } : { intensity: i.get() ?? 50 }), minutes: d.get() ?? 60, loss: loss.get(), cn: cn.get(), rate: rate.get(), f0: f0.get(), fc: fc.get(), k: k.get(), c: c.get(), cell: (cell.get() ?? 2) * 1000 }).then((r) => {
    if (!r) return;
    const x = r.storm as Json, o = ((r.outlets ?? []) as Json[])[0];
    rep.set([`${t('Rain')} ${x.rain_mm} mm · ${t('runs off')} ${x.runoff_mm} mm`, `${t('Stays in hollows')} ${r.ponded_m3} m³ · ${t('leaves the site')} ${r.leaves_m3} m³`, o ? `${t('Largest outlet')}: ${o.area_ha} ha, ${t('peak')} ${o.peak_l_s} l/s, ${o.tc_min} min` : '']);
  }), 'primary'), button('Clear rain', () => void bim.siteCall('DELETE', 'rain'))), rep.el);
  show();
  return { root: s.root, body: s.body, paint: () => year.paint() };
}

function pond(): Section {
  const s = section('Detention pond');
  const ring = shapeCtl('Top edge of the pond', 'area', 'Click the top edge of the pond, then Finish.');
  const pad = choice('or a pond made under Grading', () => rows('pads').filter((p) => p.type === 'pond').map((p) => [String(p.id), String(p.name)]), 'None', undefined, false);
  const depth = numberCtl('Depth (m)', 1.5), side = numberCtl('Side slope (horizontal to 1)', 3);
  const area = numberCtl('Catchment (ha)', 1), c = numberCtl('Runoff coefficient', 0.7), tc = numberCtl('Time of concentration (min)', 15), dur = numberCtl('Storm lasts (min)', 30);
  const year = choice('Design storm', yearsOf, 'Typed intensity'), i = numberCtl('Intensity (mm/h)', 50);
  const out = gridTable([{ key: 'type', label: 'Outlet', kind: 'select', width: '92px', options: [['pipe', 'Pipe'], ['orifice', 'Orifice'], ['weir', 'Weir'], ['vnotch', 'V-notch weir'], ['pump', 'Pump'], ['infiltration', 'Infiltration']] }, { key: 'level_m', label: 'Level m', kind: 'number' }, { key: 'v', label: 'mm, m, degrees or l/s', kind: 'number' }]);
  out.start([{ type: 'orifice', level_m: 0, v: 200 }, { type: 'weir', level_m: 1.2, v: 3 }]);
  const allow = numberCtl('Allowed outflow (l/s)', 0);
  starts(allow);
  const rep = reportBox(3);
  const fig = chart('Inflow and outflow', 140);
  s.body.append(ring.el, pad.el, pair(depth.el, side.el), pair(area.el, c.el), pair(tc.el, dur.el), year.el, pair(i.el, allow.el), out.el, buttons(button('Add an outlet', () => out.add({ type: 'orifice', level_m: 0.5, v: 150 })), button('Route the storm', () => {
    const o = out.get().map((r) => ({ type: r.type, level_m: r.level_m ?? 0, ...(r.type === 'pipe' || r.type === 'orifice' ? { diameter_mm: r.v } : r.type === 'weir' ? { length_m: r.v } : r.type === 'vnotch' ? { angle: r.v } : r.type === 'pump' ? { l_s: r.v } : { mm_h: r.v, area_m2: footprint() }) }));
    void site('pond', { ...(pad.get() ? { pad: pad.get() } : { outline: ring.get() }), depth_m: depth.get() ?? 1.5, side_slope: side.get() ?? 3, area_ha: area.get(), c: c.get(), tc_min: tc.get(), minutes: dur.get(), ...(year.get() ? { years: year.get() } : { intensity: i.get() ?? 50 }), outlets: o, allowed_l_s: allow.get() }).then((r) => {
      if (!r) return;
      fig.set([{ pts: (r.rows as number[][]).map((x) => [x[0], x[1]]), cls: 'sc-ground' }, { pts: (r.rows as number[][]).map((x) => [x[0], x[2]]), cls: 'sc-design' }], { unitX: t('minutes'), unitY: t('inflow and outflow l/s') });
      rep.set([`${t('Peak')} ${r.peak_in_l_s} ${t('to')} ${r.peak_out_l_s} l/s ${t('at')} ${r.peak_out_min} min`, `${t('Deepest')} ${r.depth_m} m · ${r.storage_m3} m³ ${t('of')} ${r.full_m3} m³`, r.overtops ? t('The pond overflows.') : r.meets === false ? t('The outflow is over the allowed rate.') : r.meets ? t('The outflow stays within the allowed rate.') : ''], !!r.overtops || r.meets === false);
    });
  }, 'primary')), rep.el, fig.el, sendReview('Detention pond', () => [s.root]));
  const footprint = (): number => { const p = ring.get(); let a = 0; p.forEach((q, k) => { const n = p[(k + 1) % p.length]; a += q[0] * n[1] - n[0] * q[1]; }); return Math.abs(a) / 2e6; };
  return { root: s.root, body: s.body, paint: () => { pad.paint(); year.paint(); } };
}

function pressure(): Section {
  const s = section('Water supply network');
  const W = (): Json => (bim.site?.water ?? {}) as Json;
  const nodes = (): Json[] => (W().nodes ?? []) as Json[];
  const names = (): Array<[string, string]> => nodes().map((n) => [String(n.id), String(n.name)]);
  const kind = selectCtl('Node', [['junction', 'Junction'], ['reservoir', 'Reservoir'], ['tank', 'Tank']], () => show());
  const dem = numberCtl('Demand (l/s)', 2), head = numberCtl('Water level (m)', 0), z = numberCtl('Level of the node (m, empty for the ground)', 0), dia = numberCtl('Tank diameter (m)', 10), lv = numberCtl('Water depth now (m)', 3), lo = numberCtl('Lowest depth (m)', 0.5), hi = numberCtl('Highest depth (m)', 5);
  starts(z); starts(head);
  const by: Record<string, HTMLElement[]> = { junction: [dem.el], reservoir: [head.el], tank: [pair(dia.el, lv.el), pair(lo.el, hi.el)] };
  const show = (): void => { for (const [k, e] of Object.entries(by)) for (const x of e) setClass(x, 'is-gone', k !== kind.get()); };
  const link = selectCtl('Link', [['pipe', 'Pipe'], ['pump', 'Pump']], () => { setClass(pd.el, 'is-gone', link.get() === 'pump'); setClass(pr.el, 'is-gone', link.get() === 'pump'); setClass(pc.el, 'is-gone', link.get() !== 'pump'); });
  const pd = numberCtl('Pipe diameter (mm)', 150), pr = numberCtl('Roughness C, or mm', 130), pc = textField('Pump points: l/s, m; l/s, m', '10, 40');
  setClass(pc.el, 'is-gone', true);
  const a = choice('From', names, 'Pick a node', undefined, false), b = choice('To', names, 'Pick a node', undefined, false);
  const law = selectCtl('Friction', [['hw', 'Hazen-Williams (C)'], ['dw', 'Darcy-Weisbach (mm)']], () => { pr.set(law.get() === 'hw' ? 130 : 0.1); void site('water_set', { formula: law.get() }); });
  const least = numberCtl('Least pressure (m of water)', 20), fac = numberCtl('Demand factor', 1), hrs = numberCtl('Run for (hours)', 24);
  const pat = textField('Demand through the day (factors)', '', (v) => void site('water_set', { pattern: numbers(v) }));
  const rep = reportBox(3);
  const tab = gridTable([{ key: 'n', label: 'Node' }, { key: 'p', label: 'Pressure m' }, { key: 'd', label: 'Demand l/s' }], undefined, true);
  const tl = gridTable([{ key: 'n', label: 'Pipe' }, { key: 'q', label: 'Flow l/s' }, { key: 'v', label: 'm/s' }, { key: 'h', label: 'Loss m' }], undefined, true);
  const fig = chart('Tank levels through the run', 120);
  const list = thingList('No nodes yet.', (x) => String(x.name ?? x.id), (x) => (x.kind === 'pipe' ? `${x.from} - ${x.to} · ${x.diameter} mm` : x.kind === 'pump' ? `${x.from} - ${x.to}` : t(String(x.kind))), (x) => void site('water_remove', { id: x.id }));
  const nm = (id: unknown): string => String(nodes().find((n) => n.id === id)?.name ?? id);
  const nearest = (p: number[]): string => String([...nodes()].sort((x, y) => Math.hypot((x.at as number[])[0] - p[0], (x.at as number[])[1] - p[1]) - Math.hypot((y.at as number[])[0] - p[0], (y.at as number[])[1] - p[1]))[0]?.id ?? '');
  const addLink = (from: string, to: string): void => {
    const c = pc.get().split(';').map(numbers).filter((x) => x.length >= 2).map((x) => [x[0], x[1]]);
    void site('water_link', { kind: link.get(), from, to, diameter: pd.get() ?? 150, rough: pr.get(), curve: c }).then((r) => { if (r) rep.set([`${r.id}: ${nm(from)} - ${nm(to)}`]); });
  };
  s.body.append(kind.el, ...Object.values(by).flat(), z.el, buttons(button('Place node', () => pick('point', 'Click where the node stands.', (p) => void site('water_node', { kind: kind.get(), at: p[0], z: z.get() === null ? null : (z.get() ?? 0) * 1000, demand_l_s: dem.get(), head_m: head.get(), diameter_m: dia.get(), level_m: lv.get(), low_m: lo.get(), high_m: hi.get() })), 'primary')),
    link.el, pair(pd.el, pr.el), pc.el, buttons(button('Draw link', () => { if (nodes().length < 2) { rep.set([t('Place two nodes first.')], true); return; } pick('line', 'Click the first node, then the second.', (p) => addLink(nearest(p[0]), nearest(p[1])), 2); }, 'primary')), pair(a.el, b.el), buttons(button('Link these two', () => addLink(a.get(), b.get()))), list.el,
    law.el, pair(least.el, fac.el), buttons(button('Solve', () => void site('water_solve', { factor: fac.get() ?? 1, least_m: least.get() ?? 0 }).then((r) => {
      if (!r) return;
      tab.set((r.nodes as Json[]).map((n) => ({ n: nm(n.id), p: n.pressure_m, d: n.demand_l_s })));
      tl.set((r.links as Json[]).map((l) => ({ n: l.id, q: l.flow_l_s, v: l.velocity_m_s ?? '', h: l.head_loss_m })));
      const low = r.low as string[];
      rep.set(low.length ? [`${t('Pressure too low at')} ${low.map(nm).join(', ')}`] : [t('Every node has the pressure it needs.')], low.length > 0);
    }), 'primary')), rep.el, tab.el, tl.el, pat.el, hrs.el, buttons(button('Run the day', () => void ask('water_day', { hours: hrs.get() ?? 24, step: 0.5, least_m: least.get() ?? 0 }).then((r) => {
      if (!r) return;
      const x = r.rows as Json[], ids = Object.keys((x[0]?.levels ?? {}) as Json);
      fig.set(ids.length ? ids.map((k) => ({ cls: 'sc-design', pts: x.map((v) => [Number(v.hour), Number((v.levels as Json)[k])]) })) : [{ cls: 'sc-design', pts: x.map((v) => [Number(v.hour), Number(v.lowest_m)]) }], { unitX: t('hours'), unitY: ids.length ? t('water depth m') : t('lowest pressure m') });
      const low = Object.entries(r.low as Json);
      rep.set([low.length ? `${t('Pressure too low at')} ${low.map(([k, v]) => `${nm(k)} (${v} m)`).join(', ')}` : t('Every node has the pressure it needs.'), `${t('Pumps use')} ${r.energy_kwh} kWh`, x.some((v) => ((v.without_water ?? []) as string[]).length) ? `${t('Without water from hour')} ${Number(x.find((v) => ((v.without_water ?? []) as string[]).length)?.hour).toFixed(1)}` : ''], low.length > 0);
    }))), fig.el, sendReview('Water supply network', () => [s.root]));
  show();
  let sig = '';
  return { root: s.root, body: s.body, paint: () => { a.paint(); b.paint(); list.paint([...nodes(), ...((W().links ?? []) as Json[])]); const f = String(W().formula ?? 'hw'); if (f !== sig) { sig = f; (law.input as HTMLSelectElement).value = f; } pat.set(((W().pattern ?? []) as number[]).join(', ')); } };
}

export const waterSections = (): Section[] => [rainfall(), timeOf(), pipes(), stormRun(), pond(), pressure()];
