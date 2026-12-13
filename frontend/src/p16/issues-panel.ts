import * as THREE from 'three';
import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { BCF, button, buttons, IDS, keyedList, note, reportBox, section, selectCtl, textField } from './kit';
import { bimStage } from './stage';
import { bim, type Json } from './store';

const STATUS = ['Open', 'In Progress', 'Resolved', 'Closed'] as const;
const TYPES = ['Issue', 'Clash', 'Request', 'Remark', 'Fault', 'Inquiry'] as const;

function cameraNow(): Json | null {
  const vp = bimStage.vp;
  if (!vp) return null;
  const s = vp.rig.getSpec();
  const dir = new THREE.Vector3(...s.target).sub(new THREE.Vector3(...s.position)).normalize();
  return { position: s.position, direction: [dir.x, dir.y, dir.z], up: [0, 0, 1], fov: s.fov };
}

function goTo(cam: Json): void {
  const vp = bimStage.vp;
  if (!vp || !cam?.position || !cam?.direction) return;
  const pos = new THREE.Vector3(...(cam.position as [number, number, number]));
  const dir = new THREE.Vector3(...(cam.direction as [number, number, number])).normalize();
  const box = bimStage.layer?.bounds();
  let dist = 5000;
  if (box) {
    const c = new THREE.Vector3((box.min[0] + box.max[0]) / 2, (box.min[1] + box.max[1]) / 2, (box.min[2] + box.max[2]) / 2);
    dist = Math.max(1000, c.sub(pos).dot(dir));
  }
  const target = pos.clone().addScaledVector(dir, dist);
  const fov = Number(cam.fov ?? 60);
  const height = 2 * dist * Math.tan((fov * Math.PI) / 360);
  vp.rig.setSpec({ position: [pos.x, pos.y, pos.z], target: [target.x, target.y, target.z], up: [0, 0, 1], projection: vp.projection, fov, height }, true);
}

