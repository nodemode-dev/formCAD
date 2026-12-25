import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { classesOf, drawn, FAMILY, focusOn, gapWord, look, ownIds, paintPairs, pairName, pickAll, said, shot, spotlight } from './coord-parts';
import { BCF, button, buttons, checkCtl, keyedList, numberCtl, pickIfc, reportBox, section, selectCtl } from './kit';
import { addModel } from './models-panel';
import { bim, NATIVE, type Json } from './store';

function fillModels(sel: HTMLSelectElement, blank: string, native = true): void {
  const opts: Array<[string, string]> = [...(blank ? [['', blank] as [string, string]] : []), ...(native ? [[NATIVE, t('The building')] as [string, string]] : []), ...bim.models().filter((m) => m.id !== NATIVE).map((m) => [String(m.id), String(m.name)] as [string, string])];
  const sig = opts.map((o) => o.join('|')).join(',');
  if (sel.dataset.sig === sig) return;
  sel.dataset.sig = sig;
  const keep = sel.value;
  sel.replaceChildren(...opts.map(([v, l]) => { const o = document.createElement('option'); o.value = v; o.textContent = l; return o; }));
  if (opts.some(([v]) => v === keep)) sel.value = keep;
}

const SHOWN = 300;
const STATES = ['New', 'Active', 'Reviewed', 'Approved', 'Resolved'] as const;

function fillKinds(sel: HTMLSelectElement, model: string): void {
  const opts: Array<[string, string]> = [['', t('Every category')], ['#structure', t('Structure')], ['#services', t('Services')], ...classesOf(model).map((c) => [c, said(c)] as [string, string])];
  const sig = opts.map((o) => o[0]).join(',');
  if (sel.dataset.sig === sig) return;
  sel.dataset.sig = sig;
  const keep = sel.value;
  sel.replaceChildren(...opts.map(([v, l]) => new Option(l, v)));
  if (opts.some(([v]) => v === keep)) sel.value = keep;
}

const kinds = (v: string): string[] => (v ? FAMILY[v] ?? [v] : []);

