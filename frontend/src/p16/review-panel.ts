import { live } from '../live/store';
import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { guardVoice } from '../ui/voice-guard';
import { req, text } from '../u8/net';
import { button, buttons, emptyWord, keyedList, note, numberCtl, reportBox, section, selectCtl, stacked, textField } from './kit';
import { compareSection, searchSection } from './review-search';
import { addSet, away, chooseCopy, sendable, sendSet } from './review-file';
import { toolButtons } from './review-tools';
import { ropts } from './review-view';
import { bim, type Json } from './store';
import { options, SETS, sheetName } from './takeoff-sets';

const TABLE: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }];
const BCF: FileKind[] = [{ name: 'BCF issues', extensions: ['bcf'] }];
const MARK_LABEL: Record<string, string> = { cloud: 'Cloud', line: 'Line', arrow: 'Arrow', rect: 'Box', ellipse: 'Ellipse', polygon: 'Polygon', polyline: 'Polyline', ink: 'Ink', highlight: 'Highlight',
  text: 'Text', textbox: 'Text box', callout: 'Callout', stamp: 'Stamp', dimension: 'Dimension', area: 'Area', image: 'Image', link: 'Hyperlink' };
const IMAGES: FileKind[] = [{ name: 'Image', extensions: ['png', 'jpg', 'jpeg'] }];
const TOOLSET: FileKind[] = [{ name: 'Markup tool set', extensions: ['json'] }];
const PUNCH_OUT: FileKind[] = [{ name: 'PDF report', extensions: ['pdf'] }, ...[{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }]];

function pageOptions(sel: HTMLSelectElement, pages: Json[]): void {
  options(sel, pages.map((p) => [String(p.n), sheetName(p)]));
}

