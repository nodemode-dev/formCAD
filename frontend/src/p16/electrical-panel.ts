import { setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { t } from '../ui/i18n';
import { button, buttons, cardTable, keyedList, note, numberCtl, readout, reportBox, section, selectCtl, textField } from './kit';
import { lines } from './site-panel';
import { sendReview } from './review-button';
import { bim, type Json } from './store';
import { choices, pickIn, problemList } from './systems-parts';
import { tools } from './tools';

const DEVICES: ReadonlyArray<readonly [string, string]> = [['socket', 'Socket'], ['light', 'Light'], ['switch', 'Switch'], ['appliance', 'Appliance'], ['heater', 'Heater'], ['motor', 'Motor'], ['charger', 'Vehicle charger'], ['data', 'Data outlet']];
const enc = encodeURIComponent;
const o = tools.options;
const put = (k: string, v: unknown): void => { o[k] = v; tools.refresh(); };

export function electricalPanel(): DockPanel {
  return {
    id: 'bimelectrical', label: 'Electrical', icon: 'schematic', order: 101,
    build(body) {
      body.classList.add('bim-panel');
      let board = '';
      let circuit = '';
      bim.onSwitch(() => { board = ''; circuit = ''; });
      const E = (): Json => (bim.electrical ?? {}) as Json;
      const rows = (k: string): Json[] => (E()[k] ?? []) as Json[];
      const rep = (k: string): Json[] => ((E().report?.[k] ?? []) as Json[]);
      const post = <T = Json>(tail: string, b: Json): Promise<T | null> => bim.docCall<T>('POST', `electrical/${tail}`, b);

      const ps = section('Panels');
      const pt = cardTable(['Panel', 'Load W', 'A', 'B', 'C', 'Amperes', 'Drop %']);
      const pRows = keyedList<Json>(pt.body, () => { const r = pt.row(); r.dataset.sub = '0'; r.addEventListener('click', () => { board = r.dataset.id ?? ''; paint(); }); return r; }, (tr, p) => {
        tr.dataset.id = String(p.id);
        tr.title = String(p.note ?? '');
        setClass(tr, 'is-on', p.id === board);
        setClass(tr, 'is-over', !!p.note);
        [p.name, p.demand_w, p.a_w, p.b_w, p.c_w, p.amps, p.drop_percent].forEach((v, i) => setText(tr.children[i] as HTMLElement, String(v)));
      }, (p) => String(p.id));
      const patchBoard = (v: Json): void => { if (board) void bim.docCall('PATCH', `electrical/panels/${enc(board)}`, v); };
      const pName = textField('Name', '', (v) => patchBoard({ name: v }));
      const pMain = numberCtl('Main breaker (A)', 63, () => patchBoard({ main: pMain.get() }));
      const pPhases = selectCtl('Phases', [['3', 'Three'], ['1', 'One']], () => patchBoard({ phases: Number(pPhases.get()) }));
      const pFed = selectCtl('Fed from', [['', 'The supply']], () => patchBoard({ fed_by: pFed.get() }));
      const pSize = selectCtl('Feeder (mm²)', [], () => patchBoard({ cable: { size: Number(pSize.get()) } }));
      ps.body.append(pt.el, buttons(button('Place a panel', () => tools.set('elpanel'), 'primary'), button('Balance phases', () => { if (board) void post('balance', { panel: board }); }), button('Remove', () => { if (board) void bim.docCall('DELETE', `electrical/panels/${enc(board)}`); }, 'danger')), pName.el, pMain.el, pPhases.el, pFed.el, pSize.el);

      const cs = section('Circuits');
      const ct = cardTable(['Circuit', 'Phase', 'Devices', 'Load W', 'Amperes', 'Breaker', 'mm²', 'Length m', 'Drop %']);
      const cRows = keyedList<Json>(ct.body, () => { const r = ct.row(); r.dataset.sub = '0'; r.addEventListener('click', () => { circuit = r.dataset.id ?? ''; put('elCircuit', circuit); bim.setTint('find', (r.dataset.ids ?? '').split(' ').filter(Boolean)); paint(); }); return r; }, (tr, c) => {
        tr.dataset.id = String(c.id);
        tr.dataset.ids = (c.device_ids as string[]).join(' ');
        tr.title = String(c.note ?? '');
        setClass(tr, 'is-on', c.id === circuit);
        setClass(tr, 'is-over', !!c.note);
        [`${c.panel_name} ${c.name}`, c.phase, c.devices, c.demand_w, c.amps, c.breaker, c.size, c.length_m, c.total_drop_percent].forEach((v, i) => setText(tr.children[i] as HTMLElement, String(v)));
      }, (c) => String(c.id));
      const patchCircuit = (v: Json): void => { if (circuit) void bim.docCall('PATCH', `electrical/circuits/${enc(circuit)}`, v); };
      const cName = textField('Name', '', (v) => patchCircuit({ name: v }));
      const cBreaker = numberCtl('Breaker (A)', 16, () => patchCircuit({ breaker: cBreaker.get() }));
      const cSize = selectCtl('Cable (mm²)', [], () => patchCircuit({ cable: { size: Number(cSize.get()) } }));
      const cMat = selectCtl('Conductor', [['copper', 'Copper'], ['aluminium', 'Aluminium']], () => patchCircuit({ cable: { material: cMat.get() } }));
      const cIns = selectCtl('Cable insulation', [['pvc', 'PVC'], ['xlpe', 'XLPE']], () => patchCircuit({ cable: { insulation: cIns.get() } }));
      const cFactor = numberCtl('Correction factor for the table', 1, () => patchCircuit({ cable: { factor: cFactor.get() } }));
      const cLen = numberCtl('Length (m, 0 to measure it)', 0, () => patchCircuit({ length: cLen.get() ?? 0 }));
      const cNote = note(t('Load, length and voltage drop follow the devices.'));
      cs.body.append(ct.el, buttons(button('New circuit', () => { if (board) void post('circuits', { panel: board }).then((r) => { if (r) { circuit = String((r.result as Json).id); put('elCircuit', circuit); } }); else cNote.set(t('Pick a panel first.'), true); }, 'primary'),
        button('Lay conduit for it', () => { if (circuit) void post('lay', { circuit, d: o.wayD }).then((r) => { if (r) cNote.set(`${((r.result as Json).ways as string[]).length} ${t('conduits laid')}, ${(r.result as Json).length_m} m`); }); }), button('Remove', () => { if (circuit) void bim.docCall('DELETE', `electrical/circuits/${enc(circuit)}`); }, 'danger')),
      cNote.el, cName.el, cBreaker.el, cSize.el, cMat.el, cIns.el, cFactor.el, cLen.el);

      const ds = section('Devices and cable ways');
      const dKind = selectCtl('Device', DEVICES, () => { put('elKind', dKind.get()); const h = Number((E().heights as Json | undefined)?.[dKind.get()] ?? 300); put('elLevel', h); dLevel.set(h); });
      const dLoad = numberCtl('Load (W, 0 for the usual)', 0, () => put('elLoad', dLoad.get() ?? 0));
      const dLevel = numberCtl('Above the floor (mm)', 300, () => put('elLevel', dLevel.get() ?? 300));
      const wKind = selectCtl('Cable way', [['conduit', 'Conduit'], ['tray', 'Tray']], () => { put('wayKind', wKind.get()); paintWay(); });
      const wD = numberCtl('Conduit diameter (mm)', 20, () => put('wayD', wD.get() ?? 20));
      const wW = numberCtl('Tray width (mm)', 200, () => put('wayW', wW.get() ?? 200));
      const wH = numberCtl('Tray height (mm)', 60, () => put('wayH', wH.get() ?? 60));
      const wLevel = numberCtl('Cable way above the floor (mm)', 2700, () => put('wayLevel', wLevel.get() ?? 2700));
      const paintWay = (): void => { const tray = wKind.get() === 'tray'; setClass(wD.el, 'is-gone', tray); setClass(wW.el, 'is-gone', !tray); setClass(wH.el, 'is-gone', !tray); };
      const picked = readout('Picked');
      const wt = cardTable(['Cable way', 'Size', 'Length m', 'Circuits', 'Full %', 'Limit %']);
      const wRows = keyedList<Json>(wt.body, () => { const r = wt.row(); r.dataset.sub = '0'; r.addEventListener('click', () => pickIn('E', r.dataset.id ?? '')); return r; }, (tr, w) => {
        tr.dataset.id = String(w.id);
        setClass(tr, 'is-over', Number(w.fill_percent) > Number(w.limit_percent));
        [w.id, w.size, w.length_m, (w.circuits as string[]).length, w.fill_percent, w.limit_percent].forEach((v, i) => setText(tr.children[i] as HTMLElement, String(v)));
      }, (w) => String(w.id));
      const mine = (): string => { const p = bim.pick; return p?.model === 'E' ? p.guid : ''; };
      const coll = (id: string): string => (id.startsWith('EP') ? 'panels' : id.startsWith('EW') ? 'ways' : 'devices');
      ds.body.append(dKind.el, dLoad.el, dLevel.el, buttons(button('Place devices', () => tools.set('eldevice'), 'primary')), picked.el,
        buttons(button('Put on the circuit', () => { const id = mine(); if (id && circuit) void (coll(id) === 'ways' ? bim.docCall('PATCH', `electrical/ways/${enc(id)}`, { circuits: [...new Set([...((rows('ways').find((w) => w.id === id)?.circuits ?? []) as string[]), circuit])] }) : post('wire', { circuit, devices: [id] })).then(() => bim.loadProps()); }),
          button('Set its load', () => { const id = mine(); if (coll(id) === 'devices' && id) void bim.docCall('PATCH', `electrical/devices/${enc(id)}`, { load: dLoad.get() ?? 0 }); }), button('Move', () => tools.set('sysmove')),
          button('Delete', () => { const id = mine(); if (id) void bim.docCall('DELETE', `electrical/${coll(id)}/${enc(id)}`).then((r) => { if (r) bim.setPick(null); }); }, 'danger')),
        wKind.el, wD.el, wW.el, wH.el, wLevel.el, buttons(button('Draw a cable way', () => tools.set('elway'))), wt.el);

      const ss = section('Cable sizing');
      const tSel = selectCtl('Current table', [['', 'None: voltage drop only']]);
      const fault = numberCtl('Fault current (A, 0 to leave out)', 0);
      const secs = numberCtl('Clears within (s)', 0.1);
      const srep = reportBox(4);
      const size = (all: boolean): void => void post<Json>('size', { ...(all ? {} : { circuits: [circuit] }), table: tSel.get(), fault: fault.get() ?? 0, seconds: secs.get() ?? 0.1 }).then((r) => {
        if (!r) return;
        const got = (r.result as Json).sized as Json[];
        srep.set([...got.slice(0, 3).map((x) => `${x.id}: ${x.size} mm², ${x.breaker} A, ${x.drop_percent} % (${t(String(x.decided_by))})`), ...(tSel.get() ? [] : [t('No current table was used, so the current each cable may carry was not checked.')])], !tSel.get());
      });
      const tName = textField('Table name', '');
      const tRows = lines('Rows from your standard: mm², A with two loaded, A with three loaded, outside diameter mm', '', 4);
      ss.body.append(tSel.el, fault.el, secs.el, buttons(button('Size every circuit', () => size(true), 'primary'), button('Size this one', () => { if (circuit) size(false); })), srep.el, tName.el, tRows.el, buttons(button('Save the table', () => {
        const data = tRows.get().split('\n').map((l) => l.trim()).filter(Boolean).map((l) => l.split(/[;\t]|,\s+|\s+/).map((x) => Number(x.replace(',', '.'))));
        void post<Json>('tables', { name: tName.get(), rows: data }).then((r) => { if (r) { srep.set([`${t('Saved')}: ${(r.result as Json).name}, ${data.length} ${t('rows')}`]); choices(tSel.input as HTMLSelectElement, [['', t('None: voltage drop only')], ...rows('tables').map((x) => [String(x.id), String(x.name)] as const), [String((r.result as Json).id), String((r.result as Json).name)]]); tSel.set(String((r.result as Json).id)); } });
      })));

      ss.body.append(sendReview('Cable sizing', () => [ss.root, cs.root, st.root]));

      const st = section('Supply and limits');
      const V = numberCtl('Voltage between phases (V)', 400), Vp = numberCtl('Voltage to neutral (V)', 230), dl = numberCtl('Voltage drop allowed for lighting (%)', 3), dp = numberCtl('Voltage drop allowed for power (%)', 5), slack = numberCtl('Extra length (%)', 10);
      for (const [c, k] of [[V, 'voltage'], [Vp, 'phase_voltage'], [dl, 'drop_light'], [dp, 'drop_power'], [slack, 'slack']] as const) c.input.addEventListener('change', () => void post('settings', { [k]: c.get() }));
      const fKind = selectCtl('Demand factor for', DEVICES, () => paint());
      const fVal = numberCtl('Demand factor (0 to 1)', 1, () => void post('settings', { demand: { [fKind.get()]: fVal.get() ?? 1 } }));
      st.body.append(V.el, Vp.el, dl.el, dp.el, slack.el, fKind.el, fVal.el);

      const xs = section('What needs attention');
      const problems = problemList('E');
      const fine = note('');
      xs.body.append(fine.el, problems.el);

      body.append(ps.root, cs.root, ds.root, ss.root, xs.root, st.root);
      const setNum = (c: { input: HTMLElement; set(v: number | null): void }, v: unknown): void => { if (document.activeElement !== c.input) c.set(v === undefined || v === null || v === '' ? null : Number(v)); };
      const paint = (): void => {
        if (!bim.electrical) return;
        const boards = rows('panels'), all = rows('circuits');
        if (!boards.some((p) => p.id === board)) board = String(boards[boards.length - 1]?.id ?? '');
        if (!all.some((c) => c.id === circuit)) { circuit = String(all[all.length - 1]?.id ?? ''); o.elCircuit = circuit; }
        pRows(rep('panels'));
        cRows(rep('circuits'));
        wRows(rep('ways'));
        const list = rep('problems');
        problems.set(list);
        fine.set(list.length ? '' : t('Nothing to report.'));
        const sizes = ((E().sections ?? []) as number[]).map((x) => [String(x), String(x)] as const);
        for (const c of [pSize, cSize]) choices(c.input as HTMLSelectElement, sizes);
        choices(pFed.input as HTMLSelectElement, [['', t('The supply')], ...boards.filter((p) => p.id !== board).map((p) => [String(p.id), String(p.name)] as const)]);
        choices(tSel.input as HTMLSelectElement, [['', t('None: voltage drop only')], ...rows('tables').map((x) => [String(x.id), String(x.name)] as const)]);
        const p = boards.find((x) => x.id === board), c = all.find((x) => x.id === circuit);
        pName.set(String(p?.name ?? '')); setNum(pMain, p?.main); pPhases.set(String(p?.phases ?? 3)); pFed.set(String(p?.fed_by ?? '')); pSize.set(String(p?.cable?.size ?? ''));
        cName.set(String(c?.name ?? '')); setNum(cBreaker, c?.breaker); cSize.set(String(c?.cable?.size ?? '')); cMat.set(String(c?.cable?.material ?? 'copper')); cIns.set(String(c?.cable?.insulation ?? 'pvc')); setNum(cFactor, c?.cable?.factor ?? 1); setNum(cLen, c?.length ?? 0);
        const s = (E().settings ?? {}) as Json;
        setNum(V, s.voltage); setNum(Vp, s.phase_voltage); setNum(dl, s.drop_light); setNum(dp, s.drop_power); setNum(slack, s.slack); setNum(fVal, (s.demand as Json | undefined)?.[fKind.get()] ?? 1);
      };
      const paintPick = (): void => {
        const id = mine();
        const x = id ? [...rows('devices'), ...rows('panels'), ...rows('ways')].find((d) => d.id === id) : undefined;
        picked.set(x ? `${x.name || x.kind || ''} ${id}${x.load !== undefined ? ` · ${x.load} W` : ''}` : '');
        if (x && id.startsWith('EP') && board !== id) { board = id; paint(); }
      };
      bim.onChange(() => { paint(); paintPick(); });
      bim.onPick(paintPick);
      paintWay();
      paint();
      return { show: paint };
    },
  };
}
