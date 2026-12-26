import { setText } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { req, text } from '../u8/net';
import { button, buttons, cardTable, checkCtl, keyedList, reportBox, section, textField, tip } from './kit';
import { bim, type Json } from './store';
import { fill, keyed } from './structure-words';

const NC1: FileKind[] = [{ name: 'DSTV NC1 file', extensions: ['nc1', 'nc'] }];
const STATE: Record<string, string> = { new: 'Not issued', changed: 'Changed', issued: 'As issued' };
const url = (tail: string): string => `/api/docs/${encodeURIComponent(bim.docId)}/building/steel/${tail}`;

export const said = (ns: string, id: unknown, english: unknown): string => (id ? keyed(`struct.${ns}.${String(id)}`, String(english ?? '')) : t(String(english ?? '')));

export const faults = (r: Json): string[] => !Number(r.failing) ? [] : [fill('The check finds {n} faults in the joints:', { n: r.failing }),
  ...((r.problems ?? []) as Json[]).slice(0, 2).map((p) => `${p.connection} ${(p.members as string[] | undefined ?? []).join(' ')}: ${said('conn', p.check_id, p.check)}, ${p.value_mm} mm, ${t('Need')} ${p.need_mm} mm`)];

export function drawingSet(): { root: HTMLElement; load(): Promise<void> } {
  const s = section('Drawing set');
  const by = textField('Issued by', '');
  const why = textField('Reason (empty: what changed)', '');
  const say = reportBox(4);
  const anyway = checkCtl('Issue and write although the check finds faults', false);
  const tab = cardTable(['Sheet', 'Title', 'Letter', 'State']);
  const rows = keyedList<Json>(tab.body, tab.row, (tr, r) => {
    [r.number, r.name, r.revision || '-', t(STATE[String(r.state)] ?? String(r.state))].forEach((v, i) => setText(tr.children[i] as HTMLElement, String(v)));
    tr.classList.toggle('is-over', r.state === 'changed');
    const what = String(r.what ?? '');
    if (tr.title !== what) tr.title = what;
  }, (r) => String(r.id));
  const load = async (): Promise<void> => {
    if (!bim.docId || !bim.isBim()) return;
    const id = bim.docId;
    const r = await req<Json>('GET', url('set')).catch(() => null);
    if (r && id === bim.docId) rows(r.sheets as Json[]);
  };
  const make = (): void => void bim.build<Json>('POST', 'steel/set', {}).then(async (r) => {
    if (!r) return;
    const x = r.result as { sheets: number; made: string[]; removed: string[]; skipped: string[] };
    await load();
    bim.schedule(0);
    const bad = faults(r.result as Json);
    say.set([x.made.length ? fill('{n} sheets made, {m} in the set. They are in the Sheets area.', { n: x.made.length, m: x.sheets }) : fill('All {m} sheets of the set are there; their drawings follow the model.', { m: x.sheets }), ...bad, x.skipped[0] ?? (x.removed.length ? `${t('Taken away')}: ${x.removed.join(', ')}` : '')].slice(0, 4), x.skipped.length + bad.length > 0);
  });
  const issue = (): void => void bim.build<Json>('POST', 'steel/set/issue', { by: by.get().trim(), text: why.get().trim(), anyway: anyway.get() }).then(async (r) => {
    if (!r) { say.set([t('Nothing was issued.')], true); return; }
    const x = (r.result as Json).issued as Json[];
    await load();
    bim.schedule(0);
    const bad = faults(r.result as Json);
    say.set([fill('{n} sheets issued', { n: x.length }), x.slice(0, 4).map((q) => `${q.number} ${q.revision}`).join(', '), ...bad].slice(0, 4), bad.length > 0);
  });
  const pack = (): void => void pickPath('save', 'Folder for the Workshop', 'workshop', [], 'Export').then(async (p) => {
    if (!p) return;
    const r = await req<Json>('POST', url('package'), { folder: p, anyway: anyway.get() }).catch((e) => { say.set([text(e)], true); return null; });
    const left = ((r?.left ?? []) as Json[]).map((x) => `${t('Not written')}: ${x.piece}, ${x.why}`);
    const bad = r ? faults(r) : [];
    if (r) say.set([fill('{n} files in {folder}', { n: r.count, folder: r.folder }), left[0] ?? t('Drawings as PDF, NC1 files, plates as DXF and the lists.'), ...bad].slice(0, 4), left.length + bad.length > 0);
  });
  s.body.append(tip(t('Arrangement drawings, a sheet for every kind of assembly and the plates, in one step. Issue gives a letter to the sheets that changed since the last time.')),
    buttons(button('Make the drawing set', make, 'primary'), button('Folder for the workshop...', pack)), tab.el, by.el, why.el, anyway.el, buttons(button('Issue the changed sheets', issue)), say.el);
  return { root: s.root, load };
}

