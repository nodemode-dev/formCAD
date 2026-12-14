import { el, q, setChecked, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, IFC_SAVE, keyedList, note, numberCtl, readout, reportBox, section, selectCtl, textField } from './kit';
import { bim, type Json } from './store';
import { tools } from './tools';

const KIND_LABEL: Record<string, string> = { wall: 'Walls', slab: 'Slabs', roof: 'Roofs', column: 'Columns', beam: 'Beams', stair: 'Stairs', railing: 'Railings', curtain: 'Curtain walls', door: 'Doors', window: 'Windows', space: 'Spaces', mass: 'Masses', object: 'Objects', freeform: 'Freeform' };

function pts(text: string): number[][] {
  return text.split(';').map((p) => p.split(',').map((v) => Number(v.trim()))).filter((p) => p.length >= 2 && p.every((v) => Number.isFinite(v)));
}

export function modelPanel(): DockPanel {
  return {
    id: 'bimbuild', label: 'Building model', icon: 'bim', order: 64,
    build(body) {
      body.classList.add('bim-panel');
      const tl = section('Drawing tools');
      const thick = numberCtl('Wall thickness (mm)', 200, () => { tools.options.thickness = thick.get() ?? 200; });
      const ext = checkCtl('External walls', true, () => { tools.options.external = ext.get(); });
      const obj = selectCtl('Object', [['table', 'Table'], ['cabinet', 'Cabinet'], ['bed', 'Bed']], () => { tools.options.object = obj.get(); });
      const roof = selectCtl('Roof shape', [['hip', 'Hipped'], ['single', 'Single slope'], ['flat', 'Flat']], () => { tools.options.roof = roof.get(); });
      const spaceName = textField('Space name', 'Room', (v) => { tools.options.name = v; });
      const tip = note(t('Pick a tool in the stage bar, click in the view on the active storey, Enter or Finish to close an outline.'));
      tl.body.append(tip.el, thick.el, ext.el, roof.el, spaceName.el, obj.el);

      const st = section('Storeys');
      const slist = el('<div class="bim-list bim-storeys" role="list"></div>');
      const sname = textField('New storey name', '');
      const sheight = numberCtl('Height (mm)', 3000);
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
      const cstoreys = textField('Copy picked to storeys (L1,L2)', '');
      const picked = (): string => (bim.pick?.model === 'B' ? bim.pick.guid : '');
      const say = (r: Json | null, line: (x: Json) => string): void => { if (r) arep.set([line(r.result as Json)]); };
      au.body.append(fkind.el, fname.el, fpts.el, fnum.el, fa0.el, fa1.el, buttons(button('Add free grid', addFree)),
        mgrid.el, mkey.el, mval.el, buttons(button('Move grid', () => void bim.build<Json>('POST', `grids/${encodeURIComponent(mgrid.get())}/move`, { [mkey.get()]: mval.get() ?? 0 }).then((r) => say(r, (x) => `${t('Moved with the grid')}: ${((x.moved ?? []) as string[]).join(', ') || t('none')}`)))),
        bgrids.el, buttons(button('Bind picked element', () => void bim.build<Json>('POST', 'grids/bind', { elements: [picked()], grids: bgrids.get().split(',').map((s) => s.trim()).filter(Boolean) }).then((r) => say(r, () => t('The element now follows those grid lines.'))))),
        face.el, dist.el, buttons(button('Push or pull picked', () => void bim.build('POST', 'pushpull', { element: picked(), face: face.get(), distance: dist.get() ?? 0 }))),
        buttons(button('Insert storey above', () => void bim.build('POST', 'storeys/insert', { ref: tools.activeStorey(), where: 'above', height: 3000 })), button('Insert storey below', () => void bim.build('POST', 'storeys/insert', { ref: tools.activeStorey(), where: 'below', height: 3000 }))),
        cstoreys.el, buttons(button('Copy picked to storeys', () => void bim.build<Json>('POST', 'copy-to-storeys', { elements: [picked()], storeys: cstoreys.get().split(',').map((s) => s.trim()).filter(Boolean) }).then((r) => say(r, (x) => `${t('Copied')}: ${(x as unknown as string[]).join(', ')}`)))),
        arep.el);

      const more = section('More elements');
      const kind = selectCtl('Element', [['stair', 'Stair'], ['curtain', 'Curtain wall'], ['beam', 'Beam'], ['railing', 'Railing']]);
      const where = textField('Points (x,y; x,y)', '');
      const extra = numberCtl('Direction or height (deg or mm)', 0);
      more.body.append(kind.el, where.el, extra.el, buttons(button('Add', () => {
        const p = pts(where.get());
        const storey = tools.activeStorey();
        const k = kind.get();
        const body: Json = { kind: k, storey };
        if (k === 'stair') Object.assign(body, { start: p[0], direction: extra.get() ?? 0 });
        else if (k === 'railing') Object.assign(body, { path: p });
        else Object.assign(body, { start: p[0], end: p[1] }, k === 'beam' && extra.get() ? { z: extra.get() } : {});
        void bim.build('POST', 'elements', body);
      }, 'primary')));

      const mass = section('Massing and options');
      const prog = textField('Programme (name=m2; ...)', 'Office=600; Meeting=120; Kitchen=60');
      const floors = numberCtl('Storeys', 3);
      const massId = textField('Mass to turn into a building', '');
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
      const rep = reportBox(3);
      ex.body.append(schema.el, mvd.el, mapping.el, buttons(button('Export IFC...', () => void pickPath('save', 'Export Building IFC', 'building.ifc', IFC_SAVE, 'Export').then(async (p) => {
        if (!p) return;
        rep.set([t('Writing...')]);
        const r = await bim.build<Json>('POST', 'export', { path: p, schema_name: schema.get(), mvd: mvd.get(), mapping: mapping.get() });
        rep.set(r ? [String(r.path), `${r.elements} ${t('elements')}, ${r.openings} ${t('openings')}`, String(r.mvd)] : [t('The export did not run. See the message above.')], !r);
      }), 'primary')), rep.el);

      body.append(tl.root, st.root, gr.root, au.root, more.root, mass.root, vis.root, ex.root);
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
