import { el, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { req, text } from '../u8/net';
import { button, buttons, keyedList, note, numberCtl, reportBox, section, selectCtl, textField } from './kit';
import { bim, type Json } from './store';

const TABLE: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }];
const JSONF: FileKind[] = [{ name: 'Analytical model', extensions: ['json'] }];
const CODES: FileKind[] = [{ name: 'Shape code table', extensions: ['csv', 'json'] }];

function xy(s: string): number[] | null {
  const v = s.split(',').map((x) => Number(x.trim()));
  return v.length >= 2 && v.every((n) => Number.isFinite(n)) ? v.slice(0, 2) : null;
}

export function steelPanel(): DockPanel {
  return {
    id: 'bimsteel', label: 'Steel and rebar', icon: 'bim', order: 70,
    build(body) {
      body.classList.add('bim-panel');
      const mb = section('Members');
      const prof = selectCtl('Profile', []);
      const kind = selectCtl('Member', [['column', 'Column'], ['beam', 'Beam or rafter']]);
      const p0 = textField('At or start (x, y)', '0, 0');
      const p1 = textField('End (x, y) for a beam', '6000, 0');
      const z0 = numberCtl('Top at start or column height (mm)', 3000);
      const z1 = numberCtl('Top at end (mm)', 3000);
      const rot = numberCtl('Column rotation (deg)', 0);
      const mrep = reportBox(1);
      mb.body.append(prof.el, kind.el, p0.el, p1.el, z0.el, z1.el, rot.el, buttons(button('Add member', () => {
        const a = xy(p0.get()), b = xy(p1.get());
        if (!a || (kind.get() === 'beam' && !b)) { mrep.set([t('Give the points as x, y.')], true); return; }
        const storey = bim.storey || String(((bim.building?.storeys ?? []) as Json[])[0]?.id ?? 'L0');
        const bodyM: Json = kind.get() === 'column' ? { kind: 'column', storey, at: a, profile: prof.get(), height: z0.get() ?? 3000, rotation: rot.get() ?? 0 } : { kind: 'beam', storey, start: a, end: b, z: z0.get() ?? 3000, z2: z1.get() ?? z0.get() ?? 3000, profile: prof.get() };
        void bim.build<Json>('POST', 'elements', bodyM).then((r) => { if (r) mrep.set([`${(r.result as Json).id} ${t('added')}`]); });
      }, 'primary')), mrep.el);

      const cn = section('Connections');
      const ccol = textField('Column', '');
      const cbeam = textField('Beam (empty for a base plate)', '');
      const rows = numberCtl('Bolt rows', 2);
      const cols = numberCtl('Bolt columns', 2);
      const dia = numberCtl('Bolt diameter (mm)', 20);
      const pitch = numberCtl('Pitch (mm)', 100);
      const gauge = numberCtl('Gauge (mm)', 100);
      const crep = reportBox(2);
      const add = (): void => {
        const members = [ccol.get().trim(), cbeam.get().trim()].filter(Boolean);
        void bim.build<Json>('POST', 'steel/connections', { type: members.length === 1 ? 'baseplate' : 'endplate', members, bolts: { rows: rows.get(), cols: cols.get(), d: dia.get(), pitch: pitch.get(), gauge: gauge.get() } })
          .then((r) => { if (r) crep.set([`${(r.result as Json).id} ${t('added')}`]); });
      };
      const copy = (): void => {
        const id = bim.pick?.model === 'B' && bim.pick.guid.startsWith('CN') ? bim.pick.guid : '';
        if (!id) { crep.set([t('Pick a connection in the view first.')], true); return; }
        void bim.build<Json>('POST', 'steel/rule', { like: id }).then((r) => { if (r) { const res = r.result as Json; crep.set([`${(res.made as string[]).length} ${t('connections placed on')} ${res.joints} ${t('joints')}`]); } });
      };
      cn.body.append(note(t('Pick a column and a beam in the view to fill their ids, or type them.')).el, ccol.el, cbeam.el, rows.el, cols.el, dia.el, pitch.el, gauge.el,
        buttons(button('Add connection', add, 'primary'), button('Copy to similar joints', copy)), crep.el);

      const rb = section('Reinforcement');
      const slab = textField('Slab', '');
      const sp = numberCtl('Spacing (mm)', 200);
      const bd = numberCtl('Bar diameter (mm)', 12);
      const cov = numberCtl('Cover (mm)', 30);
      const lay = selectCtl('Layer', [['bottom', 'Bottom'], ['top', 'Top']]);
      const wrap = el('<div class="bim-table-wrap"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
      const heads = ['Mark', 'Size', 'No.', 'Length m', 'Shape', 'Total m', 'kg'];
      (wrap.querySelector('thead tr') as HTMLElement).replaceChildren(...heads.map((h) => { const th = el('<th></th>'); setText(th, t(h)); return th; }));
      const rrep = reportBox(4);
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
          if (missing.length) rrep.set([`${t('Imported')} ${r.name}. ${t('Not in the file, scheduled with its other code or the formCAD name')}: ${missing.join(', ')}`]);
        } catch (e) { rrep.set([text(e)], true); }
      });
      const renderRows = keyedList<Json>(wrap.querySelector('tbody') as HTMLElement, () => el('<tr><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr>'), (tr, r) => {
        const cells = [r.mark, `H${r.size}`, r.number, r.length_m, r.shape, r.total_m, r.mass_kg];
        cells.forEach((v, i) => setText(tr.children[i] as HTMLElement, String(v)));
      }, (r) => `${r.element}|${r.shape}|${r.length_m}`);
      let sched: Json | null = null;
      const loadSchedule = async (): Promise<void> => {
        if (!bim.docId) return;
        try {
          sched = await req<Json>('GET', `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/schedule`);
          renderRows((sched.rows ?? []) as Json[]);
          if (sched.shape_table) codes.set(String(sched.shape_table));
          const cover = (sched.cover ?? []) as Json[];
          rrep.set([`${t('Total')} ${sched.total_m} m · ${sched.mass_kg} kg (${t('model')} ${sched.model_total_m} m)`, cover.length ? `${cover.length} ${t('sets break the cover')}: ${cover.map((c) => c.element).join(', ')}` : t('Cover is kept everywhere.'), `${t('Stock length')} ${sched.stock_m} m, ${t('laps')} ${sched.lap}`, `${t('Shape codes')}: ${sched.shape_codes} (${t(String(sched.shape_codes_status))})`], cover.length > 0);
        } catch (e) { rrep.set([text(e)], true); }
      };
      const congest = (): void => {
        const c = (sched?.congestion ?? {}) as Json;
        bim.found = Object.entries(c).filter(([, v]) => (v as Json).level !== 'low').map(([k]) => k);
        bim.setTint('find');
      };
      rb.body.append(slab.el, sp.el, bd.el, cov.el, lay.el, buttons(button('Add mesh', () => void bim.build('POST', 'steel/mesh', { slab: slab.get(), spacing: sp.get(), diameter: bd.get(), cover: cov.get(), layer: lay.get() }).then(() => void loadSchedule()), 'primary')),
        codes.el, buttons(button('Import shape codes...', importCodes)), wrap, rrep.el, buttons(button('Show congestion', congest), button('Export schedule...', () => void pickPath('save', 'Export Bending Schedule', 'bending-schedule.xlsx', TABLE, 'Export').then(async (p) => {
          if (!p) return;
          const r = await req<Json>('POST', `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/schedule/export`, { path: p }).catch((e) => { rrep.set([text(e)], true); return null; });
          if (r) rrep.set([`${r.path} · ${r.rows} ${t('rows')}`]);
        }))));

      const fb = section('Fabrication and erection');
      const step = el<HTMLInputElement>('<input class="bim-range" type="range" min="0" max="0" step="1" value="0" aria-label="Erection step">');
      const stepNote = note('');
      step.addEventListener('input', () => { bim.upto = Number(step.value); stepNote.set(bim.upto ? `${t('Showing erection steps 1 to')} ${bim.upto}` : t('Showing everything')); bim.emit(); });
      const frep = reportBox(2);
      fb.body.append(buttons(button('Number erection order', () => void bim.build<Json>('POST', 'steel/sequence').then((r) => { if (r) { const n = ((r.result as Json).steps as Json[]).length; step.max = String(n); frep.set([`${n} ${t('steps')}`]); } }))), step, stepNote.el,
        buttons(button('Export NC1...', () => void pickPath('save', 'Export NC1 Files into a Folder', 'nc1', [], 'Export').then(async (p) => {
          if (!p) return;
          const r = await req<Json>('POST', `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/nc1`, { folder: p }).catch((e) => { frep.set([text(e)], true); return null; });
          if (r) frep.set([`${(r.files as string[]).length} ${t('NC1 files in')} ${r.folder}`]);
        }), 'primary'), button('Shop drawing of the picked member', () => {
          const id = bim.pick?.model === 'B' ? bim.pick.guid : '';
          if (!id) { frep.set([t('Pick a column or a beam first.')], true); return; }
          void bim.sheetCall<Json>('POST', 'views', { type: 'member', element: id }).then((v) => { if (v) void bim.sheetCall('POST', 'layout', { views: [(v.result as Json).id], paper: 'A3', name: `Shop drawing ${id}` }).then(() => frep.set([t('Added to the Sheets area.')])); });
        }), button('Analytical model...', () => void pickPath('save', 'Export Analytical Model', 'analytical.json', JSONF, 'Export').then(async (p) => {
          if (!p) return;
          const r = await req<Json>('POST', `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/analytical/export`, { path: p }).catch((e) => { frep.set([text(e)], true); return null; });
          if (r) frep.set([`${r.nodes} ${t('nodes')}, ${r.members} ${t('members')} · ${r.path}`]);
        }))), frep.el);

      const an = section('Structural analysis');
      const arep = reportBox(3);
      const base = selectCtl('Column bases', [['fixed', 'Fixed'], ['pinned', 'Pinned']]);
      const ends = selectCtl('Beam ends', [['fixed', 'Rigid'], ['pinned', 'Pinned']]);
      const cname = textField('Load case name', 'Dead');
      const ckind = selectCtl('Kind', [['dead', 'Dead'], ['live', 'Live'], ['snow', 'Snow'], ['wind', 'Wind'], ['other', 'Other']]);
      const cq = numberCtl('Floor load on every slab (kN/m2)', 0);
      const csw = el<HTMLLabelElement>('<label class="cv-field"><span></span><input type="checkbox" checked></label>');
      setText(csw.querySelector('span') as HTMLElement, t('Self-weight of members'));
      const show = selectCtl('Show results for', []);
      const atable = el('<div class="bim-table-wrap"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
      (atable.querySelector('thead tr') as HTMLElement).replaceChildren(...['Member', 'Ratio', 'M kNm', 'N kN', 'L / deflection'].map((h) => { const th = el('<th></th>'); setText(th, t(h)); return th; }));
      const arows = keyedList<Json>(atable.querySelector('tbody') as HTMLElement, () => el('<tr><td></td><td></td><td></td><td></td><td></td></tr>'), (tr, r) => {
        const cells = [String(r.member), Number(r.ratio).toFixed(2), String(r.M_kNm), String(r.N_kN), r.span_ratio ? String(r.span_ratio) : ''];
        cells.forEach((v, i) => setText(tr.children[i] as HTMLElement, v));
        tr.classList.toggle('is-over', Number(r.ratio) > 1);
      }, (r) => String(r.member));
      const scall = async (method: string, tail: string, body2?: unknown): Promise<Json | null> => {
        try { const r = await req<Json>(method, `/api/docs/${encodeURIComponent(bim.docId)}/structure${tail}`, body2); bim.schedule(0); return r; } catch (e) { arep.set([text(e)], true); return null; }
      };
      const loadResults = async (): Promise<void> => {
        if (!bim.docId || !bim.isBim()) return;
        const s = await scall('GET', '');
        if (!s) return;
        const solved = (s.solved ?? {}) as Record<string, Json>;
        const opts = [...((s.cases ?? []) as Json[]), ...((s.combos ?? []) as Json[])].filter((c) => solved[String(c.id)]);
        const sel = show.input as HTMLSelectElement;
        const sig = opts.map((c) => `${c.id}|${c.name}`).join(',');
        if (sel.dataset.sig !== sig) { const keep = sel.value; sel.dataset.sig = sig; sel.replaceChildren(...opts.map((c) => new Option(`${c.id} ${c.name}`, String(c.id)))); if (opts.some((c) => c.id === keep)) sel.value = keep; }
        const rid = sel.value || String(s.show || opts[opts.length - 1]?.id || '');
        if (!rid || !solved[rid]) { arows([]); arep.set([`${((s.cases ?? []) as Json[]).length} ${t('load cases')}, ${((s.combos ?? []) as Json[]).length} ${t('combinations')}`]); return; }
        const r = await scall('GET', `/results/${encodeURIComponent(rid)}?limit=12`);
        if (!r) return;
        arows((r.members ?? []) as Json[]);
        arep.set([`${t('Vertical load')} ${r.vertical_load_kN} kN · ${t('reactions')} ${r.vertical_reactions_kN} kN`, `${t('Largest joint movement')} ${r.max_displacement_mm} mm · ${t('member sag is in the table as span over deflection')}`]);
      };
      show.input.addEventListener('change', () => void scall('PUT', '/settings', { show: show.get() }).then(() => void loadResults()));
      an.body.append(note(t('Columns and beams with a profile become a frame; slabs carry floor loads to the beams under them. Ratio is the largest elastic stress over the material strength, not a code check.')).el,
        base.el, ends.el, buttons(button('Apply supports', () => void scall('PUT', '/settings', { base: base.get(), beam_ends: ends.get() }))),
        cname.el, ckind.el, cq.el, csw, buttons(button('Add load case', () => void scall('POST', '/cases', { name: cname.get(), kind: ckind.get(), self_weight: (csw.querySelector('input') as HTMLInputElement).checked,
          areas: (cq.get() ?? 0) > 0 ? [{ q: cq.get() }] : [] }).then(() => void loadResults())), button('Standard combinations', () => void scall('POST', '/combos/standard').then(() => void loadResults()))),
        buttons(button('Solve', () => void scall('POST', '/solve').then(() => void loadResults()), 'primary')), show.el, atable, arep.el);
      let resDoc = '';
      bim.onChange(() => { if (bim.docId !== resDoc) { resDoc = bim.docId; void loadResults(); } });

      body.append(mb.root, cn.root, rb.root, fb.root, an.root);
      void req<Json>('GET', '/api/steel/profiles').then((r) => {
        const sel = prof.input as HTMLSelectElement;
        sel.replaceChildren(...((r.profiles ?? []) as Json[]).map((p) => { const o = document.createElement('option'); o.value = String(p.name); o.textContent = `${p.name} · ${p.mass} kg/m`; return o; }));
        sel.value = 'HEA200';
      }).catch(() => undefined);
      let rev = '';
      const paint = (): void => {
        const steps = ((bim.building?.elements ?? []) as Json[]).filter((e) => e.seq).length;
        if (step.max !== String(steps)) step.max = String(steps);
        const r = String(bim.building?.rev ?? '');
        if (r !== rev) { rev = r; void loadTables().then(() => loadSchedule()); }
      };
      bim.onPick(() => {
        const g = bim.pick?.model === 'B' ? bim.pick.guid : '';
        if (!g) return;
        if (g.startsWith('C') && !g.startsWith('CN') && !g.startsWith('CW') && document.activeElement !== ccol.input) ccol.set(g);
        else if (g.startsWith('B') && document.activeElement !== cbeam.input) cbeam.set(g);
        else if (g.startsWith('S') && !g.startsWith('SP') && !g.startsWith('ST') && document.activeElement !== slab.input) slab.set(g);
      });
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
