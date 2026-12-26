import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { req, text } from '../u8/net';
import { button, buttons, checkCtl, emptyWord, IDS, keyedList, lasts, note, portions, reportBox, section, selectCtl, stacked, textField } from './kit';
import { lines } from './site-panel';
import { bimStage } from './stage';
import { roomsPart } from './rooms-part';
import { bim, type Json } from './store';

const XLSX: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }];
const TABLE: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }];

export function dataPanel(): DockPanel {
  return {
    id: 'bimdata', label: 'Building data', icon: 'checklist', order: 66,
    build(body) {
      body.classList.add('bim-panel');

      const fd = section('Find');
      const ask = stacked(textField('Say what to look for', ''));
      ask.input.placeholder = t('doors wider than 900 on level 0');
      const said = note('');
      const flist = emptyWord(el('<div class="bim-list bim-found" role="list"></div>'), t('Elements that are found show here and light up in the view.'));
      const find = async (): Promise<void> => {
        const r = await bim.build<Json>('POST', 'find', { text: ask.get() });
        if (!r) return;
        said.set(`${r.count} ${t('found')}: ${r.understood}`);
        bim.setTint('find', r.ids as string[]);
      };
      ask.input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); void find(); } });
      fd.body.append(ask.el, buttons(button('Find and light up', () => void find(), 'primary'), button('Clear', () => { said.set(''); bim.setTint('', []); })), said.el, flist);
      const renderFound = portions<string>(flist, keyedList<string>(flist, () => {
        const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span></div>');
        r.addEventListener('click', () => {
          const id = r.dataset.id ?? '';
          const part = bimStageParts().find((x) => x.guid === id);
          if (part) bim.setPick({ model: 'B', id: part.id, guid: id, cls: part.cls });
        });
        return r;
      }, (r, id) => {
        r.dataset.id = id;
        const e = bim.element(id);
        setText(q(r, '.bim-name'), id);
        setText(q(r, '.bim-meta'), e ? `${e.kind} · ${e.name ?? ''}` : '');
        setClass(r, 'is-on', bim.pick?.guid === id);
      }, (id) => id));

      const sc = section('Schedules');
      const kind = selectCtl('Schedule', [['door', 'Doors'], ['window', 'Windows'], ['space', 'Spaces'], ['wall', 'Walls'], ['element', 'All elements']]);
      const wrap = emptyWord(el('<div class="bim-table-wrap bim-cards"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>'), t('The model has none of these yet.'));
      const headRow = q(wrap, 'thead tr');
      const tbody = q(wrap, 'tbody');
      let cols: Json[] = [];
      let colSig = '';
      const renderRows = portions<Json>(wrap, keyedList<Json>(tbody, () => el('<tr></tr>'), (tr, row) => {
        tr.dataset.id = String(row.id);
        while (tr.children.length < cols.length) tr.appendChild(el('<td></td>'));
        while (tr.children.length > cols.length) tr.lastElementChild?.remove();
        cols.forEach((c, i) => {
          const td = tr.children[i] as HTMLElement;
          const head = i ? t(String(c.label)) : '';
          if (td.dataset.h !== head) td.dataset.h = head;
          const v = row.cells[i];
          if (c.editable) {
            let inp = td.querySelector<HTMLInputElement>('input');
            if (!inp) {
              td.replaceChildren();
              inp = el<HTMLInputElement>('<input class="bim-cell" type="text" spellcheck="false" autocomplete="off">');
              inp.dataset.key = String(c.key);
              inp.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); inp?.blur(); } });
              inp.addEventListener('change', () => void bim.build('PATCH', kind.get().startsWith('SC') ? `designer/${encodeURIComponent(kind.get())}` : `schedules/${encodeURIComponent(kind.get())}`,
                { id: tr.dataset.id, key: inp?.dataset.key, value: inp?.value }).then(() => void loadSchedule()));
              td.appendChild(inp);
            }
            const s = v === null || v === undefined ? '' : String(v);
            if (document.activeElement !== inp && inp.value !== s) inp.value = s;
          } else {
            if (td.firstElementChild) td.replaceChildren();
            setText(td, v === null || v === undefined ? '' : String(v));
          }
        });
      }, (row) => String(row.id)));
      bim.onSwitch(() => renderRows([]));
      let schedSeq = 0;
      const loadSchedule = async (): Promise<void> => {
        if (!bim.docId) return;
        const seq = ++schedSeq;
        try {
          const own = kind.get().startsWith('SC');
          const r = await req<Json>('GET', `/api/docs/${encodeURIComponent(bim.docId)}/building/${own ? 'designer' : 'schedules'}/${encodeURIComponent(kind.get())}`);
          if (seq !== schedSeq) return;
          if (own) {
            const n = cols.length;
            r.rows = ((r.table ?? []) as Json[]).map((x, i) => x.type === 'row' ? { id: x.id, cells: x.text } : { id: `${x.type}-${i}`, cells: x.type === 'group' ? [x.label, ...Array(Math.max(0, n - 1)).fill('')] : [x.type === 'total' ? t('Total') : `${t('Subtotal')} ${x.label}`, ...(x.text as string[]).slice(1)] });
          }
          cols = r.columns as Json[];
          const sig = cols.map((c) => c.key).join(',');
          if (sig !== colSig) {
            colSig = sig;
            renderRows([]);
            headRow.replaceChildren(...cols.map((c) => { const th = el('<th></th>'); setText(th, t(String(c.label))); return th; }));
          }
          renderRows(r.rows as Json[]);
          const n = (r.rows as Json[]).length;
          srep.set([`${n} ${t(n === 1 ? 'row' : 'rows')}`]);
        } catch (e) { srep.set([text(e)], true); }
      };
      kind.input.addEventListener('change', () => void loadSchedule());
      const srep = reportBox(1);
      sc.body.append(kind.el, wrap, srep.el, buttons(button('Export...', () => void pickPath('save', 'Export Schedule', `${kind.get()}-schedule.xlsx`, TABLE, 'Export').then(async (p) => {
        if (!p) return;
        const r = await bim.build<Json>('POST', `${kind.get().startsWith('SC') ? 'designer' : 'schedules'}/${encodeURIComponent(kind.get())}/export`, { path: p });
        if (r) srep.set([`${r.path} · ${r.rows} ${t('rows')}`]);
      })), button('Place on a sheet', () => void bim.sheetCall<Json>('POST', 'views', { type: 'schedule', schedule: kind.get() }).then((v) => {
        if (v) void bim.sheetCall('POST', 'layout', { views: [(v.result as Json).id], paper: 'A3', name: t('Schedules') }).then(() => srep.set([t('Added to the Sheets area; it follows the model.')]));
      }))));
      const loadKinds = async (pick = ''): Promise<void> => {
        if (!bim.docId || !bim.isBim()) return;
        const r = await req<Json>('GET', `/api/docs/${encodeURIComponent(bim.docId)}/building/designer`).catch(() => null);
        if (!r) return;
        const sel = kind.input as HTMLSelectElement;
        const own = (r.schedules ?? []) as Json[];
        const sig = own.map((s) => `${s.id}|${s.name}`).join(',');
        if (sel.dataset.sig === sig && !pick) return;
        sel.dataset.sig = sig;
        const keep = pick || sel.value;
        for (const o of Array.from(sel.options)) if (o.value.startsWith('SC')) o.remove();
        for (const s of own) sel.appendChild(new Option(String(s.name), String(s.id)));
        if (Array.from(sel.options).some((o) => o.value === keep)) sel.value = keep;
        if (pick) void loadSchedule();
      };

      const dz = section('Schedule designer');
      const dname = textField('Name', 'New schedule');
      const dsrc = selectCtl('Lists', [['wall', 'Walls'], ['door', 'Doors'], ['window', 'Windows'], ['space', 'Spaces'], ['slab', 'Slabs'], ['roof', 'Roofs'], ['column', 'Columns'], ['beam', 'Beams'], ['stair', 'Stairs'],
        ['railing', 'Railings'], ['curtain', 'Curtain walls'], ['object', 'Objects'], ['rebar', 'Reinforcement'], ['steel', 'Steel members'], ['element', 'All elements'], ['systems_run', 'Ducts and pipes'],
        ['systems_equipment', 'Equipment'], ['systems_fitting', 'Duct and pipe fittings'], ['circuit', 'Circuits'], ['panel', 'Electrical panels'], ['type', 'Element types'], ['zone', 'Zones'], ['ceiling', 'Ceilings'], ['opening', 'Openings'], ['site_structure', 'Site structures'], ['site_pipe', 'Site pipes'], ['site_pad', 'Grading pads'], ['punch', 'Punch items']]);
      const dlink = selectCtl('Linked IFC models', [['without', 'Leave out'], ['with', 'Together with the building'], ['only', 'Only linked models']]);
      const dfields = lines('Fields, one per line: key | label | total (sum, count, avg, min, max) | decimals', 'id\nstorey\nlength_m | Length m | sum | 2', 4);
      const dcalc = lines('Calculated fields, one per line: name = formula', '', 2);
      const dfilt = lines('Filters, one per line: key op value (=, !=, <, <=, >, >=, contains, empty, not empty)', '', 2);
      const dgroup = textField('Group by', '');
      const dsort = textField('Sort by (key, or key desc)', '');
      const drep = reportBox(2);
      const parse = (): Json => ({
        name: dname.get(), source: dsrc.get(), linked: dlink.get(),
        fields: dfields.get().split('\n').map((l) => l.split('|').map((x) => x.trim())).filter((p) => p[0]).map(([key, label, total, dec]) => ({ key, label: label || key, total: total || 'none', decimals: dec === undefined || dec === '' ? null : Number(dec) })),
        calc: dcalc.get().split('\n').map((l) => l.split('=')).filter((p) => p.length >= 2 && p[0].trim()).map(([k, ...rest]) => ({ key: k.trim(), expr: rest.join('=').trim() })),
        filters: dfilt.get().split('\n').map((l) => l.trim()).filter(Boolean).map((l) => { const m = /^(\S+)\s+(not empty|empty|contains|!=|<=|>=|=|<|>)\s*(.*)$/.exec(l); return m ? { key: m[1], op: m[2], value: m[3] } : { key: l, op: 'not empty', value: '' }; }),
        group_by: dgroup.get().trim(), sort: dsort.get().trim() ? [{ key: dsort.get().trim().split(/\s+/)[0], desc: /\sdesc$/i.test(dsort.get().trim()) }] : [],
      });
      dz.body.append(dname.el, dsrc.el, dlink.el, dfields.el, dcalc.el, dfilt.el, dgroup.el, dsort.el,
        buttons(button('Preview', () => void req<Json>('POST', `/api/docs/${encodeURIComponent(bim.docId)}/building/designer/preview`, parse()).then((r) => {
          drep.set([`${r.count} ${t('rows')}`, `${t('Fields you can use')}: ${((r.available ?? []) as string[]).slice(0, 40).join(', ')}`]);
        }).catch((e) => drep.set([text(e)], true))), button('Save schedule', () => void bim.build<Json>('POST', 'designer', parse()).then((r) => { if (r) { drep.set([`${t('Saved as')} ${(r.result as Json).id}`]); void loadKinds(String((r.result as Json).id)); } }), 'primary')), drep.el);
      let kindDoc = '';
      bim.onChange(() => { if (bim.docId !== kindDoc) { kindDoc = bim.docId; void loadKinds(); } });

      const ex = section('Expressions and history');
      const eid = textField('Element', '');
      const ename = textField('Property name', 'Area');
      const eform = textField('Formula', 'width*height/1e6');
      const erep = reportBox(4);
      ex.body.append(note(t('A formula uses the element\'s own numbers, such as width, height, thickness, length, area and volume.')).el, eid.el, ename.el, eform.el,
        buttons(button('Set expression', () => void bim.build<Json>('POST', 'expressions', { id: eid.get() || bim.pick?.guid, name: ename.get(), formula: eform.get() }).then((r) => { if (r) erep.set(Object.entries((r.result as Json).values as Json).map(([k, v]) => `${k} = ${v}`)); })),
          button('Show history', () => void bim.build<Json>('GET', `elements/${encodeURIComponent(eid.get() || bim.pick?.guid || '')}/history`).then((r) => {
            const hist = ((r?.history ?? []) as Json[]).slice(-4).reverse();
            erep.set(hist.length ? hist.map((x) => `${String(x.when).slice(0, 16).replace('T', ' ')} ${x.prop}: ${x.old ?? ''} → ${x.new} (${x.source})`) : [t('No recorded changes.')]);
          }))), erep.el);

      const at = section('Shared attributes');
      const aname = textField('Attribute', '');
      const apset = textField('Property set', 'Office_Common');
      const atype = selectCtl('Type', [['text', 'Text'], ['number', 'Number'], ['bool', 'Yes or no']]);
      const akind = selectCtl('For', [['', 'Every element'], ['wall', 'Walls'], ['door', 'Doors'], ['window', 'Windows'], ['space', 'Spaces'], ['slab', 'Slabs']]);
      const arep = reportBox(3);
      const loadDefs = async (): Promise<Json[]> => ((await req<Json>('GET', '/api/attributes')).definitions ?? []) as Json[];
      const showDefs = async (): Promise<void> => { try { const d = await loadDefs(); arep.set(d.length ? d.slice(-3).map((x) => `${x.pset}.${x.name} · ${x.type}${(x.kinds as string[]).length ? ` · ${(x.kinds as string[]).join(', ')}` : ''}`) : [t('No shared attributes yet. They are kept for every project.')]); } catch (e) { arep.set([text(e)], true); } };
      at.body.append(aname.el, apset.el, atype.el, akind.el, buttons(
        button('Add to the list', () => void (async () => {
          try {
            const d = await loadDefs();
            await req('PUT', '/api/attributes', { definitions: [...d, { name: aname.get(), pset: apset.get(), type: atype.get(), kinds: akind.get() ? [akind.get()] : [] }] });
            aname.set('');
            await showDefs();
          } catch (e) { arep.set([text(e)], true); }
        })()),
        button('Apply to this project', () => void bim.build<Json>('POST', 'attributes/apply').then((r) => { if (r) arep.set([`${(r.result as Json).added} ${t('values added')}`]); })),
      ), arep.el);

      const hd = section('Handover');
      const hrep = reportBox(2);
      const checkIds = async (): Promise<void> => {
        const p = await pickPath('open', 'Choose IDS', '', IDS, 'Choose');
        if (!p) return;
        hrep.set([t('Checking...')]);
        const r = await bim.docCall<Json>('POST', 'building/ids-check', { ids_path: p });
        if (!r) { hrep.set([t('The check did not run. See the message above.')], true); return; }
        const failed = new Set<string>(), said: string[] = [];
        for (const s of (r.specifications ?? []) as Json[]) {
          if (s.status === false) said.push(`${t('fail')} · ${s.name}: ${s.passed}/${s.applicable}`);
          for (const n of (s.requirements ?? []) as Json[]) for (const row of (n.failed ?? []) as Json[]) if (row.element) failed.add(String(row.element));
        }
        hrep.set(said.length ? [...said, ...(failed.size ? [`${t('Elements that fail')}: ${[...failed].slice(0, 20).join(', ')}${failed.size > 20 ? ` +${failed.size - 20}` : ''}`] : [])] : [t('The building meets the IDS file.')], said.length > 0);
      };
      const bsddOn = lasts(checkCtl('Look up bSDD classes online', false, () => void req('PUT', '/api/bsdd', { enabled: bsddOn.get() }).catch((e) => hrep.set([text(e)], true))));
      const bq = textField('bSDD search', '');
      const blist = reportBox(5);
      hd.body.append(buttons(button('Export COBie...', () => void pickPath('save', 'Export COBie', 'cobie.xlsx', XLSX, 'Export').then(async (p) => {
        if (!p) return;
        const r = await bim.build<Json>('POST', 'cobie', { path: p });
        if (r) hrep.set([String(r.path), `${r.floors} ${t('floors')} · ${r.spaces} ${t('spaces')} · ${r.zones} ${t('zones')} · ${r.components} ${t('components')} · ${r.systems} ${t('systems')}`]);
      }), 'primary'), button('Check IDS...', () => void checkIds())), hrep.el, note(t('bSDD lookups send the search text to buildingSMART; they are off until you turn them on.')).el, bsddOn.el, bq.el,
      buttons(button('Search bSDD', () => void (async () => {
        try {
          const ifc = bim.pick ? bim.pick.cls : '';
          const r = await req<Json>('GET', `/api/bsdd/search?q=${encodeURIComponent(bq.get())}${ifc ? `&ifc=${encodeURIComponent(ifc)}` : ''}`);
          const rows = (r.classes ?? []) as Json[];
          blist.set(rows.length ? rows.slice(0, 5).map((c) => `${c.code || c.name} · ${c.name} · ${c.dictionary}`) : [t('Nothing found.')]);
        } catch (e) { blist.set([text(e)], true); }
      })())), blist.el);
      void req<Json>('GET', '/api/bsdd').then((s) => bsddOn.set(!!s.enabled)).catch(() => undefined);

      const rooms = roomsPart();
      body.append(fd.root, sc.root, dz.root, rooms.root, ex.root, at.root, hd.root);
      let rev = '';
      const paint = (): void => {
        rooms.paint();
        renderFound(bim.tintSource === 'find' ? bim.found : []);
        const r = `${bim.docId}|${bim.building?.rev ?? ''}`;
        if (r !== rev && bim.building) { rev = r; void loadSchedule(); }
      };
      void showDefs();
      bim.onChange(paint);
      bim.onPick(() => { if (bim.pick && document.activeElement !== eid.input) eid.set(bim.pick.guid); paint(); });
      paint();
      return { show: paint };
    },
  };
}

function bimStageParts(): Array<{ id: number; guid: string; cls: string }> {
  return bimStage.layer?.parts.get('B')?.elements ?? [];
}
