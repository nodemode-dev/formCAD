import { setClass } from '../ui/dom';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, note, numberCtl, reportBox, selectCtl, textField } from './kit';
import { ask, chart, choice, gridTable, numbers, pair, rows, section, site, type Section } from './site-forms';
import { yearsOf } from './site-water';
import { bim, type Json } from './store';

const DAY = new Set(['I', 'IA', 'II', 'III']);

export function stormNetwork(): Section {
  const s = section('Storm through the pipes and ponds');
  const help = note(t('Follows the rain in time through catchments, pipes and ponds. The catchments are the ones saved above.'));
  const kind = selectCtl('Rain', [['blocks', 'Highest in the middle, from the rainfall curve'], ['even', 'Even'], ['II', '24 hours, type II'], ['III', '24 hours, type III'], ['I', '24 hours, type I'], ['IA', '24 hours, type IA']], () => show());
  const year = choice('Design storm', yearsOf, 'Typed intensity'), i = numberCtl('Intensity (mm/h)', 50), d = numberCtl('Lasts (minutes)', 60), depth = numberCtl('Rain in 24 hours (mm)', 90), step = numberCtl('Time step (minutes)', 1);
  const net = selectCtl('Network', [['storm', 'Storm'], ['', 'All'], ['sanitary', 'Sanitary']]);
  const structures = (): Array<[string, string]> => rows('structures').map((x) => [String(x.id), `${x.name}${x.pond ? ` · ${t('pond')}` : ''}`]);
  const at = choice('Pond at the structure', structures, 'None', () => { fill(); show(); }, false);
  const len = numberCtl('Bottom length (m)', 20), wid = numberCtl('Bottom width (m)', 10), deep = numberCtl('Depth (m)', 1.5), side = numberCtl('Side slope (horizontal to 1)', 3), pipe = numberCtl('Outlet pipe (mm)', 200), weirAt = numberCtl('Overflow level (m)', 1.2), weir = numberCtl('Overflow width (m)', 3);
  const rep = reportBox(4);
  const tab = gridTable([{ key: 's', label: 'Pipe' }, { key: 'a', label: 'Peak l/s' }, { key: 'w', label: 'at min' }, { key: 'c', label: 'Can take l/s' }, { key: 'h', label: 'Waits m³' }], undefined, true);
  const fig = chart('Flow at the outfall', 140);
  const save = buttons(button('Keep the pond', () => { if (at.get()) void site('structure_pond', { structure: at.get(), length_m: len.get(), width_m: wid.get(), depth_m: deep.get(), side_slope: side.get() ?? 3, outlets: [{ type: 'orifice', level_m: 0, diameter_mm: pipe.get() }, ...(weir.get() ? [{ type: 'weir', level_m: weirAt.get() ?? 0, length_m: weir.get() }] : [])] }); }), button('No pond here', () => { if (at.get()) void site('structure_pond', { structure: at.get(), clear: true }); }));
  const box = [pair(len.el, wid.el), pair(deep.el, side.el), pipe.el, pair(weirAt.el, weir.el), save];
  const named = (id: unknown): string => String(rows('structures').find((x) => x.id === id)?.name ?? id);
  const fill = (): void => {
    const p = rows('structures').find((x) => x.id === at.get())?.pond as Json | undefined;
    if (!p) return;
    const o = (p.outlets ?? []) as Json[], w = o.find((x) => x.type === 'weir');
    len.set(Number(p.length_m)); wid.set(Number(p.width_m)); deep.set(Number(p.depth_m)); side.set(Number(p.side_slope)); pipe.set(Number(o[0]?.diameter_mm ?? 0));
    if (w) { weirAt.set(Number(w.level_m)); weir.set(Number(w.length_m)); }
  };
  const show = (): void => {
    const day = DAY.has(kind.get());
    setClass(depth.el, 'is-gone', !day);
    setClass(year.el, 'is-gone', day);
    setClass(first, 'is-gone', day);
    for (const e of box) setClass(e, 'is-gone', !at.get());
  };
  const first = pair(i.el, d.el);
  s.body.append(help.el, kind.el, depth.el, year.el, first, pair(net.el, step.el), at.el, ...box, buttons(button('Follow the storm', () => void ask('storm_route', { storm: kind.get(), depth_mm: depth.get(), minutes: d.get() ?? 60, ...(year.get() ? { years: year.get() } : { intensity: i.get() ?? 50 }), step_min: step.get() ?? 1, network: net.get() }).then((r) => {
    if (!r) return;
    const o = (r.outfalls ?? []) as Json[], p = (r.ponds ?? []) as Json[], n = (r.notes ?? []) as string[];
    tab.set((r.pipes as Json[]).map((x) => ({ s: x.pipe, a: x.peak_out_l_s, w: x.peak_out_min, c: x.capacity_l_s, h: x.held_m3 })));
    const m = r.minutes as number[], q = (r.series as Record<string, number[]>)[String(o[0]?.structure)];
    fig.set(q ? [{ cls: 'sc-design', pts: m.map((x, k) => [x, q[k]]) }] : [], { unitX: t('minutes'), unitY: 'l/s' });
    rep.set([o[0] ? `${o[0].name}: ${t('peak')} ${o[0].peak_l_s} l/s ${t('at')} ${o[0].peak_min} min` : '', `${t('Rain')} ${r.rain_mm} mm · ${t('runs off')} ${r.runoff_m3} m³ · ${t('still inside')} ${r.still_inside_m3} m³`, ...p.map((x) => `${named(x.structure)}: ${x.peak_in_l_s} ${t('to')} ${x.peak_out_l_s} l/s · ${x.depth_m} m${x.overtops ? ` · ${t('The pond overflows.')}` : ''}`), ...n], n.length > 0 || p.some((x) => x.overtops));
  }), 'primary')), rep.el, fig.el, tab.el);
  show();
  let sig = '';
  return { root: s.root, body: s.body, paint: () => { year.paint(); const n = JSON.stringify(structures()); if (n !== sig) { sig = n; at.paint(); } } };
}