export function memberSheet(id: string, type: 'member' | 'assembly', say: (s: string) => void): void {
  void bim.build<Json>('POST', 'steel/sheet', { member: id, type }).then((r) => {
    if (!r) return;
    bim.schedule(0);
    say(fill('{n} {name} is in the Sheets area.', { n: (r.result as Json).number, name: (r.result as Json).name }));
  });
}

export function markList(): { els: HTMLElement[]; load(): Promise<void> } {
  const say = reportBox(1);
  const mark = textField('Mark of the picked member', '');
  const tab = cardTable(['Mark', 'Section', 'Number', 'Members']);
  const rows = keyedList<Json>(tab.body, tab.row, (tr, r) => {
    [r.mark, r.size, r.count, (r.ids as string[]).slice(0, 4).join(', ') + ((r.ids as string[]).length > 4 ? ', ...' : '')].forEach((v, i) => setText(tr.children[i] as HTMLElement, String(v)));
  }, (r) => (r.ids as string[])[0]);
  const load = async (): Promise<void> => {
    if (!bim.docId || !bim.isBim()) return;
    const id = bim.docId;
    const r = await req<Json>('GET', url('lists')).catch(() => null);
    if (r && id === bim.docId) rows(r.assemblies as Json[]);
  };
  const give = (): void => {
    const id = bim.pick?.model === 'B' ? bim.pick.guid : '';
    if (!/^[BC]\d/.test(id)) { say.set([t('Pick a column or a beam first.')], true); return; }
    void bim.build<Json>('POST', 'steel/marks', { member: id, mark: mark.get().trim() }).then(async (r) => {
      if (!r) return;
      const x = r.result as { mark: string; members: string[] };
      await load();
      say.set([x.mark ? fill('{m} is the mark of {ids}', { m: x.mark, ids: x.members.join(', ') }) : t('The mark is given by the app again.')]);
    });
  };
  return { els: [tab.el, mark.el, buttons(button('Give this mark', give)), say.el], load };
}

export function readNc1(): HTMLElement[] {
  const say = reportBox(3);
  const all = checkCtl('Every NC1 file of its folder', false);
  const read = (): void => void pickPath('open', 'NC1 Files into the Model', '', NC1, 'Open').then(async (p) => {
    if (!p) return;
    const r = await bim.build<Json>('POST', 'steel/nc1/import', { paths: [all.get() ? p.replace(/[\\/][^\\/]*$/, '') || '/' : p] });
    if (!r) return;
    const x = r.result as { made: Json[]; members: number; left: Json[] };
    const odd = x.made.flatMap((m) => (m.different as string[]).map((d) => `${m.piece}: ${d}`));
    say.set([fill('{n} members from {f} files', { n: x.members, f: x.made.length }), ...x.made.slice(0, 1).map((m) => fill('{p} {s}, {h} holes, {c} cuts', { p: m.piece, s: m.profile, h: m.holes, c: m.cuts })), ...odd, ...x.left.map((q) => `${q.file}: ${q.why}`)].slice(0, 4), odd.length + x.left.length > 0);
  });
  return [tip(t('An NC1 file says what a piece is, not where it stands. The members are laid side by side; move them to their place.')), all.el, buttons(button('NC1 file into the model...', read)), say.el];
}
