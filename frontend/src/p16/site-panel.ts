import { el, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { text } from '../u8/net';
import { button, buttons, checkCtl, keyedList, note, numberCtl, reportBox, section, selectCtl, textField } from './kit';
import { bim, type Json } from './store';

const POINTS: FileKind[] = [{ name: 'Point file', extensions: ['csv', 'txt', 'xyz', 'pts', 'las', 'laz', 'e57'] }];
const LANDXML: FileKind[] = [{ name: 'LandXML 1.2', extensions: ['xml'] }];
const IFCX: FileKind[] = [{ name: 'IFC 4.3 site', extensions: ['ifc'] }];

export function lines(label: string, value: string, rows: number): { el: HTMLElement; get(): string; set(v: string): void } {
  const root = el(`<label class="cv-field bim-lines-field"><span></span><textarea class="cv-input bim-lines" rows="${rows}" spellcheck="false"></textarea></label>`);
  setText(root.querySelector('span') as HTMLElement, t(label));
  const area = root.querySelector('textarea') as HTMLTextAreaElement;
  area.value = value;
  area.addEventListener('keydown', (e) => e.stopPropagation());
  return { el: root, get: () => area.value, set: (v) => { if (area.value !== v) area.value = v; } };
}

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
      body.classList.add('bim-panel');
      const sb = section('Ground');
      const cloudName = textField('Name', '');
      const srep = reportBox(3);
      const cloudSel = selectCtl('Make the surface from', [['', 'A point file']]);
      const brk = lines('Breaklines (x, y, z per line; a blank line starts the next)', '', 3);
      const maxEdge = numberCtl('Longest triangle edge (mm, 0 for any)', 0);
      const addCloud = (): void => void pickPath('open', 'Add Point Cloud or Survey Points', '', POINTS, 'Add').then(async (p) => {
        if (!p) return;
        const r = await bim.siteCall<Json>('POST', 'clouds', { path: p, name: cloudName.get() });
        if (r) { const c = r.result as Json; srep.set([`${c.id} · ${Number(c.count).toLocaleString()} ${t('points')} (${Number(c.shown).toLocaleString()} ${t('shown')})`]); }
      });
      const makeSurface = (): void => {
        const groups = brk.get().split(/\n\s*\n/).map((g) => g.split('\n').map((r) => r.split(',').map((x) => Number(x.trim()))).filter((p) => p.length >= 3 && p.every((n) => Number.isFinite(n)))).filter((g) => g.length >= 2);
        const go = (src: Json): void => void bim.siteCall<Json>('POST', 'surfaces', { ...src, breaklines: groups, max_edge: maxEdge.get() ?? 0, name: cloudName.get() || 'Existing ground' })
          .then((r) => { if (r) { const s = r.result as Json; srep.set([`${s.id} ${s.name}: ${Number(s.points).toLocaleString()} ${t('points')}, ${Number(s.triangles).toLocaleString()} ${t('triangles')}`, `${t('Levels')} ${(s.z as number[]).map((z) => (z / 1000).toFixed(2)).join(' to ')} m`]); } });
        if (cloudSel.get()) go({ cloud: cloudSel.get() });
        else void pickPath('open', 'Make a Surface from Points', '', POINTS, 'Use').then((p) => { if (p) go({ path: p }); });
      };
      const contours = checkCtl('Contours', true, () => void bim.siteCall('POST', 'show', { contours: contours.get() }));
      const bands = checkCtl('Elevation bands', true, () => void bim.siteCall('POST', 'show', { bands: bands.get() }));
      const arrows = checkCtl('Slope arrows', false, () => void bim.siteCall('POST', 'show', { slopes: arrows.get() }));
      const interval = numberCtl('Contour interval (mm)', 1000, () => void bim.siteCall('POST', 'show', { contour: interval.get() ?? 1000 }));
      sb.body.append(cloudName.el, buttons(button('Add point cloud...', addCloud)), cloudSel.el, brk.el, maxEdge.el, buttons(button('Make surface', makeSurface, 'primary')), contours.el, bands.el, arrows.el, interval.el, srep.el);

      const ab = section('Alignments');
      const aSel = selectCtl('Alignment', [['', 'New alignment']]);
      const aName = textField('Name', 'Alignment 1');
      const aStart = textField('Start (x, y)', '0, 0');
      const aBear = numberCtl('Start bearing (deg from north)', 90);
      const aSta = numberCtl('Start station (mm)', 0);
      const aEls = lines('Elements, one per line: line L · arc L left|right R · spiral L left|right R1 R2 (inf for straight)', 'line 50000\nspiral 20000 left inf 100000\narc 30000 left 100000\nspiral 20000 left 100000 inf\nline 50000', 5);
      const aProf = lines('Vertical profile (station, level per line)', '', 3);
      const lane = numberCtl('Lane width (mm)', 3500);
      const nl = numberCtl('Lanes', 2);
      const fall = numberCtl('Crossfall (percent)', 2.5);
      const arep = reportBox(3);
      const wrap = el('<div class="bim-table-wrap"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
      (wrap.querySelector('thead tr') as HTMLElement).replaceChildren(...['Station m', 'Ground m', 'Design m', 'Cut or fill m'].map((h) => { const th = el('<th></th>'); setText(th, t(h)); return th; }));
      const render = keyedList<Json>(wrap.querySelector('tbody') as HTMLElement, () => el('<tr><td></td><td></td><td></td><td></td></tr>'), (tr, r) => {
        const g = r.ground as number | null, d = r.design as number | null;
        const cells = [(Number(r.sta) / 1000).toFixed(3), g === null ? '' : (g / 1000).toFixed(3), d === null ? '' : (d / 1000).toFixed(3), g === null || d === null ? '' : ((d - g) / 1000).toFixed(3)];
        cells.forEach((v, i) => setText(tr.children[i] as HTMLElement, v));
      }, (r) => String(r.sta));
      const loadAlign = async (id: string): Promise<void> => {
        if (!id) { render([]); return; }
        const r = await bim.siteGet<Json>(`alignments/${encodeURIComponent(id)}?step=10000`);
        if (!r) return;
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
      ab.body.append(aSel.el, aName.el, aStart.el, aBear.el, aSta.el, aEls.el, aProf.el, buttons(button('Save alignment', saveAlign, 'primary')), wrap, arep.el,
        lane.el, nl.el, fall.el, buttons(button('Make corridor', () => {
          const id = aSel.get();
          if (!id) { arep.set([t('Save the alignment first.')], true); return; }
          void bim.siteCall<Json>('POST', 'corridors', { alignment: id, assembly: { lane: lane.get() ?? 3500, lanes: nl.get() ?? 2, crossfall: fall.get() ?? 2.5 } }).then((r) => { if (r) arep.set([`${(r.result as Json).id} · ${(r.result as Json).triangles} ${t('triangles')}`]); });
        })));
      aSel.input.addEventListener('change', () => {
        const a = ((bim.site?.alignments ?? []) as Json[]).find((x) => x.id === aSel.get());
        if (a) {
          aName.set(String(a.name)); aStart.set((a.start as number[]).join(', ')); aBear.set(Number(a.bearing)); aSta.set(Number((a.stations as number[])[0]));
          aEls.set(elementText(a.elements as Json[])); aProf.set(((a.profile ?? []) as number[][]).map((p) => p.join(', ')).join('\n'));
        }
        void loadAlign(aSel.get());
      });

      const gb = section('Grading');
      const gType = selectCtl('Object', [['pad', 'Building pad'], ['pond', 'Pond'], ['swale', 'Swale']]);
      const gOut = lines('Outline (x, y per line)', '0, 0\n20000, 0\n20000, 10000\n0, 10000', 4);
      const gZ = numberCtl('Level (mm)', 0);
      const gDepth = numberCtl('Depth for a pond or swale (mm)', 1500);
      const grep = reportBox(2);
      gb.body.append(gType.el, gOut.el, gZ.el, gDepth.el, buttons(button('Add and measure', () => {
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
      nInv.set(null);
      const nFrom = textField('Pipe from', '');
      const nTo = textField('Pipe to', '');
      const nDia = numberCtl('Pipe diameter (mm)', 300);
      const nSlope = numberCtl('Least slope (percent)', 0.5);
      const nCover = numberCtl('Least cover (mm)', 900);
      const nrep = reportBox(4);
      nb.body.append(nNet.el, nAt.el, nInv.el, buttons(button('Add structure', () => {
        const at = nAt.get().split(',').map((x) => Number(x.trim()));
        const inv = nInv.get();
        void bim.siteCall<Json>('POST', 'structures', { at, network: nNet.get(), ...(inv !== null ? { invert: inv } : {}) }).then((r) => {
          if (!r) return;
          const s = r.result as Json;
          if (!nFrom.get()) nFrom.set(String(s.id)); else if (!nTo.get()) nTo.set(String(s.id));
          nrep.set([`${s.id} ${t('rim')} ${(Number(s.rim) / 1000).toFixed(3)} m, ${t('invert')} ${(Number(s.invert) / 1000).toFixed(3)} m`]);
        });
      })), nFrom.el, nTo.el, nDia.el, buttons(button('Add pipe', () => void bim.siteCall<Json>('POST', 'pipes', { from: nFrom.get().trim(), to: nTo.get().trim(), diameter: nDia.get() ?? 300 }).then((r) => {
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
      buttons(button('Find route', () => {
        const a = rFrom.get().split(',').map((x) => Number(x.trim())), b = rTo.get().split(',').map((x) => Number(x.trim()));
        void bim.siteCall<Json>('POST', 'routes', { start: a, end: b, max_slope: rMax.get() ?? 12 }).then((r) => { if (r) { const x = r.result as Json; rrep.set([`${x.id} · ${x.length_m} m · ${t('cost')} ${x.cost}`]); } });
      })), rrep.el);

      const xb = section('Site exchange');
      const link = checkCtl('Link the IFC file into Coordinate for IDS checks', true);
      const xrep = reportBox(2);
      xb.body.append(buttons(button('Import LandXML...', () => void pickPath('open', 'Import LandXML', '', LANDXML, 'Import').then(async (p) => {
        if (!p) return;
        const r = await bim.siteCall<Json>('POST', 'landxml/import', { path: p });
        if (r) xrep.set([`${((r.result as Json).made as string[]).join(', ')} ${t('added')}`]);
      })), button('Export LandXML...', () => void pickPath('save', 'Export LandXML', 'site.xml', LANDXML, 'Export').then(async (p) => {
        if (!p) return;
        const r = await bim.siteCall<Json>('POST', 'landxml/export', { path: p });
        if (r) xrep.set([`${r.path} · ${r.alignments} ${t('alignments')}, ${r.surfaces} ${t('surfaces')}`]);
      }))), link.el, buttons(button('Export IFC 4.3...', () => void pickPath('save', 'Export Site as IFC 4.3', 'site.ifc', IFCX, 'Export').then(async (p) => {
        if (!p) return;
        const r = await bim.siteCall<Json>('POST', 'ifc', { path: p, link: link.get() });
        if (r) xrep.set([`${r.path} · ${Object.entries(r.counts as Json).map(([k, v]) => `${v} ${k}`).join(', ')}`]);
      }), 'primary')), xrep.el);

      const help = note(t('Coordinates are in millimetres in the project frame. The site shows in the 3D view as the Site model.'));
      const rd = section('Roads and drainage');
      const rdRep = reportBox(3);
      const rdAl = textField('Alignment id', '');
      const rdSpeed = numberCtl('Design speed (km/h)', 80);
      const rdRain = numberCtl('Rainfall intensity (mm/h)', 50);
      const rdShow = (lines: string[], bad = false): void => rdRep.set(lines, bad);
      rd.body.append(rdAl.el, rdSpeed.el, buttons(button('Check the alignment', () => void bim.siteCall<Json>('POST', `alignments/${encodeURIComponent(rdAl.get())}/check`, { speed: rdSpeed.get() ?? 80 }).then((r) => {
        if (!r) return;
        const issues = (r.issues ?? []) as Json[];
        rdShow([`${t('Minimum radius')} ${r.min_radius_m} m`, ...(issues.length ? issues.slice(0, 2).map((i) => String(i.detail)) : [t('Radii, spirals and grades meet the design speed.')])], issues.length > 0);
      }))), rdRain.el, buttons(button('Design the drainage network', () => void bim.siteCall<Json>('POST', 'network/design', { intensity: rdRain.get() ?? 50 }).then((r) => {
        const rows = ((r?.result as Json | undefined)?.pipes ?? []) as Json[];
        if (r) rdShow(rows.length ? rows.slice(-3).map((p) => `${p.pipe}: ${p.flow_l_s} l/s, ${p.diameter} mm at ${p.slope_percent} %, ${p.velocity_m_s} m/s`) : [t('No pipes to design.')]);
      }))), rdRep.el);

      const tg = section('Terrain and grading');
      const tgRep = reportBox(3);
      const tgSurf = textField('Surface id (empty for the first)', '');
      const tgOp = selectCtl('Surface edit', [['raise', 'Raise points inside'], ['lower', 'Lower points inside'], ['set_z', 'Set points inside to a level'], ['delete_points', 'Delete points inside'], ['add_points', 'Add points'], ['add_breakline', 'Add a breakline'], ['boundary', 'Set the outer boundary'], ['hide', 'Add a hide boundary']]);
      const tgPts = lines('Outline or points (x, y or x, y, z per line)', '', 3);
      const tgBy = numberCtl('By or to (mm)', 500);
      const tgFeat = lines('Feature line (x, y, z per line)', '0, 0, 10000\n20000, 0, 10000\n20000, 20000, 10000\n0, 20000, 10000', 4);
      const tgClosed = checkCtl('Closed', true);
      const tgCut = numberCtl('Cut slope (horizontal to 1)', 2);
      const tgFill = numberCtl('Fill slope (horizontal to 1)', 3);
      const tgId = textField('Grading, pad or corridor id', '');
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
      tg.body.append(tgSurf.el, tgOp.el, tgPts.el, tgBy.el, buttons(button('Edit surface', editSurface)), tgFeat.el, tgClosed.el, tgCut.el, tgFill.el,
        buttons(button('Grade to daylight', grade, 'primary')), tgId.el, buttons(button('Balance cut and fill', balance), button('Make finished ground', paste), button('Mass haul', haul)), tgRep.el);
      body.append(help.el, sb.root, ab.root, gb.root, nb.root, rd.root, tg.root, rb.root, xb.root);

      let sig = '';
      const paint = (): void => {
        const s = bim.site;
        if (!s) return;
        const clouds = (s.clouds ?? []) as Json[], als = (s.alignments ?? []) as Json[];
        const next = JSON.stringify([clouds.map((c) => [c.id, c.name]), als.map((a) => [a.id, a.name]), s.show, s.contour]);
        if (next === sig) return;
        sig = next;
        const csel = cloudSel.input as HTMLSelectElement;
        const keepC = csel.value;
        csel.replaceChildren(new Option(t('A point file'), ''), ...clouds.map((c) => new Option(`${c.id} ${c.name}`, String(c.id))));
        csel.value = clouds.some((c) => c.id === keepC) ? keepC : String(clouds[clouds.length - 1]?.id ?? '');
        const asel = aSel.input as HTMLSelectElement;
        const keepA = pending || asel.value;
        pending = '';
        asel.replaceChildren(new Option(t('New alignment'), ''), ...als.map((a) => new Option(`${a.id} ${a.name}`, String(a.id))));
        asel.value = als.some((a) => a.id === keepA) ? keepA : '';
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
