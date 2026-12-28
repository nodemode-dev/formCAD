import { placeFigure } from '../direct/register';
import { commands } from '../ui/commands';
import { el, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import type { CameraSpec } from '../view3d/types';
import { button, buttons, checkCtl, keyedList, note, numberCtl, reportBox, section, selectCtl, starts, textField } from './kit';
import { bimStage } from './stage';
import { lengthOf } from './lengths';
import { bim, type Json } from './store';

const PHOTO: FileKind[] = [{ name: 'Photo', extensions: ['png', 'jpg', 'jpeg'] }];
const DAE: FileKind[] = [{ name: 'COLLADA', extensions: ['dae'] }];

function xy(s: string): number[] | null {
  const v = s.split(',').map((x) => lengthOf(x) ?? NaN);
  return v.length >= 2 && v.every((n) => Number.isFinite(n)) ? v.slice(0, 3) : null;
}

export function conceptPanel(): DockPanel {
  return {
    id: 'bimconcept', label: 'Concept', icon: 'bim', order: 90,
    build(body) {
      body.classList.add('bim-panel');
      const mb = section('Masses');
      const mOutline = textField('New mass outline (x, y; x, y; ...)', '0, 0; 12000, 0; 12000, 8000; 0, 8000');
      const mHeight = numberCtl('Height (mm)', 9000);
      const mStoreys = numberCtl('Storeys', 3);
      const mSel = selectCtl('Mass', []);
      const face = selectCtl('Face', [['top', 'Top']]);
      const dist = numberCtl('Distance (mm, negative pushes in)', 3000);
      const from = numberCtl('Pull from (mm along the face, empty for all)', 0);
      const to = numberCtl('Pull to (mm along the face)', 0);
      starts(from); starts(to);
      const mrep = reportBox(2);
      const loadFaces = async (): Promise<void> => {
        const id = mSel.get();
        const sel = face.input as HTMLSelectElement;
        if (!id) { sel.replaceChildren(new Option(t('Top'), 'top')); return; }
        const r = await bim.conceptCall<Json>('GET', `masses/${encodeURIComponent(id)}/faces`, undefined, false);
        if (!r) return;
        const keep = sel.value;
        sel.replaceChildren(...((r.faces ?? []) as Json[]).map((f) => new Option(f.face === 'top' ? t('Top') : `${t('Side')} ${f.face} · ${(Number(f.length) / 1000).toFixed(2)} m`, String(f.face))));
        if ([...sel.options].some((o) => o.value === keep)) sel.value = keep;
      };
      mSel.input.addEventListener('change', () => void loadFaces());
      mb.body.append(mOutline.el, mHeight.el, mStoreys.el, buttons(button('Add mass', () => {
        const outline = mOutline.get().split(';').map((p) => xy(p)).filter((p): p is number[] => !!p).map((p) => p.slice(0, 2));
        if (outline.length < 3) { mrep.set([t('Give three corners or more.')], true); return; }
        void bim.build<Json>('POST', 'elements', { kind: 'mass', outline, height: mHeight.get() ?? 9000, storeys: mStoreys.get() ?? 3 }).then((r) => { if (r) { pending = String((r.result as Json).id); mrep.set([`${pending} ${t('added')}`]); } });
      })), mSel.el, face.el, dist.el, from.el, to.el, buttons(button('Push or pull', () => {
        const id = mSel.get();
        if (!id) { mrep.set([t('Add or pick a mass first.')], true); return; }
        const f = face.get();
        void bim.conceptCall<Json>('POST', 'pushpull', { mass: id, face: f === 'top' ? 'top' : Number(f), distance: dist.get() ?? 0, start: from.get(), end: to.get() }).then((r) => {
          if (r) { const m = r.result as Json; mrep.set([`${m.id}: ${(m.outline as unknown[]).length} ${t('corners')}, ${(Number(m.height) / 1000).toFixed(2)} m ${t('high')}`]); void loadFaces(); }
        });
      }, 'primary'), button('Make building', () => {
        const id = mSel.get();
        if (!id) { mrep.set([t('Pick a mass first.')], true); return; }
        void bim.conceptCall<Json>('POST', 'make-building', { mass: id }).then((r) => { if (r) { const m = r.result as Json; mrep.set([`${(m.walls as unknown[]).length} ${t('walls')}, ${(m.slabs as unknown[]).length} ${t('slabs and a roof in the Model area')}`]); } });
      })), mrep.el);

      const sb = section('Sun and shadows');
      const lat = numberCtl('Latitude (deg)', 51.4779);
      const lon = numberCtl('Longitude (deg, east positive)', 0);
      const date = textField('Date (YYYY-MM-DD)', '2026-06-21');
      const time = el<HTMLInputElement>('<input class="bim-range" type="range" min="300" max="1260" step="15" value="720" aria-label="Time of day">');
      const timeNote = note('');
      const off = numberCtl('UTC offset (hours)', 1);
      const north = numberCtl('True north from the project y axis (deg)', 0);
      const shadows = checkCtl('Cast shadows', false);
      const srep = reportBox(2);
      const hhmm = (): string => { const m = Number(time.value); return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`; };
      let timer = 0;
      const send = (): void => {
        window.clearTimeout(timer);
        timer = window.setTimeout(() => void bim.conceptCall<Json>('POST', 'sun', { lat: lat.get(), lon: lon.get(), date: date.get(), time: hhmm(), utc_offset: off.get(), north: north.get() ?? 0, shadows: shadows.get() }).then((r) => {
          if (r) { const p = (r.result as Json).position as Json; srep.set([`${t('Sun altitude')} ${Number(p.altitude).toFixed(2)}°, ${t('azimuth')} ${Number(p.azimuth).toFixed(2)}°`]); }
        }), 250);
      };
      time.addEventListener('input', () => { timeNote.set(hhmm()); send(); });
      for (const c of [lat, lon, off, north]) c.input.addEventListener('change', send);
      date.input.addEventListener('change', send);
      shadows.input.addEventListener('change', send);
      bim.onSwitch(() => window.clearTimeout(timer));
      const study = (): void => void bim.conceptCall<Json>('POST', 'sun/study', { times: ['09:00', '12:00', '15:00'] }, false).then((r) => {
        if (r) srep.set(((r.steps ?? []) as Json[]).map((s) => `${s.time}: ${t('altitude')} ${Number(s.altitude).toFixed(1)}°, ${t('azimuth')} ${Number(s.azimuth).toFixed(1)}°`));
      });
      sb.body.append(lat.el, lon.el, date.el, time, timeNote.el, off.el, north.el, shadows.el, buttons(button('Study at 09:00, 12:00 and 15:00', study)), srep.el);

      const vb = section('Scenes and style');
      const style = selectCtl('Style', [['shaded', 'Shaded'], ['white', 'White model'], ['material', 'Materials']], () => void bim.conceptCall('POST', 'style', { style: style.get() }));
      const sName = textField('Scene name', '');
      const wrap = el('<div class="bim-table-wrap bim-scenes"><table class="bim-table"><tbody></tbody></table></div>');
      let current = -1;
      bim.onSwitch(() => { current = -1; });
      const go = (sc: Json): void => {
        const cam = sc.camera as Json;
        const rig = bimStage.vp?.rig;
        if (!rig) return;
        const spec: CameraSpec = { ...rig.getSpec(), position: cam.position as [number, number, number], target: cam.target as [number, number, number], height: Number(cam.height) };
        rig.setSpec(spec, true);
        bimStage.vp?.invalidate();
        if (sc.style !== bim.concept?.style) void bim.conceptCall('POST', 'style', { style: sc.style });
      };
      const render = keyedList<Json>(wrap.querySelector('tbody') as HTMLElement, () => el('<tr><td></td><td><button class="cv-btn u8-mini" type="button"></button></td></tr>'), (tr, sc) => {
        setText(tr.children[0] as HTMLElement, `${sc.name} · ${t(String(sc.style))}`);
        const b = tr.querySelector('button') as HTMLButtonElement;
        setText(b, t('Show'));
        b.onclick = () => { current = ((bim.concept?.scenes ?? []) as Json[]).findIndex((x) => x.id === sc.id); go(sc); };
      }, (sc) => String(sc.id));
      const step = (d: number): void => {
        const list = (bim.concept?.scenes ?? []) as Json[];
        if (!list.length) return;
        current = (current + d + list.length) % list.length;
        go(list[current]);
      };
      vb.body.append(style.el, sName.el, buttons(button('Save this view as a scene', () => {
        const rig = bimStage.vp?.rig;
        if (!rig) return;
        const s = rig.getSpec();
        void bim.conceptCall('POST', 'scenes', { name: sName.get(), camera: { position: s.position, target: s.target, height: s.height, projection: s.projection }, style: style.get() });
      }, 'primary'), button('Previous', () => step(-1)), button('Next', () => step(1))), wrap);

      const eb = section('Entourage, guides and sketch');
      const eKind = selectCtl('Item', [['tree', 'Tree'], ['conifer', 'Conifer'], ['bush', 'Bush'], ['person', 'Person'], ['child', 'Child'], ['seated', 'Seated person'], ['car', 'Car'], ['van', 'Van'], ['bicycle', 'Bicycle'], ['bench', 'Bench'], ['lamp', 'Street lamp']]);
      const eAt = textField('At (x, y)', '0, -5000');
      const eRot = numberCtl('Rotation (deg)', 0);
      const gA = textField('Guide from (x, y, z)', '0, 0, 0');
      const gB = textField('Guide to (x, y, z)', '12000, 0, 0');
      const stroke = textField('Stroke points (x, y; x, y; ...)', '');
      const erep = reportBox(3);
      eb.body.append(eKind.el, buttons(button('Place with the mouse', () => placeFigure(eKind.get()), 'primary')), eAt.el, eRot.el, buttons(button('Place', () => {
        const at = xy(eAt.get());
        if (at) void bim.conceptCall('POST', 'entourage', { kind: eKind.get(), at, rotation: eRot.get() ?? 0 });
      })), gA.el, gB.el, buttons(button('Measure and add guide', () => {
        const a = xy(gA.get()), b = xy(gB.get());
        if (a && b) void bim.conceptCall<Json>('POST', 'guides', { from: a, to: b }).then((r) => { if (r) erep.set([`${t('Distance')} ${(Number((r.result as Json).length) / 1000).toFixed(3)} m`]); });
      }), button('Clear guides', () => void bim.conceptCall('DELETE', 'guides'))), stroke.el, buttons(button('Clean up stroke', () => {
        const pts = stroke.get().split(';').map((p) => xy(p)).filter((p): p is number[] => !!p);
        void bim.conceptCall<Json>('POST', 'sketch', { points: pts }, false).then((r) => {
          if (!r) return;
          const res = r.result as Json, s = res.shape as Json, tips = (res.suggestions ?? []) as Json[];
          erep.set([`${t('Cleaned into a')} ${t(String(s.type))}${s.radius ? ` ${t('of radius')} ${s.radius} mm` : ''}`, ...tips.map((x) => `${t('Suggestion')}: ${t(String(x.label))}`)]);
          const first = tips.find((x) => x.action === 'mass');
          if (first) mOutline.set((first.outline as number[][]).map((p) => `${Math.round(p[0])}, ${Math.round(p[1])}`).join('; '));
        });
      })), erep.el);

      const xb = section('Materials and export');
      const xrep = reportBox(2);
      xb.body.append(buttons(button('Material from a photo...', () => void pickPath('open', 'Make a Material from a Photo', '', PHOTO, 'Use').then(async (p) => {
        if (!p) return;
        const r = await bim.conceptCall<Json>('POST', 'materials', { path: p });
        if (r) { const m = r.result as Json; xrep.set([`${m.name}: ${t('tileable texture')} ${m.size} px, ${t('seam')} ${m.seam_before} → ${m.seam_after}`]); }
      })), button('Export COLLADA...', () => void pickPath('save', 'Export COLLADA', 'model.dae', DAE, 'Export').then(async (p) => {
        if (!p) return;
        const r = await bim.conceptCall<Json>('POST', 'dae', { path: p }, false);
        if (r) xrep.set([`${r.path} · ${r.elements} ${t('elements')}`]);
      }), 'primary')), xrep.el);

      const fb = section('Smooth form');
      const go2 = (id: string) => (): void => { commands.run(id); };
      fb.body.append(note(t('Add a form, then drag the points, edges and faces of its cage.')).el, buttons(button('Box', go2('fm-box'), 'primary'), button('Cylinder', go2('fm-cylinder')), button('Sphere', go2('fm-sphere'))),
        buttons(button('Edit cage', go2('fm-edit')), button('Move', go2('fm-move')), button('Scale', go2('fm-scale')), button('Make solid', go2('fm-convert'))));

      body.append(mb.root, sb.root, vb.root, eb.root, fb.root, xb.root);
      let pending = '';
      let sig = '';
      const paint = (): void => {
        const c = bim.concept;
        if (!c) return;
        const masses = (c.masses ?? []) as Json[];
        render((c.scenes ?? []) as Json[]);
        const next = JSON.stringify([bim.docId, masses.map((m) => [m.id, m.name]), c.sun, c.style]);
        if (next === sig) return;
        sig = next;
        const sel = mSel.input as HTMLSelectElement;
        const keep = pending || sel.value;
        pending = '';
        sel.replaceChildren(...masses.map((m) => new Option(`${m.id} ${m.name || t('Mass')}`, String(m.id))));
        sel.value = masses.some((m) => m.id === keep) ? keep : String(masses[0]?.id ?? '');
        void loadFaces();
        const s = c.sun as Json;
        if (document.activeElement !== lat.input) lat.set(Number(s.lat));
        if (document.activeElement !== lon.input) lon.set(Number(s.lon));
        if (document.activeElement !== off.input) off.set(Number(s.utc_offset));
        if (document.activeElement !== north.input) north.set(Number(s.north ?? 0));
        date.set(String(s.date));
        const [hh, mm] = String(s.time).split(':').map(Number);
        if (document.activeElement !== time) { time.value = String(hh * 60 + mm); timeNote.set(String(s.time)); }
        shadows.set(!!s.shadows);
        style.set(String(c.style));
      };
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