export function fireFlow(): Section {
  const s = section('Fire flow');
  const help = note(t('The most water each junction can give while the pressure stays above the kept one. 14 m of water is about 20 psi.'));
  const keep = numberCtl('Pressure kept there (m of water)', 14), need = numberCtl('Needed (l/s)', 30), fac = numberCtl('Demand factor', 1), others = numberCtl('Pressure kept elsewhere (m of water)', 14);
  const all = checkCtl('Keep a pressure at the other junctions too', true, () => setClass(others.el, 'is-gone', !all.get()));
  const rep = reportBox(2);
  const tab = gridTable([{ key: 'n', label: 'Node' }, { key: 's', label: 'At rest m' }, { key: 'q', label: 'Can give l/s' }, { key: 'l', label: 'Held back by' }], undefined, true);
  const nm = (id: unknown): string => String((((bim.site?.water as Json | undefined)?.nodes ?? []) as Json[]).find((n) => n.id === id)?.name ?? id);
  const test = textField('Hydrant test: still m, flowing m, l/s', '');
  const told = reportBox(1);
  s.body.append(help.el, pair(keep.el, need.el), fac.el, all.el, others.el, buttons(button('Work out the fire flow', () => void ask('water_fire', { residual_m: keep.get() ?? 14, need_l_s: need.get() ?? 0, factor: fac.get() ?? 1, elsewhere_m: all.get() ? others.get() ?? 14 : null }).then((r) => {
    if (!r) return;
    const x = r.nodes as Json[], short = r.short as string[];
    tab.set(x.map((n) => ({ n: n.name, s: n.static_m ?? '', q: `${n.more ? '> ' : ''}${n.available_l_s}`, l: n.limit ? nm(n.limit) : '' })));
    rep.set(short.length ? [`${t('Too little at')} ${short.map(nm).join(', ')}`] : [t('Every junction gives what is needed.')], short.length > 0);
  }), 'primary')), rep.el, tab.el, test.el, buttons(button('From a hydrant test', () => {
    const v = numbers(test.get());
    if (v.length < 3) { told.set([t('Type the pressure at rest, the pressure while flowing, and the flow.')], true); return; }
    void ask('hydrant_test', { static_m: v[0], residual_m: v[1], flow_l_s: v[2], keep_m: keep.get() ?? 14 }).then((r) => { if (r) told.set([`${r.available_l_s} l/s ${t('at')} ${r.keep_m} m`]); });
  })), told.el);
  return { root: s.root, body: s.body };
}
