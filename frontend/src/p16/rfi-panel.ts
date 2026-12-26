import '../styles/requests.css';
import { commands } from '../ui/commands';
import { registerDockPanel, type DockPanel } from '../ui/dock';
import { el, q, setClass, setText } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { docUrl, req, text } from '../u8/net';
import { watched } from './fresh';
import { button, buttons, emptyWord, keyedList, numberCtl, section, selectCtl, textField, tip } from './kit';
import { picks } from './review-marks';
import { detailPart } from './rfi-detail';
import { newPart } from './rfi-new';
import { dueWord, matches, nextUp, peopleList, stateWord, tone } from './rfi-parts';
import { desk, type Kind } from './rfi-store';
import { bim, type Json } from './store';

const OUT: FileKind[] = [{ name: 'PDF report', extensions: ['pdf'] }, { name: 'Excel workbook', extensions: ['xlsx'] }, { name: 'CSV table', extensions: ['csv'] }, { name: 'BCF issues', extensions: ['bcf'] }];
const SHARED: FileKind[] = [{ name: 'Shared review', extensions: ['fcreview'] }];
const NEW: Array<[Kind, string, string]> = [['rfi', 'Request', 'New Request for Information'], ['submittal', 'Submittal', 'New Submittal'], ['round', 'Review round', 'New Review Round'], ['transmittal', 'Transmittal', 'New Transmittal']];
const VIEWS = [['mine', 'For you'], ['open', 'Open'], ['late', 'Late'], ['all', 'All']] as const;
const reveal = (): void => { document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: 'panel:reveal:bimrequests' } })); };
const isB = (): boolean => bim.isBim();
let start: ((kind: Kind) => void) | null = null;

