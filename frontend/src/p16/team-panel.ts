import type { DockPanel } from '../ui/dock';
import { t } from '../ui/i18n';
import { req, text } from '../u8/net';
import { button, buttons, note, numberCtl, reportBox, section, textField } from './kit';
import { bim, type Json } from './store';

export function teamPanel(): DockPanel {
  return {
    id: 'bimteam', label: 'Team', icon: 'bim', order: 120,
    build(body) {
      body.classList.add('bim-panel');
      const hb = section('Host a shared project');
      const hName = textField('Project name', 'project');
      const hAddr = textField('Listen on (127.0.0.1 for this computer only)', '127.0.0.1');
      const hPort = numberCtl('Port', 8295);
      const hrep = reportBox(4);
      hb.body.append(note(t('Hosting runs on this computer. On a network address the server is encrypted with its own certificate; give each person who should join the address, the token and the fingerprint.')).el, hName.el, hAddr.el, hPort.el, buttons(button('Start hosting', async () => {
        try {
          const r = await req<Json>('POST', '/api/team/host', { project: hName.get(), host: hAddr.get(), port: hPort.get() ?? 8295 });
          hrep.set([`${t('Address')}: ${r.url}`, `${t('Token')}: ${r.token}`, r.fingerprint ? `${t('Fingerprint')}: ${r.fingerprint}` : t('This computer only, not encrypted.'), t('The token is shown once; copy it now.')]);
          jUrl.set(String(r.local)); jTok.set(String(r.token)); jFp.set(String(r.fingerprint ?? ''));
        } catch (e) { hrep.set([text(e)], true); }
      }), button('Stop', async () => { await req('DELETE', '/api/team/host'); hrep.set([t('Not hosting.')]); })), hrep.el);

      const jb = section('Join');
      const jUrl = textField('Server address', 'http://127.0.0.1:8295');
      const jTok = textField('Project token', '');
      (jTok.input as HTMLInputElement).type = 'password';
      const jFp = textField('Certificate fingerprint (for an https address)', '');
      const jUser = textField('Your name', '');
      const srep = reportBox(4);
      const ids = textField('Element ids to reserve (comma separated, empty for the selection)', '');
      jb.body.append(jUrl.el, jTok.el, jFp.el, jUser.el, buttons(button('Join', async () => {
        const r = await bim.docCall<Json>('POST', 'team/join', { url: jUrl.get(), token: jTok.get(), user: jUser.get(), fingerprint: jFp.get() });
        if (r) { jTok.set(''); void refresh(); }
      }, 'primary'), button('Leave', () => void bim.docCall('POST', 'team/leave').then(() => refresh()))), ids.el, buttons(button('Reserve', () => {
        const list = ids.get().split(',').map((x) => x.trim()).filter(Boolean);
        const picked = bim.pick?.model === 'B' ? [String(bim.pick.guid)] : [];
        void bim.docCall('POST', 'team/reserve', { ids: list.length ? list : picked }, false).then(() => refresh());
      }), button('Release mine', () => void bim.docCall('POST', 'team/release', { ids: [] }, false).then(() => refresh()))), srep.el);

      body.append(hb.root, jb.root);
      let linked = false;
      let busy = false;
      const refresh = async (): Promise<void> => {
        if (!bim.docId) return;
        const s = await bim.docCall<Json>('GET', 'team', undefined, false);
        if (!s) return;
        linked = !!s.linked;
        if (!linked) { srep.set([t('This project is not shared.')]); return; }
        if (s.error) { srep.set([String(s.error)], true); return; }
        const others = Object.entries((s.others ?? {}) as Record<string, string>);
        srep.set([`${s.user} · ${t('rev')} ${s.rev} · ${(s.users as string[]).join(', ')}`, `${t('Reserved by you')}: ${((s.mine ?? []) as string[]).join(', ') || t('nothing')}`, `${t('Reserved by others')}: ${others.map(([i, u]) => `${i} (${u})`).join(', ') || t('nothing')}`]);
      };
      window.setInterval(() => {
        if (!linked || busy || document.hidden) return;
        busy = true;
        void bim.docCall<Json>('POST', 'team/sync', undefined, false).then((r) => { if (r && Number(r.applied) > 0) bim.schedule(0); }).finally(() => { busy = false; });
      }, 4000);
      void refresh();
      return { show: () => void refresh() };
    },
  };
}
