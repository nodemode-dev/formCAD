import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { docUrl, req } from '../u8/net';
import { button, buttons, keyedList, lasts, note, reportBox, section, selectCtl, starts, subTabs, textField, tip } from './kit';
import { bim, type Json } from './store';
import { choices } from './systems-parts';
import { FILLS, LEGENDS, viewSections } from './views-more';

const PLANS = new Set(['plan', 'rcp', 'area']);
const PDF: FileKind[] = [{ name: 'PDF sheet set', extensions: ['pdf'] }];
const PAPERS: ReadonlyArray<readonly [string, string]> = [['A0', 'A0'], ['A1', 'A1'], ['A2', 'A2'], ['A3', 'A3'], ['ARCH D', 'ARCH D'], ['ANSI D', 'ANSI D']];
const TYPE_LABEL: Record<string, string> = { plan: 'Plan', section: 'Section', elevation: 'Elevation', axon: '3D view', schedule: 'Schedule', drawlist: 'Drawing list', legend: 'Legend', bars: 'Bar drawing' };
const FIELD_LABEL: Record<string, string> = { office: 'Office', client: 'Client', number: 'Project number', author: 'Drawn by', checker: 'Checked by', issue: 'Issue', status: 'Status' };

function row(): HTMLElement {
  return el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="bim-acts"></span></div>');
}

function mini(label: string, a: string): HTMLButtonElement {
  const b = el<HTMLButtonElement>('<button class="bim-mini" type="button"></button>');
  b.dataset.a = a;
  setText(b, t(label));
  return b;
}

