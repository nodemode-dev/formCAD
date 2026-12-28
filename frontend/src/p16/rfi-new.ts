import { q } from '../ui/dom';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { button, buttons, checkCtl, section, selectCtl, stacked, textField, tip } from './kit';
import { markOf, picks } from './review-marks';
import { areaField, dateField, KIND_WORD, names, personField, show } from './rfi-parts';
import { desk, type Kind } from './rfi-store';
import { bim, type Json } from './store';

const TITLE: Record<Kind, string> = { rfi: 'New request for information', submittal: 'New submittal', round: 'New review round', transmittal: 'New transmittal' };
const TYPES = ['Shop drawing', 'Product data', 'Sample', 'Certificate', 'Calculation', 'Test report', 'Manual', 'Other'];
const PURPOSES = ['For approval', 'For information', 'For construction', 'For review', 'For tender', 'As requested', 'Record'];

/** The form for a new paper. It stands in the panel, so that the sheet stays in view and a markup can be picked meanwhile. */
export function newPart(): { root: HTMLElement; open(kind: Kind): void; paint(): void } {
  const s = section('New request for information');
  s.root.classList.add('rfi-new');
  let kind: Kind = 'rfi';
  const title = textField('Title', '');
  const question = areaField('Question');
  const to = personField('Who answers');
  const type = selectCtl('Type', TYPES.map((x) => [x, x] as const));
  const spec = textField('Spec section', '');
  const supplier = textField('Supplier', '');
  const steps = textField('Reviewers, separated by commas', '');
  steps.input.setAttribute('list', 'rfi-people');
  const inTurn = checkCtl('One after the other', true);
  const purpose = selectCtl('Purpose', PURPOSES.map((x) => [x, x] as const));
  const about = stacked(selectCtl('About', [['mark', 'The selected markup'], ['sheet', 'This sheet'], ['set', 'This drawing set'], ['all', 'All drawing sets'], ['', 'No sheet']]));
  const papers = checkCtl('Also the open requests', false);
  const due = dateField('Due');
  const message = areaField('Message');
  const hint = tip('');
  const send = button('Send', () => void make(true), 'primary');
  s.body.append(title.el, question.el, to.el, type.el, spec.el, supplier.el, stacked(steps).el, inTurn.el, purpose.el, about.el, papers.el, due.el, message.el, hint, buttons(send, button('Keep as a draft', () => void make(false)), button('Cancel', () => close())));
  const uses: Record<Kind, HTMLElement[]> = {
    rfi: [question.el, to.el, spec.el, about.el, due.el],
    submittal: [type.el, spec.el, supplier.el, steps.el, inTurn.el, about.el, due.el, message.el],
    round: [steps.el, inTurn.el, about.el, due.el, message.el],
    transmittal: [to.el, purpose.el, about.el, papers.el, message.el],
  };
  const fields = [title, question, to, spec, supplier, steps, due, message];

  function close(): void { show(s.root, false); s.root.parentElement?.classList.remove('is-making'); }

  const links = (): Json[] => {
    const v = about.get(), page = { set: bim.rset, page: bim.rpage };
    const out: Json[] = v === 'mark' ? picks.ids().map((mark) => ({ kind: 'mark', mark })) : !bim.rset || !v ? [] : v === 'sheet' ? [{ kind: 'sheet', ...page }] : v === 'set' ? [{ kind: 'set', set: bim.rset }] : ((bim.review?.sets ?? []) as Json[]).map((x) => ({ kind: 'set', set: x.id }));
    if (kind === 'transmittal' && papers.get()) out.push(...desk.all.filter((x) => x.kind !== 'transmittal' && x.turn && x.status !== 'Draft').map((x) => ({ kind: 'paper', paper: x.uid })));
    return out;
  };

  async function make(now: boolean): Promise<void> {
    if (!title.input.value.trim()) { toast(t('A title is needed.'), 'error'); title.input.focus(); return; }
    const v: Json = { kind, title: title.get(), links: links(), send: now };
    if (kind === 'rfi') Object.assign(v, { question: question.get(), to: to.get(), spec: spec.get(), due: due.get() });
    if (kind === 'submittal') Object.assign(v, { type: type.get(), spec: spec.get(), supplier: supplier.get(), steps: names(steps.get()), in_turn: inTurn.get(), due: due.get(), message: message.get() });
    if (kind === 'round') Object.assign(v, { steps: names(steps.get()), in_turn: inTurn.get(), due: due.get(), message: message.get() });
    if (kind === 'transmittal') Object.assign(v, { to: to.get(), purpose: purpose.get(), message: message.get() });
    send.disabled = true;
    const r = await desk.add(v);
    send.disabled = false;
    if (!r) return;
    for (const f of fields) f.input.value = '';
    close();
  }

  close();
  return {
    root: s.root,
    open(k) {
      kind = k;
      const head = q(s.root, 'h4');
      head.textContent = t(TITLE[k]);
      const label = to.el.querySelector('span');
      if (label) label.textContent = t(k === 'transmittal' ? 'Who gets it' : 'Who answers');
      for (const list of Object.values(uses)) for (const n of list) show(n, uses[k].includes(n));
      inTurn.set(k === 'submittal');
      about.set(k === 'rfi' ? (picks.ids().some((id) => markOf(id)) ? 'mark' : 'sheet') : k === 'submittal' ? 'sheet' : 'set');
      show(s.root, true);
      s.root.parentElement?.classList.add('is-making');
      this.paint();
      s.root.scrollIntoView({ block: 'nearest' });
      title.input.focus({ preventScroll: true });
    },
    paint() {
      const n = picks.ids().length, days = Number(desk.setup.days ?? 5);
      const mark = (about.input as HTMLSelectElement).options[0];
      mark.disabled = !n;
      if (!n && about.get() === 'mark') about.set('sheet');
      const text = kind === 'transmittal' ? t('The cover sheet lists what you hand over. Files can be added before it is sent if you keep it as a draft.') : `${t(KIND_WORD[kind])}: ${t('without a due date it is due in {n} working days.').replace('{n}', String(days))}`;
      if (hint.textContent !== text) hint.textContent = text;
    },
  };
}
