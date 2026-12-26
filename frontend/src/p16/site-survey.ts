import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, note, numberCtl, reportBox, selectCtl, starts, textField } from './kit';
import { ask, gridTable, pair, placeCtl, rows, section, site, thingList, type Section } from './site-forms';
import { saveTable } from './site-land';
import { siteView } from './site-view';
import { bim, type Json } from './store';

const SURVEY: FileKind[] = [{ name: 'Survey points', extensions: ['csv', 'txt', 'asc', 'pnt', 'xyz', 'xml', 'dxf', 'dwg', 'rw5', 'fbk', 'sdr', 'gsi', 'jxl'] }];
const TXT: FileKind[] = [{ name: 'Text report', extensions: ['txt'] }];

function points(): Section {
  const s = section('Survey points');
  const order = selectCtl('Columns of the file', [['auto', 'Find out from the file'], ['pnezd', 'Number, north, east, level, code'], ['penzd', 'Number, east, north, level, code'], ['nezd', 'North, east, level, code'], ['enzd', 'East, north, level, code']]);
  const surf = checkCtl('Make a surface from them', true);
  const rep = reportBox(4);
  const unit = selectCtl('Unit of the file', [['', 'What the file or the project says'], ['m', 'Metres'], ['ft', 'International feet'], ['us-ft', 'US survey feet'], ['mm', 'Millimetres']]);
  const read = (r: Json): string => {
    const col = ({ pnezd: 'Number, north, east, level, code', penzd: 'Number, east, north, level, code', nezd: 'North, east, level, code', enzd: 'East, north, level, code', xyz: 'East, north, level, code' } as Record<string, string>)[String(r.order)];
    const k = Number(r.unit_m), u = k === 1 ? 'Metres' : k === 0.3048 ? 'International feet' : Math.abs(k - 0.3048) < 1e-5 ? 'US survey feet' : k === 0.001 ? 'Millimetres' : '';
    return [col ? `${t('Read as')}: ${t(col)}` : '', u ? t(u) : ''].filter(Boolean).join(' · ');
  };
  const help = note(t('Text files, LandXML, DXF or DWG drawings, and field books with angles and distances (RW5, FBK, SDR, GSI, JobXML). A text file that names no unit is read in metres.'));
  const codes = note('');
  s.body.append(help.el, order.el, unit.el, surf.el, buttons(button('Import survey points...', () => void pickPath('open', 'Import Survey Points', '', SURVEY, 'Import').then(async (p) => {
    if (!p) return;
    const v = siteView();
    if (v) v.fitNext = true;
    const r = await site('survey_import', { path: p, order: order.get(), unit: unit.get(), surface: surf.get() });
    if (!r) return;
    const f = r.surface as Json | undefined, g = r.geo as Json, b = r.book as Json | undefined;
    const left = (r.left_out ?? []) as Json[];
    rep.set([...left.map((x) => `${t('Left out')}: ${x.name}. ${x.why}`), ...(b ?[`${b.stations} ${t('stations')} · ${b.shots} ${t('measurements')}`, ...(b.notes as string[])] : []), ...(f?.thinned_from ? [`${t('The surface uses')} ${Number(f.points).toLocaleString()} ${t('of')} ${Number(f.thinned_from).toLocaleString()} ${t('points, one in each cell')}`] : []),`${Number(r.made).toLocaleString()} ${t('points')}${Number(r.skipped) ? ` · ${r.skipped} ${t('lines left out')}` : ''}`, read(r), f ? `${f.id} ${f.name}: ${Number(f.triangles).toLocaleString()} ${t('triangles')}, ${f.breaklines} ${t('breaklines')}` : '', (r.odd as string[]).length ? `${t('Left out of the surface, the level looks wrong')}: ${(r.odd as string[]).slice(0, 5).join(', ')}` : '', g?.origin ?`${t('Project zero is at')} ${(g.origin as number[]).slice(0, 2).join(', ')}` : ''], left.length > 0);
  }), 'primary'), button('Save the points...', () => void saveTable('points', 'points.csv').then((v) => { if (v) rep.set([v]); })), button('Remove all points', () => void site('points_clear'))), rep.el, codes.el);
  return { root: s.root, body: s.body, paint: () => { const n = Number(bim.site?.point_count ?? 0); codes.set(n ? `${n.toLocaleString()} ${t('points in the project')}` : ''); } };
}