export function coordPanel(): DockPanel {
  return {
    id: 'bimcoord', label: 'Coordination', icon: 'issue', order: 67,
    build(body) {
      body.classList.add('bim-panel');
      const cl = section('Clash check');
      const a = selectCtl('Model A', []);
      const b = selectCtl('Model B', []);
      const mode = selectCtl('Find', [['intersection', 'Hard clashes'], ['clearance', 'Too close'], ['collision', 'Touching']]);
      const ka = selectCtl('Only these in A', [['', 'Every category']]);
      const kb = selectCtl('Only these in B', [['', 'Every category']]);
      const gap = numberCtl('Clearance (mm)', 50);
      const tol = numberCtl('Tolerance (mm)', 2);
      const topics = checkCtl('Add a BCF topic for each clash', false);
      const crep = reportBox(1);
      const clist = el('<div class="bim-list bim-clashes" role="list"></div>');
      const settings = (): Json => ({ a: a.get(), b: b.get(), mode: mode.get(), clearance: gap.get() ?? 50, tolerance: tol.get() ?? 2, a_classes: kinds(ka.get()), b_classes: kinds(kb.get()), topics: topics.get() });
      let lit: Json[] = [];
      let on = '';
      const colour = (rows: Json[]): void => { lit = rows; spotlight([]); bim.setTint(rows.length ? 'clash' : ''); paintPairs(rows); };
      const show = (c: Json): void => {
        on = `${c.a}|${c.b}`;
        const native = [a.get(), b.get()].includes(NATIVE);
        void (native ? ownIds() : Promise.resolve()).then(() => { pickAll([String(c.a), String(c.b)]); spotlight([String(c.a), String(c.b)]); look(c.camera as Json); paint(); renderItems(rowsOf(items)); });
      };
      const run = async (): Promise<void> => {
        crep.set([t('Checking...')]);
        const r = await bim.call<Json>('POST', 'clash', settings());
        if (!r) { crep.set([t('The check did not run. See the message above.')], true); return; }
        const res = r.result as Json;
        crep.set([`${res.count} ${t('clashes')}${res.topics ? ` · ${res.topics} ${t('topics added')}` : ''}${Number(res.count) > SHOWN ? ` · ${t('the first ones are listed')}: ${SHOWN}` : ''}`]);
        await ownIds();
        await bim.refresh();
        colour(((bim.coord?.clash as Json | undefined)?.results ?? []) as Json[]);
      };
      cl.body.append(a.el, ka.el, b.el, kb.el, mode.el, gap.el, tol.el, topics.el, buttons(button('Run clash check', () => void run(), 'primary'), button('Show colours', () => void ownIds().then(() => colour(((bim.coord?.clash as Json | undefined)?.results ?? []) as Json[]))), button('Clear colours', () => colour([]))), crep.el, clist);
      const renderClashes = keyedList<Json>(clist, () => {
        const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span></div>');
        r.addEventListener('click', () => { const i = Number(r.dataset.i); const c = ((bim.coord?.clash as Json)?.results ?? [])[i] as Json | undefined; if (c) show(c); });
        return r;
      }, (r, c) => {
        r.dataset.i = String(c.i);
        setText(q(r, '.bim-name'), pairName(c));
        setText(q(r, '.bim-meta'), gapWord(c));
        setClass(r, 'is-on', on === `${c.a}|${c.b}`);
      }, (c) => `${c.a}|${c.b}`);

      const ck = section('Model checks');
      const cm = selectCtl('Model', []);
      const krep = reportBox(1);
      const klist = el('<div class="bim-list bim-clashes" role="list"></div>');
      const renderFaults = keyedList<Json>(klist, () => {
        const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="coord-told"></span></div>');
        r.addEventListener('click', () => void focusOn(r.dataset.guid ?? ''));
        return r;
      }, (r, x) => {
        r.dataset.guid = String(x.guid);
        setText(q(r, '.bim-name'), `${said(x.class)} ${x.guid}`);
        setText(q(r, '.bim-meta'), String(x.check));
        setText(q(r, '.coord-told'), String(x.detail ?? ''));
      }, (x) => String(x.key));
      ck.body.append(cm.el, buttons(button('Run checks', () => void bim.call<Json>('POST', 'checks', { model: cm.get() }).then((r) => {
        if (!r) return;
        const counts = Object.entries((r.counts ?? {}) as Json);
        krep.set(counts.length ? [counts.map(([k, v]) => `${v} ${k}`).join(' · ')] : [t('No problems found.')]);
        renderFaults(((r.issues ?? []) as Json[]).slice(0, SHOWN).map((x, i) => ({ ...x, key: `${i}|${x.guid}` })));
      }))), krep.el, klist);
      bim.onSwitch(() => renderFaults([]));

      const cp = section('Compare versions');
      const pm = selectCtl('Model', []);
      const prep = reportBox(2);
      const pshow = selectCtl('Show', [['', 'All'], ['added', 'Added'], ['deleted', 'Deleted'], ['geometry', 'Shape changed'], ['place', 'Moved'], ['properties', 'Properties changed']], () => paintCompare());
      const plist = el('<div class="bim-list bim-clashes" role="list"></div>');
      let told: Json | null = null;
      let toldFor = '';
      const CHANGE: Record<string, string> = { added: 'Added', deleted: 'Deleted', changed: 'Changed' };
      const renderChanges = keyedList<Json>(plist, () => {
        const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="coord-told"></span></div>');
        r.addEventListener('click', () => { if (!focusOn(r.dataset.guid ?? '') && !focusOn(r.dataset.old ?? '')) prep.set([t('This element is only in the newer file. Add that file to see it.')]); });
        return r;
      }, (r, x) => {
        r.dataset.guid = String(x.guid);
        r.dataset.old = String(x.old);
        setText(q(r, '.bim-name'), `${said(x.class)} ${x.name || x.guid}`);
        setText(q(r, '.bim-meta'), [t(CHANGE[String(x.change)] ?? ''), x.storey].filter(Boolean).join(' · '));
        setText(q(r, '.coord-told'), String(x.text ?? ''));
      }, (x) => String(x.guid));
      const paintCompare = (): void => {
        const f = pshow.get();
        const rows = ((told?.rows ?? []) as Json[]).filter((x) => !f || x.change === f || ((x.what ?? []) as string[]).includes(f));
        renderChanges(rows.slice(0, SHOWN));
        if (!told) return;
        const n = (k: string): number => ((told?.rows ?? []) as Json[]).filter((x) => x.change === k).length;
        prep.set([`${n('added')} ${t('added')} · ${n('changed')} ${t('changed')} · ${n('deleted')} ${t('deleted')} · ${told.same} ${t('unchanged')}${rows.length > SHOWN ? ` · ${t('the first ones are listed')}: ${SHOWN}` : ''}`,
          told.twins ? `${told.twins} ${t('elements have other ids in the newer file; they were matched by kind, place and shape.')}` : t('Added elements are green, changed ones amber.')]);
      };
      const loadCompare = async (): Promise<void> => {
        const c = bim.coord?.compare as Json | null | undefined;
        const sig = c ? `${bim.docId}|${c.when}|${c.path}` : '';
        if (sig === toldFor) return;
        toldFor = sig;
        const got = c ? await bim.docCall<Json>('GET', 'bim/compare', undefined, false) : null;
        if (toldFor !== sig) return;
        told = got;
        paintCompare();
      };
      cp.body.append(pm.el, buttons(button('Compare with a newer file...', () => void pickIfc().then(async (p) => {
        if (!p) return;
        prep.set([t('Comparing...')]);
        const r = await bim.call<Json>('POST', 'compare', { model: pm.get(), path: p });
        if (!r) { prep.set([t('The compare did not run.')], true); return; }
        bim.setTint('compare');
      })), button('Add the newer file', () => { const p = String((bim.coord?.compare as Json | undefined)?.path ?? ''); if (p) void addModel(p).then(() => bim.setTint('compare')); }),
      button('Clear compare', () => void bim.call('DELETE', 'compare').then(() => { prep.set(['']); bim.setTint(''); }))), prep.el, pshow.el, plist);

      const lk = section('Linked files');
      const lrep = reportBox(3);
      lk.body.append(lrep.el);

      const cs = section('Clash sets');
      const sname = el<HTMLInputElement>('<input class="cv-input" type="text" spellcheck="false">');
      sname.placeholder = t('Name, such as Ducts against structure');
      sname.addEventListener('keydown', (e) => e.stopPropagation());
      const ignore = el<HTMLInputElement>('<input class="cv-input" type="text" spellcheck="false">');
      ignore.placeholder = t('Ignore pairs, such as Beam/Column, Slab/Beam');
      ignore.addEventListener('keydown', (e) => e.stopPropagation());
      const sgroup = selectCtl('Group by', [['class', 'Class pair'], ['storey', 'Storey'], ['a', 'Element in A'], ['b', 'Element in B'], ['none', 'No grouping']]);
      const sset = selectCtl('Set', []);
      const sstat = selectCtl('Show', [['', 'All'], ['New', 'New'], ['Active', 'Active'], ['Reviewed', 'Reviewed'], ['Approved', 'Approved'], ['Resolved', 'Resolved']], () => void loadItems());
      const srep2 = reportBox(2);
      const slist = el('<div class="bim-list bim-clashes" role="list"></div>');
      const loadSets = async (pick = ''): Promise<void> => {
        if (!bim.docId || !bim.isBim()) return;
        const r = await bim.call<Json>('GET', 'clash/sets').catch(() => null);
        const sets = ((r as Json | null)?.sets ?? []) as Json[];
        const sel = sset.input as HTMLSelectElement;
        const keep = pick || sel.value;
        const sig = sets.map((s) => `${s.id}|${s.name}|${JSON.stringify(s.counts)}`).join(',');
        if (sel.dataset.sig !== sig) { sel.dataset.sig = sig; sel.replaceChildren(...sets.map((s) => new Option(`${s.name} (${Object.entries(s.counts as Json).map(([k, v]) => `${v} ${t(k)}`).join(', ') || t('not run')})`, String(s.id)))); }
        if (sets.some((s) => s.id === keep)) sel.value = keep;
      };
      const renderItems = keyedList<Json>(slist, () => {
        const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="bim-acts"><input class="cv-input coord-who" type="text" spellcheck="false"><select class="bim-select"></select><input class="cv-input coord-note" type="text" spellcheck="false"></span></div>');
        const sel = q<HTMLSelectElement>(r, 'select'), who = q<HTMLInputElement>(r, 'input'), word = q<HTMLInputElement>(r, '.coord-note');
        word.placeholder = t('Note');
        word.setAttribute('aria-label', t('Note'));
        word.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') word.blur(); });
        word.addEventListener('click', (e) => e.stopPropagation());
        word.addEventListener('change', () => void change(r.dataset.key ?? '', { note: word.value.trim() }));
        sel.setAttribute('aria-label', t('Status'));
        who.placeholder = t('Assigned to');
        who.setAttribute('aria-label', t('Assigned to'));
        for (const s of STATES) sel.appendChild(new Option(t(s), s));
        who.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') who.blur(); });
        for (const f of [sel, who]) f.addEventListener('click', (e) => e.stopPropagation());
        sel.addEventListener('change', () => void change(r.dataset.key ?? '', { status: sel.value }));
        who.addEventListener('change', () => void change(r.dataset.key ?? '', { assignee: who.value.trim() }));
        r.addEventListener('click', () => { const it = items.find((x) => x.key === r.dataset.key); if (it?.camera) show(it); });
        return r;
      }, (r, it) => {
        const head = !!it.head;
        r.dataset.key = String(it.key);
        setClass(r, 'coord-head', head);
        setClass(q(r, '.bim-acts'), 'is-gone', head);
        setText(q(r, '.bim-name'), head ? String(it.head) : pairName(it));
        setText(q(r, '.bim-meta'), head ? String(it.n) : gapWord(it));
        if (head) return;
        setClass(r, 'is-on', on === `${it.a}|${it.b}`);
        const sel = q<HTMLSelectElement>(r, 'select'), who = q<HTMLInputElement>(r, 'input');
        if (document.activeElement !== sel && sel.value !== it.status) sel.value = String(it.status);
        for (const [f, v] of [[who, String(it.assignee ?? '')], [q<HTMLInputElement>(r, '.coord-note'), String(it.note ?? '')]] as const) if (document.activeElement !== f && f.value !== v) f.value = v;
      }, (it) => String(it.key));
      const put = (key: string, body2: Json): Promise<unknown> => bim.call('PATCH', `clash/sets/${encodeURIComponent(sset.get())}/items/${encodeURIComponent(key)}`, body2);
      const change = async (key: string, body2: Json): Promise<void> => { await put(key, body2); await loadItems(); await loadSets(); };
      let items: Json[] = [];
      const rowsOf = (list: Json[]): Json[] => {
        const n = new Map<string, number>();
        for (const it of list) n.set(String(it.group ?? ''), (n.get(String(it.group ?? '')) ?? 0) + 1);
        const out: Json[] = [];
        let was = '';
        for (const it of list) {
          const g = String(it.group ?? '');
          if (g && g !== was) out.push({ key: `group ${g}`, head: g, n: n.get(g) });
          was = g;
          out.push(it);
        }
        return out;
      };
      const loadItems = async (): Promise<void> => {
        if (!sset.get()) { items = []; renderItems([]); return; }
        const r = await bim.call<Json>('GET', `clash/sets/${encodeURIComponent(sset.get())}/items${sstat.get() ? `?status=${encodeURIComponent(sstat.get())}` : ''}`).catch(() => null);
        items = (((r as Json | null)?.items ?? []) as Json[]).slice(0, SHOWN);
        renderItems(rowsOf(items));
      };
      const every = selectCtl('Set all shown to', STATES.map((s) => [s, s] as const));
      const setAll = async (): Promise<void> => {
        const list = items.filter((it) => it.status !== every.get());
        for (const [i, it] of list.entries()) { srep2.set([`${i + 1} / ${list.length}`]); await put(String(it.key), { status: every.get() }); }
        srep2.set([`${list.length} ${t('clashes')} · ${t(every.get())}`]);
        await loadItems();
        await loadSets();
      };
      const pictures = async (): Promise<number> => {
        const open = ((bim.sum?.bcf?.topics ?? []) as Json[]).filter((x) => x.type === 'Clash' && !((x.viewpoints ?? []) as Json[]).some((v) => v.snapshot));
        const byTopic = new Map(items.filter((it) => it.topic).map((it) => [String(it.topic), it]));
        const todo = open.filter((x) => byTopic.has(String(x.guid)));
        await ownIds();
        for (const [i, x] of todo.entries()) {
          const it = byTopic.get(String(x.guid)) as Json;
          srep2.set([`${t('Taking pictures')} ${i + 1} / ${todo.length}`]);
          spotlight([String(it.a), String(it.b)]);
          look(it.camera as Json, false);
          await drawn();
          const cam = it.camera as Json;
          await bim.call('POST', `bcf/topics/${encodeURIComponent(String(x.guid))}/viewpoints`, { onto: true, snapshot: shot(), camera: { position: cam.position, direction: cam.direction, up: cam.up, fov: cam.fov }, selection: [it.a, it.b] });
        }
        spotlight([]);
        return todo.length;
      };
      const issue = async (): Promise<void> => {
        const p = await pickPath('save', 'Save BCF', 'clashes.bcf', BCF, 'Save');
        if (!p) return;
        await pictures();
        const r = await bim.call<Json>('POST', 'bcf/save', { path: p, version: '2.1' });
        if (r) srep2.set([`${(r.result as Json).topics} ${t('topics')} · ${p}`]);
      };
      sset.input.addEventListener('change', () => void loadItems());
      cs.body.append(sname, sgroup.el, ignore, buttons(button('Save as a clash set', () => void bim.call<Json>('POST', 'clash/sets', {
        ...settings(), name: sname.value.trim() || `${bim.model(a.get())?.name ?? t('The building')} ${t('against')} ${bim.model(b.get() || a.get())?.name ?? t('The building')}`, group_by: sgroup.get(),
        ignore_pairs: ignore.value.split(',').map((p) => p.split('/').map((x) => x.trim())).filter((p) => p.length === 2 && p[0] && p[1]),
      }).then((r) => { if (r) void loadSets(String((r.result as Json).id)).then(() => void loadItems()); }))), sset.el,
      buttons(button('Run this set', () => { srep2.set([t('Checking...')]); void bim.call<Json>('POST', `clash/sets/${encodeURIComponent(sset.get())}/run`).then((r) => {
        if (!r) { srep2.set([t('The check did not run. See the message above.')], true); return; }
        const x = r.result as Json;
        srep2.set([`${x.found} ${t('clashes')} · ${x.new} ${t('new')} · ${x.resolved} ${t('resolved')}`, x.ignored ? `${x.ignored} ${t('ignored by the set\'s rules')}` : '']);
        void loadSets(); void loadItems();
      }); }, 'primary'), button('Run every set', () => void (async () => {
        const opts = Array.from((sset.input as HTMLSelectElement).options).map((o) => o.value);
        let total = 0;
        for (const id of opts) { const r = await bim.call<Json>('POST', `clash/sets/${encodeURIComponent(id)}/run`); if (r) total += Number((r.result as Json).found); }
        srep2.set([`${opts.length} ${t('sets')} · ${total} ${t('clashes')}`]); void loadSets(); void loadItems();
      })())), sstat.el, srep2.el, slist, every.el, buttons(button('Set them', () => void setAll()), button('Save the topics as BCF...', () => void issue())));
      let setDoc = '';
      bim.onChange(() => { if (bim.docId !== setDoc) { setDoc = bim.docId; void loadSets().then(() => void loadItems()); } });

      body.append(cl.root, cs.root, ck.root, cp.root, lk.root);
      const paint = (): void => {
        fillModels(a.input as HTMLSelectElement, '');
        fillModels(b.input as HTMLSelectElement, t('Model A against itself'));
        fillModels(cm.input as HTMLSelectElement, '', false);
        fillModels(pm.input as HTMLSelectElement, '', false);
        setClass(gap.el, 'is-off', mode.get() !== 'clearance');
        fillKinds(ka.input as HTMLSelectElement, a.get());
        fillKinds(kb.input as HTMLSelectElement, b.get() || a.get());
        const res = ((bim.coord?.clash as Json | undefined)?.results ?? []) as Json[];
        renderClashes(res.slice(0, SHOWN).map((c, i) => ({ ...c, i })));
        if (bim.tintSource === 'clash' && lit.length) paintPairs(lit);
        void loadCompare();
        const links = (bim.coord?.links ?? []) as Json[];
        lrep.set(links.length ? links.map((l) => `${bim.model(String(l.id))?.name ?? l.id}: ${l.exists === false ? t('file missing') : l.changed ? t('changed on disk, reloading') : t('up to date')}`) : [t('No linked IFC files.')]);
      };
      for (const c of [mode, a, b]) c.input.addEventListener('change', paint);
      bim.onSwitch(() => { lit = []; on = ''; });
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