export function issuesPanel(): DockPanel {
  return {
    id: 'bimissues', label: 'Issues and checks', icon: 'issue', order: 63,
    build(body) {
      body.classList.add('bim-panel');
      const bcf = section('BCF topics');
      const filter = selectCtl('Show', [['', 'All topics'], ...STATUS.map((s) => [s, s] as const)], () => paint());
      const list = el('<div class="bim-list bim-topics" role="list"></div>');
      const empty = note();
      const title = textField('New topic title', '');
      const kind = selectCtl('Type', TYPES.map((x) => [x, x] as const));
      const comment = textField('Comment', '');
      bcf.body.append(filter.el, empty.el, list, title.el, kind.el, comment.el,
        buttons(button('Add topic at this view', () => void addTopic(), 'primary')),
        buttons(button('Open BCF...', () => void pickPath('open', 'Open BCF', '', BCF, 'Open').then((p) => { if (p) void bim.call('POST', 'bcf/open', { path: p }); })),
          button('Save BCF...', () => void pickPath('save', 'Save BCF', String(bim.sum?.bcf?.path ?? 'issues.bcf'), BCF, 'Save').then((p) => { if (p) void bim.call('POST', 'bcf/save', { path: p, version: '3.0' }); }))));

      let open = '';
      const render = keyedList<Json>(list, () => {
        const row = el('<div class="bim-topic" role="listitem"><div class="bim-topic-head"><span class="bim-topic-title"></span><span class="bim-topic-status"></span></div>' +
          '<div class="bim-topic-body"><div class="bim-topic-desc"></div><div class="bim-topic-comments"></div>' +
          '<div class="bim-topic-acts"><select class="cv-input bim-topic-set"></select><input class="cv-input bim-topic-say" type="text" spellcheck="false"><button class="bim-mini" type="button" data-a="say"></button><button class="bim-mini" type="button" data-a="view"></button></div></div></div>');
        const sel = q<HTMLSelectElement>(row, '.bim-topic-set');
        for (const s of STATUS) { const o = document.createElement('option'); o.value = s; o.textContent = t(s); sel.appendChild(o); }
        setText(q(row, '[data-a="say"]'), t('Comment'));
        setText(q(row, '[data-a="view"]'), t('Go to view'));
        const say = q<HTMLInputElement>(row, '.bim-topic-say');
        say.placeholder = t('Add a comment');
        say.addEventListener('keydown', (e) => e.stopPropagation());
        sel.addEventListener('change', () => void bim.call('PATCH', `bcf/topics/${encodeURIComponent(row.dataset.guid ?? '')}`, { status: sel.value }));
        row.addEventListener('click', (e) => {
          const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a;
          const g = row.dataset.guid ?? '';
          if (a === 'say') { if (say.value.trim()) void bim.call('PATCH', `bcf/topics/${encodeURIComponent(g)}`, { comment: say.value.trim() }).then((r) => { if (r) say.value = ''; }); return; }
          if (a === 'view') { showTopic(g); return; }
          if ((e.target as Element).closest('.bim-topic-head')) { open = open === g ? '' : g; paint(); }
        });
        return row;
      }, (row, tp) => {
        row.dataset.guid = String(tp.guid);
        setText(q(row, '.bim-topic-title'), String(tp.title));
        setText(q(row, '.bim-topic-status'), `${t(String(tp.type || 'Issue'))} · ${t(String(tp.status || 'Open'))}`);
        setText(q(row, '.bim-topic-desc'), String(tp.description ?? ''));
        const cs = ((tp.comments ?? []) as Json[]).map((c) => `${c.author ?? ''}: ${c.text ?? ''}`).join('\n');
        setText(q(row, '.bim-topic-comments'), cs);
        const sel = q<HTMLSelectElement>(row, '.bim-topic-set');
        if (document.activeElement !== sel && sel.value !== tp.status) sel.value = String(tp.status || 'Open');
        setClass(row, 'is-open', open === tp.guid);
        row.dataset.status = String(tp.status || 'Open');
      }, (tp) => String(tp.guid));

      const showTopic = (guid: string): void => {
        const tp = ((bim.sum?.bcf?.topics ?? []) as Json[]).find((x) => x.guid === guid);
        const vp = ((tp?.viewpoints ?? []) as Json[])[0];
        if (vp?.camera) goTo(vp.camera as Json);
        const sel = (vp?.selection ?? []) as string[];
        if (sel.length) {
          for (const [mid, part] of bimStage.layer?.parts ?? []) {
            const hit = part.elements.find((x) => x.guid === sel[0]);
            if (hit) { bim.setPick({ model: mid, id: hit.id, guid: hit.guid, cls: hit.cls }); break; }
          }
        }
      };

      async function addTopic(): Promise<void> {
        if (!title.get()) { title.input.focus(); return; }
        const r = await bim.call('POST', 'bcf/topics', { title: title.get(), type: kind.get(), status: 'Open', model: bim.pick?.model ?? '', selection: bim.pick ? [bim.pick.guid] : [], camera: cameraNow(), comment: comment.get() });
        if (r) { title.set(''); comment.set(''); }
      }

      const ids = section('IDS check');
      const idsPath = textField('IDS file', '');
      const bcfOut = textField('Write failures to BCF (optional)', '');
      const rep = reportBox(6);
      ids.body.append(idsPath.el, buttons(button('Choose IDS...', () => void pickPath('open', 'Choose IDS', '', IDS, 'Choose').then((p) => { if (p) idsPath.set(p); }))), bcfOut.el,
        buttons(button('Run check', () => void runIds(), 'primary')), rep.el);

      async function runIds(): Promise<void> {
        if (!idsPath.get()) { rep.set([t('Choose an IDS file first.')], true); return; }
        rep.set([t('Checking...')]);
        const r = await bim.call<Json>('POST', 'ids/check', { ids_path: idsPath.get(), bcf_out: bcfOut.get() });
        if (!r) { rep.set([t('The check did not run. See the message above.')], true); return; }
        const lines: string[] = [];
        for (const m of (r.result?.reports ?? []) as Json[]) {
          lines.push(`${m.name}: ${m.passed ? t('passes') : t('fails')} (${m.failed_elements} ${t('failing elements')})`);
          for (const s of (m.specifications ?? []) as Json[]) lines.push(`  ${s.status ? t('pass') : t('fail')} · ${s.name}: ${s.passed}/${s.applicable}`);
        }
        rep.set(lines.slice(0, 6), !(r.result?.stamp?.passed));
      }

      const paint = (): void => {
        const topics = ((bim.sum?.bcf?.topics ?? []) as Json[]).filter((x) => !filter.get() || x.status === filter.get());
        empty.set(topics.length ? '' : t('No topics. Add one at the current view, or open a BCF file.'));
        render(topics);
        const last = ((bim.sum?.ids ?? []) as Json[])[0];
        if (last && !idsPath.get()) idsPath.set(String(last.path));
      };
      body.append(bcf.root, ids.root);
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
