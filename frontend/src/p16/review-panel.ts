import { live } from '../live/store';
import { commands } from '../ui/commands';
import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { guardVoice } from '../ui/voice-guard';
import { req, text } from '../u8/net';
import { confirmAction } from '../ui/dialogs';
import { button, buttons, emptyWord, keyedList, note, reportBox, section, selectCtl, stacked, textField, tip } from './kit';
import { compareSection } from './review-search';
import { inkOf } from './review-draw';
import { compareSetsSection } from './review-issues-diff';
import { removeSection } from './review-remove';
import { addSet, away, chooseCopy, sendable, sendSet } from './review-file';
import { KIND_LABEL, STATUSES, useTool } from './review-kit';
import { changePicked, markOf, picks, rememberLook, removePicked } from './review-marks';
import { toolChest } from './review-menu';
import { chest } from './review-shell';
import { toolButtons } from './review-tools';
import { reviewView, ropts } from './review-view';
import { bim, type Json } from './store';
import { options, SETS, sheetName } from './takeoff-sets';

const TABLE: FileKind[] = [{ name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }];
const BCF: FileKind[] = [{ name: 'BCF issues', extensions: ['bcf'] }];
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
      st.body.append(slist, buttons(button('Add a set...', () => { void req('POST', '/api/review/ready').catch(() => undefined); void pickPath('open', 'Add Drawing Set', '', SETS, 'Add').then(async (p) => { const r = p ? await addSet(p) : null; if (r) { await bim.refresh(); bim.setPage(String((r.result as Json).id), 1); reviewView.focus(); } }); }, 'primary')), page.el, goto.el);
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

      const mk = section('My tools');
      const kits = emptyWord(el('<div class="bim-toolrow rvw-chest"></div>'), t('No tools of your own yet.'));
      const setSel = stacked(selectCtl('Tool set', []));
      const setName = textField('Name for a new tool set', '');
      const krep = reportBox(1);
      mk.body.append(tip(t('Markups you use often, with their colour, line and words. The keys 1 to 9 pick the first nine. Right-click a markup and choose Add to My Tools to keep it here; right-click a tool here to remove it.')),
        kits, setSel.el, setName.el, buttons(button('Use set', () => void toolSet('use', setSel.get())), button('Save as set', () => { if (setName.get().trim()) void toolSet('save', setName.get().trim()); else setName.input.focus(); }),
          button('Import...', () => void pickPath('open', 'Import Tool Set', '', TOOLSET, 'Import').then((p) => { if (p) void toolSet('import', '', p); })),
          button('Export...', () => void pickPath('save', 'Export Tool Set', 'markup-tools.json', TOOLSET, 'Export').then((p) => { if (p) void toolSet('export', '', p); }))), krep.el);
      const loadKits = (): void => void req<Json>('GET', '/api/review/tools').then((r) => {
        own = (r.tools ?? []) as Json[];
        renderKits(own.map((tl, i) => ({ ...tl, i })));
      }).catch(() => undefined);
      const takeTool = (tl: Json | undefined): boolean => {
        if (!tl) return false;
        const kind = String(tl.kind);
        rememberLook(kind, Object.fromEntries(['colour', 'width', 'opacity', 'fill', 'font_size'].filter((k) => tl[k] !== undefined && tl[k] !== null && tl[k] !== 0).map((k) => [k, tl[k]])));
        if (kind === 'stamp') ropts.stamp = String(tl.text);
        if (bim.rtool === `mark:${kind}`) bim.emit(); else void useTool(`mark:${kind}`);
        ropts.text = kind === 'stamp' ? '' : String(tl.text ?? '');
        return true;
      };
      const renderKits = keyedList<Json>(kits, () => {
        const b = el<HTMLButtonElement>('<button class="bim-mini rvw-own" type="button"><i></i><span></span></button>');
        b.addEventListener('click', () => { takeTool(own[Number(b.dataset.i)]); reviewView.focus(); });
        b.addEventListener('contextmenu', (e) => {
          e.preventDefault();
          e.stopPropagation();
          const left = own.filter((_x, i) => i !== Number(b.dataset.i));
          void confirmAction(t('Remove this tool?'), String(own[Number(b.dataset.i)]?.name ?? ''), t('Remove')).then((yes) => { if (yes) void req('PUT', '/api/review/tools', { tools: left }).then(loadKits).catch((err) => toast(text(err), 'error')); });
        });
        return b;
      }, (b, tl) => {
        b.dataset.i = String(tl.i);
        (b.firstElementChild as HTMLElement).style.setProperty('--rv-ink', inkOf(tl.colour));
        setText(b.lastElementChild, String(tl.name));
        b.title = `${t(KIND_LABEL[String(tl.kind)] ?? String(tl.kind))}${Number(tl.i) < 9 ? ` (${Number(tl.i) + 1})` : ''}`;
      }, (tl) => `${tl.i}|${tl.kind}|${tl.name}`);
      let own: Json[] = [];
      chest.run = (n) => takeTool(own[n - 1]);
      toolChest.changed = loadKits;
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

      const ml = section('Selected markup');
      const picked = note('');
      const words = textField('Text', '', (v) => { if (picks.ids().length === 1 && markOf(picks.ids()[0])?.text !== v) void changePicked({ text: v, custom: true }); });
      const about = textField('Subject', '', (v) => { if (picks.ids().length) void changePicked({ subject: v }); });
      const state = selectCtl('Status', STATUSES.map((s) => [s, s] as const), () => { if (picks.ids().length) void changePicked({ status: state.get() }); });
      const talk = emptyWord(el('<div class="bim-list rvw-talk" role="list"></div>'), t('No replies.'));
      const say = textField('Reply', '');
      const reply = (): void => { const v = say.input.value.trim(); if (!v || !picks.ids().length) return; void changePicked({ reply: v }).then((r) => { if (r) say.input.value = ''; }); };
      say.input.addEventListener('keydown', (e) => { if (e.key === 'Enter') reply(); });
      const parts = [words.el, about.el, state.el, talk, say.el, buttons(button('Reply', reply), button('Remove', () => void removePicked()))];
      const seen = buttons(button('Still right', () => void changePicked({ check: false })));
      ml.body.append(picked.el, seen, ...parts);
      const renderTalk = keyedList<Json>(talk, () => el('<div class="rvw-said" role="listitem"><b></b><span></span></div>'), (r, x) => { setText(r.children[0], `${x.author} · ${String(x.when ?? '').slice(0, 16).replace('T', ' ')}`); setText(r.children[1], String(x.text)); }, (x) => String(x.i));
      let shownFor = '';
      const paintPicked = (): void => {
        const rows = picks.marks(), m = rows[0], many = rows.length > 1;
        picked.set(!m ? t('Click a markup on the sheet or in the list.') : many ? `${rows.length} ${t('markups selected')}` : `${m.id} · ${t(KIND_LABEL[String(m.kind)] ?? String(m.kind))} · ${m.author}${m.crossed ? ` · ${t('The outline crosses itself; every part is counted once.')}` : ''}${m.check ? ` · ${t('The drawing changed here. Look at it again.')}` : ''}`);
        setClass(seen, 'is-gone', !rows.some((x) => x.check));
        for (const p of parts) setClass(p, 'is-off', !m);
        for (const c of [words, about, say]) (c.input as HTMLInputElement).disabled = !m || (many && c === words);
        const key = rows.map((x) => x.id).join('|');
        if (key !== shownFor) { shownFor = key; for (const c of [words, about, say]) c.input.value = ''; }
        words.set(m && !many ? String(m.text ?? '') : '');
        about.set(m && !many ? String(m.subject ?? '') : '');
        state.set(String(m?.status ?? 'Open'));
        renderTalk(many || !m ? [] : ((m.replies ?? []) as Json[]).map((x, i) => ({ ...x, i })));
      };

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

      const cs = compareSetsSection(), rm = removeSection();
      body.append(buttons(button('Requests and rounds', () => commands.run('p16-requests-panel')), button('Request', () => commands.run('p16-new-rfi'))), st.root, ml.root, mk.root, cp.root, cs.root, rm.root, pu.root, vn.root);
      const paint = (): void => {
        const R = bim.review;
        const sets = (R?.sets ?? []) as Json[];
        renderSets(sets);
        pageOptions(page.input as HTMLSelectElement, (bim.reviewSet()?.pages ?? []) as Json[]);
        if (page.get() !== String(bim.rpage)) page.set(String(bim.rpage));
        cp.paint();
        cs.paint();
        rm.paint();
        renderPunch(((R?.punch ?? []) as Json[]).filter(pshown));
        const vs = Object.keys((R?.punch_views ?? {}) as Json);
        const vsel = views.input as HTMLSelectElement;
        if (vsel.dataset.sig !== vs.join('|')) { const keep = vsel.value; vsel.dataset.sig = vs.join('|'); vsel.replaceChildren(new Option(t('None'), ''), ...vs.map((n) => new Option(n, n))); vsel.value = vs.includes(keep) ? keep : ''; }
        paintPunch(); paintVoice(); paintPicked();
      };
      bim.onChange(paint);
      live.on((what) => { if (what === 'state') bim.emit(); });
      paint();
      return { show: paint };
    },
  };
}
