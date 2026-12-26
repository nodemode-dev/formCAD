import { el, setClass, setText, store as keep, stored } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { text } from '../u8/net';
import { button, buttons, checkCtl, keyedList, note, numberCtl, reportBox, selectCtl, starts, textField } from './kit';
import { ask, choice, lines, pick, section, site, thingList, type Section } from './site-forms';
import { landSections } from './site-land';
import { mapSections, sheetSections } from './site-map';
import { deedSection, measureSection } from './site-measure';
import { roadSections } from './site-roads';
import { fireFlow, stormNetwork } from './site-storm';
import { surveySections } from './site-survey';
import { attachSiteView, siteView } from './site-view';
import { waterSections } from './site-water';
import { bimStage } from './stage';
import { bim, type Json } from './store';

const TABS: ReadonlyArray<readonly [string, string]> = [['ground', 'Ground'], ['roads', 'Roads'], ['land', 'Land'], ['water', 'Water'], ['map', 'Map'], ['sheets', 'Sheets']];
const TAB_KEY = 'formCAD.site.tab';

const POINTS: FileKind[] = [{ name: 'Point file', extensions: ['csv', 'txt', 'xyz', 'pts', 'las', 'laz', 'e57'] }];
const LANDXML: FileKind[] = [{ name: 'LandXML 1.2', extensions: ['xml'] }];
const IFCX: FileKind[] = [{ name: 'IFC 4.3 site', extensions: ['ifc'] }];

export { lines };

function pairs(s: string): number[][] {
  return s.split(/[\n;]/).map((r) => r.split(',').map((x) => Number(x.trim()))).filter((p) => p.length >= 2 && p.every((n) => Number.isFinite(n)));
}

