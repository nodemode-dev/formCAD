import { setClass } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, note, numberCtl, reportBox, selectCtl, starts, textField } from './kit';
import { alignmentsOf, ask, choice, gridTable, pair, pick, rows, section, shapeCtl, site, thingList, placeCtl, type Section } from './site-forms';
import { bim, type Json } from './store';

const CSV: FileKind[] = [{ name: 'Table', extensions: ['csv'] }];

export async function saveTable(kind: string, name: string, of = ''): Promise<string> {
  const p = await pickPath('save', 'Save the Table', name, CSV, 'Save');
  if (!p) return '';
  const r = await ask('table_export', { table: kind, path: p, of });
  return r ? `${r.path} · ${r.rows} ${t('rows')}` : '';
}

function parcels(): Section {
  const s = section('Parcels');
  let lines: number[][][] = [];
  const rep = reportBox(3);
  const width = numberCtl('Road reserve width (m)', 15);
  const road = choice('Along the road', () => [['*', t('All alignments')], ...alignmentsOf()], 'No road', undefined, false);
  const count = note('');
  const paintLines = (): void => count.set(lines.length ? `${lines.length} ${t('boundary lines drawn')}` : '');
  const list = thingList('No parcels yet. Draw one, or draw boundary lines and find every closed area.', (p) => String(p.name), (p) => `${Number(p.area_m2).toLocaleString()} m²`, (p) => void bim.siteCall('DELETE', `parcels/${encodeURIComponent(String(p.id))}`), (id) => { const p = rows('parcels').find((x) => x.id === id); name.set(String(p?.name ?? '')); });
  const name = textField('Name of the picked parcel', '', (v) => { if (v && list.selected()) void site('parcel_edit', { id: list.selected(), name: v }); });
  const area = numberCtl('Least lot area (m²)', 600), front = numberCtl('Least frontage (m)', 18), n = numberCtl('or a number of equal lots', 0);
  starts(n);
  const rest = selectCtl('What is left over', [['last', 'Joins the last lot'], ['spread', 'Is shared by the lots'], ['keep', 'Stays a parcel']]);
  const offArea = numberCtl('Area to split off (m²)', 500), bearing = numberCtl('Bearing of the dividing line (degrees)', 0);
  const need = (): string => { const id = list.selected(); if (!id) rep.set([t('Pick a parcel in the list first.')], true); return id; };
  const told = (r: Json | null): void => { if (r) rep.set([`${(r.made as string[]).length} ${t('parcels made')}`, ((r.parcels ?? []) as Json[]).slice(0, 4).map((p) => `${p.name} ${p.area_m2} m²`).join(' · ')]); };
  s.body.append(buttons(button('Draw a parcel', () => pick('area', 'Click the corners of the parcel, then Finish.', (p) => void site('parcel_add', { outline: p }).then((r) => { if (r) rep.set([`${r.name}: ${r.area_m2} m²`]); })), 'primary'),
    button('Draw a boundary line', () => pick('line', 'Click the points of the boundary line, then Finish. Lines may cross.', (p) => { lines.push(p); paintLines(); })), button('Forget lines', () => { lines = []; paintLines(); })), count.el, road.el, width.el,
  buttons(button('Find parcels from lines and roads', () => {
    const al = road.get() === '*' ? alignmentsOf().map(([id]) => id) : road.get() ? [road.get()] : [];
    void site('parcel_lines', { lines, alignments: al.map((id) => ({ id, width: (width.get() ?? 15) * 1000 })) }).then((r) => { if (r) { lines = []; paintLines(); told(r); } });
  })), list.el, name.el, buttons(button('Pick the road side', () => { const id = need(); if (id) pick('point', 'Click near the side of the parcel that faces the road.', (p) => void site('parcel_front', { id, at: p[0] }).then((r) => { if (r) rep.set([`${t('Frontage')} ${r.frontage_m} m`]); })); })),
  pair(area.el, front.el), pair(n.el, rest.el), buttons(button('Divide into lots', () => { const id = need(); if (id) void site('parcel_subdivide', { id, area_m2: area.get() ?? 0, frontage_m: front.get() ?? 0, count: n.get() ?? 0, rest: rest.get() }).then(told); }, 'primary'),
    button('Split along a line', () => { const id = need(); if (id) pick('line', 'Click two points of the dividing line.', (p) => void site('parcel_split', { id, line: p }).then(told), 2); })),
  pair(offArea.el, bearing.el), buttons(button('Split off that area', () => { const id = need(); if (id) void site('parcel_split', { id, area_m2: offArea.get() ?? 0, bearing: bearing.get() ?? 0 }).then(told); })), rep.el);
  return { root: s.root, body: s.body, paint: () => { road.paint(); list.paint(rows('parcels')); } };
}

