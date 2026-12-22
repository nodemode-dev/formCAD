import { agentsApi, type AgentGrant, type AgentsGranted, type AgentsState } from '../../io/api-agents';
import { events } from '../../io/events';
import { el, patchList, q, setHidden, setText } from '../dom';
import { t } from '../i18n';
import { checkRow } from '../panels/controls';

const LASTS = { session: 'Until FormCAD closes', always: 'Always' } as const;

type Kept = HTMLElement & { grant?: AgentGrant };

/** What agents may do now, since when, and the buttons that take it back. */
export function grantRows(): { el: HTMLElement; apply(s: Partial<AgentsGranted>): void } {
  const root = el(`<div class="ag-grants">
    <b class="ag-sub"></b>
    <div class="ap-list ag-list" role="list"></div>
    <p class="cv-note ag-none"></p>
    <p class="cv-note ag-msg is-bad ag-broken" role="status" hidden></p>
    <button class="cv-btn ag-all" type="button"></button>
    <b class="ag-sub"></b>
    <div class="ap-list ag-folders" role="list"></div>
    <p class="cv-note ag-nofolder"></p>
    <form class="ag-add"><input class="cv-input" type="text" spellcheck="false" autocomplete="off"><button class="cv-btn" type="submit"></button></form>
    <p class="cv-note ag-msg is-bad ag-error" role="status" hidden></p>
  </div>`);
  const [allowed, granted] = Array.from(root.querySelectorAll<HTMLElement>('.ag-sub'));
  if (allowed) setText(allowed, t('What agents may do now'));
  if (granted) setText(granted, t('Folders agents may use'));
  setText(q(root, '.ag-none'), t('No agent has a permission of its own. FormCAD asks when one wants to change a drawing or write a file.'));
  setText(q(root, '.ag-nofolder'), t('No folder is granted, so agents can neither open nor write files.'));
  setText(q(root, '.ag-broken'), t('The list of permissions was changed outside FormCAD, so none of them counts and FormCAD asks again.'));
  setText(q(root, '.ag-all'), t('Take all back'));
  setText(q(root, '.ag-add button'), t('Grant folder'));
  const input = q<HTMLInputElement>(root, '.ag-add input');
  input.placeholder = t('Folder on this computer');
  input.setAttribute('aria-label', t('Folder on this computer'));
  const error = q(root, '.ag-error');
  const list = q(root, '.ag-list');
  const folders = q(root, '.ag-folders');

  const act = async (work: Promise<AgentsState>): Promise<boolean> => {
    try {
      apply(await work);
      setHidden(error, true);
      return true;
    } catch (err) {
      setText(error, err instanceof Error ? err.message : t('The engine did not answer'));
      setHidden(error, false);
      return false;
    }
  };
  const filesAll = checkRow(t('Every outside agent may write files in these folders without asking'), (v) => { void act(agentsApi.set({ filesAll: v })); });
  root.insertBefore(filesAll.el, error);

  const line = (label: string, onRemove: (n: Kept) => void): Kept => {
    const n = el('<div class="ap-item" role="listitem"><div class="ap-head"><b class="ap-name"></b><span class="ap-state"></span><button class="cv-btn" type="button"></button></div><p class="ap-meta"></p></div>') as Kept;
    setText(q(n, 'button'), t(label));
    q(n, 'button').addEventListener('click', () => onRemove(n));
    return n;
  };
  const apply = (s: Partial<AgentsGranted>): void => {
    if (!s.grants || !s.folders) return;
    patchList(list, s.grants, {
      key: (g) => g.id,
      create: () => line('Take back', (n) => { if (n.grant) void act(agentsApi.revoke(n.grant.id)); }),
      update: (n, g) => {
        (n as Kept).grant = g;
        setText(q(n, '.ap-name'), g.agent || t('A program without a name'));
        setText(q(n, '.ap-state'), t(LASTS[g.lasts]));
        const what = g.level === 'files' ? t('Write files in {folder}').replace('{folder}', g.folder) : t('Change drawings');
        const since = t('since {time}').replace('{time}', new Date(g.since * 1000).toLocaleString());
        setText(q(n, '.ap-meta'), [what, since, ...(g.proof === 'key' ? [t('with its key')] : g.proof === 'name' ? [t('known by name only')] : [])].join(' · '));
      },
    });
    patchList(folders, s.folders, {
      key: (f) => f,
      create: () => line('Remove', (n) => { void act(agentsApi.folder(n.dataset.key ?? '', false)); }),
      update: (n, f) => setText(q(n, '.ap-name'), f),
    });
    setHidden(q(root, '.ag-none'), s.grants.length > 0);
    setHidden(q(root, '.ag-all'), s.grants.length < 2);
    setHidden(q(root, '.ag-nofolder'), s.folders.length > 0);
    setHidden(q(root, '.ag-broken'), !s.grantsChangedOutside);
    filesAll.set(!!s.filesAll);
  };
  q(root, '.ag-all').addEventListener('click', () => { void act(agentsApi.revoke(null)); });
  q<HTMLFormElement>(root, '.ag-add').addEventListener('submit', (e) => {
    e.preventDefault();
    if (input.value.trim()) void act(agentsApi.folder(input.value.trim(), true)).then((ok) => { if (ok) input.value = ''; });
  });
  events.on('consent', (e) => { if (e.event === 'grants') apply(e); });
  return { el: root, apply };
}