function radius(s: string | undefined): number | null {
  if (!s || s === 'inf' || s === '-') return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

function elements(s: string): Json[] {
  const out: Json[] = [];
  for (const row of s.split('\n')) {
    const w = row.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (!w.length) continue;
    const length = Number(w[1]);
    if (w[0] === 'line') out.push({ type: 'line', length });
    else if (w[0] === 'arc') out.push({ type: 'arc', length, turn: w[2], radius: Number(w[3]) });
    else if (w[0] === 'spiral') out.push({ type: 'spiral', length, turn: w[2], r_start: radius(w[3]), r_end: radius(w[4]) });
    else throw new Error(`${t('Unknown element')}: ${w[0]}`);
  }
  return out;
}

function elementText(list: Json[]): string {
  return list.map((e) => e.type === 'line' ? `line ${e.length}` : e.type === 'arc' ? `arc ${e.length} ${e.turn} ${e.radius}` : `spiral ${e.length} ${e.turn} ${e.r_start ?? 'inf'} ${e.r_end ?? 'inf'}`).join('\n');
}

export function sitePanel(): DockPanel {
  return {
    id: 'bimsite', label: 'Site', icon: 'bim', order: 80,
    build(body) {
      body.classList.add('bim-panel', 'site-panel');
      const sb = section('Ground');
      const cloudName = textField('Name', '');
      const srep = reportBox(3);
      const cloudSel = selectCtl('Make the surface from', [['', 'A point file']]);
      const brk = lines('Breaklines (x, y, z per line; a blank line starts the next)', '', 3);
      const maxEdge = numberCtl('Longest triangle edge (mm, 0 for any)', 0);
      const addCloud = (): void => void pickPath('open', 'Add Point Cloud or Survey Points', '', POINTS, 'Add').then(async (p) => {
        if (!p) return;
        const v = siteView();
        if (v) v.clouds.fitNext = true;
        const r = await bim.siteCall<Json>('POST', 'clouds',{ path: p, name: cloudName.get() });
        if (r) { const c = r.result as Json; srep.set([`${c.id} · ${Number(c.count).toLocaleString()} ${t('points')} (${Number(c.shown).toLocaleString()} ${t('shown')})`]); }
      });
      const clouds = (): Json[] => (bim.site?.clouds ?? []) as Json[];
      const cloudList = thingList('No point clouds yet.', (c) => String(c.name), (c) => (c.missing ? t('points not on this computer') : `${Number(c.count).toLocaleString()} ${t('points')}`), (c) => void bim.siteCall('DELETE', `clouds/${encodeURIComponent(String(c.id))}`));
      const findCloud = async (c: Json | undefined): Promise<void> => {
        if (!c) return;
        const known = await ask('cloud_look', { id: c.id });
        const path = String(known?.path ?? '') || await pickPath('open', 'Find the Points of the Cloud', '', POINTS, 'Use');
        if (!path) return;
        const v = siteView();
        if (v) v.clouds.fitNext = true;
        const r = await site('cloud_find', { id: c.id, path });
        if (r) srep.set([`${r.name}: ${Number(r.count).toLocaleString()} ${t('points')}`]);
      };
      const lost = note(''), lostActs = buttons(button('Find the points...', () => void findCloud(clouds().find((c) => c.missing))));
      const makeSurface = (): void => {
        const groups = brk.get().split(/\n\s*\n/).map((g) => g.split('\n').map((r) => r.split(',').map((x) => Number(x.trim()))).filter((p) => p.length >= 3 && p.every((n) => Number.isFinite(n)))).filter((g) => g.length >= 2);
        const v = siteView();
        if (v) v.fitNext = !((bim.site?.surfaces ?? []) as Json[]).length;
        const go = (src: Json): void => void bim.siteCall<Json>('POST', 'surfaces', { ...src, breaklines: groups, max_edge: maxEdge.get() ?? 0, name: cloudName.get() || 'Existing ground' })
          .then((r) => { if (r) { const s = r.result as Json; srep.set([`${s.id} ${s.name}: ${Number(s.points).toLocaleString()} ${t('points')}, ${Number(s.triangles).toLocaleString()} ${t('triangles')}`, `${t('Levels')} ${(s.z as number[]).map((z) => (z / 1000).toFixed(2)).join(' to ')} m`]); } });
        if (cloudSel.get()) go({ cloud: cloudSel.get() });
        else void pickPath('open', 'Make a Surface from Points', '', POINTS, 'Use').then((p) => { if (p) go({ path: p }); });
      };
      const contours = checkCtl('Contours', true, () => void bim.siteCall('POST', 'show', { contours: contours.get() }));
      const bands = checkCtl('Elevation bands', true, () => void bim.siteCall('POST', 'show', { bands: bands.get() }));
      const arrows = checkCtl('Slope arrows', false, () => void bim.siteCall('POST', 'show', { slopes: arrows.get() }));
      const interval = numberCtl('Contour interval (mm)', 1000, () => void bim.siteCall('POST', 'show', { contour: interval.get() ?? 1000 }));
      sb.body.append(cloudName.el, buttons(button('Add point cloud...', addCloud)), cloudList.el, cloudSel.el, brk.el, maxEdge.el, buttons(button('Make surface', makeSurface, 'primary')), contours.el, bands.el, arrows.el, interval.el, srep.el);

      const ab = section('Alignments');
      const aSel = selectCtl('Alignment', [['', 'New alignment']]);
      const aName = textField('Name', 'Alignment 1');
      const aStart = textField('Start (x, y)', '0, 0');
      const aBear = numberCtl('Start bearing (deg from north)', 90);
      const aSta = numberCtl('Start station (mm)', 0);
      const aEls = lines('Elements, one per line: line L · arc L left|right R · spiral L left|right R1 R2 (inf for straight)', 'line 50000\nspiral 20000 left inf 100000\narc 30000 left 100000\nspiral 20000 left 100000 inf\nline 50000', 5);
      const aProf = lines('Vertical profile (station, level per line)', '', 3);
      const arep = reportBox(3);
      const wrap = el('<div class="bim-table-wrap"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
      (wrap.querySelector('thead tr') as HTMLElement).replaceChildren(...['Station m', 'Ground m', 'Design m', 'Cut or fill m'].map((h) => { const th = el('<th></th>'); setText(th, t(h)); return th; }));
      const render = keyedList<Json>(wrap.querySelector('tbody') as HTMLElement, () => el('<tr><td></td><td></td><td></td><td></td></tr>'), (tr, r) => {
        const g = r.ground as number | null, d = r.design as number | null;
        const cells = [(Number(r.sta) / 1000).toFixed(3), g === null ? '' : (g / 1000).toFixed(3), d === null ? '' : (d / 1000).toFixed(3), g === null || d === null ? '' : ((d - g) / 1000).toFixed(3)];
        cells.forEach((v, i) => setText(tr.children[i] as HTMLElement, v));
      }, (r) => String(r.sta));
      let asked = 0;
      const loadAlign = async (id: string): Promise<void> => {
        if (!id) { asked++; render([]); arep.set([]); return; }
        const me = ++asked;
        const r = await bim.siteGet<Json>(`alignments/${encodeURIComponent(id)}?step=10000`);
        if (!r || me !== asked) return;
        render((r.profile ?? []) as Json[]);
        const g = (r.grades ?? []) as Json[];
        arep.set([`${t('Stations')}: ${(r.stations as number[]).map((s) => (s / 1000).toFixed(3)).join(', ')}`, g.length ? `${t('Grades')}: ${g.map((x) => `${x.grade_percent}%`).join(', ')}` : t('No vertical profile yet.')]);
      };
      const saveAlign = (): void => {
        let els: Json[];
        try { els = elements(aEls.get()); } catch (e) { arep.set([text(e)], true); return; }
        const s = aStart.get().split(',').map((x) => Number(x.trim()));
        const payload = { name: aName.get(), start: s, bearing: aBear.get() ?? 90, station: aSta.get() ?? 0, elements: els, profile: pairs(aProf.get()) };
        const id = aSel.get();
        void bim.siteCall<Json>(id ? 'PUT' : 'POST', id ? `alignments/${encodeURIComponent(id)}` : 'alignments', payload).then((r) => {
          if (!r) return;
          const nid = String((r.result as Json).id);
          pending = nid;
          void loadAlign(nid);
        });
      };
      let pending = '';
      ab.body.append(aSel.el, aName.el, aStart.el, aBear.el, aSta.el, aEls.el, aProf.el, buttons(button('Save alignment', saveAlign, 'primary')), wrap, arep.el);
      const picked = (): Json | undefined => ((bim.site?.alignments ?? []) as Json[]).find((x) => x.id === aSel.get());
      const fillAlign = (a: Json | undefined): void => {
        if (!a) return;
        aName.set(String(a.name)); aStart.set((a.start as number[]).join(', ')); aBear.set(Number(a.bearing)); aSta.set(Number((a.stations as number[])[0]));
        aEls.set(elementText(a.elements as Json[])); aProf.set(((a.profile ?? []) as number[][]).map((p) => p.join(', ')).join('\n'));
      };
      let shape = '', ground = '';
      const followAlign = (): void => {
        const a = picked(), was = shape, stood = ground;
        shape = a ? JSON.stringify(a) : '';
        ground = JSON.stringify([bim.docId, ((bim.site?.surfaces ?? []) as Json[]).map((x) => [x.id, x.points, x.z, x.visible]), bim.site?.stamp ?? '']);
        if (!a) { if (was) void loadAlign(''); return; }
        if (shape !== was) fillAlign(a);
        if (shape !== was || ground !== stood) void loadAlign(String(a.id));
      };
      aSel.input.addEventListener('change', () => { shape = ''; followAlign(); if (!aSel.get()) void loadAlign(''); });

      const gb = section('Grading');
      const gType = selectCtl('Object', [['pad', 'Building pad'], ['pond', 'Pond'], ['swale', 'Swale']]);
      const gOut = lines('Outline (x, y per line)', '0, 0\n20000, 0\n20000, 10000\n0, 10000', 4);
      const gZ = numberCtl('Level (mm)', 0);
      const gDepth = numberCtl('Depth for a pond or swale (mm)', 1500);
      const grep = reportBox(2);
      const xyz = (p: number[][], n = 2): string => p.map((v) => v.slice(0, n).join(', ')).join('\n');
      gb.body.append(gType.el, gOut.el, buttons(button('Draw outline', () => pick('area', 'Click the corners of the outline, then Finish.', (p) => gOut.set(xyz(p))))), gZ.el, gDepth.el, buttons(button('Add and measure', () => {
        void bim.siteCall<Json>('POST', 'pads', { type: gType.get(), outline: pairs(gOut.get()), z: gZ.get() ?? 0, depth: gDepth.get() ?? 1500 }).then(async (r) => {
          if (!r) return;
          const v = await bim.siteGet<Json>(`pads/${encodeURIComponent(String((r.result as Json).id))}/volume`);
          if (v) grep.set([`${t('Cut')} ${v.cut_m3} m³ · ${t('Fill')} ${v.fill_m3} m³ · ${t('Net')} ${v.net_m3} m³`, `${t('Plan area')} ${v.area_m2} m² ${t('at level')} ${(Number(v.level) / 1000).toFixed(3)} m`]);
        });
      }, 'primary')), grep.el);

      const nb = section('Storm and sanitary');
      const nNet = selectCtl('Network', [['storm', 'Storm'], ['sanitary', 'Sanitary']]);
      const nAt = textField('Structure at (x, y)', '0, 0');
      const nInv = numberCtl('Invert (mm, empty for rim less 1500)', 0);
      starts(nInv);
      const nName = textField('Name', '');
      const nFrom = textField('Pipe from', '');
      const nTo = textField('Pipe to', '');
      const nDia = numberCtl('Pipe diameter (mm)', 300);
      const nSlope = numberCtl('Least slope (percent)', 0.5);
      const nCover = numberCtl('Least cover (mm)', 900);
      const nrep = reportBox(4);
      const addStructure = (at: number[], link = false): void => {
        const inv = nInv.get();
        void bim.siteCall<Json>('POST', 'structures', { at, network: nNet.get(), name: nName.get(), ...(inv !== null ? { invert: inv } : {}) }).then((r) => {
          if (!r) return;
          const s = r.result as Json;
          nName.input.value = '';
          if (link) {
            if (nFrom.get()) void bim.siteCall('POST', 'pipes', { from: nFrom.get(), to: s.id, diameter: nDia.get() ?? 300 });
            nFrom.input.value = String(s.id);
          } else if (!nFrom.get()) nFrom.set(String(s.id)); else if (!nTo.get()) nTo.set(String(s.id));
          nrep.set([`${s.id} ${t('rim')} ${(Number(s.rim) / 1000).toFixed(3)} m, ${t('invert')} ${(Number(s.invert) / 1000).toFixed(3)} m`]);
          if (link) place(true);
        });
      };
      const place = (link: boolean): void => pick('point', link ? 'Click the next structure; a pipe joins it to the last one. Choose Cancel to stop.' : 'Click where the structure stands.', (p) => addStructure(p[0].slice(0, 2), link));
      nb.body.append(nNet.el, nName.el, nInv.el, buttons(button('Place structure', () => place(false), 'primary'), button('Draw a run of structures and pipes', () => { nFrom.input.value = ''; place(true); })), nAt.el, buttons(button('Add structure', () => addStructure(nAt.get().split(',').map((x) => Number(x.trim()))))), nFrom.el, nTo.el, nDia.el, buttons(button('Add pipe', () => void bim.siteCall<Json>('POST', 'pipes', { from: nFrom.get().trim(), to: nTo.get().trim(), diameter: nDia.get() ?? 300 }).then((r) => {
        if (r) { nFrom.set(nTo.get()); nTo.set(''); nrep.set([`${(r.result as Json).id} ${t('added')}`]); }
      }))), nSlope.el, nCover.el, buttons(button('Check network', () => void bim.siteGet<Json>(`network/check?min_slope=${nSlope.get() ?? 0.5}&min_cover=${nCover.get() ?? 900}`).then((r) => {
        if (!r) return;
        const issues = (r.issues ?? []) as Json[];
        nrep.set(issues.length ? issues.slice(0, 4).map((i) => `${i.pipe ?? i.structure} ${t(String(i.check))}: ${i.detail}`) : [t('The network passes every check.')], issues.length > 0);
      }), 'primary')), nrep.el);

      const rb = section('Rain and routes');
      const cell = numberCtl('Grid cell (mm)', 1000);
      const pond = numberCtl('Least ponding depth (mm)', 50);
      const rFrom = textField('Route from (x, y)', '0, 0');
      const rTo = textField('Route to (x, y)', '50000, 30000');
      const rMax = numberCtl('Steepest slope (percent)', 12);
      const rrep = reportBox(2);
      rb.body.append(cell.el, pond.el, buttons(button('Run rain', () => void bim.siteCall<Json>('POST', 'rain', { cell: cell.get() ?? 1000, pond: pond.get() ?? 50 }).then((r) => {
        if (r) { const x = r.result as Json; rrep.set([`${x.paths} ${t('flow segments')} · ${x.ponds} ${t('ponding cells')} · ${x.pond_volume_m3} m³`]); }
      }), 'primary'), button('Clear rain', () => void bim.siteCall('DELETE', 'rain'))), rFrom.el, rTo.el, rMax.el,
      buttons(button('Pick both ends', () => pick('line', 'Click where the route starts, then where it ends.', (p) => { rFrom.input.value = xyz([p[0]]); rTo.input.value = xyz([p[1]]); }, 2)), button('Find route', () => {
        const a = rFrom.get().split(',').map((x) => Number(x.trim())), b = rTo.get().split(',').map((x) => Number(x.trim()));
        void bim.siteCall<Json>('POST', 'routes', { start: a, end: b, max_slope: rMax.get() ?? 12 }).then((r) => { if (r) { const x = r.result as Json; rrep.set([`${x.id} · ${x.length_m} m · ${t('cost')} ${x.cost}`]); } });
      })), rrep.el);

      const xb = section('Site exchange');
      const link = checkCtl('Link the IFC file into Coordinate for IDS checks', true);
      const xrep = reportBox(2);
      xb.body.append(buttons(button('Import LandXML...', () => void pickPath('open', 'Import LandXML', '', LANDXML, 'Import').then(async (p) => {
        if (!p) return;
        const r = await bim.siteCall<Json>('POST', 'landxml/import', { path: p });
        if (!r) return;
        const made = (r.result as Json).made as string[], left = ((r.result as Json).left_out ?? []) as Json[];
        xrep.set([made.length ? `${made.join(', ')} ${t('added')}` : t('The file holds no surface and no road.'), ...left.map((x) => `${t('Left out')}: ${x.name}. ${x.why}`)], !made.length || left.length > 0);
      })), button('Export LandXML...', () => void pickPath('save', 'Export LandXML', 'site.xml', LANDXML, 'Export').then(async (p) => {
        if (!p) return;
        const r = await bim.siteCall<Json>('POST', 'landxml/export', { path: p });
        if (r) xrep.set([`${r.path} · ${r.alignments} ${t('alignments')}, ${r.surfaces} ${t('surfaces')}`]);
      }))), link.el, buttons(button('Export IFC 4.3...', () => void pickPath('save', 'Export Site as IFC 4.3', 'site.ifc', IFCX, 'Export').then(async (p) => {
        if (!p) return;
        const r = await bim.siteCall<Json>('POST', 'ifc', { path: p, link: link.get() });
        if (r) xrep.set([`${r.path} · ${Object.entries(r.counts as Json).map(([k, v]) => `${v} ${k}`).join(', ')}`]);
      }), 'primary')), xrep.el);

      const help = note(t('Every field names its unit. The site shows in the 3D view as the Site model.'));
      const tg = section('Terrain and grading');
      const tgRep = reportBox(3);
      const tgSurf = choice('Surface', () => ((bim.site?.surfaces ?? []) as Json[]).filter((x) => !x.live).map((x) => [String(x.id), `${x.id} ${x.name}`]), 'The first surface', undefined, false);
      const tgOp = selectCtl('Surface edit', [['raise', 'Raise points inside'], ['lower', 'Lower points inside'], ['set_z', 'Set points inside to a level'], ['delete_points', 'Delete points inside'], ['add_points', 'Add points'], ['add_breakline', 'Add a breakline'], ['boundary', 'Set the outer boundary'], ['hide', 'Add a hide boundary']]);
      const tgPts = lines('Outline or points (x, y or x, y, z per line)', '', 3);
      const tgBy = numberCtl('By or to (mm)', 500);
      const tgFeat = lines('Feature line (x, y, z per line)', '0, 0, 10000\n20000, 0, 10000\n20000, 20000, 10000\n0, 20000, 10000', 4);
      const tgClosed = checkCtl('Closed', true);
      const tgCut = numberCtl('Cut slope (horizontal to 1)', 2);
      const tgFill = numberCtl('Fill slope (horizontal to 1)', 3);
      const tgId = choice('Grading, pad or road', () => [...['corridors', 'pads', 'gradings'].flatMap((k) => ((bim.site?.[k] ?? []) as Json[]).map((x): [string, string] => [String(x.id), `${x.id} ${x.name ?? x.type ?? ''}`.trim()]))], 'None yet');
      const sid = (): string => tgSurf.get().trim() || String(((bim.site?.surfaces ?? []) as Json[])[0]?.id ?? '');
      const vol = (v: Json): string => `${t('Cut')} ${v.cut_m3} m³ · ${t('Fill')} ${v.fill_m3} m³ · ${t('Net')} ${v.net_m3} m³`;
      const editSurface = (): void => {
        const op = tgOp.get();
        const p = pairs(tgPts.get());
        const by = tgBy.get() ?? 0;
        const payload: Json = op === 'boundary' || op === 'hide' ? { op: 'boundary', kind: op === 'hide' ? 'hide' : 'outer', points: p }
          : op === 'add_points' || op === 'add_breakline' ? { op, points: p }
          : op === 'set_z' ? { op, inside: p, z: by } : { op, inside: p, by };
        void bim.siteCall<Json>('POST', `surfaces/${encodeURIComponent(sid())}/edit`, payload).then((r) => {
          if (!r) return;
          const s = r.result as Json;
          tgRep.set([`${s.id}: ${Number(s.points).toLocaleString()} ${t('points')}, ${Number(s.triangles).toLocaleString()} ${t('triangles')}`, Number(s.unrecovered) ? `${s.unrecovered} ${t('breakline segments could not be kept')}` : t('Every breakline is a triangle edge.')], Number(s.unrecovered) > 0);
        });
      };
      const grade = (): void => void bim.siteCall<Json>('POST', 'gradings', { feature: pairs(tgFeat.get()), closed: tgClosed.get(), cut_slope: tgCut.get() ?? 2, fill_slope: tgFill.get() ?? 3, surface: tgSurf.get().trim() }).then((r) => {
        if (!r) return;
        const g = r.result as Json;
        tgId.set(String(g.id));
        const fails = (g.fails ?? []) as Json[];
        tgRep.set([`${g.id} · ${vol(g)}`, `${t('Graded area')} ${g.area_m2} m²`, ...(fails.length ? [`${fails.length} ${t('corners did not reach daylight')}: ${fails[0].why}`] : [])], fails.length > 0);
      });
      const balance = (): void => {
        const id = tgId.get().trim();
        const path = id.startsWith('G') ? `pads/${encodeURIComponent(id)}/balance` : `gradings/${encodeURIComponent(id)}/balance`;
        void bim.siteCall<Json>('POST', path, { target: 0 }).then((r) => {
          if (!r) return;
          const g = r.result as Json;
          tgRep.set(id.startsWith('G') ? [`${t('Pad level')} ${(Number(g.z) / 1000).toFixed(3)} m`, vol(g.volumes as Json)] : [`${t('Moved')} ${(Number(g.shift_mm) / 1000).toFixed(3)} m`, vol(g)]);
        });
      };
      const paste = (): void => void bim.siteCall<Json>('POST', `gradings/${encodeURIComponent(tgId.get().trim())}/paste`, { name: 'Finished ground' }).then((r) => {
        if (r) { const s = r.result as Json; tgRep.set([`${s.id} ${s.name}: ${Number(s.triangles).toLocaleString()} ${t('triangles')}`]); }
      });
      const haul = (): void => void bim.siteGet<Json>(`corridors/${encodeURIComponent(tgId.get().trim())}/masshaul`).then((r) => {
        if (!r) return;
        const rows = (r.rows ?? []) as Json[];
        tgRep.set([`${t('Final ordinate')} ${r.final_m3} m³ · ${t(String(r.balance))}`, `${t('Peak')} ${r.peak_m3} m³ · ${t('Trough')} ${r.trough_m3} m³`, rows.slice(0, 6).map((x) => `${(Number(x.sta) / 1000).toFixed(0)}: ${Math.round(Number(x.ordinate_m3))}`).join(' · ')]);
      });
      const drawEdit = (): void => {
        const op = tgOp.get(), free = op === 'add_points' || op === 'add_breakline';
        pick(free ? 'line' : 'area', free ? 'Click the points, then Finish.' : 'Click the corners of the outline, then Finish.', (p) => { tgPts.set(xyz(p, free ? 3 : 2)); });
      };
      const tgLevel = numberCtl('Level of the drawn line (m, empty for the ground)', 0);
      starts(tgLevel);
      const drawFeature = (): void => pick(tgClosed.get() ? 'area' : 'line', 'Click the points of the edge to grade from, then Finish.', (p) => {
        const z = tgLevel.get();
        tgFeat.set(xyz(p.map((v) => [v[0], v[1], z === null ? v[2] : z * 1000]), 3));
      });
      tg.body.append(tgSurf.el, tgOp.el, tgPts.el, tgBy.el, buttons(button('Draw in the view', drawEdit), button('Edit surface', editSurface)), tgFeat.el, tgClosed.el, tgLevel.el, buttons(button('Draw the feature line', drawFeature)), tgCut.el, tgFill.el,
        buttons(button('Grade to daylight', grade, 'primary')), tgId.el, buttons(button('Balance cut and fill', balance), button('Make finished ground', paste), button('Mass haul', haul)), tgRep.el);
      const survey = surveySections(), roads = roadSections(), land = landSections(), water = waterSections(), maps = mapSections(), sheets = sheetSections(), measure = measureSection(), deed = deedSection(), storm = stormNetwork(), fire = fireFlow();
      const sets: Record<string, HTMLElement[]> = {
        ground: [survey[0].root, sb.root, survey[1].root, measure.root, survey[2].root, tg.root, gb.root, survey[3].root],
        roads: [...roads.slice(0, 5).map((x) => x.root), ab.root, roads[5].root],
        land: [land[0].root, deed.root, ...land.slice(1).map((x) => x.root)],
        water: [water[0].root, water[1].root, nb.root, water[2].root, storm.root, ...water.slice(3).map((x) => x.root), fire.root, rb.root],
        map: [...maps.map((x) => x.root), xb.root],
        sheets: sheets.map((x) => x.root),
      };
      const all: Section[] = [...survey, measure, deed, storm, fire, ...roads, ...land, ...water, ...maps, ...sheets];
      const nav = el('<div class="bim-tabs site-tabs" role="tablist"></div>');
      const tabs = new Map<string, HTMLElement>();
      let tab = stored(TAB_KEY) ?? 'ground';
      if (!sets[tab]) tab = 'ground';
      const show = (id: string): void => {
        tab = id;
        keep(TAB_KEY, id);
        for (const [k, b] of tabs) { setClass(b, 'is-on', k === id); b.setAttribute('aria-selected', String(k === id)); }
        for (const [k, list] of Object.entries(sets)) for (const s of list) setClass(s, 'is-gone', k !== id);
        const v = siteView();
        if (v) v.editing = id === 'roads';
      };
      for (const [id, label] of TABS) {
        const b = el('<button class="bim-tab" type="button" role="tab"></button>');
        setText(b, t(label));
        b.addEventListener('click', () => show(id));
        tabs.set(id, b);
        nav.append(b);
      }
      body.append(nav, help.el, lost.el, lostActs,...Object.values(sets).flat());
      show(tab);

      let sig = '';
      const paint = (): void => {
        if (!bim.isBim()) return;
        const s = bim.site ?? {};
        if (!siteView() && bimStage.vp) attachSiteView(bimStage.vp);
        const v = siteView();
        if (v) v.editing = tab === 'roads';
        for (const x of all) x.paint?.();
        tgSurf.paint();
        tgId.paint();
        cloudList.paint(clouds());
        const gone = clouds().filter((c) => c.missing);
        lost.set(gone.length ? `${t('The points of this cloud are not on this computer')}: ${gone.map((c) => c.name).join(', ')}. ${t('Pick the file they came from.')}` : '', true);
        setClass(lostActs, 'is-gone', !gone.length);
        const als = (s.alignments ?? []) as Json[];
        const next = JSON.stringify([clouds().map((c) => [c.id, c.name]), als.map((a) => [a.id, a.name]), s.show, s.contour]);
        if (next === sig) { followAlign(); return; }
        sig = next;
        const csel = cloudSel.input as HTMLSelectElement;
        const keepC = csel.value;
        csel.replaceChildren(new Option(t('A point file'), ''), ...clouds().map((c) => new Option(`${c.id} ${c.name}`, String(c.id))));
        csel.value = clouds().some((c) => c.id === keepC) ? keepC : String(clouds().at(-1)?.id ?? '');
        const asel = aSel.input as HTMLSelectElement;
        const keepA = pending || asel.value;
        pending = '';
        asel.replaceChildren(new Option(t('New alignment'), ''), ...als.map((a) => new Option(`${a.id} ${a.name}`, String(a.id))));
        asel.value = als.some((a) => a.id === keepA) ? keepA : '';
        followAlign();
        const show = (s.show ?? {}) as Json;
        contours.set(show.contours !== false); bands.set(show.bands !== false); arrows.set(!!show.slopes);
        if (document.activeElement !== interval.input) interval.set(Number(s.contour ?? 1000));
      };
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
