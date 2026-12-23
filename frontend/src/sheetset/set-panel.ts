import { button, buttons, checkCtl, guard, keyedList, reportBox, section, selectCtl, textField } from '../p16/kit';
import { exec, failure } from '../ui/dialogs/engine';
import type { DockPanel } from '../ui/dock';
import { docStore } from '../ui/doc-store';
import { el, q, setClass, setDisabled, setText, store, stored } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { icon } from '../ui/icons';
import { trackWork } from '../ui/output/job-feed';
import { toast } from '../ui/toast';
import { sets, typeCommand, type SheetRow, type SheetSet } from './api';

const LAST = 'formCAD.sheetSet';
const SET: FileKind[] = [{ name: 'Sheet set', extensions: ['fcset'] }];
const DRAWING: FileKind[] = [{ name: 'Drawings', extensions: ['fcad', 'dxf', 'dwg'] }];
const PDF: FileKind[] = [{ name: 'PDF document', extensions: ['pdf'] }];
const ZIP: FileKind[] = [{ name: 'Zip archive', extensions: ['zip'] }];

type Line = { key: string; head: string; sheet: SheetRow | null };
const tail = (p: string): string => p.split(/[\\/]/).pop() ?? p;
const swapExt = (p: string, ext: string): string => p.replace(/\.[^.\\/]+$/, '') + ext;