export function sheetsPanel(): DockPanel {
  return {
    id: 'bimsheets', label: 'Sheets', icon: 'layers', order: 65,
    build(body) {
      body.classList.add('bim-panel');
      const set = section('Sheet set');
      const paper = selectCtl('Sheet size', PAPERS);
      starts(paper, 'A1');
      const info = note(t('Plans, a section, elevations, schedules and a drawing list, drawn from the model each time they are shown or published.'));
      const make = button('Make sheet set', () => {
        const has = ((bim.sheets?.sheets ?? []) as Json[]).length > 0 || ((bim.sheets?.views ?? []) as Json[]).length > 0;
        void bim.sheetCall('POST', 'auto', { paper: paper.get(), replace: has });
      }, 'primary');
      set.body.append(info.el, paper.el, buttons(make));

      const sh = section('Sheets');
      const slist = el('<div class="bim-list bim-sheets" role="list"></div>');
      const sname = textField('New sheet name', '');
      sh.body.append(slist, sname.el, buttons(button('Add sheet', () => void bim.sheetCall('POST', 'sheets', { name: sname.get() || 'Sheet', paper: paper.get() }).then((r) => { if (r) sname.set(''); })),
        button('Arrange this sheet', () => { if (bim.sheet) void bim.sheetCall('PATCH', `sheets/${encodeURIComponent(bim.sheet)}`, { arrange: true }); })));

      const rv = section('Revisions');
      const rlist = el('<div class="bim-list bim-revs" role="list"></div>');
      const rcode = textField('Letter', '');
      const rdate = textField('Date (year-month-day)', '');
      const rtext = textField('What changed', '');
      const rby = lasts(textField('Made by', ''));
      const issue = (every: boolean): void => {
        if (!bim.sheet) return;
        const revision: Json = { text: rtext.get(), by: rby.get() };
        if (rcode.get()) revision.code = rcode.get();
        if (rdate.get()) revision.date = rdate.get();
        void bim.sheetCall('PATCH', `sheets/${encodeURIComponent(bim.sheet)}`, { revision, ...(every ? { every: true } : {}) }).then((r) => { if (r) for (const f of [rcode, rdate, rtext]) f.set(''); });
      };
      rcode.input.placeholder = t('the next one');
      rdate.input.placeholder = t('today');
      rv.body.append(rlist, rtext.el, rby.el, rcode.el, rdate.el, buttons(button('Add to this sheet', () => issue(false), 'primary'), button('Add to every sheet', () => issue(true))), tip(t('The table stands above the title block. Draw the clouds with Revision cloud above the sheet.')));
      const renderRevs = keyedList<Json>(rlist, () => {
        const r = row();
        q(r, '.bim-acts').append(mini('Remove', 'del'));
        r.addEventListener('click', (e) => {
          const code = r.dataset.code ?? '';
          if ((e.target as Element).closest('[data-a="del"]')) { void bim.sheetCall('PATCH', `sheets/${encodeURIComponent(bim.sheet)}`, { revision_remove: code }); return; }
          rcode.set(code); rdate.set(r.dataset.date ?? ''); rtext.set(r.dataset.text ?? ''); rby.set(r.dataset.by ?? '');
        });
        return r;
      }, (r, v) => {
        Object.assign(r.dataset, { code: String(v.code), date: String(v.date), text: String(v.text), by: String(v.by) });
        setText(q(r, '.bim-name'), `${v.code}  ${v.text}`);
        setText(q(r, '.bim-meta'), [v.date, v.by, v.clouds ? `${v.clouds} ${t(v.clouds === 1 ? 'cloud' : 'clouds')}` : ''].filter(Boolean).join(' · '));
      }, (v) => String(v.code));
      const renderSheets = keyedList<Json>(slist, () => {
        const r = row();
        q(r, '.bim-acts').append(mini('Remove', 'del'));
        r.addEventListener('click', (e) => {
          const id = r.dataset.id ?? '';
          if ((e.target as Element).closest('[data-a="del"]')) void bim.sheetCall('DELETE', `sheets/${encodeURIComponent(id)}`);
          else bim.setSheet(id);
        });
        return r;
      }, (r, s) => {
        r.dataset.id = String(s.id);
        setText(q(r, '.bim-name'), `${s.number}  ${s.name}`);
        setText(q(r, '.bim-meta'), `${String(s.paper).split(' (')[0]} · ${(s.views as Json[]).length} ${t('views')}`);
        setClass(r, 'is-on', s.id === bim.sheet);
      }, (s) => String(s.id));

      const vw = section('Views');
      const vlist = el('<div class="bim-list bim-views" role="list"></div>');
      const vtype = selectCtl('Add a view', [['plan', 'Plan'], ['rcp', 'Ceiling plan'], ['area', 'Area plan'], ['section', 'Section'], ['elevation', 'Elevation'], ['axon', '3D view'], ['schedule', 'Schedule'], ['legend', 'Legend'], ['drawlist', 'Drawing list']]);
      const more = viewSections();
      const vfill = selectCtl('Rooms coloured', FILLS.slice(1));
      const vof = selectCtl('Legend of', LEGENDS);
      const vstorey = selectCtl('Storey', []);
      const vside = selectCtl('Looking from', [['south', 'South'], ['north', 'North'], ['east', 'East'], ['west', 'West']]);
      const vsched = selectCtl('Schedule of', [['door', 'Doors'], ['window', 'Windows'], ['space', 'Spaces']]);
      const vline = textField('Section line (x,y; x,y)', '');
      const vscale = selectCtl('Scale', [['50', '1:50'], ['100', '1:100'], ['200', '1:200'], ['500', '1:500']]);
      starts(vscale, '100');
      const vdetail = selectCtl('Detail', [['auto', 'By scale'], ['coarse', 'Coarse'], ['medium', 'Medium'], ['fine', 'Fine']]);
      const vreno = selectCtl('Renovation', [['all', 'All, demolished dashed'], ['existing', 'Existing state'], ['proposed', 'Proposed state']]);
      const vphase = selectCtl('Phase', [['', 'The one worked in']]);
      const vkeep = selectCtl('Show of the phase', [['', 'As in the model'], ['all', 'Everything'], ['complete', 'The finished state'], ['before', 'The state before'], ['changes', 'Only what changes']]);
      const paintPhases = (): void => choices(vphase.input as HTMLSelectElement, [['', t('The one worked in')], ...(((bim.building?.phases as Json | undefined)?.list ?? []) as Json[]).map((x) => [String(x.id), String(x.name)] as const)]);
      bim.onChange(paintPhases);
      paintPhases();
      const DRAWN = new Set([...PLANS, 'section', 'elevation', 'axon']);
      const showFields = (): void => {
        const k = vtype.get();
        setClass(vstorey.el, 'is-gone', !PLANS.has(k));
        setClass(vfill.el, 'is-gone', k !== 'area');
        setClass(vof.el, 'is-gone', k !== 'legend');
        setClass(vside.el, 'is-gone', k !== 'elevation');
        setClass(vsched.el, 'is-gone', k !== 'schedule');
        setClass(vline.el, 'is-gone', k !== 'section');
        for (const c of [vphase, vkeep]) setClass(c.el, 'is-gone', !DRAWN.has(k));
      };
      vtype.input.addEventListener('change', showFields);
      const addView = (): void => {
        const k = vtype.get();
        const b: Json = { type: k, scale: Number(vscale.get()), detail: vdetail.get(), renovation: vreno.get(), ...(DRAWN.has(k) ? { phase: vphase.get(), phase_filter: vkeep.get() } : {}) };
        if (PLANS.has(k)) { b.type = 'plan'; b.storey = vstorey.get(); }
        if (k === 'rcp') { b.look = 'up'; b.cut = 1500; b.dims = false; }
        if (k === 'area') { b.fill = vfill.get(); b.dims = false; }
        if (k === 'legend') b.of = vof.get();
        if (k === 'elevation') b.side = vside.get();
        if (k === 'schedule') b.schedule = vsched.get();
        if (k === 'section') {
          const p = vline.get().split(';').map((x) => x.split(',').map((v) => Number(v.trim())));
          if (p.length < 2 || p.some((x) => x.length < 2 || x.some((v) => !Number.isFinite(v)))) { rep.set([t('Give the section line as two points, x,y; x,y.')], true); return; }
          b.p0 = p[0]; b.p1 = p[1];
        }
        void bim.sheetCall<Json>('POST', 'views', b).then(async (r) => {
          if (!r) return;
          const url = docUrl(bim.docId, 'sheets/'), view = String(r.result.id);
          const old = ((bim.sheets?.sheets ?? []) as Json[]).find((s) => s.id === bim.sheet);
          try {
            if (!old) throw new Error('');
            await req('POST', `${url}sheets/${encodeURIComponent(bim.sheet)}/place`, { view });
            rep.set([`${t('Placed on')} ${old.number}`]);
          } catch (e) {
            const made = await bim.sheetCall<Json>('POST', 'layout', { views: [view], paper: old ? String(old.paper) : paper.get() });
            const s = ((made?.result ?? []) as Json[])[0];
            if (!s) { rep.set([e instanceof Error ? e.message : ''], true); return; }
            bim.setSheet(String(s.id));
            rep.set([`${t('Placed on a new sheet')}: ${s.number}`, ...(old ? [`${old.number} ${t('had no room for it.')}`] : [])]);
          }
          bim.schedule(0);
        });
      };
      const rep = reportBox(2);
      const slot = el('<div class="bim-slot"></div>');
      slot.append(vstorey.el, vfill.el, vof.el, vside.el, vsched.el, vline.el);
      slot.classList.add('is-tall');
      vw.body.append(vlist, vtype.el, slot, vscale.el, vdetail.el, vreno.el, vphase.el, vkeep.el, buttons(button('Add view to this sheet', addView, 'primary')), rep.el);
      const renderViews = keyedList<Json>(vlist, () => {
        const r = row();
        q(r, '.bim-acts').append(mini('Place', 'place'), mini('Take off', 'off'), mini('Remove', 'del'));
        r.addEventListener('click', (e) => {
          const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a;
          const id = r.dataset.id ?? '';
          const sid = encodeURIComponent(bim.sheet);
          if (a === 'place' && bim.sheet) void bim.sheetCall('POST', `sheets/${sid}/place`, { view: id });
          else if (a === 'off' && bim.sheet) void bim.sheetCall('POST', `sheets/${sid}/unplace`, { view: id });
          else if (a === 'del') void bim.sheetCall('DELETE', `views/${encodeURIComponent(id)}`);
          else { more.pick(id); for (const x of vlist.children) setClass(x as HTMLElement, 'is-picked', x === r); }
        });
        return r;
      }, (r, v) => {
        setClass(r, 'is-picked', v.id === more.picked());
        r.dataset.id = String(v.id);
        const on = ((bim.sheets?.sheets ?? []) as Json[]).find((s) => s.id === bim.sheet);
        const placed = !!on && (on.views as Json[]).some((p) => p.view === v.id);
        setText(q(r, '.bim-name'), String(v.name));
        setText(q(r, '.bim-meta'), `${t(TYPE_LABEL[String(v.type)] ?? String(v.type))}${v.type === 'schedule' || v.type === 'drawlist' ? '' : ` · 1:${v.scale}`}`);
        setClass(r, 'is-on', placed);
        (q<HTMLButtonElement>(r, '[data-a="place"]')).disabled = placed || !bim.sheet;
        (q<HTMLButtonElement>(r, '[data-a="off"]')).disabled = !placed;
      }, (v) => String(v.id));

      const tb = section('Title block');
      const fields = new Map<string, ReturnType<typeof textField>>();
      for (const k of Object.keys(FIELD_LABEL)) {
        const f = textField(FIELD_LABEL[k], '');
        f.input.addEventListener('change', () => void bim.sheetCall('PUT', 'titles', { [k]: f.get() }));
        fields.set(k, f);
        tb.body.append(f.el);
      }

      const ov = section('Graphic overrides');
      const okind = selectCtl('Elements', [['', 'Any kind'], ['wall', 'Walls'], ['slab', 'Slabs'], ['column', 'Columns'], ['door', 'Doors'], ['window', 'Windows'], ['stair', 'Stairs'], ['object', 'Objects']]);
      const ostatus = selectCtl('With status', [['', 'Any status'], ['new', 'New'], ['existing', 'Existing'], ['demolish', 'Demolished']]);
      const ocolour = selectCtl('Draw in', [['1', 'Red'], ['3', 'Green'], ['5', 'Blue'], ['8', 'Grey'], ['hide', 'Hidden']]);
      const olist = reportBox(4);
      const addRule = (): void => {
        const rules = [...((bim.sheets?.rules ?? []) as Json[])];
        const r: Json = {};
        if (okind.get()) r.kind = okind.get();
        if (ostatus.get()) r.status = ostatus.get();
        if (ocolour.get() === 'hide') r.hide = true; else r.color = Number(ocolour.get());
        if (!r.kind && !r.status) { olist.set([t('Pick a kind or a status for the rule to match.')], true); return; }
        rules.push(r);
        void bim.sheetCall('PUT', 'rules', { rules });
      };
      ov.body.append(okind.el, ostatus.el, ocolour.el, buttons(button('Add rule', addRule), button('Clear rules', () => void bim.sheetCall('PUT', 'rules', { rules: [] }))), olist.el);

      const pub = section('Publish');
      const pfmt = selectCtl('Format', [['pdf', 'PDF, one file'], ['dxf', 'DXF, one file per sheet'], ['dwg', 'DWG, one file per sheet']]);
      const prep = reportBox(3);
      const publish = async (): Promise<void> => {
        const fmt = pfmt.get();
        const p = fmt === 'pdf' ? await pickPath('save', 'Publish Sheets', 'sheets.pdf', PDF, 'Publish') : await pickPath('save', 'Publish Sheets into a Folder', 'sheets', [], 'Publish');
        if (!p) return;
        prep.set([t('Publishing...')]);
        const r = await bim.sheetCall<Json>('POST', 'publish', { format: fmt, path: p });
        if (!r) { prep.set([t('Nothing was published. See the message above.')], true); return; }
        const failed = (r.failed ?? []) as Json[];
        prep.set([`${r.sheets} ${t('sheets')} · ${(r.files as string[]).length} ${t('files')}`, ...(r.files as string[]).slice(0, 1), ...failed.slice(0, 1).map((f) => `${f.sheet}: ${f.error}`)], failed.length > 0);
      };
      pub.body.append(pfmt.el, buttons(button('Publish...', () => void publish(), 'primary')), prep.el);

      subTabs(body, [['set', 'Sheets', [set.root, sh.root, pub.root]], ['views', 'Views', [vw.root, more.roots[0]]], ['notes', 'Notes', more.roots.slice(1)], ['revs', 'Revisions', [rv.root]], ['title', 'Title block', [tb.root, ov.root]]], 'formCAD.p16.sheetTab');
      let storeySig = '';
      const paint = (): void => {
        const s = bim.sheets;
        renderSheets((s?.sheets ?? []) as Json[]);
        const at = ((s?.sheets ?? []) as Json[]).find((x) => x.id === bim.sheet);
        renderRevs([...((at?.revisions ?? []) as Json[])].reverse().map((x) => ({ ...x, clouds: ((at?.clouds ?? []) as Json[]).filter((c) => c.rev === x.code).length })));
        renderViews((s?.views ?? []) as Json[]);
        more.paint();
        const storeys = (bim.building?.storeys ?? []) as Json[];
        const sig = storeys.map((x) => `${x.id}|${x.name}`).join(',');
        if (sig !== storeySig) {
          storeySig = sig;
          const sel = vstorey.input as HTMLSelectElement;
          const keep = sel.value;
          sel.replaceChildren(...storeys.map((x) => { const o = document.createElement('option'); o.value = String(x.id); o.textContent = String(x.name); return o; }));
          if (storeys.some((x) => x.id === keep)) sel.value = keep;
        }
        const titles = (s?.titles ?? {}) as Json;
        for (const [k, f] of fields) if (document.activeElement !== f.input && f.get() !== String(titles[k] ?? '')) f.set(String(titles[k] ?? ''));
        const rules = (s?.rules ?? []) as Json[];
        olist.set(rules.length ? rules.map((r) => `${r.kind ?? t('any')} · ${r.status ?? t('any')} → ${r.hide ? t('hidden') : `${t('colour')} ${r.color}`}`) : [t('No overrides.')]);
        setText(make, t(((s?.sheets ?? []) as Json[]).length ? 'Make the sheet set again' : 'Make sheet set'));
      };
      showFields();
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
