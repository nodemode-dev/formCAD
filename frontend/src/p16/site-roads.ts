import { setClass } from '../ui/dom';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, note, numberCtl, reportBox, selectCtl, starts, textField } from './kit';
import { alignmentsOf, ask, chart, choice, gridTable, m, mm, pair, pick, rows, section, site, thingList, type Section } from './site-forms';
import { saveTable } from './site-land';
import { sectionPicker } from './site-template';
import { bim, type Json } from './store';
import { text } from '../u8/net';

function drawRoad(): Section {
  const s = section('Draw an alignment');
  const name = textField('Name', '');
  const rad = numberCtl('Curve radius at corners (m)', 100);
  const spi = numberCtl('Spiral length (m, 0 for none)', 0);
  const every = numberCtl('Profile point every (m)', 50);
  const ground = checkCtl('Give it a profile that follows the ground', true);
  const rep = reportBox(2);
  const help = note(t('Click the corners of the road, then Finish. Drag a corner later to move it.'));
  s.body.append(help.el, name.el, pair(rad.el, spi.el), ground.el, every.el, buttons(button('Draw alignment', () => pick('line', 'Click the first point of the road, then its corners. Press Enter or choose Finish.', (p) => {
    const c = p.map((v) => ({ x: v[0], y: v[1], radius: mm(rad.get()), spiral: mm(spi.get()) }));
    void site('alignment_save', { name: name.get() || `${t('Road')} ${rows('alignments').length + 1}`, corners: c, follow_ground: ground.get() && rows('surfaces').length > 0, every: mm(every.get(), 50) }).then((r) => {
      if (r) { name.input.value = ''; rep.set([`${r.id} · ${m((r.stations as number[]).at(-1))} m`]); }
    });
  }), 'primary')), rep.el);
  return { root: s.root, body: s.body };
}

