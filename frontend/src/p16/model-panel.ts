import { commands } from '../ui/commands';
import { el, q, setChecked, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { copyStoreys } from './copy-storeys';
import { button, buttons, checkCtl, idField, IFC_SAVE, keyedList, lasts, note, numberCtl, readout, reportBox, section, selectCtl, subTabs, textField } from './kit';
import { toast } from '../ui/toast';
import { currentCamera, type FlyKey, play, record } from './flythrough';
import { libraryPart } from './library-part';
import { bimStage } from './stage';
import { lengthOf } from './lengths';
import { bim, type Json } from './store';
import { tools } from './tools';
import { fillTypes, KINDS as TYPED } from './types-panel';
import { docUrl, req, text } from '../u8/net';
import type { FileKind } from '../ui/file-dialogs';

const VIDEO: FileKind[] = [{ name: 'Video', extensions: ['mp4', 'webm'] }];

const KIND_LABEL: Record<string, string> = { wall: 'Walls', slab: 'Slabs', roof: 'Roofs', column: 'Columns', beam: 'Beams', stair: 'Stairs', railing: 'Railings', curtain: 'Curtain walls', door: 'Doors', window: 'Windows', space: 'Spaces', mass: 'Masses', object: 'Objects', freeform: 'Freeform', ceiling: 'Ceilings', dormer: 'Dormers', opening: 'Openings', connection: 'Connections', rebar: 'Reinforcement' };

function pts(text: string): number[][] {
  return text.split(';').map((p) => p.split(',').map((v) => lengthOf(v) ?? NaN)).filter((p) => p.length >= 2 && p.every((v) => Number.isFinite(v)));
}

export function modelPanel(): DockPanel {
  return {
    id: 'bimbuild', label: 'Building model', icon: 'bim', order: 64,
    build(body) {
      body.classList.add('bim-panel');
      const tl = section('Drawing tools');
      const thick = numberCtl('Wall thickness (mm)', 200, () => { tools.options.thickness = thick.get() ?? 200; });
      const ext = checkCtl('External walls', true, () => { tools.options.external = ext.get(); });
      const roof = selectCtl('Roof shape', [['hip', 'Hipped'], ['gable', 'Gabled'], ['single', 'Single slope'], ['flat', 'Flat']], () => { tools.options.roof = roof.get(); });
      const slope = numberCtl('Roof slope (degrees)', 30, () => { tools.options.slope = slope.get() ?? 30; });
      const roofAt = selectCtl('Eaves at', [['top', 'Top of the storey'], ['floor', 'Floor of the storey']], () => { tools.options.roofAt = roofAt.get(); });
      const through = selectCtl('Opening goes through', [['slab', 'The slab'], ['roof', 'The roof'], ['ceiling', 'The ceiling'], ['shaft', 'Every floor above']], () => { tools.options.through = through.get(); });
      const form = selectCtl('Wall opening shape', [['rect', 'Rectangular'], ['arch', 'Arched'], ['round', 'Round']], () => { tools.options.form = form.get(); });
      const sShape = selectCtl('Stair shape', [['straight', 'Straight'], ['l', 'Quarter turn'], ['u', 'Half turn'], ['winder', 'Quarter turn with winders'], ['uwinder', 'Half turn with winders'], ['spiral', 'Spiral']], () => { tools.options.stairShape = sShape.get(); });
      const sTurn = selectCtl('Turn', [['left', 'Left'], ['right', 'Right']], () => { tools.options.stairTurn = sTurn.get(); });
      const spaceName = textField('Space name', 'Room', (v) => { tools.options.name = v; });
      const tip = note(t('Pick a tool in the stage bar, click in the view on the active storey, Enter or Finish to close an outline.'));
      const dkind = selectCtl('Draw with the type of', TYPED);
      const dtype = selectCtl('Type', [['', 'No type']], () => { tools.options.types = { ...(tools.options.types as Json), [dkind.get()]: dtype.get() }; });
      const paintType = (): void => { fillTypes(dtype.input as HTMLSelectElement, dkind.get(), 'No type'); dtype.set(String((tools.options.types as Json)[dkind.get()] ?? '')); };
      dkind.input.addEventListener('change', paintType);
      const kindOf: Record<string, string> = { arcwall: 'wall', stairrail: 'railing' };
      tools.onChange(() => { const k = kindOf[tools.tool] ?? tools.tool; if (TYPED.some(([x]) => x === k)) dkind.set(k); paintType(); });
      bim.onChange(paintType);
      tl.body.classList.add('bim-toolopts');
      tip.el.classList.add('is-long');
      tl.body.append(tip.el, dkind.el, dtype.el, thick.el, ext.el, roof.el, slope.el, roofAt.el, sShape.el, sTurn.el, through.el, form.el, spaceName.el);
      const lib = libraryPart();
      bim.onChange(lib.paint);
      const needs: ReadonlyArray<readonly [HTMLElement, readonly string[]]> = [[thick.el, ['wall', 'arcwall']], [ext.el, ['wall', 'arcwall']], [roof.el, ['roof']], [slope.el, ['roof']], [roofAt.el, ['roof']], [sShape.el, ['stair']], [sTurn.el, ['stair']], [through.el, ['hole']], [form.el, ['wallhole']], [spaceName.el, ['space', 'room']]];
      const paintNeeds = (): void => {
        const now = tools.tool, k = kindOf[now] ?? now;
        for (const [n, list] of needs) setClass(n, 'is-gone', !list.includes(now));
        setClass(dkind.el, 'is-gone', !!now);
        setClass(dtype.el, 'is-gone', !!now && !TYPED.some(([x]) => x === k));
        setClass(lib.root, 'is-gone', now !== 'object');
        tip.set(now ? t(tools.hint()) : t('Pick a tool above the view. What it needs shows here.'));
      };
      tools.onChange(paintNeeds);
      paintNeeds();

      const st = section('Storeys');
      const slist = el('<div class="bim-list bim-storeys" role="list"></div>');
      const sname = textField('New storey name', '');
      const sheight = numberCtl('Height (mm)', 3000);
      const exp = el<HTMLInputElement>('<input class="bim-range" type="range" min="0" max="8000" step="250" value="0" aria-label="Explode storeys">');
      bim.onSwitch(() => { exp.value = '0'; });
      const expNote = note(t('Storeys together'));
      exp.addEventListener('input', () => { bim.explode = Number(exp.value); expNote.set(bim.explode ? `${t('Storeys apart by')} ${bim.explode} mm` : t('Storeys together')); bim.emit(); });
      st.body.append(exp, expNote.el);
      st.body.append(slist, sname.el, sheight.el, buttons(button('Add storey', () => void bim.build('POST', 'storeys', { name: sname.get(), height: sheight.get() ?? 3000 }).then((r) => { if (r) sname.set(''); }), 'primary'),
        button('Spaces from walls', () => void bim.build('POST', 'spaces', { storey: tools.activeStorey() }))));
      const renderStoreys = keyedList<Json>(slist, () => {
        const row = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="bim-acts"><button class="bim-mini" type="button" data-a="use"></button><button class="bim-mini" type="button" data-a="del"></button></span></div>');
        setText(q(row, '[data-a="use"]'), t('Show only'));
        setText(q(row, '[data-a="del"]'), t('Remove'));
        row.addEventListener('click', (e) => {
          const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a;
          if (a === 'use') bim.setView({ storey: bim.storey === row.dataset.id ? '' : row.dataset.id ?? '' });
          else if (a === 'del') void bim.build('DELETE', `storeys/${encodeURIComponent(row.dataset.id ?? '')}`);
        });
        return row;
      }, (row, s) => {
        row.dataset.id = String(s.id);
        setText(q(row, '.bim-name'), String(s.name));
        setText(q(row, '.bim-meta'), `${s.elevation} mm · ${s.height} mm`);
      }, (s) => String(s.id));

      const gr = section('Grid lines');
      const gaxis = selectCtl('Runs along', [['x', 'x (vertical line)'], ['y', 'y (horizontal line)']]);
      const gname = textField('Label', '');
      const goff = numberCtl('Offset (mm)', 0);
      const ginfo = readout('Grid');
      gr.body.append(ginfo.el, gaxis.el, gname.el, goff.el, buttons(button('Add grid line', () => void bim.build('POST', 'grids', { axis: gaxis.get(), name: gname.get(), offset: goff.get() ?? 0 }))));

      const au = section('Shape and grid tools');
      const arep = reportBox(2);
      const fkind = selectCtl('Free grid', [['line', 'Skewed line'], ['arc', 'Arc'], ['ray', 'Radial line']]);
      const fname = textField('Label', '');
      const fpts = textField('Points or centre (x,y; x,y)', '');
      const fnum = numberCtl('Radius or angle', 0);
      const fa0 = numberCtl('Arc from (deg)', 0);
      const fa1 = numberCtl('Arc to (deg)', 90);
      const addFree = (): void => {
        const p = pts(fpts.get());
        const k = fkind.get();
        const body: Json = { kind: k, name: fname.get() };
        if (k === 'line') Object.assign(body, { start: p[0], end: p[1] });
        else if (k === 'arc') Object.assign(body, { center: p[0], radius: fnum.get() ?? 0, a0: fa0.get() ?? 0, a1: fa1.get() ?? 90 });
        else Object.assign(body, { center: p[0], angle: fnum.get() ?? 0 });
        void bim.build('POST', 'grids/free', body);
      };
      const mgrid = textField('Grid to move', '');
      const mkey = selectCtl('Change', [['offset', 'Offset'], ['radius', 'Radius'], ['angle', 'Angle']]);
      const mval = numberCtl('New value', 0);
      const bgrids = textField('Bind picked to grids (A,1)', '');
      const face = selectCtl('Push or pull face', [['top', 'Top'], ['bottom', 'Bottom'], ['start', 'Start'], ['end', 'End'], ['left', 'Left side'], ['right', 'Right side'], ['edge0', 'Edge 1'], ['edge1', 'Edge 2'], ['edge2', 'Edge 3'], ['edge3', 'Edge 4']]);
      const dist = numberCtl('Distance (mm)', 500);
      const picked = (): string => (bim.pick?.model === 'B' ? bim.pick.guid : '');
      const say = (r: Json | null, line: (x: Json) => string): void => { if (r) arep.set([line(r.result as Json)]); };
      au.body.append(fkind.el, fname.el, fpts.el, fnum.el, fa0.el, fa1.el, buttons(button('Add free grid', addFree)),
        mgrid.el, mkey.el, mval.el, buttons(button('Move grid', () => void bim.build<Json>('POST', `grids/${encodeURIComponent(mgrid.get())}/move`, { [mkey.get()]: mval.get() ?? 0 }).then((r) => say(r, (x) => `${t('Moved with the grid')}: ${((x.moved ?? []) as string[]).join(', ') || t('none')}`)))),
        bgrids.el, buttons(button('Bind picked element', () => void bim.build<Json>('POST', 'grids/bind', { elements: [picked()], grids: bgrids.get().split(',').map((s) => s.trim()).filter(Boolean) }).then((r) => say(r, () => t('The element now follows those grid lines.'))))),
        face.el, dist.el, buttons(button('Push or pull picked', () => void bim.build('POST', 'pushpull', { element: picked(), face: face.get(), distance: dist.get() ?? 0 }))),
        buttons(button('Insert storey above', () => void bim.build('POST', 'storeys/insert', { ref: tools.activeStorey(), where: 'above', height: 3000 })), button('Insert storey below', () => void bim.build('POST', 'storeys/insert', { ref: tools.activeStorey(), where: 'below', height: 3000 }))),
        arep.el);
      const copies = copyStoreys();

      const more = section('More elements');
      const kind = selectCtl('Element', [['stair', 'Stair'], ['curtain', 'Curtain wall'], ['beam', 'Beam'], ['railing', 'Railing']]);
      const where = textField('Points (x,y; x,y)', '');
      const extra = numberCtl('Direction or height (deg or mm)', 0);
      const stairShape = selectCtl('Stair shape', [['straight', 'Straight'], ['l', 'Quarter turn'], ['u', 'Half turn'], ['spiral', 'Spiral']]);
      const stairTurn = selectCtl('Turn', [['left', 'Left'], ['right', 'Right']]);
      more.body.append(kind.el, where.el, extra.el, stairShape.el, stairTurn.el, buttons(button('Add', () => {
        const p = pts(where.get());
        const storey = tools.activeStorey();
        const k = kind.get();
        const body: Json = { kind: k, storey };
        if (k === 'stair') Object.assign(body, { start: p[0], direction: extra.get() ?? 0, shape: stairShape.get(), turn: stairTurn.get() });
        else if (k === 'railing') Object.assign(body, { path: p });
        else Object.assign(body, { start: p[0], end: p[1] }, k === 'beam' && extra.get() ? { z: extra.get() } : {});
        void bim.build('POST', 'elements', body);
      }, 'primary')));

      const mass = section('Massing and options');
      const prog = textField('Programme (name=m2; ...)', 'Office=600; Meeting=120; Kitchen=60');
      const floors = numberCtl('Storeys', 3);
      const massId = idField('Mass to turn into a building', ['mass']);
      const optSet = textField('Option set', '');
      const optName = textField('Option to show', '');
      mass.body.append(prog.el, floors.el, buttons(button('Make mass', () => {
        const programme = prog.get().split(';').map((x) => x.split('=')).filter((x) => x.length === 2).map(([n, a]) => ({ name: n.trim(), area: Number(a) }));
        void bim.build('POST', 'mass', { programme, storeys: floors.get() ?? 3, storey: tools.activeStorey() });
      })), massId.el, buttons(button('Make building from mass', () => void bim.build('POST', `mass/${encodeURIComponent(massId.get())}/convert`, {}))),
      optSet.el, optName.el, buttons(button('Show option', () => void bim.build('POST', 'options', { set: optSet.get(), name: optName.get() }))));

      const vis = section('Show element types');
      const boxes = el('<div class="bim-kinds"></div>');
      vis.body.append(boxes);
      const checks = new Map<string, ReturnType<typeof checkCtl>>();

      const ex = section('Export IFC');
      const schema = selectCtl('Schema', [['IFC4', 'IFC4'], ['IFC2X3', 'IFC2X3'], ['IFC4X3', 'IFC4X3']]);
      const mvd = selectCtl('Model view', [['reference', 'Reference view'], ['design', 'Design transfer view']]);
      const mapping = textField('Exchange mapping (optional)', '');
      const shared = checkCtl('Write the shared coordinates', true);
      const rep = reportBox(3);
      const exportIfc = (): void => void pickPath('save', 'Export Building IFC', 'building.ifc', IFC_SAVE, 'Export').then(async (p) => {
        if (!p) return;
        rep.set([t('Writing...')]);
        const r = await bim.docCall<Json>('POST', shared.get() ? 'bim/shared-export' : 'building/export', { path: p, schema_name: schema.get(), mvd: mvd.get(), mapping: mapping.get() });
        rep.set(r ? [String(r.path), `${r.elements} ${t('elements')}, ${r.openings} ${t('openings')}`, String(r.mvd), ...(r.note ? [String(r.note)] : []), ...((r.notes ?? []) as string[])] : [t('The export did not run. See the message above.')], !r || !!r.note);
        if (r) toast(`${t('Saved')} ${r.path}`);
      });
      ex.body.append(note(t('Export IFC... at the top of this panel writes the file with these settings.')).el, schema.el, mvd.el, mapping.el, shared.el, rep.el);
      commands.add({ id: 'p16-export-ifc', label: 'Export IFC...', icon: 'bim', group: 'BIM', run: exportIfc, enabled: () => bim.isBim() });

      const maps = section('Exchange mappings');
      const mapName = textField('Mapping name', '');
      const mapClasses = textField('IFC class per kind (wall=IfcWall.SOLIDWALL; ...)', '');
      const mapRename = textField('Property renames (Pset_A.Name=Pset_B.Name; ...)', '');
      const mapNote = note('');
      const pairs = (text: string): string[][] => text.split(';').map((x) => x.split('=').map((s) => s.trim())).filter((x) => x.length === 2 && x[0] && x[1]);
      const loadMaps = async (pick: boolean): Promise<void> => {
        if (!bim.docId) return;
        const r = await req<Json>('GET', docUrl(bim.docId, 'building/mappings')).catch(() => null);
        if (!r) return;
        const all = (r.mappings ?? {}) as Record<string, Json>;
        mapNote.set(Object.keys(all).length ? `${t('Mappings')}: ${Object.keys(all).join(', ')}` : t('No mappings yet.'));
        const m = pick ? all[mapName.get()] : undefined;
        if (!m) return;
        const classes = (m.classes ?? {}) as Record<string, string>;
        const pre = (m.predefined ?? {}) as Record<string, string>;
        mapClasses.set(Object.keys({ ...classes, ...pre }).map((k) => `${k}=${classes[k] ?? ''}${pre[k] ? `.${pre[k]}` : ''}`).join('; '));
        mapRename.set(Object.entries((m.rename ?? {}) as Record<string, string>).map(([a, b]) => `${a}=${b}`).join('; '));
      };
      maps.body.append(mapName.el, mapClasses.el, mapRename.el, mapNote.el, buttons(
        button('Load', () => void loadMaps(true)),
        button('Save', () => {
          const classes: Record<string, string> = {};
          const predefined: Record<string, string> = {};
          for (const [k, v] of pairs(mapClasses.get())) {
            const [cls, pre] = v.split('.');
            if (cls) classes[k] = cls;
            if (pre) predefined[k] = pre;
          }
          const rename = Object.fromEntries(pairs(mapRename.get()));
          void bim.build('POST', `mappings/${encodeURIComponent(mapName.get())}`, { classes, predefined, rename }).then(() => loadMaps(false));
        }, 'primary'),
        button('Remove', () => void bim.build('DELETE', `mappings/${encodeURIComponent(mapName.get())}`).then(() => loadMaps(false)))));
      let mapDoc = '';
      bim.onChange(() => { if (bim.docId !== mapDoc) { mapDoc = bim.docId; void loadMaps(false); } });

      const fly = section('Fly-through');
      const gapS = numberCtl('Seconds to the next view', 3);
      const fps = selectCtl('Frames per second', [['30', '30'], ['24', '24'], ['60', '60']]);
      const frep = reportBox(2);
      let keys: FlyKey[] = [];
      let stop: (() => void) | null = null;
      const showKeys = (): void => frep.set([keys.length ? `${keys.length} ${t('views')} · ${keys[keys.length - 1].at} s` : t('No views yet. Move the view, then Add this view.')]);
      const saveKeys = (): void => void bim.build<Json>('PUT', 'flythrough', { keys }).then((r) => { if (r) { keys = (r.result as Json).keys as FlyKey[]; showKeys(); } });
      const loadKeys = async (): Promise<void> => {
        if (!bim.docId || !bim.isBim()) return;
        const r = await req<Json>('GET', `/api/docs/${encodeURIComponent(bim.docId)}/building/flythrough`).catch(() => null);
        if (r) { keys = (r.keys ?? []) as FlyKey[]; showKeys(); }
      };
      const playBtn = button('Play', () => {
        if (stop) { stop(); return; }
        setText(playBtn, t('Stop'));
        stop = play(keys, () => { stop = null; setText(playBtn, t('Play')); });
      });
      fly.body.append(gapS.el, buttons(button('Add this view', () => {
        const cam = currentCamera();
        if (!cam) { frep.set([t('Open the 3D view first.')], true); return; }
        keys = [...keys, { at: keys.length ? keys[keys.length - 1].at + Math.max(0.2, gapS.get() ?? 3) : 0, camera: cam }];
        saveKeys();
      }, 'primary'), playBtn, button('Clear', () => { keys = []; saveKeys(); })), fps.el,
      buttons(button('Record video...', () => void pickPath('save', 'Record Fly-through Video', 'flythrough.mp4', VIDEO, 'Record').then(async (p) => {
        if (!p) return;
        try {
          const r = await record(bim.docId, keys, p, Number(fps.get()), (d, n) => frep.set([`${t('Recording')} ${d} / ${n}`]));
          frep.set([`${r.path} · ${r.frames} ${t('frames')} · ${Math.round(r.bytes / 1024)} KB`]);
        } catch (e) { frep.set([text(e)], true); }
      }))), frep.el);
      let flyDoc = '';
      bim.onChange(() => { if (bim.docId !== flyDoc) { flyDoc = bim.docId; void loadKeys(); } });

      const ai = section('AI visualizer');
      {
      const purl = lasts(textField('Provider address', ''));
      const pmodel = lasts(textField('Model', ''));
      const pfmt = lasts(selectCtl('Request format', [['images-edit', 'Image edit (multipart)'], ['json', 'JSON with the picture']]));
      const pkey = el<HTMLLabelElement>('<label class="cv-field"><span></span><input class="cv-input" type="password" autocomplete="off" spellcheck="false"></label>');
      setText(pkey.querySelector('span') as HTMLElement, t('Key (kept in this computer\'s secret store)'));
      const prompt = textField('Describe the look', 'Daylight, light timber and concrete, soft shadows');
      const shot = el('<div class="bim-shot" aria-label="Visualizer result"></div>');
      const arep = reportBox(2);
      let lastImage = '';
      bim.onSwitch(() => { lastImage = ''; shot.replaceChildren(); });
      const loadAi = (): void => void req<Json>('GET', '/api/visualizer').then((s) => {
        if (s.url && document.activeElement !== purl.input) purl.set(String(s.url));
        if (s.model && document.activeElement !== pmodel.input) pmodel.set(String(s.model));
        pfmt.set(String(s.format || 'images-edit'));
        arep.set([s.url ? (s.has_key ? t('Provider set, key stored.') : t('Provider set, no key stored.')) : t('No provider set. FormCAD works without one.')]);
      }).catch(() => undefined);
      ai.body.append(note(t('Sends a picture of the 3D view and your description to an image service you choose. Nothing is sent until you press Render.')).el, purl.el, pmodel.el, pfmt.el, pkey,
        buttons(button('Save provider', () => {
          const inp = pkey.querySelector('input') as HTMLInputElement;
          void req<Json>('PUT', '/api/visualizer', { url: purl.get(), model: pmodel.get(), format: pfmt.get(), key: inp.value }).then(() => { inp.value = ''; loadAi(); }).catch((e) => arep.set([text(e)], true));
        }), button('Forget key', () => void req<Json>('DELETE', '/api/visualizer/key').then(() => loadAi()))), prompt.el,
        buttons(button('Render the view', () => {
          const vp = bimStage.vp;
          if (!vp) { arep.set([t('Open the 3D view first.')], true); return; }
          arep.set([t('Sending the view...')]);
          void req<Json>('POST', '/api/visualizer/render', { image: vp.snapshot().toDataURL('image/png'), prompt: prompt.get() }).then((r) => {
            lastImage = String(r.image);
            const img = el<HTMLImageElement>('<img alt="">');
            img.src = `data:image/png;base64,${lastImage}`;
            img.alt = t('Visualizer result');
            shot.replaceChildren(img);
            arep.set([`${Math.round(Number(r.bytes) / 1024)} KB`]);
          }).catch((e) => arep.set([text(e)], true));
        }, 'primary'), button('Save image...', () => {
          if (!lastImage) { arep.set([t('Render the view first.')], true); return; }
          void pickPath('save', 'Save Visualizer Image', 'visual.png', [{ name: 'PNG image', extensions: ['png'] }], 'Save').then((p) => {
            if (p) void req<Json>('POST', '/api/visualizer/render/save', { image: lastImage, path: p }).then((r) => arep.set([String(r.path)])).catch((e) => arep.set([text(e)], true));
          });
        })), shot, arep.el);
      loadAi();
      }

      body.append(buttons(button('Export IFC...', exportIfc)));
      const openTab = subTabs(body, [['draw', 'Draw', [tl.root, lib.root]], ['storeys', 'Storeys and grids', [st.root, copies, gr.root, au.root]], ['more', 'More elements', [more.root, mass.root]], ['show', 'Show', [vis.root, fly.root, ai.root]], ['ifc', 'IFC settings', [ex.root, maps.root]]], 'formCAD.p16.modelTab');
      let wasTool = '';
      tools.onChange(() => { if (tools.tool && tools.tool !== wasTool) openTab('draw'); wasTool = tools.tool; });
      const paint = (): void => {
        const b = bim.building;
        renderStoreys((b?.storeys ?? []) as Json[]);
        const grids = (b?.grids ?? []) as Json[];
        ginfo.set(grids.length ? grids.map((g) => (g.axis === 'free' ? `${g.name}@${g.kind}` : `${g.name}@${g.axis}${g.offset}`)).join(' ') : t('none'));
        for (const k of (b?.kinds ?? []) as string[]) {
          let c = checks.get(k);
          if (!c) {
            const box = checkCtl(KIND_LABEL[k] ?? k, true, () => bim.setView(box.get() ? { show: k } : { hide: k }));
            c = box;
            checks.set(k, c);
            boxes.appendChild(c.el);
          }
          setChecked(c.input as HTMLInputElement, !bim.hiddenKinds.has(k));
        }
      };
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
