import * as THREE from 'three';
import { buffer, docUrl, req, text } from '../u8/net';
import { el, q, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { BCF, button, buttons, checkCtl, IDS, keyedList, note, reportBox, section, selectCtl, textField } from './kit';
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

function shot(): string {
  const c = bimStage.vp?.snapshot();
  if (!c || !c.width || !c.height) return '';
  const k = Math.min(1, 1280 / Math.max(c.width, c.height));
  const out = document.createElement('canvas');
  out.width = Math.max(1, Math.round(c.width * k));
  out.height = Math.max(1, Math.round(c.height * k));
  out.getContext('2d')?.drawImage(c, 0, 0, out.width, out.height);
  return out.toDataURL('image/png');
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
      const tprio = selectCtl('Priority', [['', 'No priority'], ['Low', 'Low'], ['Normal', 'Normal'], ['High', 'High'], ['Critical', 'Critical']]);
      const tassign = textField('Assigned to', '');
      const tdue = textField('Due (YYYY-MM-DD)', '');
      const tsnap = checkCtl('Keep a picture of the view', true);
      const bver = selectCtl('Save as', [['3.0', 'BCF 3.0'], ['2.1', 'BCF 2.1']]);
      bcf.body.append(filter.el, empty.el, list, title.el, kind.el, tprio.el, tassign.el, tdue.el, comment.el, tsnap.el,
        buttons(button('Add topic at this view', () => void addTopic(), 'primary')),
        bver.el, buttons(button('Open BCF...', () => void pickPath('open', 'Open BCF', '', BCF, 'Open').then((p) => { if (p) void bim.call('POST', 'bcf/open', { path: p }); })),
          button('Save BCF...', () => void pickPath('save', 'Save BCF', String(bim.sum?.bcf?.path ?? 'issues.bcf'), BCF, 'Save').then((p) => { if (p) void bim.call('POST', 'bcf/save', { path: p, version: bver.get() }); }))));

      const srv = section('BCF server');
      const surl = textField('Server address', '');
      const sproj = selectCtl('Project', []);
      const stok = textField('Access token', '');
      (stok.input as HTMLInputElement).type = 'password';
      const srep = reportBox(2);
      const sAct = async (path: string, body2?: Json): Promise<void> => {
        const r = await bim.call<Json>('POST', path, body2 ?? {});
        if (!r) return;
        const x = r.result as Json;
        srep.set(path.endsWith('connect') ? [`${t('Connected to')} ${x.name} (BCF ${x.version})`] : path.endsWith('pull') ? [`${x.added} ${t('added')}, ${x.updated} ${t('updated')}`, ...((x.conflicts ?? []) as Json[]).slice(0, 1).map((c) => `${t('Changed here and on the server, kept yours')}: ${c.title}`)]
          : path.endsWith('push') ? [`${x.topics} ${t('topics')}, ${x.comments} ${t('comments')}, ${x.viewpoints} ${t('views')} ${t('sent')}`] : [t('Disconnected')], !!((x.conflicts ?? []) as Json[]).length);
      };
      srv.body.append(note(t('A BCF API 2.1 or 3.0 server you name. The token is stored in this computer\'s secret store, never in the project.')).el, surl.el, stok.el,
        buttons(button('List projects', () => void req<Json>('POST', '/api/bim/bcf/server/projects', { url: surl.get(), token: stok.get() }).then((r) => {
          const rows = (r.projects ?? []) as Json[];
          (sproj.input as HTMLSelectElement).replaceChildren(...rows.map((p) => new Option(String(p.name), String(p.id))));
          srep.set([`${rows.length} ${t('projects')}`]);
        }).catch((err) => srep.set([text(err)], true)))), sproj.el,
        buttons(button('Connect', () => void sAct('bcf/server/connect', { url: surl.get(), project: sproj.get(), token: stok.get() }).then(() => stok.set('')), 'primary'),
          button('Pull', () => void sAct('bcf/server/pull')), button('Push', () => void sAct('bcf/server/push')), button('Disconnect', () => void sAct('bcf/server/disconnect'))), srep.el);

      let open = '';
      const render = keyedList<Json>(list, () => {
        const row = el('<div class="bim-topic" role="listitem"><div class="bim-topic-head"><span class="bim-topic-title"></span><span class="bim-topic-status"></span></div><div class="bim-topic-meta"></div>' +
          '<div class="bim-topic-body"><img class="bim-topic-shot is-off" alt=""><div class="bim-topic-desc"></div>' +
          '<div class="bim-topic-fields"><select class="cv-input" data-f="priority"></select><input class="cv-input" data-f="assigned" type="text" spellcheck="false"><input class="cv-input" data-f="due" type="date"><input class="cv-input" data-f="labels" type="text" spellcheck="false"></div>' +
          '<div class="bim-topic-comments"></div>' +
          '<div class="bim-topic-acts"><select class="cv-input bim-topic-set"></select><input class="cv-input bim-topic-say" type="text" spellcheck="false"><button class="bim-mini" type="button" data-a="say"></button><button class="bim-mini" type="button" data-a="view"></button>' +
          '<button class="bim-mini" type="button" data-a="addview"></button><button class="bim-mini" type="button" data-a="del"></button></div></div></div>');
        const sel = q<HTMLSelectElement>(row, '.bim-topic-set');
        for (const s of STATUS) { const o = document.createElement('option'); o.value = s; o.textContent = t(s); sel.appendChild(o); }
        const prio = q<HTMLSelectElement>(row, '[data-f="priority"]');
        for (const s of ['', 'Low', 'Normal', 'High', 'Critical']) prio.appendChild(new Option(s ? t(s) : t('No priority'), s));
        q<HTMLInputElement>(row, '[data-f="assigned"]').placeholder = t('Assigned to');
        q<HTMLInputElement>(row, '[data-f="labels"]').placeholder = t('Labels, comma separated');
        setText(q(row, '[data-a="say"]'), t('Comment'));
        setText(q(row, '[data-a="view"]'), t('Go to view'));
        setText(q(row, '[data-a="addview"]'), t('Add this view'));
        setText(q(row, '[data-a="del"]'), t('Delete'));
        const say = q<HTMLInputElement>(row, '.bim-topic-say');
        say.placeholder = t('Add a comment');
        for (const inp of row.querySelectorAll<HTMLInputElement>('input')) inp.addEventListener('keydown', (e) => e.stopPropagation());
        const patch = (b: Json): void => void bim.call('PATCH', `bcf/topics/${encodeURIComponent(row.dataset.guid ?? '')}`, b);
        sel.addEventListener('change', () => patch({ status: sel.value }));
        prio.addEventListener('change', () => patch({ priority: prio.value }));
        for (const f of ['assigned', 'due', 'labels']) {
          q<HTMLInputElement>(row, `[data-f="${f}"]`).addEventListener('change', (e) => {
            const v = (e.target as HTMLInputElement).value;
            patch(f === 'labels' ? { labels: v.split(',').map((x) => x.trim()).filter(Boolean) } : { [f]: v });
          });
        }
        row.addEventListener('click', (e) => {
          const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a;
          const g = row.dataset.guid ?? '';
          if (a === 'say') { if (say.value.trim()) void bim.call('PATCH', `bcf/topics/${encodeURIComponent(g)}`, { comment: say.value.trim() }).then((r) => { if (r) say.value = ''; }); return; }
          if (a === 'view') { showTopic(g); return; }
          if (a === 'addview') { void bim.call('POST', `bcf/topics/${encodeURIComponent(g)}/viewpoints`, { camera: cameraNow(), selection: bim.pick ? [bim.pick.guid] : [], snapshot: shot() }); return; }
          if (a === 'del') { void bim.call('DELETE', `bcf/topics/${encodeURIComponent(g)}`); return; }
          if ((e.target as Element).closest('.bim-topic-head')) { open = open === g ? '' : g; paint(); }
        });
        return row;
      }, (row, tp) => {
        row.dataset.guid = String(tp.guid);
        setText(q(row, '.bim-topic-title'), String(tp.title));
        setText(q(row, '.bim-topic-status'), `${t(String(tp.type || 'Issue'))} · ${t(String(tp.status || 'Open'))}`);
        const meta = [tp.priority ? t(String(tp.priority)) : '', tp.assigned ? `${t('to')} ${tp.assigned}` : '', tp.due ? `${t('due')} ${String(tp.due).slice(0, 10)}` : '', ...((tp.labels ?? []) as string[])].filter(Boolean).join(' · ');
        setText(q(row, '.bim-topic-meta'), meta);
        const keepVal = (sel2: string, v: string): void => { const n = q<HTMLInputElement>(row, sel2); if (document.activeElement !== n && n.value !== v) n.value = v; };
        keepVal('[data-f="priority"]', String(tp.priority ?? ''));
        keepVal('[data-f="assigned"]', String(tp.assigned ?? ''));
        keepVal('[data-f="due"]', String(tp.due ?? '').slice(0, 10));
        keepVal('[data-f="labels"]', ((tp.labels ?? []) as string[]).join(', '));
        const vpShot = ((tp.viewpoints ?? []) as Json[]).find((v) => v.snapshot);
        const img = q<HTMLImageElement>(row, '.bim-topic-shot');
        const want = open === tp.guid && vpShot ? `${tp.guid}|${vpShot.guid}` : '';
        if (want && img.dataset.for !== want) {
          img.dataset.for = want;
          void buffer(docUrl(bim.docId, `bim/bcf/topics/${encodeURIComponent(String(tp.guid))}/snapshot?viewpoint=${encodeURIComponent(String(vpShot?.guid ?? ''))}`)).then((data) => {
            if (!data || img.dataset.for !== want) return;
            const url = URL.createObjectURL(new Blob([data], { type: 'image/png' }));
            const probe = new Image();
            probe.src = url;
            void probe.decode().then(() => { if (img.src.startsWith('blob:')) URL.revokeObjectURL(img.src); img.src = url; setClass(img, 'is-off', false); }).catch(() => URL.revokeObjectURL(url));
          });
        }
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
        const r = await bim.call('POST', 'bcf/topics', { title: title.get(), type: kind.get(), status: 'Open', model: bim.pick?.model ?? '', selection: bim.pick ? [bim.pick.guid] : [], camera: cameraNow(), comment: comment.get(),
          priority: tprio.get(), assigned: tassign.get(), due: tdue.get(), snapshot: tsnap.get() ? shot() : '' });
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
      body.append(bcf.root, srv.root, ids.root);
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
