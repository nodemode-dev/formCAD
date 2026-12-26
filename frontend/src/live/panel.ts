import { docStore } from '../ui/doc-store';
import type { DockPanel } from '../ui/dock';
import { el, q, setClass, setHidden, setText, setTitle } from '../ui/dom';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { button, buttons, guard, numberCtl, reportBox, section, selectCtl, textField } from '../p16/kit';
import { keyedList, lasts, note } from '../p16/kit';
import { docUrl, req } from '../u8/net';
import { selection } from '../ui/panels/selection-bus';
import { fillSelect, reportBox as lastingReport } from '../p14b/kit';
import { initials, live, stateWords, type Person } from './store';

interface DocRow { id: string; name: string; kind: string; by: string; people: string[] }
interface Listing { docs: DocRow[]; role: string; name: string }
interface Row { rev: number; who: string; agent: boolean; at: number; label: string; count: number }
interface Version { id: string; name: string; note: string; rev: number; who: string; at: number }
interface Compared { from: number; to: number; added: Array<{ handle: number }>; changed: Array<{ handle: number }>; removed: unknown[]; features: Array<{ label: string; how: string }>; records: Array<{ table: string; name: string; how: string }>; areas: string[]; counts: Record<string, number> }
interface VaultRow { id: string; name: string; where: string; state: string; lock: { owner: string; mine: boolean } | null }
interface VaultState { connected: boolean; url?: string; user?: string; error?: string; docs?: VaultRow[] }

const STATE: Record<string, string> = { same: 'In step', 'to push': 'To send', 'to pull': 'To fetch', diverged: 'Both changed', 'both changed': 'Both changed' };
const when = (at: number): string => new Date(at * 1000).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
const mini = (label: string, run: () => void): HTMLButtonElement => {
  const b = el<HTMLButtonElement>('<button class="lv-mini" type="button"></button>');
  setText(b, t(label));
  b.addEventListener('click', (e) => { e.stopPropagation(); run(); });
  return b;
};