export function reviewPanel(): DockPanel {
  return {
    id: 'bimreview', label: 'Review', icon: 'issue', order: 68,
    build(body) {
      body.classList.add('bim-panel');
      const st = section('Drawing sets');
      const slist = emptyWord(el('<div class="bim-list bim-rsets" role="list"></div>'), t('No set yet. Add a PDF, DXF or DWG file.'));
      const page = stacked(selectCtl('Sheet', []));
      const goto = textField('Go to sheet number', '');
      page.input.addEventListener('change', () => bim.setPage(bim.rset, Number(page.get())));
      goto.input.addEventListener('keydown', (e) => {
        if (e.key !== 'Enter') return;
        e.preventDefault();
        void req<Json>('GET', `/api/docs/${encodeURIComponent(bim.docId)}/review/sets/${encodeURIComponent(bim.rset)}/find?label=${encodeURIComponent(goto.get())}`).then((p) => bim.setPage(bim.rset, Number(p.n))).catch((err) => toast(text(err), 'error'));
      });
      st.body.append(slist, buttons(button('Add a set...', () => void pickPath('open', 'Add Drawing Set', '', SETS, 'Add').then((p) => { if (p) void addSet(p); }), 'primary')), page.el, goto.el);
      const renderSets = keyedList<Json>(slist, () => {
        const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="bim-acts"><button class="bim-mini" type="button" data-a="send"></button><button class="bim-mini" type="button" data-a="own"></button><button class="bim-mini" type="button" data-a="del"></button></span></div>');
        setText(q(r, '[data-a="del"]'), t('Remove'));
        setText(q(r, '[data-a="send"]'), t('Send to the others'));
        setText(q(r, '[data-a="own"]'), t('Choose my copy...'));
        r.addEventListener('click', (e) => {
          const id = r.dataset.id ?? '';
          const s = ((bim.review?.sets ?? []) as Json[]).find((x) => x.id === id);
          if (s && (e.target as Element).closest('[data-a="send"]')) void sendSet(s);
          else if (s && (e.target as Element).closest('[data-a="own"]')) chooseCopy(s);
          else if ((e.target as Element).closest('[data-a="del"]')) void bim.reviewCall('DELETE', `sets/${encodeURIComponent(id)}`);
          else bim.setPage(id, 1);
        });
        return r;
      }, (r, s) => {
        r.dataset.id = String(s.id);
        setText(q(r, '.bim-name'), String(s.name));
        setText(q(r, '.bim-meta'), `${String(s.kind).toUpperCase()} · ${(s.pages as Json[]).length} ${t('sheets')}${away(s) ? ` · ${t('not on this computer')}` : ''}`);
        setClass(q(r, '[data-a="send"]'), 'is-gone', !sendable(s));
        setClass(q(r, '[data-a="own"]'), 'is-gone', !away(s));
        setClass(r, 'is-on', s.id === bim.rset);
      }, (s) => String(s.id));

      const mk = section('Markup');
      const tools = el('<div class="bim-toolrow"></div>');
      const paintTools = toolButtons(tools, Object.entries(MARK_LABEL).map(([k, v]) => [`mark:${k}`, v] as const));
      const mtext = textField('Text', '', (v) => { ropts.text = v; });
      const stamp = selectCtl('Stamp', []);
      stamp.input.addEventListener('change', () => { ropts.stamp = stamp.get(); });
      const colour = selectCtl('Colour', [['red', 'Red'], ['blue', 'Blue'], ['green', 'Green'], ['amber', 'Amber'], ['yellow', 'Yellow'], ['orange', 'Orange'], ['black', 'Black']]);
      colour.input.addEventListener('change', () => { ropts.colour = colour.get(); ropts.chosen = true; });
      const usual = (): void => { if (!ropts.chosen) { ropts.colour = bim.rtool === 'mark:highlight' ? 'yellow' : 'red'; if (colour.get() !== ropts.colour) colour.set(ropts.colour); } };
      const link = numberCtl('Callout links to sheet', 1, () => { ropts.link = Number(link.get() ?? 1); });
      const url = textField('Hyperlink address', '', (v) => { ropts.url = v; });
      const image = textField('Image file', '', (v) => { ropts.image = v; });
      const kits = el('<div class="bim-toolrow"></div>');
      const setSel = stacked(selectCtl('Tool set', []));
      const setName = textField('Name for a new tool set', '');
      const krep = reportBox(1);
      mk.body.append(note(t('Pick a tool, then click on the sheet: two clicks for a box, cloud, ellipse, line, arrow, callout, text box, dimension, hyperlink or image; one for text or a stamp; clicks then Enter or a double-click for a polygon, polyline or area; drag for ink. Esc cancels. Dimensions and areas need a calibrated sheet.')).el,
        tools, mtext.el, stamp.el, colour.el, link.el, url.el, image.el, buttons(button('Choose image...', () => void pickPath('open', 'Choose Image', '', IMAGES, 'Choose').then((p) => { if (p) { image.set(p); ropts.image = p; } }))),
        kits, setSel.el, setName.el, buttons(button('Use set', () => void toolSet('use', setSel.get())), button('Save as set', () => { if (setName.get().trim()) void toolSet('save', setName.get().trim()); else setName.input.focus(); }),
          button('Import...', () => void pickPath('open', 'Import Tool Set', '', TOOLSET, 'Import').then((p) => { if (p) void toolSet('import', '', p); })),
          button('Export...', () => void pickPath('save', 'Export Tool Set', 'markup-tools.json', TOOLSET, 'Export').then((p) => { if (p) void toolSet('export', '', p); }))), krep.el);
      const loadKits = (): void => void req<Json>('GET', '/api/review/tools').then((r) => {
        kits.replaceChildren(...((r.tools ?? []) as Json[]).map((tl) => {
          const b = el<HTMLButtonElement>('<button class="bim-mini" type="button"></button>');
          setText(b, String(tl.name));
          b.addEventListener('click', () => { ropts.colour = String(tl.colour); ropts.chosen = true; colour.set(ropts.colour); if (tl.kind === 'stamp') { ropts.stamp = String(tl.text); stamp.set(ropts.stamp); } else if (tl.text) { ropts.text = String(tl.text); mtext.set(ropts.text); } bim.setTool(`mark:${tl.kind}`); });
          return b;
        }));
      }).catch(() => undefined);
      const loadSets = (): void => void req<Json>('GET', '/api/review/toolsets').then((r) => {
        const rows = (r.sets ?? []) as Json[];
        const sel = setSel.input as HTMLSelectElement;
        const keep = sel.value;
        sel.replaceChildren(...rows.map((s) => new Option(`${s.name} (${t(String(s.library))}, ${s.tools})`, `${s.library}|${s.name}`)));
        if (rows.some((s) => `${s.library}|${s.name}` === keep)) sel.value = keep;
      }).catch(() => undefined);
      const toolSet = async (action: string, name: string, path = ''): Promise<void> => {
        const [lib, nm] = action === 'use' ? name.split('|') : ['own', name];
        try {
          const r = await req<Json>('POST', `/api/review/toolsets/${action}`, { name: nm ?? '', library: lib, path });
          krep.set([action === 'export' ? `${r.path}` : action === 'save' ? `${t('Saved')} ${r.saved}` : `${((r.tools ?? []) as Json[]).length} ${t('tools')}`]);
          loadKits(); loadSets();
        } catch (err) { krep.set([text(err)], true); }
      };
      loadKits();
      loadSets();

      const picked = note('');
      const change = (b: Json): void => { const m = bim.rsel?.kind === 'mark' ? bim.selected() : undefined; if (m) void bim.reviewCall('PATCH', `marks/${encodeURIComponent(String(m.id))}`, b); else toast(t('Pick a markup on the sheet first.'), 'info'); };
      const pickRow = buttons(button('Give it this colour', () => change({ colour: ropts.colour })), button('Give it this text', () => change({ text: ropts.text })),
        button('Remove it', () => { const m = bim.rsel?.kind === 'mark' ? bim.selected() : undefined; if (m) { bim.select(null); void bim.reviewCall('DELETE', `marks/${encodeURIComponent(String(m.id))}`); } else toast(t('Pick a markup on the sheet first.'), 'info'); }));
      mk.body.append(picked.el, pickRow);
      const paintPicked = (): void => {
        const m = bim.rsel?.kind === 'mark' ? bim.selected() : undefined;
        picked.set(m ? `${m.id} ${t(MARK_LABEL[String(m.kind)] ?? String(m.kind))} · ${t('drag its handles to move or resize it')}` : t('With no tool on, click a markup on the sheet to move, resize or change it.'));
      };

      const ml = section('Markup list');
      const mfilter = selectCtl('Show', [['', 'All markups'], ['Open', 'Open'], ['Accepted', 'Accepted'], ['Rejected', 'Rejected'], ['Completed', 'Completed'], ['Cancelled', 'Cancelled']], () => paint());
      const mlist = emptyWord(el('<div class="bim-list bim-marks" role="list"></div>'), t('No markups in this set.'));
      ml.body.append(mfilter.el, mlist);
      const renderMarks = keyedList<Json>(mlist, () => {
        const r = el('<div class="bim-topic" role="listitem"><div class="bim-topic-head"><span class="bim-topic-title"></span><span class="bim-topic-status"></span></div>' +
          '<div class="bim-topic-body"><div class="bim-topic-comments"></div><div class="bim-topic-acts"><select class="cv-input bim-topic-set"></select><input class="cv-input bim-topic-say" type="text" spellcheck="false"><button class="bim-mini" type="button" data-a="say"></button></div></div></div>');
        const sel = q<HTMLSelectElement>(r, 'select');
        for (const s of ['Open', 'Accepted', 'Rejected', 'Completed', 'Cancelled']) sel.appendChild(new Option(t(s), s));
        setText(q(r, '[data-a="say"]'), t('Reply'));
        const say = q<HTMLInputElement>(r, '.bim-topic-say');
        say.placeholder = t('Add a reply');
        say.addEventListener('keydown', (e) => e.stopPropagation());
        sel.addEventListener('change', () => void bim.reviewCall('PATCH', `marks/${encodeURIComponent(r.dataset.id ?? '')}`, { status: sel.value }));
        r.addEventListener('click', (e) => {
          const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a;
          if (a === 'say') { if (say.value.trim()) void bim.reviewCall('PATCH', `marks/${encodeURIComponent(r.dataset.id ?? '')}`, { reply: say.value.trim() }).then((x) => { if (x) say.value = ''; }); return; }
          if ((e.target as Element).closest('.bim-topic-head')) {
            const m = ((bim.review?.marks ?? []) as Json[]).find((x) => x.id === r.dataset.id);
            openMark = openMark === r.dataset.id ? '' : String(r.dataset.id);
            if (m) { bim.setPage(String(m.set), Number(m.page)); bim.select({ kind: 'mark', id: String(m.id) }); }
            paint();
          }
        });
        return r;
      }, (r, m) => {
        r.dataset.id = String(m.id);
        setText(q(r, '.bim-topic-title'), `${m.id} ${t(MARK_LABEL[String(m.kind)] ?? String(m.kind))}${m.text ? ` · ${m.text}` : ''}`);
        setText(q(r, '.bim-topic-status'), `${m.author} · ${t(String(m.status ?? 'Open'))}`);
        setText(q(r, '.bim-topic-comments'), ((m.replies ?? []) as Json[]).map((x) => `${x.author}: ${x.text}`).join('\n'));
        const sel = q<HTMLSelectElement>(r, 'select');
        if (document.activeElement !== sel && sel.value !== (m.status ?? 'Open')) sel.value = String(m.status ?? 'Open');
        setClass(r, 'is-open', openMark === m.id);
      }, (m) => String(m.id));
      let openMark = '';

      const pu = section('Punch list');
      const ptitle = textField('New item', '', (v) => { ropts.punch = v; });
      const pwho = textField('Assignee', '', (v) => { ropts.assignee = v; });
      const pbtn = el('<div class="bim-toolrow"></div>');
      const paintPunch = toolButtons(pbtn, [['punch', 'Pin on the sheet']]);
      const plist = emptyWord(el('<div class="bim-list bim-punch" role="list"></div>'), t('No punch items.'));
      const prep = reportBox(2);
      const pprio = selectCtl('Priority', [['Normal', 'Normal'], ['Low', 'Low'], ['High', 'High'], ['Critical', 'Critical']]);
      pprio.input.addEventListener('change', () => { ropts.priority = pprio.get(); });
      const ptrade = textField('Trade', '');
      const fstat = selectCtl('Show status', [['', 'Any status'], ['Open', 'Open'], ['In progress', 'In progress'], ['Ready to check', 'Ready to check'], ['Closed', 'Closed']], () => paint());
      const fprio = selectCtl('Show priority', [['', 'Any priority'], ['Low', 'Low'], ['Normal', 'Normal'], ['High', 'High'], ['Critical', 'Critical']], () => paint());
      const ftext = textField('Find', '', () => paint());
      const views = selectCtl('Saved view', [['', 'None']]);
      const vname = textField('Save the filter as', '');
      views.input.addEventListener('change', () => {
        const v = ((bim.review?.punch_views ?? {}) as Record<string, Json>)[views.get()] ?? {};
        fstat.set(String(v.status ?? '')); fprio.set(String(v.priority ?? '')); ftext.set(String(v.text ?? ''));
        paint();
      });
      const pfilter = (): Json => ({ ...(fstat.get() ? { status: fstat.get() } : {}), ...(fprio.get() ? { priority: fprio.get() } : {}), ...(ftext.get() ? { text: ftext.get() } : {}) });
      const ptext = (p: Json): string => `${p.title} ${p.note ?? ''}`.toLowerCase();
      const pshown = (p: Json): boolean => (!fstat.get() || p.status === fstat.get()) && (!fprio.get() || (p.priority ?? 'Normal') === fprio.get()) && (!ftext.get() || ptext(p).includes(ftext.get().toLowerCase()));
      pu.body.append(ptitle.el, pwho.el, pprio.el, ptrade.el, buttons(button('Add without a pin', () => void bim.reviewCall('POST', 'punch', { title: ropts.punch, assignee: ropts.assignee, priority: pprio.get(), trade: ptrade.get() }).then((r) => { if (r) ptitle.set(''); }))), pbtn,
        fstat.el, fprio.el, ftext.el, views.el, vname.el, buttons(button('Save view', () => { if (vname.get().trim()) void bim.reviewCall('PUT', `punch/views/${encodeURIComponent(vname.get().trim())}`, pfilter()).then((r) => { if (r) vname.set(''); }); })), plist,
        buttons(button('Export...', () => void pickPath('save', 'Export Punch List', 'punch-list.pdf', PUNCH_OUT, 'Export').then(async (p) => { if (!p) return; const r = await bim.reviewCall<Json>('POST', 'punch/export', { path: p, filter: pfilter() }); if (r) prep.set([`${r.path} · ${r.items} ${t('items')}${r.pages ? ` · ${r.pages} ${t('pages')}` : ''}`]); })),
          button('Export BCF...', () => void pickPath('save', 'Export Punch List as BCF', 'punch-list.bcf', BCF, 'Export').then(async (p) => { if (!p) return; const r = await bim.reviewCall<Json>('POST', 'punch/bcf', { path: p, filter: pfilter() }); if (r) prep.set([`${r.path} · ${r.topics} ${t('topics')}`]); })),
          button('Send to Issues', () => void bim.reviewCall<Json>('POST', 'punch/issues', { filter: pfilter() }).then((r) => { if (r) prep.set([`${(r.result as Json).added} ${t('added')}, ${(r.result as Json).updated} ${t('updated')} ${t('in Issues and checks')}`]); }))), prep.el);
      const renderPunch = keyedList<Json>(plist, () => {
        const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="bim-acts"><button class="bim-mini" type="button" data-a="photo"></button><select class="bim-select bim-pstatus" aria-label="Status"></select></span></div>');
        const sel = q<HTMLSelectElement>(r, 'select');
        setText(q(r, '[data-a="photo"]'), t('Photo'));
        sel.addEventListener('change', () => void bim.reviewCall('PATCH', `punch/${encodeURIComponent(r.dataset.id ?? '')}`, { status: sel.value }));
        sel.addEventListener('click', (e) => e.stopPropagation());
        r.addEventListener('click', (e) => {
          const p = ((bim.review?.punch ?? []) as Json[]).find((x) => x.id === r.dataset.id);
          if ((e.target as Element).closest('[data-a="photo"]')) {
            void pickPath('open', 'Add a Photo', '', IMAGES, 'Add').then((ph) => { if (ph && p) void bim.reviewCall('PATCH', `punch/${encodeURIComponent(String(p.id))}`, { photos: [...((p.photos ?? []) as string[]), ph] }); });
            return;
          }
          if (p?.set) bim.setPage(String(p.set), Number(p.page));
        });
        return r;
      }, (r, p) => {
        r.dataset.id = String(p.id);
        setText(q(r, '.bim-name'), `${p.id} ${p.title}`);
        const nph = ((p.photos ?? []) as string[]).length;
        setText(q(r, '.bim-meta'), [t(String(p.priority ?? 'Normal')), p.assignee, nph ? `${nph} ${t('photos')}` : ''].filter(Boolean).join(' · '));
        const sel = q<HTMLSelectElement>(r, 'select');
        const sts = (bim.review?.punch_status ?? []) as string[];
        if (sel.options.length !== sts.length) sel.replaceChildren(...sts.map((s) => { const o = document.createElement('option'); o.value = s; o.textContent = t(s); return o; }));
        if (sel.value !== p.status) sel.value = String(p.status);
      }, (p) => String(p.id));

      const cp = compareSection();
      const sr = searchSection();

      const vn = section('Voice note');
      const vrep = reportBox(1);
      const vpin = el('<div class="bim-toolrow"></div>');
      const paintVoice = toolButtons(vpin, [['voice', 'Pin the recording']]);
      let rec: MediaRecorder | null = null;
      let started = 0;
      guardVoice(() => rec !== null || ropts.voice !== null);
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

      body.append(st.root, sr.root, mk.root, ml.root, pu.root, cp.root, vn.root);
      const paint = (): void => {
        const R = bim.review;
        const sets = (R?.sets ?? []) as Json[];
        renderSets(sets);
        pageOptions(page.input as HTMLSelectElement, (bim.reviewSet()?.pages ?? []) as Json[]);
        if (page.get() !== String(bim.rpage)) page.set(String(bim.rpage));
        const ssel = stamp.input as HTMLSelectElement;
        const stamps = (R?.stamps ?? []) as string[];
        if (ssel.options.length !== stamps.length) { ssel.replaceChildren(...stamps.map((s) => { const o = document.createElement('option'); o.value = s; o.textContent = t(s); return o; })); ssel.value = ropts.stamp; }
        cp.paint();
        renderPunch(((R?.punch ?? []) as Json[]).filter(pshown));
        renderMarks(((R?.marks ?? []) as Json[]).filter((m) => m.set === bim.rset && (!mfilter.get() || (m.status ?? 'Open') === mfilter.get())));
        const vs = Object.keys((R?.punch_views ?? {}) as Json);
        const vsel = views.input as HTMLSelectElement;
        if (vsel.dataset.sig !== vs.join('|')) { const keep = vsel.value; vsel.dataset.sig = vs.join('|'); vsel.replaceChildren(new Option(t('None'), ''), ...vs.map((n) => new Option(n, n))); vsel.value = vs.includes(keep) ? keep : ''; }
        usual(); paintTools(); paintPunch(); paintVoice(); paintPicked();
      };
      bim.onChange(paint);
      live.on((what) => { if (what === 'state') bim.emit(); });
      paint();
      return { show: paint };
    },
  };
}