function shapeRoad(): Section {
  const s = section('Corners and profile');
  let ground: number[][] = [];
  let load = 0;
  const sel = choice('Alignment', alignmentsOf, 'No alignment yet', () => { void open(); });
  const corners = gridTable([{ key: 'x', label: 'x m', kind: 'number' }, { key: 'y', label: 'y m', kind: 'number' }, { key: 'radius', label: 'Radius m', kind: 'number' }, { key: 'spiral', label: 'Spiral m', kind: 'number' }]);
  const prof = gridTable([{ key: 's', label: 'Station m', kind: 'number' }, { key: 'z', label: 'Level m', kind: 'number' }, { key: 'l', label: 'Curve m', kind: 'number' }], () => draw());
  const fig = chart('Profile of the alignment');
  const rep = reportBox(3);
  const pv = (): number[][] => prof.get().filter((r) => r.s !== null && r.z !== null).map((r) => [Number(r.s), Number(r.z), Number(r.l ?? 0)]).sort((a, b) => a[0] - b[0]);
  const smooth = (p: number[][]): number[][] => {
    if (p.length < 2) return p;
    const out: number[][] = [];
    const n = 160, a = p[0][0], b = p[p.length - 1][0];
    for (let i = 0; i <= n; i++) {
      const x = a + ((b - a) * i) / n;
      let k = p.findIndex((q) => q[0] >= x);
      k = k < 1 ? 1 : k;
      let y = p[k - 1][1] + ((p[k][1] - p[k - 1][1]) * (x - p[k - 1][0])) / Math.max(p[k][0] - p[k - 1][0], 1e-9);
      for (let j = 1; j < p.length - 1; j++) {
        const L = p[j][2] ?? 0, s0 = p[j][0] - L / 2;
        if (L > 0 && x > s0 && x < s0 + L) {
          const g1 = (p[j][1] - p[j - 1][1]) / (p[j][0] - p[j - 1][0]), g2 = (p[j + 1][1] - p[j][1]) / (p[j + 1][0] - p[j][0]);
          y = p[j][1] - (g1 * L) / 2 + g1 * (x - s0) + ((g2 - g1) / (2 * L)) * (x - s0) ** 2;
        }
      }
      out.push([x, y]);
    }
    return out;
  };
  const draw = (): void => {
    const p = pv();
    fig.set([{ pts: ground, cls: 'sc-ground' }, { pts: smooth(p), cls: 'sc-design' }, {
      pts: p, cls: 'sc-tangent', drag: (i, x, y, done) => {
        const lo = i ? p[i - 1][0] + 0.1 : p[0][0], hi = i < p.length - 1 ? p[i + 1][0] - 0.1 : p[p.length - 1][0];
        const q = p.map((r) => [...r]);
        q[i] = [i === 0 || i === p.length - 1 ? p[i][0] : Math.round(Math.min(Math.max(x, lo), hi) * 10) / 10, Math.round(y * 100) / 100, p[i][2]];
        prof.set(q.map((r) => ({ s: r[0], z: r[1], l: r[2] || '' })));
        draw();
        if (done) void save();
      },
    }], { unitX: t('station m'), unitY: t('level m') });
  };
  const open = async (): Promise<void> => {
    const id = sel.get(), me = ++load;
    if (!id) { corners.set([]); prof.set([]); ground = []; draw(); return; }
    const [res, a] = await Promise.all([ask('corners', { id }), bim.siteGet<Json>(`alignments/${encodeURIComponent(id)}?step=10000`)]);
    if (me !== load || !res || !a) return;
    const cs = res.corners as Json[] | null;
    setClass(corners.el, 'is-gone', !cs);
    corners.set((cs ?? []).map((v) => ({ x: Number(m(v.x, 3)), y: Number(m(v.y, 3)), radius: Number(m(v.radius, 3)) || '', spiral: Number(m(v.spiral, 3)) || '' })));
    ground = ((a.profile ?? []) as Json[]).filter((r) => r.ground !== null).map((r) => [Number(r.sta) / 1000, Number(r.ground) / 1000]);
    prof.set(((rows('alignments').find((x) => x.id === id)?.profile ?? []) as number[][]).map((r) => ({ s: Number(m(r[0], 3)), z: Number(m(r[1], 3)), l: r[2] ? Number(m(r[2], 3)) : '' })));
    draw();
    const g = (a.grades ?? []) as Json[];
    rep.set([`${t('Length')} ${m(Number((res.span as number[])[1]) - Number((res.span as number[])[0]))} m`, g.length ? `${t('Grades')}: ${g.slice(0, 6).map((x) => `${x.grade_percent}%`).join(', ')}` : t('No vertical profile yet.')]);
  };
  const save = async (extra: Json = {}): Promise<void> => {
    const id = sel.get();
    if (!id) { rep.set([t('Draw an alignment first.')], true); return; }
    const c = corners.get().filter((r) => r.x !== null && r.y !== null).map((r) => ({ x: mm(r.x), y: mm(r.y), radius: mm(r.radius), spiral: mm(r.spiral) }));
    const p = pv().map((r) => [r[0] * 1000, r[1] * 1000, r[2] * 1000]);
    const r = await site('alignment_save', { id, ...(c.length > 1 ? { corners: c } : {}), profile: p, ...extra });
    if (r) { const made = (r.remade ?? []) as string[]; rep.set([made.length ? `${t('Saved. Rebuilt')} ${made.join(', ')}` : t('Saved.')]); }
  };
  s.body.append(sel.el, corners.el, buttons(button('Add corner', () => pick('point', 'Click the place of the new last corner.', (q) => {
    const have = corners.get(), turn = (have.map((r) => Number(r.radius)).filter((v) => v > 0).at(-1)) ?? 100;
    corners.set([...have.map((r, i) => (i === have.length - 1 && !Number(r.radius) ? { ...r, radius: turn } : r)), { x: Number(m(q[0][0], 3)), y: Number(m(q[0][1], 3)), radius: '', spiral: '' }]);
    void save();
  }))), fig.el, prof.el,
    buttons(button('Add profile point', () => { const p = pv(); const e = p.at(-1); prof.add(e ? { s: e[0] + 20, z: e[1], l: '' } : { s: 0, z: 0, l: '' }); draw(); }), button('Follow the ground', () => void save({ follow_ground: true, every: 50000 })), button('Save', () => void save(), 'primary')), rep.el);
  let sig = '';
  return { root: s.root, body: s.body, paint: () => { sel.paint(); const a = rows('alignments').find((x) => x.id === sel.get()); const n = JSON.stringify([a?.elements, a?.profile, a?.start]); if (n !== sig) { sig = n; void open(); } } };
}

