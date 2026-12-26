import { el, q, setClass, setText } from '../ui/dom';
import { confirmAction } from '../ui/dialogs';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { buffer, docUrl, req, text } from '../u8/net';
import { button, buttons, checkCtl, emptyWord, keyedList, numberCtl, section, selectCtl, stacked, textField } from './kit';
import { picks } from './review-marks';
import { reviewView } from './review-view';
import { areaField, dateField, KIND_WORD, names, nextUp, personField, show, stateWord } from './rfi-parts';
import { desk, type Kind } from './rfi-store';
import { bim, type Json } from './store';

const ANY: FileKind[] = [{ name: 'Pictures and documents', extensions: ['png', 'jpg', 'jpeg', 'pdf', 'xlsx', 'docx', 'csv', 'txt', 'dxf', 'dwg', 'zip', 'ifc'] }];
const PDF: FileKind[] = [{ name: 'PDF report', extensions: ['pdf'] }];
const ZIP: FileKind[] = [{ name: 'ZIP archive', extensions: ['zip'] }];
const picture = (name: unknown): boolean => /\.(png|jpe?g)$/i.test(String(name));
const when = (v: unknown): string => String(v ?? '').slice(0, 16).replace('T', ' ');

export function goTo(place: Json | null | undefined): void {
  if (!place) return;
  if (bim.area !== 'review') document.querySelector<HTMLElement>('.bim-tab[data-area="review"]')?.click();
  if (place.box) reviewView.goTo(String(place.set), Number(place.page), place.box as number[]);
  else bim.setPage(String(place.set), Number(place.page));
  if (place.mark) picks.set([String(place.mark)]);
}

