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

      body.append(cl.root, ck.root, cp.root, lk.root);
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
