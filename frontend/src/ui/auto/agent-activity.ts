import type { DockAppTab } from '../../dock/adapter';
import { events, type AgentTrafficEvent } from '../../io/events';
import { el, q, setClass, setHidden, setText, store, stored } from '../dom';
import { t } from '../i18n';
import { icon } from '../icons';

type Source = AgentTrafficEvent['source'];

const CAP = 500;
const PIN_SLACK = 24;
const HIDDEN_KEY = 'formcad.agentActivity.hidden';
const SOURCES: ReadonlyArray<readonly [Source, string]> = [['outside', 'Outside'], ['tab', 'Agent tabs']];
const CHIP: Record<Source, string> = { outside: 'Outside', tab: 'Agent tab' };

let rows: readonly AgentTrafficEvent[] = [];
const views = new Set<View>();

events.on('agenttraffic', (e) => {
  rows = rows.length >= CAP ? [...rows.slice(rows.length - CAP + 1), e] : [...rows, e];
  for (const v of views) v.queue(e);
});

function readHidden(): ReadonlySet<Source> {
  try {
    const v: unknown = JSON.parse(stored(HIDDEN_KEY) ?? '[]');
    return new Set(Array.isArray(v) ? v.filter((x): x is Source => x === 'outside' || x === 'tab') : []);
  } catch {
    return new Set();
  }
}

const two = (n: number): string => String(n).padStart(2, '0');
const clock = (at: number): string => { const d = new Date(at); return `${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())}`; };

function part(tag: string, cls: string, text: string): HTMLElement {
  const n = document.createElement(tag);
  n.className = cls;
  n.textContent = text;
  return n;
}

function rowOf(e: AgentTrafficEvent): HTMLElement {
  const row = part('div', `aa-row is-${e.source === 'tab' ? 'tab' : 'outside'}`, '');
  setClass(row, 'is-bad', !e.ok);
  const ms = `${Math.round(e.ms)} ms`;
  const text = part('span', 'aa-text', '');
  text.append(part('span', 'aa-client', e.client || t(CHIP[e.source] ?? 'Outside')), ' ', part('span', 'aa-title', e.title || e.name), ' ', part('code', 'aa-name', e.name));
  text.title = [e.client, e.title, e.name].filter(Boolean).join(' · ');
  row.append(
    part('time', 'aa-time', clock(e.at)),
    part('span', 'aa-chip', t(CHIP[e.source] ?? 'Outside')),
    text,
    part('span', 'aa-ms', e.ok ? ms : e.note ? t('refused') : `${t('failed')} · ${ms}`),
  );
  if (e.note) row.append(part('p', 'aa-note', e.note));
  return row;
}

class View {
  readonly root: HTMLElement;
  private readonly log: HTMLElement;
  private readonly empty: HTMLElement;
  private readonly count: HTMLElement;
  private readonly chips: HTMLButtonElement[] = [];
  private hidden: ReadonlySet<Source> = readHidden();
  private pending: AgentTrafficEvent[] = [];
  private raf = 0;
  private stick = true;
  private resize: ResizeObserver | null = null;

  constructor() {
    this.root = el(`<div class="aa">
      <div class="aa-head">
        <div class="aa-filters" role="group"></div>
        <span class="aa-count"></span>
        <button type="button" class="cv-tt-btn aa-clear">${icon('delete', 14)}</button>
      </div>
      <div class="aa-log" role="log" aria-live="polite" tabindex="0"><p class="aa-empty"></p></div>
    </div>`);
    this.log = q(this.root, '.aa-log');
    this.empty = q(this.root, '.aa-empty');
    this.count = q(this.root, '.aa-count');
    const filters = q(this.root, '.aa-filters');
    filters.setAttribute('aria-label', t('Show calls from'));
    this.log.setAttribute('aria-label', t('Agent activity'));
    setText(this.empty, t('No agent has called FormCAD yet. Calls from outside agents and agent tabs show here as they happen.'));
    for (const [source, label] of SOURCES) {
      const b = el<HTMLButtonElement>(`<button type="button" class="aa-filter is-${source}"></button>`);
      b.dataset.source = source;
      setText(b, t(label));
      b.addEventListener('click', () => this.toggle(source));
      this.chips.push(b);
      filters.append(b);
    }
    const clear = q<HTMLButtonElement>(this.root, '.aa-clear');
    clear.title = t('Clear the activity list');
    clear.setAttribute('aria-label', clear.title);
    clear.addEventListener('click', () => this.clear());
    this.log.append(...rows.map(rowOf));
    this.watchScroll();
    this.paint();
  }

  queue(e: AgentTrafficEvent): void {
    this.pending = [...this.pending, e];
    if (!this.raf) this.raf = requestAnimationFrame(() => this.flush());
  }

  dispose(): void {
    if (this.raf) cancelAnimationFrame(this.raf);
    this.raf = 0;
    this.pending = [];
    this.resize?.disconnect();
  }

  pin(): void { this.log.scrollTop = this.log.scrollHeight; }

  private flush(): void {
    this.raf = 0;
    const batch = this.pending;
    this.pending = [];
    if (!batch.length) return;
    const l = this.log;
    const frag = document.createDocumentFragment();
    frag.append(...batch.map(rowOf));
    l.append(frag);
    const all = Array.from(l.querySelectorAll('.aa-row'));
    for (const n of all.slice(0, Math.max(0, all.length - CAP))) n.remove();
    this.paint();
    if (this.stick) this.pin();
  }

  private watchScroll(): void {
    const l = this.log;
    l.addEventListener('scroll', () => { if (l.clientHeight > 0) this.stick = l.scrollHeight - l.scrollTop - l.clientHeight <= PIN_SLACK; }, { passive: true });
    if (typeof ResizeObserver === 'undefined') return;
    this.resize = new ResizeObserver(() => { if (this.stick) this.pin(); });
    this.resize.observe(l);
  }

  private toggle(source: Source): void {
    const next = new Set(this.hidden);
    if (next.has(source)) next.delete(source); else next.add(source);
    this.hidden = next;
    store(HIDDEN_KEY, JSON.stringify([...next]));
    this.paint();
  }

  private clear(): void {
    rows = [];
    for (const v of views) v.wipe();
  }

  wipe(): void {
    this.pending = [];
    for (const n of Array.from(this.log.querySelectorAll('.aa-row'))) n.remove();
    this.paint();
  }

  private paint(): void {
    for (const b of this.chips) {
      const on = !this.hidden.has(b.dataset.source as Source);
      if (b.getAttribute('aria-pressed') !== String(on)) b.setAttribute('aria-pressed', String(on));
      setClass(b, 'is-on', on);
    }
    for (const [source] of SOURCES) setClass(this.root, `hide-${source}`, this.hidden.has(source));
    const shown = rows.filter((r) => !this.hidden.has(r.source)).length;
    setText(this.count, shown === 1 ? t('1 call') : `${shown} ${t('calls')}`);
    setHidden(this.empty, rows.length > 0);
  }
}

export const activityTab: DockAppTab = {
  id: 'activity',
  label: 'Agent activity',
  icon: icon('pfLog', 13),
  mount(host: HTMLElement) {
    const view = new View();
    host.append(view.root);
    views.add(view);
    requestAnimationFrame(() => view.pin());
    return () => { view.dispose(); views.delete(view); view.root.remove(); };
  },
};
