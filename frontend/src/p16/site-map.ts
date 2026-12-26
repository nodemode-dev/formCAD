import { setClass } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, note, numberCtl, reportBox, selectCtl, stacked, starts, textField } from './kit';
import { alignmentsOf, ask, choice, numbers, pair, placeCtl, rows, section, site, thingList, type Section } from './site-forms';
import { siteView } from './site-view';
import { bimStage } from './stage';
import { bim, type Json } from './store';

const MAPS: FileKind[] = [{ name: 'Map data', extensions: ['geojson', 'json', 'shp', 'tif', 'tiff'] }];
const OUT: Record<string, FileKind> = { geojson: { name: 'GeoJSON', extensions: ['geojson'] }, shp: { name: 'Shapefile', extensions: ['shp'] }, tif: { name: 'GeoTIFF', extensions: ['tif'] } };
const PDF: FileKind[] = [{ name: 'PDF sheet set', extensions: ['pdf'] }];
const PAPERS: ReadonlyArray<readonly [string, string]> = [['A1', 'A1'], ['A0', 'A0'], ['A2', 'A2'], ['A3', 'A3'], ['ARCH D', 'ARCH D'], ['ANSI D', 'ANSI D']];
const SCALES: ReadonlyArray<readonly [string, string]> = [['500', '1:500'], ['200', '1:200'], ['250', '1:250'], ['1000', '1:1000'], ['2000', '1:2000']];

const near = (v: number): number => Math.round(v * 1e4) / 1e4;

