import { el, q, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { again, starts } from './fresh';
import { textField } from './kit';
import { bim, type Json } from './store';
import { desk, type Kind } from './rfi-store';

export interface Area { el: HTMLElement; input: HTMLTextAreaElement; get(): string; set(v: string): void }

export function areaField(label: string, onChange?: (v: string) => void): Area {
  const root = el('<label class="cv-field is-stack rfi-area"><span></span><textarea class="cv-input" rows="3" spellcheck="true"></textarea></label>');
  setText(q(root, 'span'), t(label));
  const input = q<HTMLTextAreaElement>(root, 'textarea');
  input.addEventListener('keydown', (e) => e.stopPropagation());
  input.addEventListener('change', () => onChange?.(input.value.trim()));
  if (!onChange) bim.onSwitch(() => again(input));
  return starts({ el: root, input, get: () => input.value.trim(), set: (v: string) => { if (input.value !== v && document.activeElement !== input) input.value = v; } }, '');
}

export function dateField(label: string, onChange?: (v: string) => void): ReturnType<typeof textField> {
  const f = textField(label, '', onChange);
  f.input.type = 'date';
  return f;
}

/** A field for a person: names used so far are offered. */
export function personField(label: string, onChange?: (v: string) => void): ReturnType<typeof textField> {
  const f = textField(label, '', onChange);
  f.input.setAttribute('list', 'rfi-people');
  return f;
}

export const names = (v: string): string[] => v.split(/[,;]/).map((x) => x.trim()).filter(Boolean);

export function peopleList(): { el: HTMLElement; paint(): void } {
  const list = el('<datalist id="rfi-people"></datalist>');
  let sig = '';
  return { el: list, paint() {
    const all = [...new Set([desk.name(), ...desk.people].filter(Boolean))], now = all.join('|');
    if (now === sig) return;
    sig = now;
    list.replaceChildren(...all.map((n) => { const o = document.createElement('option'); o.value = n; return o; }));
  } };
}

const DOES: Record<string, string> = { send: 'to send', answer: 'to answer', close: 'to close', review: 'to review', resubmit: 'to hand in again' };
export const KIND_WORD: Record<Kind, string> = { rfi: 'Request', submittal: 'Submittal', round: 'Review round', transmittal: 'Transmittal' };

export function nextUp(x: Json): string {
  const who = x.turn as { who: string[]; what: string } | null;
  return who ? `${x.mine ? t('You') : who.who.join(', ')} ${t(DOES[who.what] ?? who.what)}` : '';
}

export function dueWord(x: Json): string {
  if (!x.due || !x.turn || x.status === 'Draft') return '';
  const n = Number(x.days_left);
  return n < 0 ? `${-n} ${t(n === -1 ? 'day late' : 'days late')}` : n === 0 ? t('due today') : `${t('due')} ${x.due}`;
}

export const stateWord = (x: Json): string => (x.verdict ? t(String(x.verdict)) : t(String(x.status)));

/** The colour of a state: what waits, what came back, what is settled. */
export function tone(x: Json): string {
  if (x.late) return 'late';
  if (x.verdict === 'Revise and resubmit' || x.verdict === 'Rejected') return 'back';
  if (x.status === 'Closed' || x.status === 'Void' || x.status === 'Sent') return 'done';
  return x.status === 'Draft' ? 'draft' : x.mine ? 'mine' : 'open';
}

export function matches(x: Json, view: string, kind: string, find: string): boolean {
  if (kind && x.kind !== kind) return false;
  if (view === 'mine' && !x.mine || view === 'open' && !x.turn || view === 'late' && !x.late) return false;
  if (!find) return true;
  const hay = [x.number, x.title, x.question, x.message, x.spec, x.discipline, x.to, x.from, ...((x.steps ?? []) as Json[]).map((s) => s.who), ...((x.answers ?? []) as Json[]).map((a) => a.text)].join(' ').toLowerCase();
  return find.toLowerCase().split(/\s+/).every((w) => hay.includes(w));
}

export function show(node: HTMLElement, on: boolean): void { setClass(node, 'is-gone', !on); }