export function teamPanel(): DockPanel {
  return {
    id: 'team', label: 'Team', icon: 'people', order: 34, home: true,
    build(body) {
      body.classList.add('lv-panel');
      const now = section('This drawing');
      const state = el('<div class="lv-now"><i class="lv-dot"></i><span class="lv-now-text"></span></div>');
      const why = note();
      const people = el('<div class="lv-people"></div>');
      const alone = note(t('Nobody else is here.'));
      const paintPeople = keyedList<Person>(people, () => el('<button class="lv-person" type="button"><span class="lv-face"></span><span class="lv-person-name"></span><span class="lv-person-doing"></span></button>'), (n, p) => {
        q(n, '.lv-face').style.setProperty('--peer', `var(--peer-${p.color % 8})`);
        setText(q(n, '.lv-face'), initials(p.name));
        setText(q(n, '.lv-person-name'), p.name);
        const holds = Object.values(live.status.holds ?? {}).filter((h) => h.name === p.name).length;
        setText(q(n, '.lv-person-doing'), [p.role === 'viewer' ? t('looking only') : '', p.p?.doing ?? '', holds ? `${t('holds')} ${holds}` : '', p.p?.agent ? t('with an agent') : ''].filter(Boolean).join(' · '));
        setClass(n, 'is-followed', live.following === p.cid);
        setTitle(n, live.following === p.cid ? t('Click to stop following') : t('Click to follow this view'));
        n.onclick = () => live.follow(live.following === p.cid ? '' : p.cid);
      }, (p) => p.cid);
      const shareName = textField('Share this drawing as', '');
      const shareBtn = button('Share this drawing', () => void share(), 'primary');
      const leaveBtn = button('Stop sharing here', () => void leave());
      const holdBtn = button('Hold selection', () => void hold(true));
      const freeBtn = button('Release what I hold', () => void hold(false));
      const linkedRow = buttons(holdBtn, freeBtn, leaveBtn);
      const shareRow = buttons(shareBtn);
      now.body.append(state, why.el, people, alone.el, shareName.el, shareRow, linkedRow);

      const joinS = section('Team server');
      const serverSel = selectCtl('Known servers', [['', t('A new server')]], () => void pickServer());
      const jUrl = lasts(textField('Invitation or server address', '', () => askLess()));
      const jUser = lasts(textField('Your name', ''));
      const jTok = textField('Token from the host', '');
      jTok.input.type = 'password';
      jTok.input.autocomplete = 'off';
      const jFp = textField('Certificate fingerprint (for an https address)', '');
      const invited = (): boolean => jUrl.get().trim().toLowerCase().startsWith('formcad-team:');
      const askLess = (): void => { for (const f of [jTok, jFp]) setHidden(f.el, !!serverSel.get() || invited()); };
      jUrl.input.addEventListener('input', askLess);
      const shared = el('<div class="lv-list"></div>');
      const sharedNote = note(t('Paste the invitation from the host, give your name and press Join.'));
      const paintShared = keyedList<DocRow>(shared, () => { const n = el('<div class="lv-row"><span class="lv-row-main"></span><span class="lv-row-sub"></span></div>'); return n; }, (n, d) => {
        setText(q(n, '.lv-row-main'), d.name);
        setText(q(n, '.lv-row-sub'), [t(d.kind), d.people.length ? d.people.join(', ') : ''].filter(Boolean).join(' · '));
        if (!n.querySelector('.lv-mini')) n.append(mini('Open', () => void openShared(d.id)));
      }, (d) => d.id);
      const joinBtn = button('Join', () => void join(), 'primary');
      joinS.body.append(serverSel.el, jUrl.el, jUser.el, jTok.el, jFp.el, buttons(joinBtn, button('Refresh', () => void list())), sharedNote.el, shared);

      const past = section('History');
      const vName = textField('Name this version', '');
      const versions = el('<div class="lv-list"></div>');
      const changes = el('<div class="lv-list lv-changes"></div>');
      const rep = reportBox(4);
      let marked: number | null = null;
      const rowOf = (n: HTMLElement, rev: number, title: string, sub: string): void => {
        setText(q(n, '.lv-row-main'), title);
        setText(q(n, '.lv-row-sub'), sub);
        if (!n.querySelector('.lv-mini')) n.append(mini('Compare', () => void compare(rev)), mini('Open', () => void openCopy(rev, title)), mini('Restore', () => void restore(rev, title)));
        setClass(n, 'is-selected', marked === rev);
      };
      const make = (): HTMLElement => el('<div class="lv-row"><span class="lv-row-main"></span><span class="lv-row-sub"></span></div>');
      const paintVersions = keyedList<Version>(versions, make, (n, v) => rowOf(n, v.rev, v.name, `${v.who} · ${when(v.at)}${v.note ? ` · ${v.note}` : ''}`), (v) => v.id);
      const paintChanges = keyedList<Row>(changes, make, (n, r) => rowOf(n, r.rev, r.label || t('Change'), `${r.who}${r.agent ? ` (${t('agent')})` : ''} · ${when(r.at)}`), (r) => String(r.rev));
      past.body.append(vName.el, buttons(button('Save version', () => void saveVersion(), 'primary')), versions, note(t('Latest changes')).el, changes, rep.el);

      const host = section('Host on this computer');
      const hName = lasts(textField('Project name', 'project'));
      const hAddr = lasts(selectCtl('Who can join', [['127.0.0.1', t('This computer only')]]));
      const hPort = lasts(numberCtl('Port', 8295));
      const hrep = lastingReport(2);
      const invites = buttons(button('Copy invitation to edit', () => void copyInvite(false)), button('Copy invitation to look', () => void copyInvite(true)));
      setHidden(invites, true);
      host.body.append(note(t('This computer keeps the shared drawings. On the network everything is encrypted. Send each person an invitation; it is one line of text that opens this project, so give it only to them.')).el, hName.el, hAddr.el, hPort.el,
        buttons(button('Start hosting', () => void startHost(false), 'primary'), button('Stop', () => void stopHost()), button('New tokens', () => void startHost(true))), hrep.el, invites);

      const vault = section('Vault on the team server');
      const vnote = note();
      const vlist = el('<div class="lv-list"></div>');
      const paintVault = keyedList<VaultRow>(vlist, () => { const n = make(); return n; }, (n, d) => {
        setText(q(n, '.lv-row-main'), d.name);
        setText(q(n, '.lv-row-sub'), [t(STATE[d.state] ?? d.state), d.lock ? `${t('locked by')} ${d.lock.mine ? t('you') : d.lock.owner}` : ''].filter(Boolean).join(' · '));
        n.querySelectorAll('.lv-mini').forEach((b) => b.remove());
        if (d.where !== 'server') n.append(mini('Send', () => void vaultDo('push', d.id)));
        if (d.where !== 'here') n.append(mini('Fetch', () => void vaultDo('pull', d.id)), mini(d.lock?.mine ? 'Unlock' : 'Lock', () => void vaultLock(d.id, !d.lock?.mine)));
      }, (d) => `${d.id}|${d.state}|${d.lock?.mine ?? ''}|${d.lock?.owner ?? ''}`);
      vault.body.append(vnote.el, vlist, buttons(button('Connect the vault', () => void vaultConnect(), 'primary'), button('Refresh', () => void vaultList()), button('Disconnect', () => void vaultOff())));

      body.append(now.root, joinS.root, past.root, vault.root, host.root);

      const paint = (): void => {
        const s = live.status;
        for (const n of [now.root, past.root]) setHidden(n, !docStore.activeId);
        setText(q(state, '.lv-now-text'), s.linked ? `${stateWords(s)} · ${s.name ?? ''} · ${s.user ?? ''}` : stateWords(s));
        setClass(state, 'is-live', s.state === 'live');
        setClass(state, 'is-away', s.linked && s.state !== 'live' && s.state !== 'refused');
        setClass(state, 'is-stopped', s.state === 'refused');
        why.set(s.why ?? '', s.state === 'refused');
        const rows = [...live.people.values()];
        paintPeople(rows);
        setHidden(alone.el, !s.linked || rows.length > 0);
        setHidden(shareName.el, s.linked);
        setHidden(shareRow, s.linked);
        setHidden(linkedRow, !s.linked);
      };
      const url = (): string => serverSel.get() || jUrl.get();
      const servers = async (): Promise<void> => {
        const r = await guard(() => req<{ servers: Array<{ url: string; user: string }> }>('GET', '/api/team/servers'));
        if (!r) return;
        const was = serverSel.get();
        fillSelect(serverSel.input as HTMLSelectElement, [['', t('A new server')], ...r.servers.map((s) => [s.url, s.url] as [string, string])]);
        if (r.servers[0] && !was) { serverSel.set(r.servers[0].url); jUser.set(r.servers[0].user); }
        void pickServer();
      };
      const pickServer = async (): Promise<void> => {
        const known = !!serverSel.get();
        setHidden(jUrl.el, known);
        askLess();
        if (known) await list();
      };
      const list = async (): Promise<void> => {
        if (!url() || !serverSel.get() && invited()) return;
        try {
          const r = await req<Listing>('POST', '/api/team/docs', { url: url() });
          paintShared(r.docs);
          sharedNote.set(r.docs.length ? `${t('Signed in as')} ${r.name}${r.role === 'viewer' ? ` · ${t('looking only')}` : ''}` : t('This project shares nothing yet. Share the open drawing from above.'));
        } catch (e) {
          paintShared([]);
          sharedNote.set(e instanceof Error ? e.message : '', true);
        }
      };
      const join = async (): Promise<void> => {
        const r = await guard(() => req<Listing & { url: string }>('POST', '/api/team/join', { url: url(), token: jTok.get(), user: jUser.get(), fingerprint: jFp.get() }));
        if (!r) return;
        jTok.input.value = '';
        jUrl.set('');
        await servers();
        serverSel.set(r.url);
        await pickServer();
      };
      const share = async (): Promise<void> => {
        const id = docStore.activeId;
        if (!id) { toast(t('Open a document first.'), 'info'); return; }
        const r = await guard(() => req('POST', docUrl(id, 'team/share'), { url: url(), name: shareName.get() || (docStore.current()?.name ?? '') }));
        if (r) { await live.refresh(); void list(); void history(); }
      };
      const leave = async (): Promise<void> => {
        const id = docStore.activeId;
        if (!id) return;
        const r = await guard(() => req<{ kept_back: number }>('POST', docUrl(id, 'team/leave')));
        if (r) toast(r.kept_back ? t('Stopped sharing. {n} changes had not been sent; they are only in this copy.').replace('{n}', String(r.kept_back)) : t('Stopped sharing. This copy is yours alone now.'), 'info');
      };
      const hold = async (on: boolean): Promise<void> => {
        const id = docStore.activeId;
        if (!id) return;
        const ids = on ? selection.handles.map((h) => `e/${h}`) : Object.entries(live.status.holds ?? {}).filter(([, h]) => h.mine && h.keep).map(([k]) => k);
        if (!ids.length) { toast(on ? t('Select the objects to hold first.') : t('You hold nothing.'), 'info'); return; }
        await guard(() => req('POST', docUrl(id, on ? 'team/reserve' : 'team/release'), { ids }));
      };
      const openShared = async (doc: string): Promise<void> => {
        const r = await guard(() => req<{ id: string }>('POST', '/api/team/open', { url: url(), doc }));
        if (r) { await docStore.refresh(); docStore.switchTo(r.id); }
      };
      const history = async (): Promise<void> => {
        const id = docStore.activeId;
        if (!id || !live.linked) { paintVersions([]); paintChanges([]); return; }
        if (live.status.state !== 'live') return;
        try {
          const r = await req<{ rows: Row[]; versions: Version[] }>('GET', docUrl(id, 'team/history?limit=60'));
          paintVersions(r.versions);
          paintChanges(r.rows);
        } catch { return; }
      };
      const saveVersion = async (): Promise<void> => {
        const id = docStore.activeId;
        if (!id || !vName.get()) { toast(t('Give the version a name.'), 'info'); return; }
        const r = await guard(() => req('POST', docUrl(id, 'team/versions'), { name: vName.get() }));
        if (r) { vName.input.value = ''; void history(); }
      };
      const compare = async (rev: number): Promise<void> => {
        const id = docStore.activeId;
        if (!id) return;
        const c = await guard(() => req<Compared>('GET', docUrl(id, `team/compare?older=${rev}`)));
        if (!c) return;
        marked = rev;
        rep.set([`${t('Since then')}: ${c.counts.added} ${t('added')}, ${c.counts.changed} ${t('changed')}, ${c.counts.removed} ${t('removed')}`,
          c.features.length ? `${t('Features')}: ${c.features.slice(0, 6).map((f) => `${f.label} ${t(f.how)}`).join(', ')}` : '',
          c.records.length ? `${t('Layers and styles')}: ${c.records.slice(0, 6).map((r) => `${r.name} ${t(r.how)}`).join(', ')}` : '',
          c.areas.length ? `${t('Areas')}: ${c.areas.map((a) => t(a)).join(', ')}` : ''].filter(Boolean));
        const handles = [...c.added, ...c.changed].map((x) => x.handle).slice(0, 2000);
        selection.select(handles);
        void history();
      };
      const openCopy = async (rev: number, title: string): Promise<void> => {
        const id = docStore.activeId;
        if (!id) return;
        const r = await guard(() => req<{ id: string }>('POST', docUrl(id, 'team/copy'), { rev, title: `${docStore.current()?.name ?? ''} ${title}`.trim() }));
        if (r) { await docStore.refresh(); docStore.switchTo(r.id); }
      };
      const restore = async (rev: number, title: string): Promise<void> => {
        const id = docStore.activeId;
        if (!id) return;
        const r = await guard(() => req<{ changed: number }>('POST', docUrl(id, 'team/restore'), { rev }));
        if (r) toast(r.changed ? `${t('Restored')} ${title}. ${t('Undo brings back what was there.')}` : t('Nothing has changed since then.'), 'info');
      };
      const startHost = async (renew: boolean): Promise<void> => {
        if (renew) await req('DELETE', '/api/team/host').catch(() => null);
        try {
          const r = await req<Record<string, string>>('POST', '/api/team/host', { project: hName.get(), host: hAddr.get(), port: hPort.get() ?? 8295, renew });
          paintHost(r);
          serverSel.set('');
          jUrl.set(String(r.invite));
          await pickServer();
          if (jUser.get().trim()) await join();
          else { toast(t('Give your name under Team server and press Join, so the others see who you are.'), 'info'); jUser.input.focus(); }
        } catch (e) { hrep.set([e instanceof Error ? e.message : ''], true); }
      };
      const paintHost = (r: Record<string, unknown>): void => {
        setHidden(invites, !r.url);
        hrep.set(r.url ? [`${t('Hosting')} ${String(r.project)} · ${String(r.url)}`, r.fingerprint ? `${t('Fingerprint')}: ${String(r.fingerprint)}` : t('This computer only, not encrypted.')] : [t('Not hosting.')]);
      };
      const stopHost = async (): Promise<void> => { const r = await guard(() => req('DELETE', '/api/team/host')); if (r) paintHost({}); };
      const hostNow = async (): Promise<void> => {
        const r = await guard(() => req<{ url?: string; project?: string; fingerprint?: string; addresses: string[]; last: { project: string; host: string; port: number } | null }>('GET', '/api/team/host'));
        if (!r) return;
        fillSelect(hAddr.input as HTMLSelectElement, [...r.addresses.map((a) => [a, `${t('Computers on the network')} (${a})`] as [string, string]), ['127.0.0.1', t('This computer only')]]);
        const was = r.last?.host ?? '';
        hAddr.set(was === '127.0.0.1' || r.addresses.includes(was) ? was : r.addresses[0] ?? '127.0.0.1');
        if (r.last) { hName.set(r.last.project); hPort.set(r.last.port); }
        paintHost(r);
      };
      const copyInvite = async (look: boolean): Promise<void> => {
        const r = await guard(() => req<Record<string, string>>('POST', '/api/team/host', { project: hName.get() }));
        if (!r) return;
        const text = look ? r.viewer_invite : r.invite;
        try {
          await navigator.clipboard.writeText(text);
          toast(t('The invitation is copied. Send it to one person.'), 'info');
        } catch { hrep.set([text]); }
      };
      const vaultList = async (): Promise<void> => {
        const s = await guard(() => req<VaultState>('GET', '/api/vault/default/remote'));
        if (!s) return;
        paintVault(s.docs ?? []);
        vnote.set(!s.connected ? t('Connect the vault to a team server to send and fetch versions, and to lock a file for everyone.') : s.error ?? `${s.url} · ${s.user}`, !!s.error);
      };
      const vaultConnect = async (): Promise<void> => {
        const r = await guard(() => req<VaultState>('POST', '/api/vault/default/remote', { url: url(), token: jTok.get(), user: jUser.get(), fingerprint: jFp.get() }));
        if (r) await vaultList();
      };
      const vaultOff = async (): Promise<void> => { await guard(() => req('DELETE', '/api/vault/default/remote')); await vaultList(); };
      const vaultDo = async (what: 'push' | 'pull', doc: string): Promise<void> => {
        const r = await guard(() => req<{ versions: number; bytes: number; message?: string }>('POST', `/api/vault/default/remote/${what}`, { doc }));
        if (r) toast(r.message ?? (r.versions ? `${r.versions} ${t(what === 'push' ? 'versions sent' : 'versions fetched')}` : t('Already in step.')), r.message ? 'error' : 'info');
        await vaultList();
      };
      const vaultLock = async (doc: string, on: boolean): Promise<void> => {
        await guard(() => req('POST', '/api/vault/default/remote/lock', { doc, on }));
        await vaultList();
      };

      let later = 0;
      const soon = (): void => { if (!later) later = window.setTimeout(() => { later = 0; if (past.root.isConnected && !past.root.classList.contains('is-folded')) void history(); }, 800); };
      live.on((what) => {
        if (what === 'state' || what === 'people' || what === 'holds') paint();
        if (what === 'state' || what === 'versions') void history();
      });
      past.head.addEventListener('click', () => void history());
      vault.head.addEventListener('click', () => void vaultList());
      document.addEventListener('formcad:team-doc', soon);
      docStore.onChange(paint);
      paint();
      let first = true;
      return { show: () => { paint(); if (first) { first = false; void servers(); void vaultList(); void hostNow(); } void history(); } };
    },
  };
}
