import { el, setClass, setText, store, stored } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { req, text } from '../u8/net';
import { button, buttons, cardTable, checkCtl, idField, keyedList, note, numberCtl, reportBox, section, selectCtl, starts, textField, tip } from './kit';
import { bimStage } from './stage';
import { onOwnSizes, showSizeTables } from '../ui/size-tables';
import { sendReview } from './review-button';
import { lengthOf } from './lengths';
import { bim, type Json } from './store';
import { barSet, factorSets, moreBars, projectLists, shopSettings, steelStairs, strengthNotes } from './steel-make';
import { drawingSet, faults, markList, memberSheet, readNc1, said } from './steel-set';
import { tools } from './tools';
import { analysisKind } from './structure-analysis';
import { areaLoad } from './structure-loads';
import { memberDesign } from './structure-design';
import { shellResults } from './structure-shells';
import { fill, keyed } from './structure-words';

const TAB_KEY = 'formCAD.p16.steel-tab';
const CUTN: Record<string, string> = { cope: 'Cope', notch: 'Notch the flange', angle: 'Angled end', bevel: 'Weld bevel' };

const TABLE: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }];
const JSONF: FileKind[] = [{ name: 'Analytical model', extensions: ['json'] }];
const CODES: FileKind[] = [{ name: 'Shape code table', extensions: ['csv', 'json'] }];

const TYPES: [string, string][] = [['endplate', 'End plate'], ['fin', 'Fin plate'], ['clip', 'Clip angles'], ['bent', 'Bent plate'], ['moment', 'Extended end plate'], ['baseplate', 'Base plate'], ['cap', 'Cap plate'],
  ['splice', 'Splice'], ['gusset', 'Bracing gusset']];
const LABEL: Record<string, string> = Object.fromEntries(TYPES);
const NC1F: FileKind[] = [{ name: 'DSTV NC1 file', extensions: ['nc1', 'nc'] }];

function xy(s: string): number[] | null {
  const v = s.split(',').map((x) => lengthOf(x) ?? NaN);
  return v.length >= 2 && v.every((n) => Number.isFinite(n)) ? v.slice(0, 2) : null;
}

