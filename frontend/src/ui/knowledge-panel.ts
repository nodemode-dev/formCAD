import { button, buttons, keyedList, note, reportBox, section, textField } from '../p16/kit';
import { req, text } from '../u8/net';
import type { DockPanel } from './dock';
import { el, setText } from './dom';
import { t } from './i18n';

type Json = Record<string, unknown>;
const tail = (p: string): string => p.split(/[\\/]/).pop() ?? p;

export function knowledgePanel(): DockPanel {
  return {
    id: 'knowledge', label: 'Knowledge', icon: 'search', order: 140,
    build(body) {
      body.classList.add('bim-panel', 'kn-panel');
      const sp = section('Knowledge spaces');
      const rep = reportBox(2);
      const list = el('<div class="bim-table-wrap"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
      (list.querySelector('thead tr') as HTMLElement).replaceChildren(...['Space', 'Files', 'Parts', ''].map((h) => { const th = el('<th></th>'); setText(th, t(h)); return th; }));
      const rows = keyedList<Json>(list.querySelector('tbody') as HTMLElement, (s) => {
        const tr = el('<tr><td></td><td></td><td></td><td></td></tr>');
        const rm = button('Remove', () => void call('DELETE', `/api/knowledge/spaces/${encodeURIComponent(String(s.name))}`).then(() => load()));
        (tr.children[3] as HTMLElement).append(rm);
        return tr;
      }, (tr, s) => {
        setText(tr.children[0] as HTMLElement, String(s.name));
        (tr.children[0] as HTMLElement).title = String(s.folder);
        setText(tr.children[1] as HTMLElement, String(s.files) + (Number(s.unreadable) ? ` (${s.unreadable} ${t('unreadable')})` : ''));
        setText(tr.children[2] as HTMLElement, String(s.parts));
      }, (s) => String(s.name));
      const name = textField('Name', 'Practice');
      const folder = textField('Folder', '');
      const call = async (method: string, path: string, b?: unknown): Promise<Json | null> => {
        try { return await req<Json>(method, path, b); } catch (e) { rep.set([text(e)], true); return null; }
      };
      const load = async (): Promise<void> => {
        const r = await call('GET', '/api/knowledge');
        if (r) rows((r.spaces ?? []) as Json[]);
      };
      const done = (r: Json | null): void => {
        if (r) rep.set([`${r.files} ${t('files read')}, ${r.parts} ${t('parts')} · ${r.unchanged} ${t('unchanged')}, ${r.skipped} ${t('skipped')}`, ((r.errors ?? []) as Json[]).length ? `${((r.errors ?? []) as Json[]).length} ${t('files could not be read')}` : '']);
        void load();
      };
      sp.body.append(note(t('Folders of your own documents (PDF, Word, text, Markdown, HTML, DXF notes) that the assistant can search. They are read and indexed on this computer only.')).el,
        list, name.el, folder.el,
        buttons(button('Add folder', () => void call('POST', '/api/knowledge/spaces', { name: name.get(), folder: folder.get() }).then(done), 'primary'),
          button('Read again', () => void call('POST', '/api/knowledge/index', {}).then(done))), rep.el);

      const se = section('Search');
      const q = textField('Search for', '');
      const srep = reportBox(1);
      const out = el('<div class="kn-results"></div>');
      const hits = keyedList<Json>(out, () => el('<div class="kn-hit"><div class="kn-where"></div><div class="kn-snip"></div></div>'), (n, r) => {
        setText(n.children[0] as HTMLElement, `${tail(String(r.file))}${r.where ? ` · ${r.where}` : ''} · ${r.space}`);
        (n.children[0] as HTMLElement).title = String(r.file);
        setText(n.children[1] as HTMLElement, String(r.snippet));
      }, (r) => `${r.file}#${r.part}`);
      const run = async (): Promise<void> => {
        if (!q.get().trim()) return;
        const r = await call('GET', `/api/knowledge/search?q=${encodeURIComponent(q.get())}&limit=12`);
        if (!r) return;
        const res = (r.results ?? []) as Json[];
        hits(res);
        srep.set([res.length ? `${res.length} ${res.length === 1 ? t('passage') : t('passages')}` : t('Nothing found.')]);
      };
      (q.input as HTMLInputElement).addEventListener('keydown', (e) => { if (e.key === 'Enter') void run(); });
      se.body.append(q.el, buttons(button('Search', () => void run(), 'primary')), srep.el, out);
      body.append(sp.root, se.root);
      return { show: () => void load() };
    },
  };
}