function place(): Section {
  const s = section('Place on the map');
  let all: Json[] = [], sig = '', asked = 0, wait = 0, held: Json | null = null, loaded = '';
  const now = reportBox(5);
  const find = textField('Search map grids', '');
  find.input.placeholder = t('Country, state, name or EPSG number');
  const sel = selectCtl('Map grid', [['', 'Own numbers']], () => show());
  const list = sel.input as HTMLSelectElement;
  stacked(find);
  stacked(sel);
  const found = note('');
  const fillGrids = (r: Json, want: string): void => {
    all = r.systems as Json[];
    const more = held && !all.some((c) => c.code === held?.code) ? [held, ...all] : all;
    list.replaceChildren(new Option(t('Own numbers'), ''), ...more.map((c) => { const o = new Option(`${c.name} (${c.code})`, String(c.code)); o.title = String(c.area ?? ''); return o; }));
    list.value = more.some((c) => String(c.code) === want) ? want : find.input.value.trim() && all.length ? String(all[0].code) : '';
    found.set(`${Number(r.found).toLocaleString()} ${t('of')} ${Number(r.held).toLocaleString()} ${t('grids')}`);
    show();
  };
  const seek = async (want = list.value): Promise<void> => {
    const n = ++asked, g = numbers(ll.get());
    const r = await ask('geo_list', { search: find.input.value, ...(g.length >= 2 ? { lat: g[0], lon: g[1] } : {}) });
    if (r && n === asked) {
      if (!el.input.childElementCount) (el.input as HTMLSelectElement).replaceChildren(...(r.ellipsoids as string[]).map((x) => new Option(x, x, x === 'GRS 1980', x === 'GRS 1980')));
      fillGrids(r, want);
    }
  };
  const later = (): void => { window.clearTimeout(wait); wait = window.setTimeout(() => void seek(), 180); };
  find.input.addEventListener('input', later);
  const kind = selectCtl('Projection', [['tm', 'Transverse Mercator'], ['lcc2', 'Lambert conic, two parallels'], ['lcc1', 'Lambert conic, one parallel'], ['local', 'Local grid']], () => show());
  const el = selectCtl('Ellipsoid', []);
  const lat0 = numberCtl('Latitude of origin (degrees)', 0), lon0 = numberCtl('Central meridian (degrees)', 3), k0 = numberCtl('Scale at the origin', 0.9996), fe = numberCtl('False easting', 500000), fn = numberCtl('False northing', 0), sp1 = numberCtl('First parallel (degrees)', 49), sp2 = numberCtl('Second parallel (degrees)', 44);
  const own = [kind.el, el.el, pair(lat0.el, lon0.el), pair(fe.el, fn.el), k0.el, pair(sp1.el, sp2.el)];
  const show = (): void => {
    const o = !list.value, k = kind.get();
    own.forEach((e, i) => setClass(e, 'is-gone', !o || (i > 0 && k === 'local') || (i === 4 && k === 'lcc2') || (i === 5 && k !== 'lcc2')));
    const c = [...all, ...(held ? [held] : [])].find((x) => String(x.code) === list.value);
    const a = String(c?.area ?? '');
    area.set(a);
  };
  const e = numberCtl('East of project zero (unit of the grid)', 0), n = numberCtl('North of project zero (unit of the grid)', 0), h = numberCtl('Level of project zero (m)', 0), rot = numberCtl('Turn of the project (degrees)', 0);
  const area = note('');
  area.el.classList.add('site-area');
  const ll = textField('or its latitude, longitude', '');
  ll.input.addEventListener('input', later);
  const spot = placeCtl('Place in the project', 'Click the place to look up.', () => look());
  const rep = reportBox(2);
  const look = (): void => { const p = spot.get(); if (p) void ask('geo_find', { x: p[0], y: p[1] }).then((r) => { if (r) rep.set([`${t('East')} ${Number(r.east).toFixed(3)} · ${t('North')} ${Number(r.north).toFixed(3)}`, `${Number(r.lat).toFixed(7)}, ${Number(r.lon).toFixed(7)}`]); }); };
  s.body.append(now.el, find.el, found.el, sel.el, area.el, ...own, pair(e.el, n.el), pair(h.el, rot.el), ll.el, buttons(button('Set the place', () => {
    const crs = list.value ? list.value : { method: kind.get(), ellipsoid: el.get(), lat0: lat0.get(), lon0: lon0.get(), k0: k0.get(), fe: fe.get(), fn: fn.get(), sp1: sp1.get(), sp2: sp2.get(), name: t('Own map grid') };
    const g = numbers(ll.get());
    void site('geo', { crs, rotation: rot.get() ?? 0, ...(g.length >= 2 ? { lat: g[0], lon: g[1], height: h.get() ?? 0 } : { origin: [e.get() ?? 0, n.get() ?? 0, h.get() ?? 0] }) }).then((r) => { if (r) { sig = ''; ll.input.value = ''; } });
  }, 'primary'), button('Take it off the map', () => void site('geo', { clear: true }))), spot.el, rep.el);
  const paint = (): void => {
    const g = (bim.site?.geo ?? {}) as Json, k = JSON.stringify(g);
    if (loaded === bim.docId && k === sig || !bim.docId) return;
    loaded = bim.docId;
    sig = k;
    const c = g.crs as Json | undefined;
    const notes = (g.notes ?? []) as string[];
    now.set(c ? [String(c.name), `${t('Project zero is at')} ${(g.origin as number[]).map(near).join(', ')}`, g.lonlat ? `${(g.lonlat as number[])[1]}, ${(g.lonlat as number[])[0]}` : '', ...notes.map((x) => t(x))] : [t('The project has no place on the map yet.')], notes.some((x) => x.includes('outside the area')));
    const code = String(c?.code ?? '').replace('EPSG:', '');
    held = c && code ? { code, name: c.name, area: c.area } : null;
    if (c) {
      const o = g.origin as number[];
      e.set(near(o[0])); n.set(near(o[1])); h.set(near(o[2])); rot.set(Number(g.rotation));
      find.input.value = '';
    }
    void seek(code);
  };
  show();
  return { root: s.root, body: s.body, paint };
}