export function steelPanel(): DockPanel {
  return {
    id: 'bimsteel', label: 'Steel and rebar', icon: 'bim', order: 70,
    build(body) {
      body.classList.add('bim-panel');
      const mb = section('Members');
      const prof = selectCtl('Profile', [], () => choose());
      let profiles: Json[] = [];
      const showFamily = (want: string): void => {
        const f = fam.get(), sel = prof.input as HTMLSelectElement;
        const plain = (s: string): string => s.toUpperCase().replace(/[\s*]/g, (c) => (c === '*' ? 'X' : ''));
        const q = plain(find.get());
        const hits = q ? profiles.filter((p) => plain(String(p.name)).includes(q)) : [];
        const list = hits.length ? hits.sort((a, b) => Number(plain(String(b.name)).startsWith(q)) - Number(plain(String(a.name)).startsWith(q))) : f ? profiles.filter((p) => (p.own ? 'My sizes' : String(p.family)) === f) : profiles;
        sel.replaceChildren(...list.map((p) => new Option(`${p.name} · ${p.mass} kg/m${p.own ? ` · ${t('my size')}` : ''}`, String(p.name), p.name === 'HEA200')));
        if (list.some((p) => p.name === want)) sel.value = want;
      };
      const chosen = (): string => String(tools.options.profile ?? '');
      /** The profile Beam and Column draw with is one choice, shown here and beside the tool. */
      const choose = (): void => {
        if (!prof.get()) return;
        tools.options.profile = prof.get();
        tools.options.grade = grade.get();
        tools.refresh();
      };
      /** A project without a steel type draws with the profile that stands here; a type somebody chose beside the tool is kept. */
      const start = (): void => {
        if (bim.area !== 'steel' || chosen() || !prof.get() || !bim.building) return;
        const picked = (tools.options.types ?? {}) as Record<string, string>;
        const own = ((bim.building.types ?? []) as Json[]).some((x) => (x.kind === 'beam' || x.kind === 'column') && /^steel/i.test(String(x.material ?? x.name)));
        if (!own && !picked.beam && !picked.column) choose();
      };
      const showChoice = (): void => {
        if (chosen() && chosen() !== prof.get() && profiles.some((p) => p.name === chosen())) { find.set(''); fam.set(''); showFamily(chosen()); }
        using.set(chosen() ? fill('Beam and Column in the bar draw with {p}, {g}.', { p: chosen(), g: String(tools.options.grade ?? grade.get()) }) : t('Beam and Column in the bar draw with their type until you choose a profile.'));
      };
      const using = note(' ');
      const find = textField('Find a size (W12, IPE 300, L4X4)', '');
      find.input.addEventListener('input', () => { showFamily(prof.get()); choose(); });
      const fam = selectCtl('Section table', [['', 'All section tables']], () => { find.set(''); showFamily(prof.get()); choose(); });
      tools.onChange(showChoice);
      const grade = selectCtl('Steel grade', ['S355', 'S235', 'S275', 'S420', 'S460', 'A992', 'A36', 'A572-50', 'A500-C'].map((g) => [g, g] as [string, string]), () => { tools.options.grade = grade.get(); tools.refresh(); });
      const kind = selectCtl('Member', [['column', 'Column'], ['beam', 'Beam or rafter']]);
      const p0 = textField('At or start (x, y)', '0, 0');
      const p1 = textField('End (x, y) for a beam', '6000, 0');
      const z0 = numberCtl('Top at start or column height (mm)', 3000);
      const z1 = numberCtl('Top at end (mm)', 3000);
      const rot = numberCtl('Column rotation (deg)', 0);
      const mrep = reportBox(1);
      mb.body.append(find.el, fam.el, prof.el, grade.el, using.el, kind.el, p0.el, p1.el, z0.el, z1.el, rot.el, buttons(button('Add member', () => {
        const a = xy(p0.get()), b = xy(p1.get());
        if (!a || (kind.get() === 'beam' && !b)) { mrep.set([t('Give the points as x, y.')], true); return; }
        const storey = bim.storey || String(((bim.building?.storeys ?? []) as Json[])[0]?.id ?? 'L0');
        const bodyM: Json = kind.get() === 'column' ? { kind: 'column', storey, at: a, profile: prof.get(), grade: grade.get(), height: z0.get() ?? 3000, rotation: rot.get() ?? 0 } : { kind: 'beam', storey, start: a, end: b, z: z0.get() ?? 3000, z2: z1.get() ?? z0.get() ?? 3000, profile: prof.get(), grade: grade.get() };
        void bim.build<Json>('POST', 'elements', bodyM).then((r) => { if (r) mrep.set([fill('{id} added', { id: (r.result as Json).id })]); });
      }, 'primary'), button('My sizes...', showSizeTables)), mrep.el);

      const cn = section('Connections');
      const ccol = idField('Column', ['column', 'beam']);
      const cbeam = idField('Beam (empty for a base plate)', ['beam', 'column']);
      const rows = numberCtl('Bolt rows', 2);
      const cols = numberCtl('Bolt columns', 2);
      const dia = numberCtl('Bolt diameter (mm)', 20);
      const pitch = numberCtl('Pitch (mm)', 100);
      const gauge = numberCtl('Gauge (mm)', 100);
      const thick = numberCtl('Plate thickness (mm), 0 for the usual one', 0);
      const leg = numberCtl('Weld leg (mm)', 6);
      const crep = reportBox(7);
      const sizes = (): Json => ({ bolts: { rows: rows.get(), cols: cols.get(), d: dia.get(), pitch: pitch.get(), gauge: gauge.get() }, weld: leg.get() ?? 6, ...(thick.get() ? { plate: { t: thick.get() } } : {}) });
      const joint = (): string => (bim.pick?.model === 'B' && bim.pick.guid.startsWith('CN') ? bim.pick.guid : '');
      const held = async (id: string): Promise<Json | null> => {
        const r = await req<Json>('GET', `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/connections/${encodeURIComponent(id)}`).catch(() => null);
        return r ? r.set as Json : null;
      };
      let filled = '';
      const fillFrom = async (): Promise<void> => {
        const id = joint();
        if (!id || id === filled) { if (!id) filled = ''; return; }
        filled = id;
        const e = await held(id);
        if (!e || id !== joint()) return;
        const b = e.bolts as Json;
        ctype.set(String(e.type));
        for (const [c, k] of [[rows, 'rows'], [cols, 'cols'], [dia, 'd'], [pitch, 'pitch'], [gauge, 'gauge']] as const) c.set(Math.round(Number(b[k]) * 10) / 10);
        thick.set(Number((e.plate as Json).t));
        leg.set(Number(e.weld));
      };
      bim.onPick(() => void fillFrom());
      const change = async (): Promise<void> => {
        const id = joint();
        const e = id ? await held(id) : null;
        if (!e) { crep.set([t('Pick a connection in the view first.')], true); return; }
        const s = sizes();
        const r = await bim.build<Json>('PATCH', `elements/${encodeURIComponent(id)}`, { ...s, type: ctype.get(), bolts: { ...(e.bolts as Json), ...(s.bolts as Json) }, plate: { ...(e.plate as Json), ...((s.plate ?? {}) as Json) } });
        if (!r) return;
        await loadChecks();
        crep.set([fill('{id} changed; its bolts, holes and welds follow', { id })]);
      };
      const ctype = selectCtl('Connection', TYPES);
      const add = (): void => {
        const members = [ccol.get().trim(), cbeam.get().trim()].filter(Boolean);
        const kind = members.length === 1 && !['baseplate', 'cap'].includes(ctype.get()) ? 'baseplate' : ctype.get();
        void bim.build<Json>('POST', 'steel/connections', { type: kind, members, ...sizes() })
          .then((r) => { if (r) crep.set([fill('{id} added', { id: (r.result as Json).id })]); });
      };
      const rbc = selectCtl('Beam to column', [['fin', 'Fin plate'], ['endplate', 'End plate'], ['clip', 'Clip angles'], ['moment', 'Extended end plate']]);
      const rbb = selectCtl('Beam to beam', [['fin', 'Fin plate'], ['clip', 'Clip angles'], ['endplate', 'End plate']]);
      const auto = (): void => void bim.build<Json>('POST', 'steel/autopilot', { rules: { beam_column: rbc.get(), beam_beam: rbb.get() } }).then((r) => {
        if (!r) return;
        const res = r.result as Json;
        const made = Object.entries((res.made ?? {}) as Record<string, number>).map(([k, n]) => `${n} ${t(LABEL[k] ?? k)}`);
        const bad = faults(res);
        const left = ((res.skipped ?? []) as Json[]).map((s) => `${(s.members as string[]).join(' ')}: ${s.why}`);
        crep.set([`${fill('{n} connections placed', { n: res.total })}${made.length ? `: ${made.join(', ')}` : ''}, ${fill('{n} copes and notches cut where beams enter', { n: res.copes })}`,
          ...(left.length ? [fill('{n} joints left out:', { n: left.length }), left[0], left.slice(1).join(' · ')] : []), ...bad], left.length + bad.length > 0);
        void loadChecks(false);
      });
      const ctab = cardTable(['Connection', 'Part', 'Checks', 'mm', 'Need']), cwrap = ctab.el;
      const crows = keyedList<Json>(ctab.body, ctab.row, (tr, r) => {
        [r.connection, r.part, said('conn', r.check_id, r.check), r.value_mm, r.need_mm].forEach((v, i) => setText(tr.children[i] as HTMLElement, String(v)));
        tr.classList.toggle('is-over', !r.ok);
      }, (r) => `${r.connection}|${r.part}|${r.check}`);
      const loadChecks = async (tell = true): Promise<void> => {
        if (!bim.docId || !bim.isBim()) return;
        const id = bim.docId;
        const r = await req<Json>('GET', `/api/docs/${encodeURIComponent(id)}/building/steel/checks`).catch(() => null);
        if (!r || id !== bim.docId) return;
        const all = (r.rows ?? []) as Json[];
        crows(all.filter((x) => !x.ok).concat(all.filter((x) => x.ok).slice(0, Math.max(0, 6 - all.filter((x) => !x.ok).length))));
        if (tell) crep.set([r.failing ? fill('{n} connections · {f} checks fail', { n: r.connections, f: r.failing }) : fill('{n} connections · every bolt keeps its edge distance and spacing', { n: r.connections })], Number(r.failing) > 0);
      };
      const partsOf = (): void => {
        const id = bim.pick?.model === 'B' && bim.pick.guid.startsWith('CN') ? bim.pick.guid : '';
        if (!id) { crep.set([t('Pick a connection in the view first.')], true); return; }
        void req<Json>('GET', `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/connections/${encodeURIComponent(id)}`).then((p) => {
          crep.set([`${id} ${t(String(p.label))}`, ...((p.plates ?? []) as Json[]).map((x) => `${x.name} ${x.size} · ${fill('{n} holes', { n: x.holes })} · ${x.mass_kg} kg`),
            ...((p.angles ?? []) as Json[]).map((x) => `${x.name} ${x.size}`), ...((p.bolts ?? []) as Json[]).map((b) => `${b.count} x ${b.size} x ${b.length} ${b.grade}${b.anchor ? ` ${t('anchor')}` : ''}`),
            ...((p.welds ?? []) as Json[]).map((w) => `${t('Weld')} ${w.part}: ${w.symbol}, ${w.length_mm} mm`)]);
        }).catch((e) => crep.set([text(e)], true));
      };
      const copy = (): void => {
        const id = bim.pick?.model === 'B' && bim.pick.guid.startsWith('CN') ? bim.pick.guid : '';
        if (!id) { crep.set([t('Pick a connection in the view first.')], true); return; }
        void bim.build<Json>('POST', 'steel/rule', { like: id }).then((r) => { if (r) { const res = r.result as Json; crep.set([fill('{n} connections placed on {m} joints', { n: (res.made as string[]).length, m: res.joints })]); } });
      };
      cn.body.append(tip(t('Pick a column and a beam in the view to fill their ids, or type them. A beam onto another beam names the carrying beam first.')), ctype.el, ccol.el, cbeam.el, rows.el, cols.el, dia.el, pitch.el, gauge.el, thick.el, leg.el,
        buttons(button('Add connection', add, 'primary'), button('Change the picked connection', () => void change()),button('Copy to similar joints', copy)), rbc.el, rbb.el,
        buttons(button('Connect every joint', auto, 'primary'), button('Check connections', () => void loadChecks()), button('Parts of the picked connection', partsOf)), cwrap, crep.el, sendReview('Steel connections', () => [cn.root, st.root]));

      const st = section('Connection strength');
      const fV = numberCtl('Design shear V (kN)', 0);
      const fN = numberCtl('Design axial N (kN, tension +)', 0);
      const fM = numberCtl('Design moment M (kNm)', 0);
      const srep = reportBox(2);
      const stab = cardTable(['Connection', 'Checks', 'Demand', 'Resistance', 'Utilisation']), swrap = stab.el;
      const srows = keyedList<Json>(stab.body, stab.row, (tr, r) => {
        const where = [r.clause, r.detail].filter(Boolean).join(' · ');
        if (tr.title !== where) tr.title = where;
        [r.connection, `${said('conn', r.check_id, r.check)} · ${String(r.clause ?? '')}`, `${r.demand} ${r.unit}`, `${r.resistance} ${r.unit}`, r.utilisation === null ? '-' : `${Math.round(Number(r.utilisation) * 100)}%`].forEach((v, i) => setText(tr.children[i] as HTMLElement, String(v)));
        tr.classList.toggle('is-over', !r.ok);
      }, (r) => `${r.connection}|${r.check}`);
      const leftBox = el('<div class="steel-left"></div>');
      const leftOut = strengthNotes(leftBox);
      const sets = factorSets(() => void loadStrength());
      const loadStrength = async (): Promise<void> => {
        if (!bim.docId || !bim.isBim()) return;
        const id = bim.docId;
        const r = await req<Json>('GET', `/api/docs/${encodeURIComponent(id)}/building/steel/strength`).catch(() => null);
        if (!r || id !== bim.docId) return;
        const all = (r.rows ?? []) as Json[];
        srows(all);
        leftOut((r.left_out ?? []) as Json[]);
        await sets.load();
        sets.show(String((r.factors as Json | undefined)?.name ?? ''));
        srep.set([all.length ? (Number(r.failing) ? fill('{n} checks fail', { n: r.failing }) : t('Every check holds.')) : t('No connection has design forces yet.'), said('basis', r.basis_id, r.basis)], Number(r.failing) > 0);
      };
      const setForces = (): void => {
        const id = bim.pick?.model === 'B' && bim.pick.guid.startsWith('CN') ? bim.pick.guid : '';
        if (!id) { srep.set([t('Pick a connection in the view first.')], true); return; }
        void bim.build('PATCH', `elements/${encodeURIComponent(id)}`, { forces: { V: fV.get() ?? 0, N: fN.get() ?? 0, M: fM.get() ?? 0 } }).then(() => loadStrength());
      };
      st.body.append(fV.el, fN.el, fM.el, buttons(button('Set on the picked connection', setForces, 'primary'), button('Check strength', () => void loadStrength())), swrap, srep.el, leftBox, sets.el);

      const cu = section('Cuts and copes');
      const cmem = idField('Member', ['beam', 'column']);
      const ckindc = selectCtl('Cut type', [['cope', 'Cope'], ['notch', 'Notch the flange'], ['angle', 'Angled end'], ['bevel', 'Weld bevel']]);
      const cend = selectCtl('End', [['start', 'Start'], ['end', 'End']]);
      const cfl = selectCtl('Beam flange', [['top', 'Top'], ['bottom', 'Bottom'], ['both', 'Both (bevel)']]);
      const clen = numberCtl('Length (mm), or angle for an angled end or bevel', 100);
      const cdep = numberCtl('Depth (mm)', 30);
      const curep = reportBox(1);
      const cutCall = (b: Json): void => void bim.build<Json>('POST', 'steel/cuts', { member: cmem.get().trim(), ...b }).then((r) => {
        if (r) curep.set([`${(r.result as Json).member}: ${((r.result as Json).cuts as Json[]).map((c) => `${t(CUTN[String(c.type)] ?? String(c.type))} ${t(String(c.end) === 'start' ? 'Start' : String(c.end) === 'end' ? 'End' : String(c.end))}`).join(', ') || t('no cuts')}`]);
      });
      const addCut = (): void => {
        const k = ckindc.get();
        const v = clen.get() ?? 0;
        const c: Json = { type: k, end: cend.get() };
        if (k !== 'angle') c.flange = k === 'bevel' ? cfl.get() : (cfl.get() === 'both' ? 'top' : cfl.get());
        if (k === 'cope' || k === 'notch') c.length = v;
        if (k === 'cope') c.depth = cdep.get() ?? 30;
        if (k === 'angle') c.web = v;
        if (k === 'bevel') c.angle = v;
        cutCall({ add: c });
      };
      cu.body.append(cmem.el, ckindc.el, cend.el, cfl.el, clen.el, cdep.el, buttons(button('Add cut', addCut, 'primary'), button('Clear cuts', () => cutCall({ clear: true }))), curep.el);

      const rb = section('Reinforcement');
      const slab = idField('Slab', ['slab']);
      const sp = numberCtl('Spacing (mm)', 200);
      const bd = numberCtl('Bar diameter (mm)', 12);
      const cov = numberCtl('Cover (mm)', 30);
      const lay = selectCtl('Layer', [['bottom', 'Bottom'], ['top', 'Top']]);
      const rtab = cardTable(['Mark', 'Size', 'No.', 'Length m', 'Shape', 'Total m', 'kg']), wrap = rtab.el;
      const rrep = reportBox(4);
      const placed = reportBox(1);
      const told = reportBox(4);
      const codes = selectCtl('Shape codes', [], () => void bim.build('POST', 'steel/shape-codes', { table: codes.get() }).then(() => void loadSchedule()));
      let tablesSig = '';
      const loadTables = async (): Promise<void> => {
        const r = await req<Json>('GET', '/api/rebar/shape-tables').catch(() => null);
        if (!r) return;
        const list = (r.tables ?? []) as Json[];
        const sig = list.map((x) => `${x.id}:${x.name}`).join('|');
        if (sig === tablesSig) return;
        tablesSig = sig;
        const sel = codes.input as HTMLSelectElement;
        const cur = String(sched?.shape_table ?? sel.value ?? '');
        sel.replaceChildren(...list.map((x) => new Option(x.source === 'imported' ? `${x.name} (${t('imported')})` : String(x.name), String(x.id))));
        if (cur) sel.value = cur;
      };
      const importCodes = (): void => void pickPath('open', 'Import a Shape Code Table', '', CODES, 'Import').then(async (p) => {
        if (!p) return;
        try {
          const r = await req<Json>('POST', '/api/rebar/shape-tables/import', { path: p });
          await loadTables();
          codes.set(String(r.id));
          await bim.build('POST', 'steel/shape-codes', { table: r.id });
          await loadSchedule();
          const missing = (r.unmapped ?? []) as string[];
          if (missing.length) told.set([`${t('Imported')} ${r.name}. ${t('Not in the file, scheduled with its other code or the formCAD name')}: ${missing.join(', ')}`]);
        } catch (e) { told.set([text(e)], true); }
      });
      const lit = (): void => { for (const tr of rtab.body.children) setClass(tr as HTMLElement, 'is-on', (tr as HTMLElement).dataset.id === bim.pick?.guid); };
      bim.onPick(lit);
      const renderRows = keyedList<Json>(rtab.body, () => {
        const tr = rtab.row();
        tr.dataset.sub = '0';
        tr.tabIndex = 0;
        const take = (): void => { const p = bimStage.layer?.pickOf(tr.dataset.id ?? ''); if (p) bim.clicked(p, false); };
        tr.addEventListener('click', take);
        tr.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); take(); } });
        return tr;
      }, (tr, r) => {
        tr.dataset.id = String(r.element);
        const cells = [r.mark, r.size_name, r.number, r.length_m, r.shape, r.total_m, r.mass_kg];
        cells.forEach((v, i) => setText(tr.children[i] as HTMLElement, String(v)));
        const dims = Object.entries((r.dims ?? {}) as Json).map(([k, v]) => `${k} ${v}`).join(', ');
        if (tr.title !== dims) tr.title = dims;
      }, (r) => `${r.element}|${r.mark}|${r.shape}|${r.length_m}|${JSON.stringify(r.dims ?? {})}`);
      let sched: Json | null = null;
      const loadSchedule = async (): Promise<void> => {
        const id = bim.docId;
        if (!id || !bim.isBim()) return;
        try {
          const got = await req<Json>('GET', `/api/docs/${encodeURIComponent(id)}/building/steel/schedule`);
          if (id !== bim.docId) return;
          sched = got;
          renderRows((sched.rows ?? []) as Json[]);
          lit();
          if (sched.shape_table) codes.set(String(sched.shape_table));
          const cover = (sched.cover ?? []) as Json[];
          const lap = sched.lap_d === undefined ? String(sched.lap) : fill('{n} x diameter', { n: sched.lap_d });
          rrep.set([fill('Total {m} m · {kg} kg (model {mm} m)', { m: sched.total_m, kg: sched.mass_kg, mm: sched.model_total_m }), cover.length ? `${fill('{n} sets break the cover', { n: new Set(cover.map((c) => c.element)).size })}: ${[...new Set(cover.map((c) => c.element))].join(', ')}` : t('Cover is kept everywhere.'),
            [fill('Stock length {m} m, laps {lap}', { m: sched.stock_m, lap }), ...((sched.couplers ?? []) as Json[]).map((c) => fill('{n} couplers H{d}', { n: c.number, d: c.size })), ...(Number(sched.too_long) ? [fill('{n} bars longer than the stock length', { n: sched.too_long })] : []), ...(((sched.stale ?? []) as string[]).length ? [fill('{n} sets no longer fit their concrete', { n: (sched.stale as string[]).length })] : [])].join(' · '), `${t('Shape codes')}: ${t(String(sched.shape_codes))} (${t(String(sched.shape_codes_status))}). ${t(String(sched.length_rule ?? ''))}`], cover.length > 0);
        } catch (e) { rrep.set([text(e)], true); }
      };
      const congest = (): void => {
        const c = (sched?.congestion ?? {}) as Json;
        bim.found = Object.entries(c).filter(([, v]) => (v as Json).level !== 'low').map(([k]) => k);
        bim.setTint('find');
        const by = new Map(Object.values(c).map((v) => [String((v as Json).host), v as Json]));
        const worst = [...by].sort((a, b) => Number(b[1].ratio_percent) - Number(a[1].ratio_percent)).slice(0, 3);
        told.set(worst.length ? [`${t('Steel in the concrete section')}: ${worst.map(([id, v]) => `${id} ${Number(v.ratio_percent).toFixed(2)}%`).join(', ')}`] : [t('No member holds bars yet.')], worst.some(([, v]) => v.level === 'high'));
      };
      const rhost = idField('Host beam, column, wall or footing', ['beam', 'column', 'wall', 'slab']);
      const below = numberCtl('Beam: number of bars at the bottom', 3);
      const above = numberCtl('Beam: number of bars at the top', 2);
      const inCol = numberCtl('Column: number of bars, 0 for three on a side', 0);
      const ld = numberCtl('Link diameter (mm)', 8);
      const forHost = (): void => {
        const id = rhost.get().trim(), beam = /^B\d/.test(id), col = /^C\d/.test(id);
        for (const c of [below, above]) setClass(c.el, 'is-gone', !beam);
        setClass(inCol.el, 'is-gone', !col);
        setClass(ld.el, 'is-gone', !beam && !col);
      };
      rhost.input.addEventListener('input', forHost);
      rhost.input.addEventListener('change', forHost);
      const placeIn = (): void => {
        const id = rhost.get().trim();
        const opts: Json = { host: id, cover: cov.get(), spacing: sp.get() };
        if (id.startsWith('B')) Object.assign(opts, { bottom_d: bd.get(), top_d: Math.max(10, (bd.get() ?? 12) - 4), bottom: below.get() ?? 3, top: above.get() ?? 2, link_d: ld.get() ?? 8 });
        else if (id.startsWith('C')) Object.assign(opts, { bar_d: bd.get(), link_d: ld.get() ?? 8, ...(inCol.get() ? { count: inCol.get(), bars: inCol.get() } : {}) });
        else if (id.startsWith('S')) opts.bar_d = bd.get();
        else if (id.startsWith('W')) Object.assign(opts, { vertical_d: bd.get(), vertical_spacing: sp.get(), horizontal_spacing: sp.get() });
        void bim.build<Json>('POST', 'steel/rebar/place', opts).then((r) => { if (r) { placed.set([fill('{n} bar sets placed in {host}', { n: (r.result as string[]).length, host: id })]); void loadSchedule(); } });
      };
      const marks = (): void => void bim.build<Json>('POST', 'steel/rebar/marks', {}).then((r) => { if (r) { const m = r.result as Json; told.set([fill('{n} bar marks over {m} sets', { n: m.marks, m: m.sets })]); void loadSchedule(); } });
      const rchecks = (): void => void req<Json>('GET', `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/rebar/checks`).then((r) => {
        const rows = [...((r.rules ?? []) as Json[]).map((x) => `${x.element}: ${said('rebar', x.check_id, x.check)}${x.value_mm !== undefined ? ` ${x.value_mm} mm` : ''}, ${fill('need {d} mm', { d: x.need_mm })}${x.ok ? '' : ` · ${fill('{n} bars short', { n: x.bars })}`}`),
          ...((r.cover ?? []) as Json[]).map((c) => `${c.element}: ${c.detail_id === 'bars_in_opening' ? fill('{n} bars in an opening or too close to its edge', { n: c.bars }) : c.detail_id ? fill('{n} bars closer to a face than the cover', { n: c.bars }) : c.detail}`)];
        told.set(rows.length ? rows.slice(0, 4) : [t('Laps, hooks and cover are kept.')], ((r.cover ?? []) as Json[]).length > 0 || ((r.rules ?? []) as Json[]).some((x) => !x.ok));
      }).catch((e) => told.set([text(e)], true));
      const trim = checkCtl('Extra bars round openings', false);
      const cutOpen = (): void => void bim.build<Json>('POST', 'steel/rebar/cut-openings').then(async (r) => {
        if (!r) return;
        const x = r.result as Json;
        await loadSchedule();
        told.set([Number(x.bars) ? fill('{n} bars cut in {m} sets', { n: x.bars, m: (x.sets as string[]).length }) : t('No bar crosses an opening.')]);
      });
      const drawing = (): void => void bim.docCall<Json>('POST', 'building/steel/rebar/drawing', { host: rhost.get().trim() }).then((r) => {
        if (r) placed.set([fill('The bars of {host} are on sheet {n} in the Sheets area.', { host: rhost.get(), n: (r.result as Json).number })]);
      });
      rb.body.append(slab.el, sp.el, bd.el, cov.el, lay.el, trim.el, buttons(button('Add mesh', () => void bim.build('POST', 'steel/mesh', { slab: slab.get(), spacing: sp.get(), diameter: bd.get(), cover: cov.get(), layer: lay.get(), trim: trim.get() }).then(() => void loadSchedule()), 'primary')),
        rhost.el, below.el, above.el, inCol.el, ld.el, buttons(button('Place bars in the host', placeIn, 'primary'), button('Drawing of its bars', drawing)), placed.el);
      const follow = (): void => void bim.build<Json>('POST', 'steel/rebar/follow').then(async (r) => {
        if (!r) return;
        const x = r.result as { sets: string[]; left: string[] };
        await loadSchedule();
        told.set([x.sets.length ? fill('{n} sets made again for their concrete', { n: x.sets.length }) : t('Every set fits its concrete.'), ...(x.left.length ? [`${t('Changed by hand and left as they are')}: ${x.left.join(', ')}`] : [])], x.left.length > 0);
      });
      const sc = section('Bending schedule');
      sc.body.append(buttons(button('Number bar marks', marks), button('Check laps and cover', rchecks), button('Cut bars at openings', cutOpen), button('Fit bars to the concrete', follow)), told.el,
        codes.el, buttons(button('Import shape codes...', importCodes)), wrap, rrep.el, buttons(button('Show congestion', congest), button('Export schedule...', () => void pickPath('save', 'Export Bending Schedule', 'bending-schedule.xlsx', TABLE, 'Export').then(async (p) => {
          if (!p) return;
          const r = await req<Json>('POST', `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/schedule/export`, { path: p }).catch((e) => { told.set([text(e)], true); return null; });
          if (r) told.set([fill('{path} · {n} rows', { path: r.path, n: r.rows })]);
        }))), sendReview('Reinforcement', () => [rb.root, sc.root]));

      const bars = moreBars(() => void loadSchedule());
      const flights = steelStairs();
      const fb = section('Fabrication and erection');
      const marked = markList();
      const step = el<HTMLInputElement>('<input class="bim-range" type="range" min="0" max="0" step="1" value="0" aria-label="Erection step">');
      const stepNote = note('');
      step.addEventListener('input', () => { bim.upto = Number(step.value); stepNote.set(bim.upto ? fill('Showing erection steps 1 to {n}', { n: bim.upto }) : t('Showing everything')); bim.emit(); });
      const frep = reportBox(2);
      fb.body.append(buttons(button('Number erection order', () => void bim.build<Json>('POST', 'steel/sequence').then((r) => { if (r) { const n = ((r.result as Json).steps as Json[]).length; step.max = String(n); frep.set([fill('{n} steps', { n })]); } }))), step, stepNote.el,
        buttons(button('Export NC1...', () => void pickPath('save', 'Export NC1 Files into a Folder', 'nc1', [], 'Export').then(async (p) => {
          if (!p) return;
          const r = await req<Json>('POST', `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/nc1`, { folder: p }).catch((e) => { frep.set([text(e)], true); return null; });
          const left = ((r?.left ?? []) as Json[]).map((x) => `${t('Not written')}: ${x.piece}, ${x.why}`);
          if (r) frep.set([fill('{n} NC1 files in {folder}', { n: (r.files as string[]).length, folder: r.folder }), ...left.slice(0, 4)], left.length > 0);
        }), 'primary'), button('Shop drawing of the picked member', () => {
          const id = bim.pick?.model === 'B' ? bim.pick.guid : '';
          if (!id) { frep.set([t('Pick a column or a beam first.')], true); return; }
          memberSheet(id, 'member', (s) => frep.set([s]));
        }), button('Analytical model...', () => void pickPath('save', 'Export Analytical Model', 'analytical.json', JSONF, 'Export').then(async (p) => {
          if (!p) return;
          const r = await req<Json>('POST', `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/analytical/export`, { path: p }).catch((e) => { frep.set([text(e)], true); return null; });
          if (r) frep.set([`${fill('{n} nodes, {m} members', { n: r.nodes, m: r.members })} · ${r.path}`]);
        }))), frep.el);
      const ncBox = el('<div class="steel-nc" aria-label="NC1 drawing"></div>');
      const ncNote = note(t('Pick a member or a connection, or open an NC1 file, to draw it here.'));
      let ncSig = '';
      const drawNc = (r: Json | null): void => {
        if (!r) return;
        const s = r.summary as Json;
        const sig = `${s.piece}|${s.length}|${s.holes}|${String(r.svg).length}`;
        ncNote.set(`${s.piece} · ${s.profile} · ${s.length} mm · ${s.slots ? fill('{n} holes ({s} slotted)', { n: s.holes, s: s.slots }) : fill('{n} holes', { n: s.holes })} · ${t('blocks')} ${(s.blocks as string[]).join(' ')}`);
        if (sig === ncSig) return;
        ncSig = sig;
        const doc = new DOMParser().parseFromString(String(r.svg), 'image/svg+xml');
        const svg = doc.documentElement;
        if (svg.nodeName.toLowerCase() === 'svg') ncBox.replaceChildren(document.importNode(svg, true));
      };
      const ncCall = (b: Json): void => void req<Json>('POST', `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/nc1/view`, b).then(drawNc).catch((e) => ncNote.set(text(e), true));
      const pickedPiece = (): string => (bim.pick?.model === 'B' ? bim.pick.guid : '');
      const sheetOf = (type: string, extra: Json, name: string): void => void bim.sheetCall<Json>('POST', 'views', { type, ...extra }).then((v) => {
        if (v) void bim.sheetCall('POST', 'layout', { views: [(v.result as Json).id], paper: 'A3', name }).then(() => frep.set([t('Added to the Sheets area.')]));
      });
      fb.body.append(buttons(button('Draw NC1 of the picked piece', () => { const id = pickedPiece(); if (!id) { ncNote.set(t('Pick a member or a connection first.'), true); return; } ncCall({ id }); }),
        button('Open an NC1 file...', () => void pickPath('open', 'Open an NC1 File', '', NC1F, 'Open').then((p) => { if (p) ncCall({ path: p }); })),
        button('Plates as DXF...', () => void pickPath('save', 'Export Plates as DXF into a Folder', 'plates', [], 'Export').then(async (p) => {
          if (!p) return;
          const r = await req<Json>('POST', `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/plates/dxf`, { folder: p }).catch((e) => { frep.set([text(e)], true); return null; });
          if (r) frep.set([fill('{n} DXF files in {folder}', { n: (r.files as string[]).length, folder: r.folder })]);
        }))), ncBox, ncNote.el, ...readNc1(),
        buttons(button('Assembly drawing of the picked member', () => { const id = pickedPiece(); if (!id || id.startsWith('CN')) { frep.set([t('Pick a column or a beam first.')], true); return; } memberSheet(id, 'assembly', (s) => frep.set([s])); }),
          button('Steel arrangement of this storey', () => { const st = bim.storey || String(((bim.building?.storeys ?? []) as Json[])[0]?.id ?? 'L0'); sheetOf('arrangement', { storey: st }, `Steel arrangement ${st}`); })), ...marked.els, ...projectLists(), ...shopSettings());

      const an = section('Structural analysis');
      const arep = reportBox(3);
      const base = selectCtl('Column bases', [['fixed', 'Fixed'], ['pinned', 'Pinned']]);
      const ends = selectCtl('Beam ends', [['fixed', 'Rigid'], ['pinned', 'Pinned']]);
      const cname = textField('Load case name', 'Dead');
      const ckind = selectCtl('Kind', [['dead', 'Dead'], ['live', 'Live'], ['snow', 'Snow'], ['wind', 'Wind'], ['other', 'Other']]);
      const cq = areaLoad();
      const csw = el<HTMLLabelElement>('<label class="cv-field"><span></span><input type="checkbox" checked></label>');
      setText(csw.querySelector('span') as HTMLElement, t('Self-weight of members'));
      const show = selectCtl('Show results for', []);
      const atab = cardTable(['Member', 'Ratio', 'M kNm', 'N kN', 'L / deflection']), atable = atab.el;
      const arows = keyedList<Json>(atab.body, atab.row, (tr, r) => {
        const cells = [String(r.member), Number(r.ratio).toFixed(2), String(r.M_kNm), String(r.N_kN), r.span_ratio ? String(r.span_ratio) : ''];
        cells.forEach((v, i) => setText(tr.children[i] as HTMLElement, v));
        tr.classList.toggle('is-over', Number(r.ratio) > 1);
      }, (r) => String(r.member));
      const kindCtl = analysisKind();
      const shells = shellResults();
      const design = memberDesign();
      const scall = async (method: string, tail: string, body2?: unknown): Promise<Json | null> => {
        try { const r = await req<Json>(method, `/api/docs/${encodeURIComponent(bim.docId)}/structure${tail}`, body2); bim.schedule(0); return r; } catch (e) { arep.set([text(e)], true); return null; }
      };
      const loadResults = async (): Promise<void> => {
        if (!bim.docId || !bim.isBim()) return;
        const doc = bim.docId;
        const s = await scall('GET', '');
        if (!s || doc !== bim.docId) return;
        const solved = (s.solved ?? {}) as Record<string, Json>;
        const opts = [...((s.cases ?? []) as Json[]), ...((s.combos ?? []) as Json[])].filter((c) => solved[String(c.id)]);
        const sel = show.input as HTMLSelectElement;
        const sig = opts.map((c) => `${c.id}|${c.name}`).join(',');
        if (sel.dataset.sig !== sig) { const keep = sel.value; sel.dataset.sig = sig; sel.replaceChildren(...opts.map((c) => new Option(`${c.id} ${c.name}`, String(c.id)))); if (opts.some((c) => c.id === keep)) sel.value = keep; }
        const rid = sel.value || String(s.show || opts[opts.length - 1]?.id || '');
        if (!rid || !solved[rid]) { arows([]); kindCtl.paint(null, ''); void shells.load(null, ''); void design.load(''); arep.set([fill('{cases} load cases, {combos} combinations', { cases: ((s.cases ?? []) as Json[]).length, combos: ((s.combos ?? []) as Json[]).length })]); return; }
        const r = await scall('GET', `/results/${encodeURIComponent(rid)}?limit=12`);
        if (!r || doc !== bim.docId) return;
        arows((r.members ?? []) as Json[]);
        arep.set([fill('Vertical load {load} kN · reactions {reactions} kN', { load: r.vertical_load_kN, reactions: r.vertical_reactions_kN }),
          fill('Largest joint movement {d} mm · member sag is in the table as span over deflection', { d: r.max_displacement_mm })]);
        kindCtl.paint(r, rid);
        void shells.load(r, rid);
        await design.load(rid);
      };
      show.input.addEventListener('change', () => void scall('PUT', '/settings', { show: show.get() }).then(() => void loadResults()));
      const solveBtn = button('Solve', () => {
        if (solveBtn.disabled) return;
        solveBtn.disabled = true;
        arep.set([t('Solving...')]);
        void scall('POST', '/solve', kindCtl.body()).then((r) => (r ? loadResults() : undefined)).finally(() => { solveBtn.disabled = false; });
      }, 'primary');
      an.body.append(tip(t('Columns and beams with a profile become a frame; slabs and walls join it as plates. Ratio is the largest elastic stress over the material strength; Member design checks each member to the code of its material.')),
        base.el, ends.el, buttons(button('Apply supports', () => void scall('PUT', '/settings', { base: base.get(), beam_ends: ends.get() }))),
        cname.el, ckind.el, ...cq.els, csw, buttons(button('Add load case', () => void scall('POST', '/cases', { name: cname.get(), kind: ckind.get(), self_weight: (csw.querySelector('input') as HTMLInputElement).checked,
          areas: cq.areas() }).then(() => void loadResults())), button('Standard combinations', () => void scall('POST', '/combos/standard').then(() => void loadResults()))),
        ...kindCtl.els, buttons(solveBtn), show.el, ...kindCtl.after, atable, arep.el, sendReview('Frame analysis', () => [an.root, shells.root]));
      let resDoc = '';
      bim.onChange(() => { if (bim.docId !== resDoc) { resDoc = bim.docId; void loadResults(); void loadChecks(); void design.refreshOptions(); void shells.settings(); } });

      bim.onSwitch(() => {
        crows([]); srows([]); arows([]); renderRows([]); leftOut([]);
        sched = null;
        ncSig = '';
        ncBox.replaceChildren();
        step.value = '0';
      });

      const picked = barSet();
      const dset = drawingSet();
      const areas: [string, string, HTMLElement[]][] = [['members', 'Members', [mb.root, cu.root, flights.root]], ['joints', 'Connections', [cn.root, st.root]], ['bars', 'Bars', [picked, rb.root, bars.section.root, sc.root]],
        ['shop', 'Shop and site', [dset.root, fb.root]], ['analysis', 'Analysis', [an.root, design.root, shells.root]]];
      const tabs = el('<div class="bim-subtabs" role="tablist"></div>');
      const open = (id: string): void => {
        const now = areas.some(([x]) => x === id) ? id : 'members';
        store(TAB_KEY, now);
        for (const b of tabs.children) { const on = (b as HTMLElement).dataset.tab === now; setClass(b as HTMLElement, 'is-on', on); b.setAttribute('aria-selected', String(on)); }
        for (const [x, , list] of areas) for (const n of list) setClass(n, 'is-gone', x !== now);
        bim.setBars(now === 'bars');
        if (now === 'shop') { void dset.load(); void marked.load(); }
      };
      for (const [id, label] of areas) {
        const b = el<HTMLButtonElement>('<button class="bim-tab" type="button" role="tab"></button>');
        b.dataset.tab = id;
        setText(b, t(label));
        b.addEventListener('click', () => { open(id); if (body.getBoundingClientRect().top < tabs.getBoundingClientRect().top) body.scrollIntoView({ block: 'start' }); });
        tabs.append(b);
      }
      body.append(tabs, ...areas.flatMap(([, , list]) => list));
      open(stored(TAB_KEY) ?? 'members');
      let profDoc = '', profSig = '';
      const loadProfiles = (): void => void req<Json>('GET', '/api/steel/profiles').then((r) => {
        const sel = prof.input as HTMLSelectElement;
        const list = [...((r.profiles ?? []) as Json[])].sort((a, b) => Number(!!b.own) - Number(!!a.own));
        const sig = JSON.stringify(list);
        if (sig === profSig) return;
        const now = sel.value, first = !profSig;
        profSig = sig;
        profiles = list;
        const groups = ['', ...new Set(list.map((p) => (p.own ? 'My sizes' : String(p.family))))];
        const held = fam.get();
        (fam.input as HTMLSelectElement).replaceChildren(...groups.map((g) => new Option(t(g || 'All section tables'), g)));
        if (groups.includes(held)) fam.set(held);
        showFamily(now);
        starts(prof, 'HEA200');
        if (!first && list.some((p) => p.name === now)) showFamily(now);
        start();
        showChoice();
      }).catch(() => undefined);
      loadProfiles();
      onOwnSizes(loadProfiles);
      bim.onChange(() => { if (bim.docId !== profDoc) { profDoc = bim.docId; loadProfiles(); } });
      let rev = '';
      const paint = (): void => {
        start();
        const steps = ((bim.building?.elements ?? []) as Json[]).filter((e) => e.seq).length;
        if (step.max !== String(steps)) step.max = String(steps);
        const r = `${bim.docId}|${bim.building?.rev ?? ''}`;
        if (r !== rev && bim.building) { rev = r; cq.paint(); void loadTables().then(() => loadSchedule()); void sets.load(); void bars.load(); if (!dset.root.classList.contains('is-gone')) { void dset.load(); void marked.load(); } }
      };
      bim.onPick(() => {
        const g = bim.pick?.model === 'B' ? bim.pick.guid : '';
        if (!g) return;
        if (g.startsWith('C') && !g.startsWith('CN') && !g.startsWith('CW') && document.activeElement !== ccol.input) ccol.set(g);
        else if (g.startsWith('B') && document.activeElement !== cbeam.input) cbeam.set(g);
        else if (g.startsWith('S') && !g.startsWith('SP') && !g.startsWith('ST') && document.activeElement !== slab.input) slab.set(g);
        if (/^(B|C)\d/.test(g) && document.activeElement !== cmem.input) cmem.set(g);
        if (/^(B|C|W|S)\d/.test(g) && document.activeElement !== rhost.input) { rhost.set(g); forHost(); }
        if (/^(C|W|S|ST|D|WN)\d/.test(g)) bars.pick(g);
      });
      bim.onChange(paint);
      paint();
      forHost();
      return { show: paint };
    },
  };
}
