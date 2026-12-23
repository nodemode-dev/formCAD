import { button, buttons, keyedList, reportBox, section } from '../p16/kit';
import { call } from '../io/api';
import { exec, failure } from '../ui/dialogs/engine';
import type { DockPanel } from '../ui/dock';
import { docStore } from '../ui/doc-store';
import { el, q, setClass, setDisabled, setText } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { gate } from '../ui/panel-gate';

interface Problem { id: string; table: string; name: string; problem: string; text: string; ignored: boolean; used?: boolean; replace?: string }
interface Found { standard: string; path: string; problems: Problem[]; count: number; names: Record<string, string[]> }

const STANDARD: FileKind[] = [{ name: 'Standards file or drawing', extensions: ['fcstandard', 'fcad', 'dxf', 'dwg', 'dwt'] }];
const SAVE: FileKind[] = [{ name: 'Standards file', extensions: ['fcstandard'] }];
const MANY: FileKind[] = [{ name: 'Sheet set or drawing', extensions: ['fcset', 'fcad', 'dxf', 'dwg'] }];
const REPORT: FileKind[] = [{ name: 'Report', extensions: ['html', 'csv', 'txt'] }];
const tail = (p: string): string => p.split(/[\\/]/).pop() ?? p;

export function standardsPanel(): DockPanel {
  return {
    id: 'standards', label: 'Drawing Standards', icon: 'standards', order: 26,
    build(body) {
      body.classList.add('ss-panel');
      let found: Found | null = null;
      let forDoc = '';
      let busy = false;
      const name = el('<output class="ss-std"></output>');
      const list = el('<div class="ss-list ss-problems" role="list"></div>');
      const empty = el('<p class="ss-empty"></p>');
      const stage = el('<div class="ss-stage"></div>');
      stage.append(list, empty);
      const rep = reportBox(2);

      const act = async <T>(command: string, args: Record<string, unknown>): Promise<T | null> => {
        if (busy) return null;
        busy = true;
        sync();
        const r = await exec(command, args);
        busy = false;
        sync();
        return (r?.result as T | undefined) ?? null;
      };

      const rows = keyedList<Problem>(list, (p) => {
        const r = el('<div class="ss-problem" role="listitem"><span class="ss-text"></span><span class="ss-acts"><button class="bim-mini" type="button" data-a="fix"></button><button class="bim-mini" type="button" data-a="skip"></button></span></div>');
        setText(q(r, '[data-a="fix"]'), t('Fix'));
        let sel: HTMLSelectElement | null = null;
        if (p.problem === 'unknown' && p.used) {
          sel = el<HTMLSelectElement>('<select class="cv-input ss-swap"></select>');
          sel.setAttribute('aria-label', t('Replace with'));
          q(r, '.ss-text').after(sel);
          for (const n of found?.names[p.table] ?? []) sel.add(new Option(n, n));
          sel.value = p.replace ?? '';
        }
        r.addEventListener('click', (e) => {
          const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a;
          const skip = r.classList.contains('is-skipped');
          if (a === 'fix') void act('standards', { action: 'fix', ids: [p.id], replace: sel ? { [p.id]: sel.value } : undefined }).then(() => check());
          if (a === 'skip') void act('standards', { action: 'ignore', ids: [p.id], ignore: !skip }).then(() => check());
        });
        return r;
      }, (r, p) => {
        setText(q(r, '.ss-text'), p.text);
        setClass(r, 'is-skipped', p.ignored);
        setText(q(r, '[data-a="skip"]'), t(p.ignored ? 'Notice' : 'Ignore'));
        setDisabled(q<HTMLButtonElement>(r, '[data-a="fix"]'), p.ignored);
      }, (p) => p.id);

      const paint = (): void => {
        setText(name, found ? tail(found.path) : t('No standard linked'));
        if (found && name.title !== found.path) name.title = found.path;
        rows(found?.problems ?? []);
        setText(empty, t(!found ? 'Link a standards file, or a drawing whose layers and styles are right, and check this drawing against it.' : 'This drawing meets the standard.'));
        setClass(empty, 'is-off', !!found?.problems.length);
        sync();
      };

      const check = async (): Promise<void> => {
        const id = docStore.activeId;
        if (!id) return;
        let got: Found | null = null;
        let bad = '';
        try { got = await call<Found>('GET', `/api/docs/${encodeURIComponent(id)}/standards`); } catch (e) { bad = failure(e); }
        if (docStore.activeId !== id) return;
        forDoc = id;
        found = got?.path ? got : null;
        rep.set(bad ? [bad] : found ? [t('{n} problems.').replace('{n}', String(found.count))] : [], !!bad);
        paint();
      };

      const link = async (): Promise<void> => {
        const p = await pickPath('open', 'Link Standards File', '', STANDARD, 'Link');
        if (p && await act('standards', { action: 'link', standard: p })) await check();
      };
      const save = async (): Promise<void> => {
        const p = await pickPath('save', 'Save This Drawing as the Standard', 'standard.fcstandard', SAVE, 'Save');
        if (!p) return;
        const r = await act<{ path: string; layers: number }>('standards', { action: 'save', path: p });
        if (r) rep.set([`${t('Saved')}: ${r.path}`]);
      };
      const fixAll = async (): Promise<void> => {
        const r = await act<{ fixed: string[]; left: Array<{ why: string }> }>('standards', { action: 'fix' });
        await check();
        if (r) rep.set([`${t('Fixed')}: ${r.fixed.length}`, r.left[0]?.why ?? t('Undo takes it back in one step.')], r.left.length > 0);
      };
      const many = async (): Promise<void> => {
        const p = await pickPath('open', 'Check Many Drawings', '', MANY, 'Check');
        if (!p) return;
        const out = await pickPath('save', 'Report of the Check', 'standards-report.html', REPORT, 'Save');
        if (!out) return;
        const r = await act<{ files: unknown[]; problems: number; report?: string }>('standardsbatch', { files: [p], out });
        if (r) rep.set([`${r.files.length} ${t('drawings')}, ${r.problems} ${t('problems')}`, r.report ?? '']);
      };

      const bLink = button('Link...', () => void link());
      const bSave = button('Save drawing as standard...', () => void save());
      const bCheck = button('Check again', () => void check());
      const bFix = button('Fix all', () => void fixAll(), 'primary');
      const bMany = button('Check many drawings...', () => void many());
      const sync = (): void => {
        const doc = !!docStore.activeId;
        setDisabled(bLink, busy || !doc);
        setDisabled(bSave, busy || !doc);
        setDisabled(bCheck, busy || !found);
        setDisabled(bFix, busy || !found?.count);
        setDisabled(bMany, busy || !found);
      };
      const more = section('Standard and batch');
      more.body.append(buttons(bSave), buttons(bMany));
      const top = el('<div class="ss-top"></div>');
      top.append(name, bLink);
      body.append(top, stage, rep.el, buttons(bFix, bCheck), more.root);

      const open = gate(['standards'], ['drawing', 'part', 'assembly'], () => { if (docStore.activeId !== forDoc) void check(); });
      docStore.onChange(() => {
        sync();
        if (docStore.activeId === forDoc) return;
        if (open()) void check();
      });
      paint();
      return { show: () => { if (docStore.activeId && docStore.activeId !== forDoc) void check(); } };
    },
  };
}