function edgeParts(kind: string, w: number, cut: number, fill: number): Json[] {
  const day = { type: 'daylight', cut, fill };
  if (kind === 'kerb') return [{ type: 'curb', height: 150, width: 150 }, { type: 'sidewalk', width: w }, day];
  if (kind === 'ditch') return [{ type: 'shoulder', width: w }, { type: 'ditch', foreslope: 4, depth: 600, bottom: 600, backslope: 3 }, day];
  return [{ type: 'shoulder', width: w }, day];
}

function road(): Section {
  const s = section('Road along an alignment');
  const sel = choice('Alignment', alignmentsOf, 'Draw an alignment first', () => { void view(0); });
  const kind = selectCtl('Edge', [['kerb', 'Kerb and sidewalk'], ['shoulder', 'Shoulder and side slope'], ['ditch', 'Shoulder and ditch']]);
  const lane = numberCtl('Lane width (m)', 3.5), n = numberCtl('Lanes each side', 1), edge = numberCtl('Sidewalk or shoulder width (m)', 1.8), fall = numberCtl('Crossfall (percent)', 2.5), sup = numberCtl('Superelevation (percent, 0 for none)', 0), cut = numberCtl('Cut slope (horizontal to 1)', 2), fill = numberCtl('Fill slope (horizontal to 1)', 3), step = numberCtl('Section every (m)', 5);
  const side = selectCtl('Widen the lane on the', [['right', 'Right side'], ['left', 'Left side']]);
  const follow = choice('to follow', () => [...rows('offsets').map((o): [string, string] => [`o:${o.id}`, `${o.id} · ${t('offset')} ${m(o.offset)} m`]), ...rows('alignments').filter((a) => a.id !== sel.get()).map((a): [string, string] => [`a:${a.id}`, String(a.name)])], 'Nothing, constant width', undefined, false);
  const what = selectCtl('Take from the line', [['width', 'Its place'], ['level', 'Its level'], ['both', 'Place and level']]);
  const carve = checkCtl('Cut the road into the ground and keep it up to date', true);
  const rep = reportBox(3);
  const fig = chart('Cross section', 130);
  const slide = numberCtl('Section number', 1, () => { void view((slide.get() ?? 1) - 1); });
  let at = 0;
  const corr = (): Json | undefined => rows('corridors').find((c) => c.alignment === sel.get());
  const view = async (i: number): Promise<void> => {
    const c = corr();
    if (!c) { fig.set([]); return; }
    const x = await ask('section', { id: c.id, index: Math.max(0, i) });
    if (!x) return;
    const q = x.section as Json;
    at = Number(x.index);
    slide.set(at + 1);
    const pts = (a: unknown): number[][] => ((a ?? []) as number[][]).map((p) => [p[0] / 1000, p[1] / 1000]);
    fig.set([{ pts: pts(q.ground), cls: 'sc-ground' }, { pts: pts(q.design), cls: 'sc-design' }], { equal: true, unitX: `${q.label} (${at + 1} / ${x.count})`, unitY: q.cut_m2 === undefined ? '' : `${t('Cut')} ${q.cut_m2} m² · ${t('Fill')} ${q.fill_m2} m²` });
  };
  const assembly = (): Json => ({ both: [...Array.from({ length: Math.max(1, Math.min(6, n.get() ?? 1)) }, () => ({ type: 'lane', width: mm(lane.get(), 3.5) })), ...edgeParts(kind.get(), mm(edge.get(), 1.8), cut.get() ?? 2, fill.get() ?? 3)] });
  const make = async (): Promise<void> => {
    if (!sel.get()) { rep.set([t('Draw an alignment first.')], true); return; }
    const f = follow.get();
    const targets = f ? [{ side: side.get(), kind: what.get(), follow: f.startsWith('o:') ? { offset: f.slice(2) } : { alignment: f.slice(2) } }] : [];
    let regions: Json[];
    try { regions = form.regions() ?? [{ assembly: assembly() }]; } catch (e) { rep.set([text(e)], true); return; }
    const r = await site('corridor_make', { alignment: sel.get(), regions,crossfall: fall.get() ?? 2.5, superelevation: sup.get() || null, step: mm(step.get(), 5), targets, finish: carve.get() });
    if (!r) return;
    const v = r.volumes as Json | null;
    rep.set([`${r.id} · ${r.sections} ${t('sections')}`, v ? `${t('Cut')} ${v.cut_m3} m³ · ${t('Fill')} ${v.fill_m3} m³ · ${t('Net')} ${v.net_m3} m³` : t('Add a surface to get earthworks.'), Number(r.misses) ? `${r.misses} ${t('slopes did not reach the ground')}` : ''], false);
    void view(at);
  };
  const plain = [kind.el, pair(lane.el, n.el), edge.el];
  const shape = (): void => { for (const e of plain) setClass(e, 'is-gone', form.on()); for (const e of form.more) setClass(e, 'is-gone', !form.on()); };
  const form = sectionPicker(cut, fill, () => shape());
  shape();
  s.body.append(sel.el, form.top, ...plain, ...form.more, fall.el, pair(cut.el, fill.el), pair(sup.el, step.el), side.el, follow.el, what.el, carve.el,
    buttons(button('Make road', () => void make(), 'primary'), button('Make a separate finished ground',() => void site('corridor_finish', { ids: [] }).then((r) => { if (r) rep.set([`${r.id} ${r.name}`, `${Number(r.triangles).toLocaleString()} ${t('triangles')}`]); }))), rep.el, fig.el,
    pair(slide.el), buttons(button('Previous section', () => void view(at - 1)), button('Next section', () => void view(at + 1)), button('Mass haul', () => {
      const c = corr();
      if (c) void bim.siteGet<Json>(`corridors/${encodeURIComponent(String(c.id))}/masshaul`).then((r) => { if (r) { fig.set([{ pts: ((r.rows ?? []) as Json[]).map((x) => [Number(x.sta) / 1000, Number(x.ordinate_m3)]), cls: 'sc-design' }], { unitX: t('station m'), unitY: 'm³' }); rep.set([`${t('Final ordinate')} ${r.final_m3} m³ · ${t(String(r.balance))}`, `${t('Peak')} ${r.peak_m3} m³ · ${t('Trough')} ${r.trough_m3} m³`]); } });
    }), button('Save the volumes by station...', () => { const c = corr(); if (c) void saveTable('earthwork', 'volumes.csv', String(c.id)).then((v) => { if (v) rep.set([v]); }); else rep.set([t('Make a road first')], true); })));
  let sig = '';
  return { root: s.root, body: s.body, paint: () => { sel.paint(); follow.paint(); form.paint(); const c = corr(); const k = JSON.stringify([c?.id, c?.volumes, c?.triangles]); if (k !== sig) { sig = k; void view(at); } } };
}