function areaTable(): Section {
  const s = section('Area table');
  const grid = gridTable([{ key: 'n', label: 'Lot' }, { key: 'name', label: 'Name', width: '88px' }, { key: 'a', label: 'Area m²' }, { key: 'f', label: 'Front m' }], undefined, true);
  const side = gridTable([{ key: 'b', label: 'Bearing', width: '104px' }, { key: 'l', label: 'Length m' }, { key: 'r', label: 'Radius m' }], undefined, true);
  const style = selectCtl('Bearings as', [['quadrant', 'N 45°30\'15" E'], ['azimuth', '45°30\'15"']], () => { sig = ''; void load(); });
  const which = choice('Sides of parcel', () => rows('parcels').map((p) => [String(p.id), String(p.name)]), 'No parcel', () => showSides());
  const rep = reportBox(2);
  let sig = '', data: Json[] = [];
  const showSides = (): void => side.set(((data.find((p) => p.id === which.get())?.courses ?? []) as Json[]).map((c) => ({ b: c.bearing, l: c.length_m, r: c.radius_m ?? '' })));
  const load = async (): Promise<void> => {
    const r = await ask('parcel_table', { style: style.get() });
    if (!r) return;
    data = r.parcels as Json[];
    grid.set(data.map((p) => ({ n: p.number, name: p.name, a: p.area_m2, f: p.frontage_m })));
    showSides();
    rep.set([`${r.lots} ${t('lots')} · ${Number(r.lot_area_m2).toLocaleString()} m²`, `${t('Roads')} ${Number(r.road_area_m2).toLocaleString()} m²`]);
  };
  for (const g of [grid, side]) for (const i of g.el.querySelectorAll('input')) i.readOnly = true;
  s.body.append(grid.el, rep.el, which.el, style.el, side.el, buttons(button('Save the table...', () => void saveTable('parcels', 'parcels.csv').then((v) => { if (v) rep.set([v]); }))));
  return { root: s.root, body: s.body, paint: () => { which.paint(); const n = JSON.stringify(rows('parcels')); if (n !== sig) { sig = n; if (rows('parcels').length) void load(); else { data = []; grid.set([]); side.set([]); rep.set([]); } } } };
}

function parking(): Section {
  const s = section('Parking');
  const shape = shapeCtl('Area', 'area', 'Click the corners of the parking area, then Finish.', 'Draw', () => void run());
  const keep = shapeCtl('Keep clear', 'area', 'Click the corners of the part without stalls, then Finish.', 'Draw', () => { if (shape.get().length) void run(); });
  const gate = placeCtl('Entrance', 'Click the entrance; accessible stalls go near it.', () => { if (shape.get().length) void run(); });
  const ang = selectCtl('Stall angle', [['90', '90°'], ['60', '60°'], ['45', '45°'], ['30', '30°'], ['0', 'Along the aisle']]);
  const w = numberCtl('Stall width (m)', 2.5), l = numberCtl('Stall length (m)', 5), aisle = numberCtl('Aisle width (m)', 6), back = numberCtl('Distance from the edge (m)', 1), isl = numberCtl('Island after every (stalls, 0 for none)', 0), iw = numberCtl('Island width (m)', 2.5);
  const acc = numberCtl('Accessible stalls', 2), aw = numberCtl('Accessible stall width (m)', 2.5), al = numberCtl('Accessible stall length (m)', 5), ag = numberCtl('Access aisle width (m)', 1.5), turn = numberCtl('Bearing of the rows (empty for the best)', 0);
  starts(turn);
  const ends = checkCtl('Aisle at both ends', true);
  const rep = reportBox(3);
  let id = '';
  const list = thingList('No parking yet.', (p) => String(p.name), (p) => `${p.count} ${t('stalls')} · ${p.m2_per_stall} m²`, (p) => void bim.siteCall('DELETE', `parking/${encodeURIComponent(String(p.id))}`), (x) => {
    id = x;
    const p = rows('parking').find((v) => v.id === x);
    if (!p) return;
    const o = p.options as Json;
    ang.set(String(o.angle)); w.set(Number(o.stall_w) / 1000); l.set(Number(o.stall_l) / 1000); aisle.set(Number(o.aisle) / 1000); back.set(Number(o.setback) / 1000); isl.set(Number(o.island_every)); iw.set(Number(o.island_w) / 1000);
    acc.set(Number(o.accessible)); aw.set(Number(o.accessible_w) / 1000); al.set(Number(o.accessible_l) / 1000); ag.set(Number(o.access_aisle) / 1000); ends.set(!!o.ends);
  });
  const values = (): Json => ({ angle: Number(ang.get()), stall_w: (w.get() ?? 2.5) * 1000, stall_l: (l.get() ?? 5) * 1000, aisle: (aisle.get() ?? 6) * 1000, setback: (back.get() ?? 1) * 1000, island_every: isl.get() ?? 0, island_w: (iw.get() ?? 2.5) * 1000, ends: ends.get(), accessible: acc.get() ?? 0, accessible_w: (aw.get() ?? 2.5) * 1000, accessible_l: (al.get() ?? 5) * 1000, access_aisle: (ag.get() ?? 1.5) * 1000, bearing: turn.get() });
  const told = (r: Json | null): void => { if (r) rep.set([`${r.count} ${t('stalls')}: ${r.standard} ${t('standard')}, ${r.accessible_count} ${t('accessible')}`, `${r.m2_per_stall} m² ${t('for each stall')}`, Number(r.short) ? `${r.short} ${t('accessible stalls did not fit')}` : ''], Number(r.short) > 0); };
  const run = async (): Promise<void> => {
    const r = await site('parking', { ...values(), outline: shape.get(), ...(keep.get().length ? { keep_out: [keep.get()] } : {}), ...(gate.get() ? { entrance: gate.get() } : {}) });
    if (r) { told(r); shape.set([]); keep.set([]); }
  };
  s.body.append(ang.el, pair(w.el, l.el), pair(aisle.el, back.el), pair(isl.el, iw.el), pair(acc.el, aw.el), pair(al.el, ag.el), turn.el, ends.el, keep.el, gate.el, shape.el, list.el,
    buttons(button('Lay out the picked area again', () => { if (id) void site('parking', { id, ...values(), ...(gate.get() ? { entrance: gate.get() } : {}), ...(keep.get().length ? { keep_out: [keep.get()] } : {}) }).then(told); else rep.set([t('Draw the parking area first.')], true); }, 'primary')), rep.el);
  return { root: s.root, body: s.body, paint: () => { list.paint(rows('parking')); setClass(list.el, 'is-gone', false); } };
}

export const landSections = (): Section[] => [parcels(), areaTable(), parking()];
