import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { req, text } from '../u8/net';
import { button, buttons, checkCtl, keyedList, note, reportBox, section, selectCtl, textField } from './kit';
import { bimStage } from './stage';
import { bim, type Json } from './store';

const XLSX: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }];
const TABLE: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }];

export function dataPanel(): DockPanel {
  return {
    id: 'bimdata', label: 'Building data', icon: 'checklist', order: 66,
    build(body) {
      body.classList.add('bim-panel');

      const fd = section('Find');
      const ask = textField('Find', '');
      ask.input.placeholder = t('doors wider than 900 on level 0');
      const said = note('');
      const flist = el('<div class="bim-list bim-found" role="list"></div>');
      const find = async (): Promise<void> => {
        const r = await bim.build<Json>('POST', 'find', { text: ask.get() });
        if (!r) return;
        said.set(`${r.count} ${t('found')}: ${r.understood}`);
        bim.setTint('find', r.ids as string[]);
      };
      ask.input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); void find(); } });
      fd.body.append(ask.el, buttons(button('Find and light up', () => void find(), 'primary'), button('Clear', () => { said.set(''); bim.setTint('', []); })), said.el, flist);
      const renderFound = keyedList<string>(flist, () => {
        const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span></div>');
        r.addEventListener('click', () => {
          const id = r.dataset.id ?? '';
          const part = bimStageParts().find((x) => x.guid === id);
          if (part) bim.setPick({ model: 'B', id: part.id, guid: id, cls: part.cls });
        });
        return r;
      }, (r, id) => {
        r.dataset.id = id;
        const e = ((bim.building?.elements ?? []) as Json[]).find((x) => x.id === id);
        setText(q(r, '.bim-name'), id);
        setText(q(r, '.bim-meta'), e ? `${e.kind} · ${e.name ?? ''}` : '');
        setClass(r, 'is-on', bim.pick?.guid === id);
      }, (id) => id);

      const sc = section('Schedules');
      const kind = selectCtl('Schedule', [['door', 'Doors'], ['window', 'Windows'], ['space', 'Spaces'], ['wall', 'Walls'], ['element', 'All elements']]);
      const wrap = el('<div class="bim-table-wrap"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
      const headRow = q(wrap, 'thead tr');
      const tbody = q(wrap, 'tbody');
      let cols: Json[] = [];
      let colSig = '';
      const renderRows = keyedList<Json>(tbody, () => el('<tr></tr>'), (tr, row) => {
        tr.dataset.id = String(row.id);
        while (tr.children.length < cols.length) tr.appendChild(el('<td></td>'));
        while (tr.children.length > cols.length) tr.lastElementChild?.remove();
        cols.forEach((c, i) => {
          const td = tr.children[i] as HTMLElement;
          const v = row.cells[i];
          if (c.editable) {
            let inp = td.querySelector<HTMLInputElement>('input');
            if (!inp) {
              td.replaceChildren();
              inp = el<HTMLInputElement>('<input class="bim-cell" type="text" spellcheck="false" autocomplete="off">');
              inp.dataset.key = String(c.key);
              inp.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); inp?.blur(); } });
              inp.addEventListener('change', () => void bim.build('PATCH', `schedules/${encodeURIComponent(kind.get())}`, { id: tr.dataset.id, key: inp?.dataset.key, value: inp?.value }).then(() => void loadSchedule()));
              td.appendChild(inp);
            }
            const s = v === null || v === undefined ? '' : String(v);
            if (document.activeElement !== inp && inp.value !== s) inp.value = s;
          } else {
            if (td.firstElementChild) td.replaceChildren();
            setText(td, v === null || v === undefined ? '' : String(v));
          }
        });
      }, (row) => String(row.id));
      let schedSeq = 0;
      const loadSchedule = async (): Promise<void> => {
        if (!bim.docId) return;
        const seq = ++schedSeq;
        try {
          const r = await req<Json>('GET', `/api/docs/${encodeURIComponent(bim.docId)}/building/schedules/${encodeURIComponent(kind.get())}`);
          if (seq !== schedSeq) return;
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
        const r = await bim.build<Json>('POST', `schedules/${encodeURIComponent(kind.get())}/export`, { path: p });
        if (r) srep.set([`${r.path} · ${r.rows} ${t('rows')}`]);
      }))));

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
      const bsddOn = checkCtl('Look up bSDD classes online', false, () => void req('PUT', '/api/bsdd', { enabled: bsddOn.get() }).catch((e) => hrep.set([text(e)], true)));
      const bq = textField('bSDD search', '');
      const blist = reportBox(5);
      hd.body.append(buttons(button('Export COBie...', () => void pickPath('save', 'Export COBie', 'cobie.xlsx', XLSX, 'Export').then(async (p) => {
        if (!p) return;
        const r = await bim.build<Json>('POST', 'cobie', { path: p });
        if (r) hrep.set([String(r.path), `${r.floors} ${t('floors')} · ${r.spaces} ${t('spaces')} · ${r.components} ${t('components')}`]);
      }), 'primary')), hrep.el, note(t('bSDD lookups send the search text to buildingSMART; they are off until you turn them on.')).el, bsddOn.el, bq.el,
      buttons(button('Search bSDD', () => void (async () => {
        try {
          const ifc = bim.pick ? bim.pick.cls : '';
          const r = await req<Json>('GET', `/api/bsdd/search?q=${encodeURIComponent(bq.get())}${ifc ? `&ifc=${encodeURIComponent(ifc)}` : ''}`);
          const rows = (r.classes ?? []) as Json[];
          blist.set(rows.length ? rows.slice(0, 5).map((c) => `${c.code || c.name} · ${c.name} · ${c.dictionary}`) : [t('Nothing found.')]);
        } catch (e) { blist.set([text(e)], true); }
      })())), blist.el);
      void req<Json>('GET', '/api/bsdd').then((s) => bsddOn.set(!!s.enabled)).catch(() => undefined);

      body.append(fd.root, sc.root, ex.root, at.root, hd.root);
      let rev = '';
      const paint = (): void => {
        renderFound(bim.tintSource === 'find' ? bim.found : []);
        const r = String(bim.building?.rev ?? '');
        if (r !== rev) { rev = r; void loadSchedule(); }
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
