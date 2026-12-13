import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { req, text } from '../u8/net';
import { button, buttons, keyedList, note, numberCtl, reportBox, section, selectCtl, textField } from './kit';
import { ropts } from './review-view';
import { bim, type Json } from './store';

const SETS: FileKind[] = [{ name: 'Drawing set', extensions: ['pdf', 'dxf', 'dwg'] }];
const TABLE: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }];
const BCF: FileKind[] = [{ name: 'BCF issues', extensions: ['bcf'] }];
const MARK_LABEL: Record<string, string> = { cloud: 'Cloud', line: 'Line', arrow: 'Arrow', rect: 'Box', text: 'Text', stamp: 'Stamp', callout: 'Callout', highlight: 'Highlight' };

export function toolButtons(host: HTMLElement, list: ReadonlyArray<readonly [string, string]>): () => void {
  const btns = new Map<string, HTMLButtonElement>();
  for (const [id, label] of list) {
    const b = el<HTMLButtonElement>('<button class="bim-tab bim-tool" type="button"></button>');
    setText(b, t(label));
    b.addEventListener('click', () => bim.setTool(id));
    btns.set(id, b);
    host.appendChild(b);
  }
  return () => { for (const [id, b] of btns) setClass(b, 'is-on', bim.rtool === id); };
}

function pageOptions(sel: HTMLSelectElement, pages: Json[]): void {
  const sig = pages.map((p) => `${p.n}|${p.label}`).join(',');
  if (sel.dataset.sig === sig) return;
  sel.dataset.sig = sig;
  sel.replaceChildren(...pages.map((p) => { const o = document.createElement('option'); o.value = String(p.n); o.textContent = `${p.n} · ${p.label}`; return o; }));
}