/** One paper: what it says, what it is about, whose turn it is, and the next step as one button. */
export function detailPart(): { root: HTMLElement; paint(): void } {
  const s = section('Selected paper');
  s.root.classList.add('rfi-detail');
  const head = el('<div class="rfi-head"><b class="rfi-no"></b><span class="rfi-pill"></span><span class="rfi-next"></span></div>');
  const none = emptyWord(el('<div class="bim-list rfi-none"></div>'), t('Click a paper in the list.'));
  const save = (k: string) => (v: string): void => { const x = desk.get(); if (x && String(x[k] ?? '') !== v) void desk.edit({ [k]: v }); };
  const title = stacked(textField('Title', '', save('title')));
  const question = areaField('Question', save('question'));
  const suggestion = areaField('Suggested answer', save('suggestion'));
  const message = areaField('Message', save('message'));
  const to = personField('To', save('to'));
  const due = dateField('Due', save('due'));
  const needed = dateField('Needed on site', save('needed'));
  const prio = selectCtl('Priority', [['Low', 'Low'], ['Normal', 'Normal'], ['High', 'High'], ['Critical', 'Critical']], () => save('priority')(prio.get()));
  const disc = textField('Discipline', '', save('discipline'));
  const spec = textField('Spec section', '', save('spec'));
  const effect = (k: 'cost' | 'time', n: 'amount' | 'days') => (): void => {
    const sel = k === 'cost' ? cost : time, num = k === 'cost' ? amount : days, x = desk.get();
    if (x) void desk.edit({ [k]: { effect: num.get() !== null && sel.get() === 'None' && num.get() !== (x[k] as Json)?.[n] ? 'Yes' : sel.get(), [n]: num.get() } });
  };
  const EFF = [['None', 'None'], ['Possible', 'Possible'], ['Yes', 'Yes']] as const;
  const cost = selectCtl('Effect on cost', EFF, effect('cost', 'amount'));
  const amount = numberCtl('Amount', 0, effect('cost', 'amount'));
  const time = selectCtl('Effect on time', EFF, effect('time', 'days'));
  const days = numberCtl('Days', 0, effect('time', 'days'));
  const people = stacked(textField('Reviewers, separated by commas', '', (v) => { if (desk.get()) void desk.edit({ steps: names(v) }); }));

  const steps = el('<div class="rfi-steps" role="list"></div>');
  const paintSteps = keyedList<Json>(steps, () => el('<div class="rfi-step" role="listitem"><b></b><span></span><em></em></div>'), (r, x) => {
    setText(r.children[0], `${x.who}${x.part ? ` · ${x.part}` : ''}`);
    setText(r.children[1], x.when ? `${x.stamp ? t(String(x.stamp)) : t('Done')} · ${String(x.when).slice(0, 10)}` : t('Waiting'));
    setText(r.children[2], String(x.note ?? ''));
    r.dataset.stamp = String(x.stamp || (x.when ? 'Done' : ''));
  }, (x) => String(x.id));
  const open = el('<div class="rfi-open"></div>');

  const links = el('<div class="rfi-links" role="list"></div>');
  const paintLinks = keyedList<Json>(links, () => {
    const r = el('<div class="rfi-link" role="listitem"><button class="bim-mini" type="button" data-a="go"></button><button class="bim-mini" type="button" data-a="del">×</button></div>');
    q(r, '[data-a="del"]').title = t('Take off');
    q(r, '[data-a="del"]').setAttribute('aria-label', t('Take off'));
    r.addEventListener('click', (e) => {
      const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a, k = ((desk.get()?.links ?? []) as Json[]).find((l) => l.id === r.dataset.id);
      if (!k) return;
      if (a === 'del') { void desk.act('unlink', { link: k.id }); return; }
      if (k.kind === 'paper') { const y = desk.all.find((p) => p.uid === k.paper); if (y) desk.pick(String(y.id)); return; }
      if (k.place) goTo(k.place as Json); else toast(k.kind === 'element' ? String(k.text || k.guid) : `${k.file ?? ''} ${t('is not in this project.')}`, 'info');
    });
    return r;
  }, (r, k) => {
    r.dataset.id = String(k.id);
    const what = k.kind === 'set' ? String(k.name) : k.kind === 'sheet' ? `${t('Sheet')} ${k.label}` : k.kind === 'mark' ? `${k.label} · ${k.text || t('Markup')}` : String(k.text || k.guid || '');
    setText(q(r, '[data-a="go"]'), what);
    q(r, '[data-a="go"]').title = t('Go there');
    setClass(r, 'is-lost', !k.place && ['set', 'sheet', 'mark'].includes(String(k.kind)));
  }, (k) => String(k.id));
  const addMark = button('Link the selected markup', () => void Promise.all(picks.ids().map((mark) => desk.act('link', { kind: 'mark', mark }))));
  const addSheet = button('Link this sheet', () => { if (bim.rset) void desk.act('link', { kind: 'sheet', set: bim.rset, page: bim.rpage }); });

  const files = el('<div class="rfi-files" role="list"></div>');
  const paintFiles = keyedList<Json>(files, () => {
    const r = el('<div class="rfi-file" role="listitem"><img alt="" class="is-off"><button class="bim-mini" type="button" data-a="save"></button><button class="bim-mini" type="button" data-a="del">×</button></div>');
    q(r, '[data-a="save"]').title = t('Save a copy...');
    q(r, '[data-a="del"]').title = t('Take off');
    q(r, '[data-a="del"]').setAttribute('aria-label', t('Take off'));
    r.addEventListener('click', (e) => {
      const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a, x = desk.get(), f = ((x?.files ?? []) as Json[]).find((l) => l.id === r.dataset.id);
      if (!f || !x) return;
      if (a === 'del') { void desk.act('detach', { file: f.id }); return; }
      const ext = String(f.name).split('.').pop() ?? '';
      void pickPath('save', 'Save a Copy', String(f.name), [{ name: ext.toUpperCase(), extensions: [ext] }], 'Save').then((path) => { if (path) void req('POST', docUrl(bim.docId, `requests/${x.id}/files/${f.id}/save`), { path }).then(() => toast(`${t('Saved')} ${path}`, 'info')).catch((err) => toast(text(err), 'error')); });
    });
    return r;
  }, (r, f) => {
    r.dataset.id = String(f.id);
    setText(q(r, '[data-a="save"]'), String(f.name));
    const img = q<HTMLImageElement>(r, 'img'), x = desk.get();
    show(img, picture(f.name));
    if (!x || !picture(f.name) || img.dataset.for === f.id) return;
    img.dataset.for = String(f.id);
    void buffer(desk.file(String(x.id), String(f.id))).then((data) => {
      if (!data) return;
      const url = URL.createObjectURL(new Blob([data]));
      img.onload = () => { URL.revokeObjectURL(url); setClass(img, 'is-off', false); };
      img.src = url;
    }).catch(() => undefined);
  }, (f) => String(f.id));
  const addFile = button('Add a file...', () => void pickPath('open', 'Add a File', '', ANY, 'Add').then((path) => { if (path) void desk.act('attach', { path }); }));

  const talk = el('<div class="rfi-talk" role="list"></div>');
  const paintTalk = keyedList<Json>(talk, () => el('<div class="rvw-said" role="listitem"><b></b><span></span></div>'), (r, a) => {
    setText(r.children[0], `${t(a.official ? 'Answer' : 'Remark')} · ${a.who} · ${when(a.when)}`);
    setText(r.children[1], String(a.text));
    setClass(r, 'is-official', !!a.official);
  }, (a) => String(a.id));

  const say = areaField('Text');
  const reviewer = personField('Reviewer');
  const stamp = stacked(selectCtl('Stamp', [['', 'Without a stamp'], ['Approved', 'Approved'], ['Approved as noted', 'Approved as noted'], ['Revise and resubmit', 'Revise and resubmit'], ['Rejected', 'Rejected']]));
  const onSheets = checkCtl('Also put the stamp on the sheets', true);
  const label = say.el.querySelector('span') as HTMLElement;
  const spoken = async (what: string, v: Json = {}): Promise<void> => { const r = await desk.act(what, { text: say.get(), ...v }); if (r) say.input.value = ''; };
  const B: Record<string, HTMLButtonElement> = {
    send: button('Send', () => void desk.act('send'), 'primary'),
    answer: button('Give the answer', () => void spoken('answer'), 'primary'),
    remark: button('Only a remark', () => void spoken('remark')),
    review: button('Give the stamp', () => void desk.act('review', { reviewer: reviewer.get(), stamp: stamp.get(), note: say.get(), on_sheets: onSheets.get() && desk.get()?.kind === 'submittal' }).then((r) => { if (r) say.input.value = ''; }), 'primary'),
    resubmit: button('Hand in again', () => void spoken('resubmit'), 'primary'),
    next: button('Start the next round', () => void desk.act('next').then((r) => { if (r) desk.pick(String((r.result as Json).id)); }), 'primary'),
    close: button('Close', () => void closeIt(), 'primary'),
    reopen: button('Open again', () => void spoken('reopen')),
    comment: button('Add to the history', () => void spoken('comment')),
    void: button('Set to void', () => void spoken('void')),
    remove: button('Delete the draft', () => void desk.call('DELETE', `/${desk.picked}`)),
  };
  async function closeIt(): Promise<void> {
    const x = desk.get();
    if (!x) return;
    const left = Number((x.open as Json | undefined)?.left ?? 0), missing = ((x.steps ?? []) as Json[]).filter((r) => !r.when).length;
    const unfinished = x.kind === 'round' && (left || missing) || x.kind === 'submittal' && !String(x.verdict).startsWith('Approved');
    if (unfinished && !(await confirmAction(t('Close it anyway?'), x.kind === 'round' ? `${missing} ${t('people have not reviewed')}, ${left} ${t('markups are open')}` : `${t('It came back with')} "${t(String(x.verdict))}".`, t('Close')))) return;
    await spoken('close', unfinished ? { anyway: true } : {});
  }
  const acts = buttons(...Object.values(B));

  const log = el('<details class="rfi-log"><summary></summary><div role="list"></div></details>');
  setText(q(log, 'summary'), t('History'));
  const paintLog = keyedList<Json>(q(log, 'div'), () => el('<div class="rvw-said" role="listitem"><b></b><span></span></div>'), (r, g) => { setText(r.children[0], `${when(g.when)} · ${g.who} · ${t(String(g.what))}`); setText(r.children[1], String(g.text ?? '')); }, (g) => String(g.id));

  const file = async (kinds: FileKind[], ext: string): Promise<void> => {
    const x = desk.get();
    if (!x) return;
    const path = await pickPath('save', 'Export', `${x.number}.${ext}`, kinds, 'Export');
    const r = path ? await desk.write(path, { ids: [x.uid] }) : null;
    if (r) toast(`${t('Saved')} ${r.path}${((r.missing ?? []) as string[]).length ? ` · ${t('Not on this computer')}: ${(r.missing as string[]).join(', ')}` : ''}`, 'info');
  };
  const mail = button('Copy as a message', () => { const x = desk.get(); if (x) void req<Json>('GET', docUrl(bim.docId, `requests/${x.id}/letter`)).then((r) => navigator.clipboard.writeText(`${r.subject}\n\n${r.text}`).then(() => toast(`${t('Copied. Paste it into a message to')} ${r.to}`, 'info'))).catch((err) => toast(text(err), 'error')); });
  const zip = button('Hand over as ZIP...', () => void file(ZIP, 'zip'));

  const parts = [head, title.el, question.el, suggestion.el, talk, message.el, steps, open, say.el, reviewer.el, stamp.el, onSheets.el, acts, to.el, people.el, due.el, needed.el, prio.el, disc.el, spec.el, cost.el, amount.el, time.el, days.el,
    links, buttons(addMark, addSheet), files, buttons(addFile), log, buttons(button('PDF...', () => void file(PDF, 'pdf')), zip, mail)];
  s.body.append(none, ...parts);

  let shown = '';
  const paint = (): void => {
    const x = desk.get();
    show(none, !x);
    for (const p of parts) show(p, !!x);
    if (!x) { shown = ''; return; }
    const kind = x.kind as Kind, st = String(x.status), rfi = kind === 'rfi', live = st !== 'Closed' && st !== 'Void' && st !== 'Sent', turn = String((x.turn as Json | null)?.what ?? '');
    const fresh = shown !== `${x.id}|${st}`;
    if (!shown.startsWith(`${x.id}|`)) {
      say.input.value = '';
      for (const f of [title, question, suggestion, message, to, due, needed, disc, spec, people, amount, days]) f.input.blur();
    }
    shown = `${x.id}|${st}`;
    setText(q(head, '.rfi-no'), `${x.number}${kind === 'submittal' ? ` · R${x.rev}` : ''}`);
    setText(q(head, '.rfi-pill'), stateWord(x));
    setText(q(head, '.rfi-next'), nextUp(x) || t(KIND_WORD[kind]));
    title.set(String(x.title)); question.set(String(x.question ?? '')); suggestion.set(String(x.suggestion ?? '')); message.set(String(x.message ?? ''));
    to.set(String(x.to ?? '')); due.set(String(x.due ?? '')); needed.set(String(x.needed ?? '')); prio.set(String(x.priority)); disc.set(String(x.discipline ?? '')); spec.set(String(x.spec ?? ''));
    cost.set(String((x.cost as Json)?.effect ?? 'None')); amount.set((x.cost as Json)?.amount ?? null); time.set(String((x.time as Json)?.effect ?? 'None')); days.set((x.time as Json)?.days ?? null);
    const rows = (x.steps ?? []) as Json[];
    people.set(rows.map((r) => r.who).join(', '));
    for (const f of [title, question, suggestion, message, to, due, needed, prio, disc, spec, cost, amount, time, days, people]) (f.input as HTMLInputElement).disabled = !live || f === people && st === 'Returned';
    show(question.el, rfi); show(suggestion.el, rfi && (st === 'Draft' || !!x.suggestion)); show(message.el, !rfi && (st === 'Draft' || !!x.message)); show(to.el, rfi || kind === 'transmittal');
    show(people.el, st === 'Draft' && !rfi && kind !== 'transmittal'); show(steps, rows.length > 0); show(due.el, kind !== 'transmittal'); show(needed.el, kind === 'submittal');
    show(spec.el, rfi || kind === 'submittal'); for (const f of [cost, amount, time, days]) show(f.el, rfi);
    paintSteps(rows);
    const c = x.open as Json | undefined;
    show(open, !!c && st !== 'Draft');
    if (c) setText(open, `${c.left} ${t('of')} ${c.marks} ${t('markups are open')}${Object.keys(c.people as Json).length ? `: ${Object.entries(c.people as Json).map(([k, n]) => `${k} ${n}`).join(', ')}` : ''}`);
    paintLinks((x.links ?? []) as Json[]);
    paintFiles((x.files ?? []) as Json[]);
    paintTalk((x.answers ?? []) as Json[]);
    paintLog([...((x.log ?? []) as Json[])].reverse());
    const reviewing = st === 'In review', me = rows.find((r) => String(r.who).toLowerCase() === desk.name().toLowerCase() && !r.when), wait = ((x.turn as Json | null)?.who ?? []) as string[];
    if (fresh && reviewing) reviewer.input.value = String(me?.who ?? wait[0] ?? '');
    for (const p of [reviewer.el, stamp.el]) show(p, reviewing);
    show(onSheets.el, reviewing && kind === 'submittal');
    setText(B.review, t(kind === 'round' ? 'My review is done' : 'Give the stamp'));
    setText(label, t(reviewing ? 'Note' : turn === 'answer' ? 'Answer' : 'Text'));
    const can: Record<string, boolean> = { send: st === 'Draft', answer: rfi && st === 'Open', remark: rfi && (st === 'Open' || st === 'Answered'), review: reviewing, resubmit: turn === 'resubmit', next: kind === 'round' && (st === 'Reviewed' || reviewing), close: turn === 'close' || kind === 'round' && st === 'Reviewed',
      reopen: rfi && ['Answered', 'Closed', 'Void'].includes(st) || !rfi && kind !== 'transmittal' && (st === 'Closed' || st === 'Void'), comment: st !== 'Draft', void: st !== 'Draft' && st !== 'Void' && st !== 'Closed', remove: st === 'Draft' };
    for (const [k, b] of Object.entries(B)) show(b, !!can[k]);
    setClass(B.next, 'is-primary', st === 'Reviewed');
    show(say.el, st !== 'Draft');
    show(addMark, picks.ids().length > 0); show(addSheet, !!bim.rset);
    show(zip, kind === 'transmittal');
  };
  return { root: s.root, paint };
}