function junction(): Section {
  const s = section('Road junction');
  const main = choice('Main road', alignmentsOf, 'Draw two alignments first', undefined, false);
  const side = choice('Side road', alignmentsOf, 'Draw two alignments first');
  const rad = numberCtl('Corner radius (m)', 8), blend = numberCtl('Blend the side road over (m)', 15);
  const rep = reportBox(3);
  const list = thingList('No junctions yet.', (j) => String(j.name), (j) => `R ${m(j.radius, 1)} m · ${j.steepest_percent} %`, (j) => void site('junction_remove', { id: j.id }));
  const help = note(t('Two roads that touch or cross. A side road that stops a few metres short is brought to the main road.'));
  const carve = checkCtl('Cut the roads into the ground and keep them up to date', true);
  s.body.append(help.el, main.el, side.el, pair(rad.el, blend.el), carve.el,buttons(button('Make junction', () => void site('junction', { main: main.get(), side: side.get(), radius: mm(rad.get(), 8), blend: mm(blend.get(), 15), finish: carve.get() }).then((r) => {
    if (r) rep.set([`${r.name}: ${t('corner arcs')} ${(r.returns as number[]).join('°, ')}°`, `${t('Steepest grade in the junction')} ${r.steepest_percent} %`, Number(r.misses) ? `${r.misses} ${t('slopes did not reach the ground')}` : '']);
  }), 'primary')), rep.el, list.el);
  return { root: s.root, body: s.body, paint: () => { main.paint(); side.paint(); if (!main.get()) main.set(String(rows('alignments')[0]?.id ?? '')); list.paint(rows('junctions')); } };
}