export function setPanel(): DockPanel {
  return {
    id: 'sheetset', label: 'Sheet Set Manager', icon: 'sheetSet', order: 24,
    build(body) {
      body.classList.add('ss-panel');
      let cur: SheetSet | null = null;
      let picked = new Set<string>();
      let anchor = '';
      let busy = false;

      const which = selectCtl('Sheet set', []);
      const pick = which.input as HTMLSelectElement;
      const list = el('<div class="ss-list" role="listbox" aria-multiselectable="true" tabindex="0"></div>');
      list.setAttribute('aria-label', t('Sheets'));
      const empty = el('<p class="ss-empty"></p>');
      setText(empty, t('Make a sheet set, or open one, and add the drawings whose layouts belong together.'));
      const stage = el('<div class="ss-stage"></div>');
      stage.append(list, empty);
      const rep = reportBox(3);

      const say = (lines: string[], bad = false): void => rep.set(lines, bad);
      const run = async <T>(fn: () => Promise<T>): Promise<T | null> => {
        if (busy) return null;
        busy = true;
        sync();
        try {
          return await fn();
        } catch (e) {
          say([failure(e)], true);
          return null;
        } finally {
          busy = false;
          sync();
        }
      };
      const change = async (action: string, args: Record<string, unknown>): Promise<SheetSet | null> => {
        const at = cur?.path;
        if (!at) return null;
        const got = await run(() => sets.act(at, action, args));
        if (got) { say([]); show(got); }
        return got;
      };

      const names = (): string[] => cur ? cur.sheets.filter((s) => picked.has(s.id)).map((s) => s.id) : [];
      const only = (): SheetRow | null => { const ids = names(); return ids.length === 1 ? cur?.sheets.find((s) => s.id === ids[0]) ?? null : null; };

      const paintRow = keyedList<Line>(list, (x) => {
        if (!x.sheet) return el('<div class="ss-group" role="presentation"></div>');
        const r = el(`<div class="ss-row" role="option" draggable="true"><span class="ss-num"></span><span class="ss-title"></span><span class="ss-flag" aria-hidden="true">${icon('warning', 14)}</span><span class="ss-file"></span></div>`);
        r.dataset.id = x.sheet.id;
        return r;
      }, (n, x) => {
        if (!x.sheet) { setText(n, x.head); return; }
        const s = x.sheet;
        setText(q(n, '.ss-num'), s.number || '-');
        setText(q(n, '.ss-title'), s.title);
        const where = s.found ? `${tail(s.file)} · ${s.layout}` : `${t('Missing')}: ${s.file}`;
        setText(q(n, '.ss-file'), where);
        if (n.title !== s.full) n.title = s.full;
        setClass(n, 'is-lost', !s.found);
        setClass(n, 'is-quiet', !s.publish);
        const on = picked.has(s.id);
        setClass(n, 'is-on', on);
        if (n.getAttribute('aria-selected') !== String(on)) n.setAttribute('aria-selected', String(on));
      }, (x) => x.key);

      const paint = (): void => {
        const lines: Line[] = [];
        let last = '';
        for (const s of cur?.sheets ?? []) {
          if (s.group !== last) {
            last = s.group;
            const g = cur?.groups.find((v) => v.id === s.group);
            if (g) lines.push({ key: `g:${g.id}`, head: g.name, sheet: null });
          }
          lines.push({ key: s.id, head: '', sheet: s });
        }
        for (const g of cur?.groups ?? []) if (!cur?.sheets.some((s) => s.group === g.id)) lines.push({ key: `g:${g.id}`, head: g.name, sheet: null });
        paintRow(lines);
        setClass(empty, 'is-off', !!cur && cur.sheets.length > 0);
        const s = only();
        for (const [f, v] of [[number, s?.number], [title, s?.title], [group, s ? cur?.groups.find((g) => g.id === s.group)?.name ?? '' : '']] as const) {
          f.set(v ?? '');
          setDisabled(f.input, !s);
        }
        publishIt.set(!!s?.publish);
        setDisabled(publishIt.input as HTMLInputElement, !s);
        paintProps();
        sync();
      };

      const show = (st: SheetSet): void => {
        cur = st;
        picked = new Set([...picked].filter((id) => st.sheets.some((s) => s.id === id)));
        store(LAST, st.path);
        if (!Array.from(pick.options).some((o) => o.value === st.path)) pick.add(new Option(st.name, st.path));
        for (const o of Array.from(pick.options)) if (o.value === st.path && o.textContent !== st.name) o.textContent = st.name;
        if (pick.value !== st.path) pick.value = st.path;
        paint();
      };

      const load = async (path: string): Promise<void> => {
        const got = await run(() => sets.act(path, 'info'));
        if (got) { say([]); show(got); }
      };

      const refresh = async (): Promise<void> => {
        const known = await sets.known(docStore.activeId).catch(() => null);
        if (!known) return;
        for (const p of known.recent) if (!Array.from(pick.options).some((o) => o.value === p)) pick.add(new Option(tail(p).replace(/\.fcset$/, ''), p));
        const want = known.here || cur?.path || stored(LAST) || known.recent[0] || '';
        if (want && (known.here || known.recent.includes(want))) await load(want);
        else paint();
      };

      const go = async (s: SheetRow): Promise<void> => {
        const doc = await docStore.openPath(s.full);
        if (doc) await exec('layout', { action: 'set', name: s.layout });
      };

      list.addEventListener('click', (e) => {
        const id = (e.target as Element).closest<HTMLElement>('.ss-row')?.dataset.id;
        if (!id || !cur) return;
        const ids = cur.sheets.map((s) => s.id);
        if (e.shiftKey && anchor) {
          const [a, b] = [ids.indexOf(anchor), ids.indexOf(id)].sort((x, y) => x - y);
          picked = new Set(ids.slice(Math.max(0, a), b + 1));
        } else if (e.ctrlKey || e.metaKey) {
          if (picked.has(id)) picked.delete(id); else picked.add(id);
          anchor = id;
        } else { picked = new Set([id]); anchor = id; }
        paint();
      });
      list.addEventListener('dblclick', (e) => {
        const s = cur?.sheets.find((x) => x.id === (e.target as Element).closest<HTMLElement>('.ss-row')?.dataset.id);
        if (s) void go(s);
      });
      list.addEventListener('keydown', (e) => {
        if (!cur?.sheets.length) return;
        const ids = cur.sheets.map((s) => s.id);
        const at = ids.indexOf(anchor);
        const step = e.key === 'ArrowDown' ? 1 : e.key === 'ArrowUp' ? -1 : 0;
        if (step) {
          e.preventDefault();
          anchor = ids[Math.max(0, Math.min(ids.length - 1, at + step))];
          picked = new Set([anchor]);
          paint();
          list.querySelector<HTMLElement>(`[data-id="${anchor}"]`)?.scrollIntoView({ block: 'nearest' });
        } else if (e.key === 'Enter') { e.preventDefault(); const s = only(); if (s) void go(s); }
      });
      let over: HTMLElement | null = null;
      const mark = (n: HTMLElement | null): void => { if (over !== n) { setClass(over, 'is-over', false); over = n; setClass(over, 'is-over', true); } };
      list.addEventListener('dragstart', (e) => {
        const id = (e.target as Element).closest<HTMLElement>('.ss-row')?.dataset.id;
        if (!id) return;
        if (!picked.has(id)) { picked = new Set([id]); anchor = id; paint(); }
        e.dataTransfer?.setData('text/plain', id);
        if (e.dataTransfer) e.dataTransfer.effectAllowed = 'move';
      });
      list.addEventListener('dragover', (e) => {
        const n = (e.target as Element).closest<HTMLElement>('.ss-row, .ss-group');
        if (!n) return;
        e.preventDefault();
        mark(n);
      });
      list.addEventListener('dragend', () => mark(null));
      list.addEventListener('drop', (e) => {
        e.preventDefault();
        const n = (e.target as Element).closest<HTMLElement>('.ss-row, .ss-group');
        mark(null);
        const ids = names();
        if (!n || !ids.length) return;
        const id = n.dataset.id;
        if (id) { if (!picked.has(id)) void change('move', { sheets: ids, before: id }); return; }
        const g = cur?.groups.find((v) => v.name === n.textContent);
        if (g) void change('move', { sheets: ids, group: g.name, index: 0 });
      });

      const number = textField('Number', '', (v) => { const s = only(); if (s) void change('edit', { sheet: s.id, number: v }); });
      const title = textField('Title', '', (v) => { const s = only(); if (s) void change('edit', { sheet: s.id, title: v }); });
      const group = textField('Group', '', (v) => { const s = only(); if (s) void change('edit', { sheet: s.id, group: v }); });
      const publishIt = checkCtl('Publish this sheet', true, () => { const s = only(); if (s) void change('edit', { sheet: s.id, publish: publishIt.get() }); });

      const first = textField('First number', '101');
      const props = el('<div class="ss-props"></div>');
      const pname = textField('New field', '');
      const paintProps = keyedProps(props, (name, value) => void change('props', { props: { [name]: value } }), () => cur?.props ?? {});

      const makeSet = async (): Promise<void> => {
        const p = await pickPath('save', 'New Sheet Set', 'sheets.fcset', SET, 'Create');
        if (!p) return;
        const got = await run(() => sets.act(p, 'new'));
        if (got) { say([]); picked.clear(); show(got); }
      };
      const openSet = async (): Promise<void> => { const p = await pickPath('open', 'Open Sheet Set', '', SET, 'Open'); if (p) await load(p); };
      const addDrawing = async (): Promise<void> => {
        const p = await pickPath('open', 'Add the Layouts of a Drawing', docStore.current()?.path ?? '', DRAWING, 'Add');
        if (!p) return;
        const s = only();
        await change('add', { file: p, group: s ? cur?.groups.find((g) => g.id === s.group)?.name ?? '' : '' });
      };
      const shift = (by: number): void => {
        const ids = names();
        if (!cur || !ids.length) return;
        const all = cur.sheets.map((s) => s.id);
        const at = by < 0 ? all.indexOf(ids[0]) - 1 : all.indexOf(ids[ids.length - 1]) + 1;
        if (at >= 0 && at < all.length) void change('move', by < 0 ? { sheets: ids, before: all[at] } : { sheets: ids, after: all[at] });
      };
      const checkSet = async (): Promise<void> => {
        const at = cur?.path;
        if (!at) return;
        const got = await run(() => sets.act<{ problems: Array<{ text: string }> }>(at, 'check'));
        if (!got) return;
        const n = got.problems.length;
        say(n ? [t('{n} problems found.').replace('{n}', String(n)), ...got.problems.slice(0, 2).map((p) => p.text)] : [t('Files and numbers are in order.')], n > 0);
      };
      const publish = async (all: boolean): Promise<void> => {
        const at = cur?.path;
        if (!at) return;
        const out = await pickPath('save', 'Publish Sheet Set', swapExt(at, '.pdf'), PDF, 'Publish');
        if (!out) return;
        const got = await run(() => trackWork(`${t('Publish')} ${tail(out)}`, () => sets.publish(at, out, all ? null : names(), withIndex.get())));
        if (!got) return;
        say([`${got.sheets} ${t('sheets')}, ${got.pages} ${t('pages')}: ${got.path}`, ...got.notes.slice(0, 2)], got.notes.length > 0);
        toast(`${t('Published')} ${tail(got.path)}`);
      };
      const pack = async (): Promise<void> => {
        const at = cur?.path;
        if (!at) return;
        const out = await pickPath('save', 'Package Sheet Set', swapExt(at, '.zip'), ZIP, 'Package');
        if (!out) return;
        const got = await run(() => trackWork(`${t('Package')} ${tail(out)}`, () => sets.pack(at, out)));
        if (!got) return;
        const bad = [...got.missing.map((m) => `${t('Missing')}: ${m.path}`), ...got.unsaved.map((n) => `${t('Not saved yet')}: ${n}`), ...got.clashes];
        say([`${got.files} ${t('files')}: ${got.path}`, ...bad.slice(0, 2)], bad.length > 0);
      };
      const place = async (): Promise<void> => {
        const at = cur?.path;
        if (!at || !docStore.activeId) return;
        if (await typeCommand('sheetlist', at)) say([t('Click where the sheet list goes. It follows the set from then on.')]);
      };

      const bNew = button('New...', () => void makeSet());
      const bOpen = button('Open...', () => void openSet());
      const bAdd = button('Add drawing...', () => void addDrawing(), 'primary');
      const bUp = button('Up', () => shift(-1));
      const bDown = button('Down', () => shift(1));
      const bGo = button('Open sheet', () => { const s = only(); if (s) void go(s); });
      const bDrop = button('Remove', () => void change('remove', { sheets: names() }));
      const bNumber = button('Renumber', () => void change('renumber', { sheets: names().length > 1 ? names() : null, start: first.get() || '101' }));
      const bCheck = button('Check files', () => void checkSet());
      const bAll = button('Publish set...', () => void publish(true), 'primary');
      const bSome = button('Publish chosen...', () => void publish(false));
      const bPack = button('Package...', () => void pack());
      const bList = button('Place sheet list', () => void place());
      const bField = button('Add field', () => { const n = pname.get(); if (n) void change('props', { props: { [n]: '' } }).then((r) => { if (r) pname.set(''); }); });
      const withIndex = checkCtl('Index page with links', true);

      const sync = (): void => {
        const n = names().length;
        for (const b of [bNew, bOpen]) setDisabled(b, busy);
        for (const b of [bAdd, bField]) setDisabled(b, busy || !cur);
        for (const b of [bNumber, bCheck, bAll, bPack]) setDisabled(b, busy || !cur?.sheets.length);
        for (const b of [bUp, bDown, bDrop, bSome]) setDisabled(b, busy || !n);
        setDisabled(bGo, busy || n !== 1);
        setDisabled(bList, busy || !cur || !docStore.activeId);
      };

      const sheet = section('Selected sheet');
      sheet.body.append(number.el, title.el, group.el, publishIt.el, buttons(bGo, bUp, bDown, bDrop));
      const num = section('Numbers and files');
      num.body.append(first.el, buttons(bNumber, bCheck));
      const fields = section('Title block fields of the set');
      const hint = el('<p class="ss-hint"></p>');
      setText(hint, t('A text in a title block shows them: %{sheet:number}, %{sheet:title}, %{set:name} and %{set:client} for a field called client.'));
      fields.body.append(props, pname.el, buttons(bField), hint);
      const out = section('Publish and hand over');
      out.body.append(withIndex.el, buttons(bAll, bSome), buttons(bPack, bList));
      body.append(which.el, buttons(bNew, bOpen, bAdd), stage, rep.el, sheet.root, num.root, fields.root, out.root);

      pick.addEventListener('change', () => { picked.clear(); void load(pick.value); });
      let seen = docStore.activeId;
      docStore.onChange(() => {
        sync();
        if (docStore.activeId === seen) return;
        seen = docStore.activeId;
        void refresh();
      });
      paint();
      void refresh();
      return { show: () => { if (cur && !busy) void guard(() => load((cur as SheetSet).path)); else if (!cur) void refresh(); } };
    },
  };
}

function keyedProps(host: HTMLElement, save: (name: string, value: string | null) => void, read: () => Record<string, string>): () => void {
  const paint = keyedList<[string, string]>(host, ([name]) => {
    const r = el(`<label class="cv-field ss-prop"><span></span><input class="cv-input" type="text" spellcheck="false" autocomplete="off"><button class="bim-mini" type="button">${icon('close', 12)}</button></label>`);
    setText(q(r, 'span'), name);
    const b = q<HTMLButtonElement>(r, 'button');
    b.title = t('Remove field');
    b.setAttribute('aria-label', `${t('Remove field')} ${name}`);
    const input = q<HTMLInputElement>(r, 'input');
    input.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); input.blur(); } });
    input.addEventListener('change', () => save(name, input.value));
    b.addEventListener('click', (e) => { e.preventDefault(); save(name, null); });
    return r;
  }, (r, [, value]) => {
    const input = q<HTMLInputElement>(r, 'input');
    if (document.activeElement !== input && input.value !== value) input.value = value;
  }, ([name]) => name);
  return () => paint(Object.entries(read()));
}