export function requestsPanel(): DockPanel {
  return {
    id: 'bimrequests', label: 'Requests and rounds', icon: 'people', order: 64,
    build(body) {
      body.classList.add('bim-panel', 'rfi-panel');
      const make = newPart(), detail = detailPart(), people = peopleList();
      start = (kind) => make.open(kind);
      const bar = el('<div class="rfi-bar"><span></span></div>');
      setText(bar.firstElementChild, t('New'));
      for (const [kind, label, title] of NEW) { const b = button(label, () => make.open(kind)); b.title = t(title); bar.append(b); }

      let view = 'open';
      const tabs = el('<div class="rfi-tabs" role="tablist"></div>');
      const tab = VIEWS.map(([id, label]) => {
        const b = el<HTMLButtonElement>('<button class="bim-tab" type="button" role="tab"><span></span> <b></b></button>');
        setText(q(b, 'span'), t(label));
        b.dataset.view = id;
        b.addEventListener('click', () => { view = id; paint(); });
        tabs.append(b);
        return b;
      });
      const kind = selectCtl('Show', [['', 'Every kind'], ['rfi', 'Requests'], ['submittal', 'Submittals'], ['round', 'Review rounds'], ['transmittal', 'Transmittals']], () => paint());
      const find = textField('Find', '');
      find.input.addEventListener('input', () => paint());
      const list = emptyWord(el('<div class="bim-list rfi-list" role="listbox" tabindex="0"></div>'), '');
      const render = keyedList<Json>(list, () => {
        const r = el('<div class="rfi-row" role="option"><b class="rfi-no"></b><span class="rfi-title"></span><span class="rfi-pill"></span><span class="rfi-next"></span><span class="rfi-due"></span></div>');
        r.addEventListener('click', () => desk.pick(r.dataset.id === desk.picked ? '' : r.dataset.id ?? ''));
        return r;
      }, (r, x) => {
        r.dataset.id = String(x.id);
        r.dataset.tone = tone(x);
        setText(q(r, '.rfi-no'), String(x.number));
        setText(q(r, '.rfi-title'), String(x.title));
        setText(q(r, '.rfi-pill'), stateWord(x));
        setText(q(r, '.rfi-next'), nextUp(x));
        setText(q(r, '.rfi-due'), dueWord(x));
        setClass(r, 'is-on', x.id === desk.picked);
        r.setAttribute('aria-selected', String(x.id === desk.picked));
      }, (x) => String(x.id));
      let rows: Json[] = [];
      list.addEventListener('keydown', (e) => {
        const d = e.key === 'ArrowDown' ? 1 : e.key === 'ArrowUp' ? -1 : 0;
        if (!d || !rows.length) return;
        e.preventDefault();
        e.stopPropagation();
        const i = rows.findIndex((x) => x.id === desk.picked);
        desk.pick(String(rows[Math.min(rows.length - 1, Math.max(0, i < 0 ? 0 : i + d))].id));
        list.querySelector('.is-on')?.scrollIntoView({ block: 'nearest' });
      });

      const out = section('Lists and reports');
      const filter = (): Json => ({ ...(kind.get() ? { kind: kind.get() } : {}), ...(view === 'all' ? {} : { [view]: true }), ...(find.get() ? { text: find.get() } : {}) });
      out.body.append(tip(t('Writes what the list above shows: a PDF with a register and each paper, a workbook with one sheet per kind, what is open and the log, or BCF topics.')),
        buttons(button('Export the list...', () => void pickPath('save', 'Export Requests', 'requests.pdf', OUT, 'Export').then(async (p) => { const r = p ? await desk.write(p, filter()) : null; if (r) toast(`${t('Saved')} ${r.path}`, 'info'); })),
          button('Send to Issues', () => void req<Json>('POST', docUrl(bim.docId, 'requests/issues'), { filter: filter() }).then((r) => { bim.schedule(0); toast(`${(r.result as Json).added} ${t('added')}, ${(r.result as Json).updated} ${t('updated')} ${t('in Issues and checks')}`, 'info'); }).catch((e) => toast(text(e), 'error')))));

      const sh = section('Work together with one file');
      const where = el('<div class="rfi-where"></div>'), state = el('<div class="rfi-state" role="status"></div>');
      const begin = button('Start a shared file...', () => void pickPath('save', 'Start a Shared Review', 'review.fcreview', SHARED, 'Start').then((p) => { if (p) void desk.sync(p); }), 'primary');
      const join = button('Join a shared file...', () => void pickPath('open', 'Join a Shared Review', '', SHARED, 'Join').then((p) => { if (p) void desk.sync(p); }));
      const now = button('Compare now', () => void desk.sync());
      const stop = button('Stop', () => void desk.leave());
      sh.body.append(tip(t('Put one file into a folder that all of you can reach, such as a network drive or a synchronised folder. Requests, rounds, markups and the drawing sets go through it by themselves; drafts stay with you. No server and no account are needed.')), where, state, buttons(begin, join, now, stop));

      const set = section('Your name and the project');
      const me = textField('Your name', desk.me, (v) => desk.setName(v));
      const put = (k: string) => (v: string): void => { if (String(desk.setup[k] ?? '') !== v) void desk.call('PUT', '/setup', { [k]: v }); };
      const project = textField('Project', '', put('project')), no = textField('Project number', '', put('number'));
      const days = numberCtl('Working days for an answer', 5, () => { if (days.get() !== null) put('days')(String(days.get())); });
      set.body.append(tip(t('Your name signs what you do here and decides what is listed under For you. Use the same name as the others do for you.')), me.el, project.el, no.el, days.el);

      body.append(people.el, bar, tabs, kind.el, find.el, list, make.root, detail.root, sh.root, out.root, set.root);
      desk.seen = () => body.offsetParent !== null;

      let mark = '';
      const paint = (): void => {
        const counts: Record<string, unknown> = { mine: desk.sum.mine, open: desk.sum.open, late: desk.sum.late, all: desk.sum.all };
        for (const b of tab) { const id = b.dataset.view ?? ''; setText(q(b, 'b'), String(counts[id] ?? 0)); setClass(b, 'is-on', id === view); b.setAttribute('aria-selected', String(id === view)); setClass(b, 'is-late', id === 'late' && Number(counts.late ?? 0) > 0); }
        rows = desk.all.filter((x) => matches(x, view, kind.get(), find.input.value.trim()) || x.id === desk.picked);
        const none = desk.all.length ? t('Nothing here. Choose All to see every paper.') : t('No requests yet. Pick a markup or a sheet, then choose Request.');
        if (list.dataset.none !== none) list.dataset.none = none;
        render(rows);
        make.paint(); detail.paint(); people.paint();
        const path = String(desk.share.path ?? '');
        setText(where, path || t('This project is not shared.'));
        where.title = path;
        setText(state, desk.state);
        setClass(state, 'is-bad', desk.bad);
        for (const [b, on] of [[begin, !path], [join, !path], [now, !!path], [stop, !!path]] as const) setClass(b, 'is-gone', !on);
        me.set(desk.name()); project.set(String(desk.setup.project ?? '')); no.set(String(desk.setup.number ?? '')); days.set(Number(desk.setup.days ?? 5));
      };
      desk.onChange(paint);
      bim.onChange(() => {
        const id = picks.ids()[0] ?? '';
        if (id !== mark) {
          mark = id;
          const x = id ? desk.all.find((p) => ((p.links ?? []) as Json[]).some((k) => (k.place as Json | null)?.mark === id)) : undefined;
          if (x && x.id !== desk.picked) { desk.pick(String(x.id)); return; }
        }
        make.paint(); detail.paint();
      });
      paint();
      return { show: () => { if (isB()) void desk.load(); } };
    },
  };
}

registerDockPanel(watched(requestsPanel()));
commands.add(
  { id: 'p16-requests-panel', label: 'Requests and Rounds Panel', icon: 'people', group: 'Window', run: reveal, enabled: isB },
  ...NEW.map(([kind, , label]) => ({ id: `p16-new-${kind}`, label: `${label}...`, icon: 'people', group: 'BIM', run: () => { reveal(); start?.(kind); }, enabled: isB })),
);