function groups(): Section {
  const s = section('Point groups and codes');
  let data: Json = {}, sig = '';
  const name = textField('Group name', ''), inc = textField('Codes, such as GS EP*', ''), exc = textField('without the codes', ''), num = textField('Point numbers, such as 1-50, 60', ''), above = numberCtl('Above level (m)', 0), below = numberCtl('Below level (m)', 0);
  starts(above); starts(below);
  const rep = reportBox(2);
  const list = thingList('No groups yet.', (g) => String(g.name), (g) => `${g.count} ${t('points')}${g.hidden ? ` · ${t('hidden')}` : ''}`, (g) => void site('group_remove', { id: g.id }));
  const pickOf = (): Json | undefined => ((data.groups ?? []) as Json[]).find((g) => g.id === list.selected());
  const st = gridTable([{ key: 'match', label: 'Code' }, { key: 'mark', label: 'Mark', kind: 'select', options: [['cross', 'Cross'], ['circle', 'Circle'], ['square', 'Square'], ['triangle', 'Triangle'], ['tree', 'Tree'], ['dot', 'Dot'], ['none', 'Hidden']] }, { key: 'color', label: 'Colour', kind: 'number' }, { key: 'layer', label: 'Layer', wide: true }, { key: 'breakline', label: 'Break', kind: 'check' }]);
  const w = { begin: textField('Line begins', 'B'), end: textField('Line ends', 'E'), curve: textField('Curve begins', 'BC'), straight: textField('Curve ends', 'EC'), close: textField('Line closes', 'CL') };
  const help = note(t('Points with the same code and number, such as EP1, are joined into a line.'));
  const load = async (): Promise<void> => {
    const r = await ask('survey');
    if (!r) return;
    data = r;
    list.paint((r.groups ?? []) as Json[]);
    st.set((r.styles ?? []) as Json[]);
    for (const [k, f] of Object.entries(w)) f.set(String((r.codes as Json)[k]));
    rep.set([((r.by_code ?? []) as Array<[string, number]>).slice(0, 8).map(([c, n]) => `${c || t('no code')} ${n}`).join(' · '), `${r.lines} ${t('lines from field codes')}`]);
  };
  s.body.append(rep.el, name.el, inc.el, exc.el, num.el, pair(above.el, below.el), buttons(button('Add group', () => void site('group', { name: name.get(), codes: inc.get(), except: exc.get(), numbers: num.get(), above_m: above.get(), below_m: below.get() }).then((r) => { if (r) rep.set([`${r.name}: ${r.count} ${t('points')}`]); }), 'primary')), list.el,
    buttons(button('Make surface', () => void site('survey_surface', { group: list.selected(), name: String(pickOf()?.name ?? '') || t('Survey ground') }).then((r) => { if (r) rep.set([`${r.id} ${r.name}: ${Number(r.triangles).toLocaleString()} ${t('triangles')}, ${r.breaklines} ${t('breaklines')}`]); })), button('Hide or show', () => { const g = pickOf(); if (g) void site('group', { ...g, hidden: !g.hidden }); })),
    help.el, pair(w.begin.el, w.end.el), pair(w.curve.el, w.straight.el), w.close.el, st.el, buttons(button('Add a code style', () => st.add({ mark: 'cross', color: 7, layer: 'SURVEY' })), button('Use styles and codes', () => void site('styles', { rows: st.get() }).then((r) => { if (r) void site('codes', Object.fromEntries(Object.entries(w).map(([k, f]) => [k, f.get()]))); }), 'primary')));
  return { root: s.root, body: s.body, paint: () => { const n = String(bim.site?.stamp ?? ''); if (n !== sig) { sig = n; void load(); } } };
}

