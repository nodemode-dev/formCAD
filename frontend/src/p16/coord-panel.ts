import * as THREE from 'three';
import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, keyedList, numberCtl, pickIfc, reportBox, section, selectCtl } from './kit';
import { bimStage } from './stage';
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

function look(cam: Json): void {
  const vp = bimStage.vp;
  if (!vp || !cam?.target) return;
  const tgt = cam.target as [number, number, number];
  const d = new THREE.Vector3(...(cam.direction as [number, number, number])).normalize().multiplyScalar(-2500);
  vp.rig.fitBox([tgt[0] + Math.min(d.x, 0) - 600, tgt[1] + Math.min(d.y, 0) - 600, tgt[2] - 600], [tgt[0] + Math.max(d.x, 0) + 600, tgt[1] + Math.max(d.y, 0) + 600, tgt[2] + Math.max(d.z, 0) + 600], true);
}

export function coordPanel(): DockPanel {
  return {
    id: 'bimcoord', label: 'Coordination', icon: 'issue', order: 67,
    build(body) {
      body.classList.add('bim-panel');
      const cl = section('Clash check');
      const a = selectCtl('Model A', []);
      const b = selectCtl('Model B', []);
      const mode = selectCtl('Find', [['intersection', 'Hard clashes'], ['clearance', 'Too close'], ['collision', 'Touching']]);
      const gap = numberCtl('Clearance (mm)', 50);
      const topics = checkCtl('Add a BCF topic for each clash', true);
      const crep = reportBox(1);
      const clist = el('<div class="bim-list bim-clashes" role="list"></div>');
      const run = async (): Promise<void> => {
        crep.set([t('Checking...')]);
        const r = await bim.call<Json>('POST', 'clash', { a: a.get(), b: b.get(), mode: mode.get(), clearance: gap.get() ?? 50, topics: topics.get() });
        if (!r) { crep.set([t('The check did not run. See the message above.')], true); return; }
        const res = r.result as Json;
        crep.set([`${res.count} ${t('clashes')}${res.topics ? ` · ${res.topics} ${t('topics added')}` : ''}`]);
        bim.setTint('clash');
      };
      cl.body.append(a.el, b.el, mode.el, gap.el, topics.el, buttons(button('Run clash check', () => void run(), 'primary'), button('Show colours', () => bim.setTint('clash')), button('Clear colours', () => bim.setTint(''))), crep.el, clist);
      const renderClashes = keyedList<Json>(clist, () => {
        const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span></div>');
        r.addEventListener('click', () => { const i = Number(r.dataset.i); const c = ((bim.coord?.clash as Json)?.results ?? [])[i] as Json | undefined; if (c) look(c.camera as Json); });
        return r;
      }, (r, c) => {
        r.dataset.i = String(c.i);
        setText(q(r, '.bim-name'), `${String(c.a_class).slice(3)} ${c.a_name || c.a} · ${String(c.b_class).slice(3)} ${c.b_name || c.b}`);
        setText(q(r, '.bim-meta'), `${c.type} · ${Math.round(Number(c.distance))} mm`);
      }, (c) => `${c.a}|${c.b}`);

      const ck = section('Model checks');
      const cm = selectCtl('Model', []);
      const krep = reportBox(5);
      ck.body.append(cm.el, buttons(button('Run checks', () => void bim.call<Json>('POST', 'checks', { model: cm.get() }).then((r) => {
        if (!r) return;
        const counts = Object.entries((r.counts ?? {}) as Json);
        const first = ((r.issues ?? []) as Json[]).slice(0, 4).map((x) => `${x.check}: ${String(x.class).slice(3)} ${x.guid}${x.detail ? ` (${x.detail})` : ''}`);
        krep.set(counts.length ? [counts.map(([k, v]) => `${v} ${k}`).join(' · '), ...first] : [t('No problems found.')]);
      }))), krep.el);

      const cp = section('Compare versions');
      const pm = selectCtl('Model', []);
      const prep = reportBox(2);
      cp.body.append(pm.el, buttons(button('Compare with a newer file...', () => void pickIfc().then(async (p) => {
        if (!p) return;
        prep.set([t('Comparing...')]);
        const r = await bim.call<Json>('POST', 'compare', { model: pm.get(), path: p });
        if (!r) { prep.set([t('The compare did not run.')], true); return; }
        const res = r.result as Json;
        prep.set([`${res.added} ${t('added')} · ${res.changed} ${t('changed')} · ${res.deleted} ${t('deleted')}`, t('Added elements are green, changed ones amber.')]);
        bim.setTint('compare');
      })), button('Clear compare', () => void bim.call('DELETE', 'compare').then(() => { prep.set(['']); bim.setTint(''); }))), prep.el);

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
      const sgroup = selectCtl('Group by', [['class', 'Class pair'], ['a', 'Element in A'], ['b', 'Element in B'], ['none', 'No grouping']]);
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
        const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="bim-acts"><select class="bim-select" aria-label="Status"></select></span></div>');
        const sel = q<HTMLSelectElement>(r, 'select');
        for (const s of ['New', 'Active', 'Reviewed', 'Approved', 'Resolved']) sel.appendChild(new Option(t(s), s));
        sel.addEventListener('click', (e) => e.stopPropagation());
        sel.addEventListener('change', () => void bim.call('PATCH', `clash/sets/${encodeURIComponent(sset.get())}/items/${encodeURIComponent(r.dataset.key ?? '')}`, { status: sel.value }).then(() => { void loadItems(); void loadSets(); }));
        r.addEventListener('click', () => { const it = items.find((x) => x.key === r.dataset.key); if (it?.camera) look(it.camera as Json); });
        return r;
      }, (r, it) => {
        r.dataset.key = String(it.key);
        setText(q(r, '.bim-name'), `${String(it.a_class).slice(3)} ${it.a_name || it.a} · ${String(it.b_class).slice(3)} ${it.b_name || it.b}`);
        setText(q(r, '.bim-meta'), [it.group, `${Math.round(Number(it.distance))} mm`, it.assignee].filter(Boolean).join(' · '));
        const sel = q<HTMLSelectElement>(r, 'select');
        if (document.activeElement !== sel && sel.value !== it.status) sel.value = String(it.status);
      }, (it) => String(it.key));
      let items: Json[] = [];
      const loadItems = async (): Promise<void> => {
        if (!sset.get()) { items = []; renderItems([]); return; }
        const r = await bim.call<Json>('GET', `clash/sets/${encodeURIComponent(sset.get())}/items${sstat.get() ? `?status=${encodeURIComponent(sstat.get())}` : ''}`).catch(() => null);
        items = (((r as Json | null)?.items ?? []) as Json[]).slice(0, 300);
        renderItems(items);
      };
      sset.input.addEventListener('change', () => void loadItems());
      cs.body.append(sname, sgroup.el, ignore, buttons(button('Save as a clash set', () => void bim.call<Json>('POST', 'clash/sets', {
        name: sname.value.trim() || `${a.get()} ${t('against')} ${b.get() || a.get()}`, a: a.get(), b: b.get(), mode: mode.get(), clearance: gap.get() ?? 50, group_by: sgroup.get(),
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
      })())), sstat.el, srep2.el, slist);
      let setDoc = '';
      bim.onChange(() => { if (bim.docId !== setDoc) { setDoc = bim.docId; void loadSets().then(() => void loadItems()); } });

      body.append(cl.root, cs.root, ck.root, cp.root, lk.root);
      const paint = (): void => {
        fillModels(a.input as HTMLSelectElement, '');
        fillModels(b.input as HTMLSelectElement, t('Model A against itself'));
        fillModels(cm.input as HTMLSelectElement, '', false);
        fillModels(pm.input as HTMLSelectElement, '', false);
        setClass(gap.el, 'is-off', mode.get() !== 'clearance');
        const res = ((bim.coord?.clash as Json | undefined)?.results ?? []) as Json[];
        renderClashes(res.slice(0, 200).map((c, i) => ({ ...c, i })));
        const links = (bim.coord?.links ?? []) as Json[];
        lrep.set(links.length ? links.map((l) => `${bim.model(String(l.id))?.name ?? l.id}: ${l.exists === false ? t('file missing') : l.changed ? t('changed on disk, reloading') : t('up to date')}`) : [t('No linked IFC files.')]);
      };
      mode.input.addEventListener('change', paint);
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