function offsets(): Section {
  const s = section('Offset lines and widening');
  const sel = choice('Alignment', alignmentsOf, 'Draw an alignment first');
  const off = numberCtl('Offset (m, left is plus)', -3.5), from = numberCtl('Widen from station (m)', 0), to = numberCtl('to station (m)', 0), off2 = numberCtl('Offset after the widening (m)', -7);
  starts(from); starts(to);
  const list = thingList('No offset lines yet.', (o) => `${o.id} · ${m(o.offset)} m`, (o) => (o.widen ? `${m((o.widen as Json).from, 0)} to ${m((o.widen as Json).to, 0)} m: ${m((o.widen as Json).offset)} m` : String(o.alignment)), (o) => void bim.siteCall('DELETE', `offsets/${encodeURIComponent(String(o.id))}`));
  s.body.append(sel.el, off.el, pair(from.el, to.el), off2.el, buttons(button('Add offset line', () => {
    if (!sel.get()) return;
    const w = from.get() !== null && to.get() !== null ? { from: mm(from.get()), to: mm(to.get()), offset: mm(off2.get()) } : null;
    void bim.siteCall('POST', `alignments/${encodeURIComponent(sel.get())}/offset`, { offset: mm(off.get()), widen: w });
  }, 'primary')), list.el);
  return { root: s.root, body: s.body, paint: () => { sel.paint(); list.paint(rows('offsets')); } };
}

function speed(): Section {
  const s = section('Check against a design speed');
  const sel = choice('Alignment', alignmentsOf, 'Draw an alignment first');
  const v = numberCtl('Design speed (km/h)', 50), e = numberCtl('Superelevation (percent)', 6), g = numberCtl('Steepest grade (percent)', 8);
  const rep = reportBox(4);
  s.body.append(sel.el, v.el, pair(e.el, g.el), buttons(button('Check', () => {
    if (sel.get()) void bim.siteCall<Json>('POST', `alignments/${encodeURIComponent(sel.get())}/check`, { speed: v.get() ?? 50, e_max: e.get() ?? 6, max_grade: g.get() ?? 8 }).then((r) => {
      if (!r) return;
      const i = (r.issues ?? []) as Json[];
      rep.set([`${t('Minimum radius')} ${r.min_radius_m} m · ${t('stops within')} ${r.stopping_sight_m} m · K ${r.min_k_crest} / ${r.min_k_sag}`, ...(i.length ? i.slice(0, 3).map((x) => `${m(x.station, 1)} m: ${x.detail}`) : [t('Radii, spirals, grades and vertical curves meet the design speed.')])], i.length > 0);
    });
  }, 'primary')), rep.el);
  return { root: s.root, body: s.body, paint: () => sel.paint() };
}

export const roadSections = (): Section[] => [drawRoad(), shapeRoad(), road(), junction(), offsets(), speed()];