function traverse(): Section {
  const s = section('Traverse adjustment');
  const start = placeCtl('Start point', 'Click the start of the traverse.');
  const az = textField('Azimuth of the first leg', '90°00\'00"'), close = textField('Closing angle at the end', ''), end = placeCtl('End point, if it is not a loop', 'Click the known end point.'), endAz = textField('Known azimuth at the end', '');
  const legs = gridTable([{ key: 'to', label: 'To', width: '40px' }, { key: 'angle', label: 'Angle right', width: '78px' }, { key: 'distance', label: 'Distance m', kind: 'number', width: '60px' }]);
  legs.start([{ to: '2', angle: '', distance: '' }, { to: '3', angle: '', distance: '' }, { to: '4', angle: '', distance: '' }]);
  const by = selectCtl('Angles in the table are', [['angle', 'Turned to the right from the last leg'], ['azimuth', 'Azimuths of the legs']]);
  const method = selectCtl('Adjust by', [['compass', 'Compass rule'], ['least', 'Least squares']]);
  const sd = numberCtl('Distance accuracy (mm)', 5), ppm = numberCtl('and parts per million', 5), sa = numberCtl('Angle accuracy (seconds)', 5);
  const rep = reportBox(5);
  const res = gridTable([{ key: 'n', label: 'Point', width: '40px' }, { key: 'e', label: 'East m', width: '84px' }, { key: 'h', label: 'North m', width: '84px' }], undefined, true);
  const input = (): Json => {
    const p = start.get() ?? [0, 0], q = end.get();
    return { start: p.map((v) => v / 1000), azimuth: by.get() === 'angle' ? az.get() : '', legs: legs.get().filter((l) => l.distance !== null).map((l) => ({ to: l.to, distance: l.distance, [by.get()]: l.angle })), close_angle: close.get(), end_azimuth: endAz.get(), ...(q ? { end: q.map((v) => v / 1000) } : {}), method: method.get(), sd_distance_mm: sd.get(), sd_ppm: ppm.get(), sd_angle_s: sa.get() };
  };
  const told = (r: Json | null): void => {
    if (!r) return;
    res.set((r.points as Json[]).map((p) => ({ n: p.name, e: Number(p.e).toFixed(4), h: Number(p.n).toFixed(4) })));
    rep.set([`${t('Closes within')} ${Number(r.misclosure_m).toFixed(4)} m ${t('over')} ${Number(r.perimeter_m).toFixed(3)} m`, r.precision ? `${t('Precision')} 1 : ${Math.floor(Number(r.precision)).toLocaleString()}` : t('It closes exactly.'), r.angular_s === null ? '' : `${t('Angles miss by')} ${Number(r.angular_s).toFixed(1)}"`, r.sigma0 ? `${t('Reference deviation')} ${Number(r.sigma0).toFixed(3)}` : '', r.area_m2 ? `${t('Area')} ${Number(r.area_m2).toFixed(2)} m²` : '']);
  };
  s.body.append(start.el, az.el, by.el, legs.el, buttons(button('Add a leg', () => legs.add({ to: String(legs.get().length + 2) }))), close.el, end.el, endAz.el, method.el, pair(sd.el, ppm.el), sa.el, buttons(button('Adjust', () => void ask('traverse', input()).then(told), 'primary'), button('Keep the points', () => void site('traverse_save', input()).then(told)), button('Save the report...', () => void pickPath('save', 'Save the Closure Report', 'traverse.txt', TXT, 'Save').then((p) => { if (p) void ask('traverse_report', { ...input(), path: p }).then((r) => { if (r) rep.set([String(r.path)]); }); }))), rep.el, res.el);
  return { root: s.root, body: s.body };
}

function surfaces(): Section {
  const s = section('Surfaces');
  const list = thingList('No surface yet.', (x) => `${x.id} ${x.name}`, (x) => `${Number(x.points).toLocaleString()} ${t('points')}${x.visible ? '' : ` · ${t('hidden')}`}`, (x) => void bim.siteCall('DELETE', `surfaces/${encodeURIComponent(String(x.id))}`));
  s.body.append(list.el, buttons(button('Show or hide', () => { const x = rows('surfaces').find((v) => v.id === list.selected()); if (x) void site('surface_show', { id: x.id, visible: !x.visible }); })));
  return { root: s.root, body: s.body, paint: () => list.paint(rows('surfaces')) };
}

export const surveySections = (): Section[] => [points(), surfaces(), groups(), traverse()];
