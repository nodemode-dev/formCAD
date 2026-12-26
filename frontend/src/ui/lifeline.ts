import '../styles/lifeline.css';
import { api, call, type DocSummary } from '../io/api';
import { events } from '../io/events';
import { engineAway } from '../io/window-key';
import { WEB } from '../web/host';
import { docStore } from './doc-store';
import { el, q, setClass, setText } from './dom';
import { t } from './i18n';
import { icon } from './icons';
import { toast } from './toast';

const PATIENCE = 900;
const TYPED = 'input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=button]), textarea, [contenteditable=""], [contenteditable=true]';
const HELD = ['Enter', 'Tab', 'Escape'];

const box = el(`<div class="ll-box" role="alert"><span class="ll-icon" aria-hidden="true">${icon('warning', 18)}</span><span class="ll-text"><strong></strong><span></span></span><button class="cv-btn" type="button"></button></div>`);
const again = q<HTMLButtonElement>(box, 'button');
let lost = false;
let timer = 0;
let leaving = false;
let before: DocSummary[] = [];
let front: string | null = null;

const field = (n: EventTarget | null): HTMLElement | null => (n instanceof Element ? n.closest<HTMLElement>(TYPED) : null);
const valueOf = (n: HTMLElement): string => (n instanceof HTMLInputElement || n instanceof HTMLTextAreaElement ? n.type === 'password' ? '' : n.value : n.innerText);

function words(): void {
  setText(q(box, 'strong'), t('The engine has stopped.'));
  setText(q(box, '.ll-text > span'), '__TAURI_INTERNALS__' in window ? t('Nothing can be changed now. Choose Start again in the message FormCAD shows; unsaved work is offered after that.') : WEB ? t('Nothing can be changed now. Start again brings your open drawings back.') : t('Nothing can be changed until it runs again. This page connects again by itself, and what you are typing stays.'));
  setText(again, t('Start again'));
}

function nudge(): void {
  box.classList.remove('is-nudged');
  requestAnimationFrame(() => box.classList.add('is-nudged'));
}

function refuse(e: Event): void {
  if (!lost || !e.isTrusted) return;
  const target = e.target instanceof Element ? e.target : null;
  if (target && box.contains(target)) return;
  if (e instanceof KeyboardEvent) {
    if (e.key === 'Shift' || e.key === 'Control' || e.key === 'Meta' || e.key === 'Alt') return;
    const command = e.ctrlKey || e.metaKey;
    if (field(target) ? !HELD.includes(e.key) && !(command && /^[sp]$/i.test(e.key)) : command && /^[cr+\-0]$/i.test(e.key) || /^F\d/.test(e.key)) return;
  } else {
    if (e instanceof MouseEvent && e.button === 1) return;
    if (field(target) && field(target) === document.activeElement) return;
  }
  e.preventDefault();
  e.stopImmediatePropagation();
  if (e.type === 'pointerdown' || e.type === 'keydown') nudge();
}

function show(on: boolean): void {
  lost = on;
  engineAway(on);
  setClass(box, 'is-shown', on);
}

function gone(): void {
  timer = 0;
  if (lost || leaving || events.state === 'open') return;
  before = docStore.docs;
  front = docStore.activeId;
  show(true);
}

function kept(): string {
  const f = field(document.activeElement);
  return f ? valueOf(f).trim() : '';
}

/** Another engine knows none of the open drawings: saved ones are opened again, the rest is offered by the recovery list. */
async function bringBack(typed: string): Promise<void> {
  const dirty = before.filter((d) => d.dirty);
  const copies = dirty.length ? await call<{ items: { title: string }[] }>('GET', '/api/docs/recovery').then((r) => r.items, () => null) : [];
  const missing = copies ? dirty.filter((d) => !copies.some((c) => c.title === d.name)) : [];
  const saved = before.filter((d) => d.path && (!d.dirty || missing.includes(d))).sort((a, b) => Number(a.id === front) - Number(b.id === front));
  for (const d of saved) await api.openDoc(d.path as string).catch(() => undefined);
  if (dirty.length > missing.length) toast(t('The engine runs again. Open the recovered copy to go on; changes of the last seconds may be missing.'), 'error', { ms: 20000 });
  else toast(t('The engine runs again.'), 'info', { ms: 20000 });
  if (missing.length) toast(t('The last changes in {name} are lost: the engine stopped before a recovery copy was written.').replace('{name}', missing.map((d) => d.name).join(', ')), 'error', { ms: 60000 });
  if (typed) toast(`${t('You were typing')}: ${typed.length > 120 ? `${typed.slice(0, 120)}…` : typed}`, 'info', { ms: 60000, actions: [{ label: t('Copy'), run: () => { void navigator.clipboard?.writeText(typed).catch(() => undefined); } }] });
}

export function startLifeline(): void {
  for (const type of ['pointerdown', 'mousedown', 'click', 'dblclick', 'contextmenu', 'keydown', 'drop']) window.addEventListener(type, refuse, { capture: true, passive: false });
  window.addEventListener('pagehide', () => { leaving = true; });
  window.addEventListener('pageshow', () => { leaving = false; });
  again.hidden = !WEB;
  again.addEventListener('click', () => location.reload());
  words();
  document.body.append(box);
  events.onState((s) => {
    if (s === 'closed') { if (!timer && !lost) { words(); timer = window.setTimeout(gone, PATIENCE); } return; }
    if (s !== 'open') return;
    window.clearTimeout(timer);
    timer = 0;
    const typed = kept(), other = events.takeRenewed(), was = lost;
    if (!was && other) { before = docStore.docs; front = docStore.activeId; }
    if (was) show(false);
    if (other) void bringBack(typed);
  });
}

startLifeline();