export function reviewPanel(): DockPanel {
  return {
    id: 'bimreview', label: 'Review', icon: 'issue', order: 68,
    build(body) {
      body.classList.add('bim-panel');
      const st = section('Drawing sets');
      const slist = el('<div class="bim-list bim-rsets" role="list"></div>');
      const page = selectCtl('Sheet', []);
      const goto = textField('Go to sheet number', '');
      page.input.addEventListener('change', () => bim.setPage(bim.rset, Number(page.get())));
      goto.input.addEventListener('keydown', (e) => {
        if (e.key !== 'Enter') return;
        e.preventDefault();
        void req<Json>('GET', `/api/docs/${encodeURIComponent(bim.docId)}/review/sets/${encodeURIComponent(bim.rset)}/find?label=${encodeURIComponent(goto.get())}`).then((p) => bim.setPage(bim.rset, Number(p.n))).catch((err) => toast(text(err), 'error'));
      });
      st.body.append(slist, buttons(button('Add a set...', () => void pickPath('open', 'Add Drawing Set', '', SETS, 'Add').then((p) => { if (p) void bim.reviewCall('POST', 'sets', { path: p }); }), 'primary')), page.el, goto.el);
      const renderSets = keyedList<Json>(slist, () => {
        const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="bim-acts"><button class="bim-mini" type="button" data-a="del"></button></span></div>');
        setText(q(r, '[data-a="del"]'), t('Remove'));
        r.addEventListener('click', (e) => {
          const id = r.dataset.id ?? '';
          if ((e.target as Element).closest('[data-a="del"]')) void bim.reviewCall('DELETE', `sets/${encodeURIComponent(id)}`);
          else bim.setPage(id, 1);
        });
        return r;
      }, (r, s) => {
        r.dataset.id = String(s.id);
        setText(q(r, '.bim-name'), String(s.name));
        setText(q(r, '.bim-meta'), `${String(s.kind).toUpperCase()} · ${(s.pages as Json[]).length} ${t('sheets')}`);
        setClass(r, 'is-on', s.id === bim.rset);
      }, (s) => String(s.id));

      const mk = section('Markup');
      const tools = el('<div class="bim-toolrow"></div>');
      const paintTools = toolButtons(tools, Object.entries(MARK_LABEL).map(([k, v]) => [`mark:${k}`, v] as const));
      const mtext = textField('Text', '', (v) => { ropts.text = v; });
      const stamp = selectCtl('Stamp', []);
      stamp.input.addEventListener('change', () => { ropts.stamp = stamp.get(); });
      const colour = selectCtl('Colour', [['red', 'Red'], ['blue', 'Blue'], ['green', 'Green'], ['amber', 'Amber']]);
      colour.input.addEventListener('change', () => { ropts.colour = colour.get(); });
      const link = numberCtl('Callout links to sheet', 1, () => { ropts.link = Number(link.get() ?? 1); });
      const kits = el('<div class="bim-toolrow"></div>');
      mk.body.append(note(t('Pick a tool, then click on the sheet: two clicks for a box, cloud, line, arrow or callout, one for text or a stamp. Esc cancels.')).el, tools, mtext.el, stamp.el, colour.el, link.el, kits);
      void req<Json>('GET', '/api/review/tools').then((r) => {
        for (const tl of (r.tools ?? []) as Json[]) {
          const b = el<HTMLButtonElement>('<button class="bim-mini" type="button"></button>');
          setText(b, String(tl.name));
          b.addEventListener('click', () => { ropts.colour = String(tl.colour); colour.set(ropts.colour); if (tl.kind === 'stamp') { ropts.stamp = String(tl.text); stamp.set(ropts.stamp); } else if (tl.text) { ropts.text = String(tl.text); mtext.set(ropts.text); } bim.setTool(`mark:${tl.kind}`); });
          kits.appendChild(b);
        }
      }).catch(() => undefined);

      const pu = section('Punch list');
      const ptitle = textField('New item', '', (v) => { ropts.punch = v; });
      const pwho = textField('Assignee', '', (v) => { ropts.assignee = v; });
      const pbtn = el('<div class="bim-toolrow"></div>');
      const paintPunch = toolButtons(pbtn, [['punch', 'Pin on the sheet']]);
      const plist = el('<div class="bim-list bim-punch" role="list"></div>');
      const prep = reportBox(1);
      pu.body.append(ptitle.el, pwho.el, buttons(button('Add without a pin', () => void bim.reviewCall('POST', 'punch', { title: ropts.punch, assignee: ropts.assignee }).then((r) => { if (r) ptitle.set(''); }))), pbtn, plist,
        buttons(button('Export...', () => void pickPath('save', 'Export Punch List', 'punch-list.xlsx', TABLE, 'Export').then(async (p) => { if (!p) return; const r = await bim.reviewCall<Json>('POST', 'punch/export', { path: p }); if (r) prep.set([`${r.path} · ${r.items}`]); })),
          button('Export BCF...', () => void pickPath('save', 'Export Punch List as BCF', 'punch-list.bcf', BCF, 'Export').then(async (p) => { if (!p) return; const r = await bim.reviewCall<Json>('POST', 'punch/bcf', { path: p }); if (r) prep.set([`${r.path} · ${r.topics} ${t('topics')}`]); }))), prep.el);
      const renderPunch = keyedList<Json>(plist, () => {
        const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="bim-acts"><select class="bim-select bim-pstatus" aria-label="Status"></select></span></div>');
        const sel = q<HTMLSelectElement>(r, 'select');
        sel.addEventListener('change', () => void bim.reviewCall('PATCH', `punch/${encodeURIComponent(r.dataset.id ?? '')}`, { status: sel.value }));
        sel.addEventListener('click', (e) => e.stopPropagation());
        r.addEventListener('click', () => { const p = ((bim.review?.punch ?? []) as Json[]).find((x) => x.id === r.dataset.id); if (p?.set) bim.setPage(String(p.set), Number(p.page)); });
        return r;
      }, (r, p) => {
        r.dataset.id = String(p.id);
        setText(q(r, '.bim-name'), `${p.id} ${p.title}`);
        setText(q(r, '.bim-meta'), String(p.assignee || ''));
        const sel = q<HTMLSelectElement>(r, 'select');
        const sts = (bim.review?.punch_status ?? []) as string[];
        if (sel.options.length !== sts.length) sel.replaceChildren(...sts.map((s) => { const o = document.createElement('option'); o.value = s; o.textContent = t(s); return o; }));
        if (sel.value !== p.status) sel.value = String(p.status);
      }, (p) => String(p.id));

      const cp = section('Compare sheets');
      const bset = selectCtl('Against set', []);
      const bpage = numberCtl('Sheet', 1);
      const crep = reportBox(4);
      cp.body.append(bset.el, bpage.el, buttons(button('Compare', () => void (async () => {
        const body2 = { a_set: bim.rset, a_page: bim.rpage, b_set: bset.get() || bim.rset, b_page: Number(bpage.get() ?? 1) };
        try {
          const r = await req<Json>('POST', `/api/docs/${encodeURIComponent(bim.docId)}/review/compare`, body2);
          crep.set((r.description ?? []) as string[]);
          bim.rcompare = body2;
          bim.emit();
        } catch (err) { crep.set([text(err)], true); }
      })(), 'primary'), button('Back to the sheet', () => { bim.rcompare = null; bim.emit(); })), crep.el);

      const vn = section('Voice note');
      const vrep = reportBox(1);
      const vpin = el('<div class="bim-toolrow"></div>');
      const paintVoice = toolButtons(vpin, [['voice', 'Pin the recording']]);
      let rec: MediaRecorder | null = null;
      let started = 0;
      const record = button('Record', () => void (async () => {
        if (rec) { rec.stop(); return; }
        try {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          const chunks: Blob[] = [];
          rec = new MediaRecorder(stream);
          rec.ondataavailable = (e) => chunks.push(e.data);
          rec.onstop = () => void (async () => {
            stream.getTracks().forEach((tr) => tr.stop());
            const blob = new Blob(chunks, { type: rec?.mimeType || 'audio/webm' });
            const bytes = new Uint8Array(await blob.arrayBuffer());
            let bin = '';
            for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
            ropts.voice = { data: btoa(bin), mime: blob.type || 'audio/webm', seconds: (performance.now() - started) / 1000 };
            rec = null;
            setText(record, t('Record'));
            vrep.set([`${ropts.voice.seconds.toFixed(1)} s ${t('recorded; pin it on the sheet')}`]);
            bim.setTool('voice');
          })();
          started = performance.now();
          rec.start();
          setText(record, t('Stop'));
          vrep.set([t('Recording...')]);
        } catch (err) { vrep.set([text(err)], true); }
      })());
      vn.body.append(note(t('Recorded and played on this computer; the file stays in your FormCAD data folder.')).el, buttons(record), vpin, vrep.el);

      body.append(st.root, mk.root, pu.root, cp.root, vn.root);
      const paint = (): void => {
        const R = bim.review;
        const sets = (R?.sets ?? []) as Json[];
        renderSets(sets);
        pageOptions(page.input as HTMLSelectElement, (bim.reviewSet()?.pages ?? []) as Json[]);
        if (page.get() !== String(bim.rpage)) page.set(String(bim.rpage));
        const ssel = stamp.input as HTMLSelectElement;
        const stamps = (R?.stamps ?? []) as string[];
        if (ssel.options.length !== stamps.length) { ssel.replaceChildren(...stamps.map((s) => { const o = document.createElement('option'); o.value = s; o.textContent = t(s); return o; })); ssel.value = ropts.stamp; }
        const bs = bset.input as HTMLSelectElement;
        const sig = sets.map((s) => `${s.id}|${s.name}`).join(',');
        if (bs.dataset.sig !== sig) { bs.dataset.sig = sig; bs.replaceChildren(...sets.map((s) => { const o = document.createElement('option'); o.value = String(s.id); o.textContent = String(s.name); return o; })); }
        renderPunch((R?.punch ?? []) as Json[]);
        paintTools(); paintPunch(); paintVoice();
      };
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