function files(): Section {
  const s = section('Map files');
  const use = selectCtl('Use the shapes as', [['auto', 'What they are'], ['points', 'Survey points'], ['lines', 'Map lines'], ['parcels', 'Parcels'], ['surface', 'Ground levels']]);
  const crs = textField('Map grid, if the file names none (EPSG)', ''), field = textField('Column with the level', '');
  const rep = reportBox(3);
  const list = thingList('No map lines yet.', (x) => String(x.name), (x) => `${x.count} ${t('lines')}`, (x) => void bim.siteCall('DELETE', `maps/${encodeURIComponent(String(x.id))}`));
  const fmt = selectCtl('Save as', [['geojson', 'GeoJSON'], ['shp', 'Shapefile'], ['tif', 'GeoTIFF of the ground']], () => { for (const c of what) setClass(c[1].el, 'is-gone', fmt.get() === 'tif'); setClass(cell.el, 'is-gone', fmt.get() !== 'tif'); });
  const what: Array<[string, ReturnType<typeof checkCtl>]> = [['parcels', checkCtl('Parcels', true)], ['alignments', checkCtl('Alignments', true)], ['points', checkCtl('Survey points and lines', true)], ['drainage', checkCtl('Structures and pipes', true)], ['contours', checkCtl('Contours', false)]];
  const cell = numberCtl('Cell size (m, empty to choose)', 1);
  starts(cell);
  setClass(cell.el, 'is-gone', true);
  const help = note(t('GeoJSON, shapefile and GeoTIFF elevation.'));
  s.body.append(help.el, use.el, crs.el, field.el, buttons(button('Bring in a map file...', () => void pickPath('open', 'Bring In a Map File', '', MAPS, 'Open').then(async (p) => {
    if (!p) return;
    const v = siteView();
    if (v) v.fitNext = true;
    const r = await site('map_import', { path: p, use: use.get(), ...(crs.get() ? { crs: crs.get() } : {}), level_field: field.get() });
    if (r) rep.set([r.surface ? `${r.surface}: ${Number(r.points).toLocaleString()} ${t('points')}` : `${r.points} ${t('points')} · ${r.lines} ${t('lines')} · ${r.parcels} ${t('parcels')}`, String(r.crs)]);
  }), 'primary')), list.el, fmt.el, ...what.map((c) => c[1].el), cell.el, buttons(button('Save a map file...', () => void pickPath('save', 'Save a Map File', `site.${fmt.get()}`, [OUT[fmt.get()]], 'Save').then(async (p) => {
    if (!p) return;
    const r = await ask('map_export', { path: p, what: what.filter((c) => c[1].get()).map((c) => c[0]), cell_m: cell.get() });
    if (r) rep.set([(r.files as string[]).join(', '), String(r.crs), r.placed ? '' : t('The project has no place on the map, so the file uses project coordinates.')]);
  }))), rep.el);
  return { root: s.root, body: s.body, paint: () => list.paint(rows('maps')) };
}

function sheets(): Section {
  const s = section('Plan and profile sheets');
  const al = choice('Alignment', alignmentsOf, 'Draw an alignment first'), paper = selectCtl('Paper', PAPERS), scale = selectCtl('Scale', SCALES), vex = selectCtl('Stretch levels', [['', 'What fits'], ['10', '10 times'], ['5', '5 times'], ['2', '2 times'], ['1', 'Not at all']]);
  const every = numberCtl('Cross section every (m)', 20), sc = selectCtl('Cross section scale', [['', 'What fits'], ['50', '1:50'], ['200', '1:200'], ['100', '1:100'], ['250', '1:250'], ['500', '1:500']]);
  const cor = choice('Road', () => rows('corridors').map((c) => [String(c.id), `${c.id} · ${rows('alignments').find((a) => a.id === c.alignment)?.name ?? ''}`]), 'Make a road first');
  const rep = reportBox(3);
  const told = (r: Json | null): void => { if (r) rep.set([((r.sheets ?? []) as Json[]).map((x) => x.number).join(', '), r.vexag ? `${t('Levels stretched')} ${r.vexag} ${t('times')}` : '']); };
  const run = (op: string, v: Json): void => void bim.siteCall<Json>('POST', `do/${op}`, v).then((r) => told((r?.result as Json) ?? null));
  const fmt = selectCtl('Format', [['pdf', 'PDF, one file'], ['dwg', 'DWG, one file per sheet'], ['dxf', 'DXF, one file per sheet']]);
  s.body.append(al.el, pair(paper.el, scale.el), vex.el, buttons(button('Make plan and profile sheets', () => run('sheets_along', { alignment: al.get(), paper: paper.get(), scale: Number(scale.get()), vexag: vex.get() }), 'primary')), cor.el, pair(every.el, sc.el),
    buttons(button('Make cross section sheets', () => run('sheets_across', { corridor: cor.get(), paper: paper.get(), every: (every.get() ?? 20) * 1000, ...(sc.get() ? { scale: Number(sc.get()) } : {}) })), button('Make table sheets', () => run('sheets_tables', { paper: paper.get() }))),
    buttons(button('Show the sheets', () => void bimStage.setArea('sheets'))), fmt.el, buttons(button('Publish...', () => void (async () => {
      const p = fmt.get() === 'pdf' ? await pickPath('save', 'Publish Sheets', 'site.pdf', PDF, 'Publish') : await pickPath('save', 'Publish Sheets into a Folder', 'sheets', [], 'Publish');
      if (!p) return;
      const r = await bim.sheetCall<Json>('POST', 'publish', { format: fmt.get(), path: p });
      if (r) rep.set([`${r.sheets} ${t('sheets')} · ${(r.files as string[]).length} ${t('files')}`, String((r.files as string[])[0] ?? '')]);
    })())), rep.el);
  return { root: s.root, body: s.body, paint: () => { al.paint(); cor.paint(); } };
}

export const mapSections = (): Section[] => [place(), files()];
export const sheetSections = (): Section[] => [sheets()];
