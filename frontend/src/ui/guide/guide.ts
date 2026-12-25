import { onShellMounted } from '../../app';
import { drawingCanvas } from '../../canvas/mount';
import { api } from '../../io/api';
import { events } from '../../io/events';
import { part } from '../../part/api';
import { commands } from '../commands';
import { docStore } from '../doc-store';
import { el, q, setClass, setHidden, setText, setTitle, store } from '../dom';
import { onLanguage, t } from '../i18n';
import { icon } from '../icons';
import { labelledTools } from '../shell-part1';
import { sysvars } from '../sysvar-store';
import { toast } from '../toast';
import '../trade/register';
import { kernelOffer } from './kernel-offer';
import { DONE_KEY, finishedGuides, nextStep, sessionOf, SESSIONS, type GuideEntity, type GuideLook, type GuideSession } from './sessions';

const LIVE_KEY = 'formCAD.guide';
const EMPTY: GuideLook = { space: '', entities: [], features: [], exports: [] };

interface Live { session: GuideSession; doc: string; step: number; atStart: GuideLook; exports: string[] }

class Guide {
  private readonly root = el<HTMLElement>(
    '<section class="cv-guide" role="complementary" hidden>' +
    `<header class="cv-guide-head"><span class="cv-guide-name"></span><span class="cv-guide-count"></span><button class="cv-icon-btn cv-guide-fold" type="button" aria-expanded="true">${icon('chevronDown', 14)}</button><button class="cv-icon-btn cv-guide-leave" type="button">${icon('close', 14)}</button></header>` +
    '<div class="cv-guide-bar" role="progressbar" aria-valuemin="0"><i></i></div>' +
    '<div class="cv-guide-body"><div class="cv-guide-now" aria-live="polite"><h2 class="cv-guide-title"></h2><p class="cv-guide-text"></p></div><div class="cv-guide-need" role="status" hidden><span></span><button class="cv-btn cv-btn-primary" type="button"></button></div><div class="cv-guide-keys"></div>' +
    '<footer class="cv-guide-foot"><span class="cv-guide-was" role="status"></span><button class="cv-btn cv-btn-ghost cv-guide-skip" type="button"></button><button class="cv-btn cv-guide-show" type="button"></button></footer></div></section>');
  private readonly keys: HTMLElement[] = [];
  private live: Live | null = null;
  private timer = 0;
  private looking = false;
  private again = false;
  private pulse: HTMLElement | null = null;
  private pulseTimer = 0;
  private folded = false;
  private needed = -1;

  constructor(stage: HTMLElement) {
    const list = q(this.root, '.cv-guide-keys');
    for (let i = 0; i < 3; i++) { const k = el('<kbd class="cv-key" hidden></kbd>'); this.keys.push(k); list.append(k); }
    stage.append(this.root);
    this.on('.cv-guide-leave', () => this.leave());
    this.on('.cv-guide-fold', () => { this.folded = !this.folded; this.paint(); });
    this.on('.cv-guide-skip', () => { if (this.live) this.goTo(this.live.step + 1, ''); });
    this.on('.cv-guide-show', () => { if (!this.live) return; if (this.away()) docStore.switchTo(this.live.doc); else if (this.over()) this.leave(); else this.showTool(); });
    events.on('doc', (e) => { if (e.id === this.live?.doc) this.look(); });
    events.on('job', (e) => {
      const live = this.live;
      if (!live || this.away() || e.state !== 'done' || !String(e.label ?? '').startsWith(`${t('Export')} `)) return;
      live.exports.push(String(e.label));
      this.look();
    });
    docStore.onChange(() => this.follow());
    onLanguage(() => this.paint());
    this.on('.cv-guide-need button', () => kernelOffer.install());
    kernelOffer.onChange(() => { this.need(); if (!kernelOffer.missing) this.look(); });
  }

  /** The line on the missing geometry kernel stays through the step it was installed in, so that the card keeps its place. */
  private need(): void {
    const live = this.live, k = kernelOffer;
    const asks = !!live?.session.kernel && !this.away() && !this.over();
    if (asks && k.missing) this.needed = live.step;
    const on = asks && (k.missing || this.needed === live.step);
    const box = q(this.root, '.cv-guide-need');
    setHidden(box, !on);
    setClass(this.root, 'is-needing', on);
    if (!on) return;
    const button = q<HTMLButtonElement>(box, 'button');
    setText(q(box, 'span'), !k.missing ? t('The geometry kernel is installed. Carry on.') : k.installing ? `${t('Installing kernel')} ${Math.round(k.progress * 100)}%` : k.said ? t(k.said) : t('Solid shapes need the geometry kernel, a one-time download.'));
    setText(button, t('Install kernel'));
    button.style.visibility = k.missing && !k.installing ? '' : 'hidden';
  }

  get running(): string | null { return this.live?.session.id ?? null; }

  async start(session: GuideSession): Promise<void> {
    const doc = await docStore.create(session.template, session.name);
    if (!doc) return;
    for (const [name, value] of Object.entries(session.vars ?? {})) await sysvars.set(name, value);
    this.folded = false;
    this.live = { session, doc: doc.id, step: 0, atStart: EMPTY, exports: [] };
    this.keep();
    this.paint();
    const v = session.view;
    if (v) requestAnimationFrame(() => {
      const c = drawingCanvas();
      if (!c) return;
      c.setView(v.x, v.y, v.height);
      const w = this.root.offsetWidth;
      if (c.view.width > 2 * w) c.setView(v.x + w / 2 / c.view.scale, v.y, v.height);
    });
    this.look();
  }

  leave(): void {
    this.live = null;
    this.keep();
    this.unpulse();
    this.paint();
  }

  resume(): void {
    if (this.live) return;
    try {
      const v = JSON.parse(sessionStorage.getItem(LIVE_KEY) ?? 'null') as { id?: string; doc?: string; step?: number; atStart?: GuideLook } | null;
      const session = sessionOf(v?.id);
      if (!session || !v?.doc || !docStore.docs.some((d) => d.id === v.doc)) return;
      this.live = { session, doc: v.doc, step: Math.max(0, Math.min(session.steps.length, Number(v.step) || 0)), atStart: v.atStart ?? EMPTY, exports: [] };
      this.paint();
      this.look();
    } catch {
      return;
    }
  }

  private on(sel: string, fn: () => void): void { q(this.root, sel).addEventListener('click', fn); }
  private away(): boolean { return !!this.live && docStore.activeId !== this.live.doc; }
  private over(): boolean { return !!this.live && this.live.step >= this.live.session.steps.length; }

  private keep(): void {
    const l = this.live;
    try {
      if (l) sessionStorage.setItem(LIVE_KEY, JSON.stringify({ id: l.session.id, doc: l.doc, step: l.step, atStart: { ...l.atStart, entities: [] } }));
      else sessionStorage.removeItem(LIVE_KEY);
    } catch { return; }
  }

  private follow(): void {
    if (!this.live) { this.resume(); return; }
    if (docStore.docs.length && !docStore.docs.some((d) => d.id === this.live?.doc)) { this.leave(); return; }
    this.paint();
    this.look();
  }

  private look(): void {
    if (this.timer || !this.live || this.over()) return;
    this.timer = window.setTimeout(() => { this.timer = 0; void this.check(); }, 150);
  }

  private async check(): Promise<void> {
    if (this.looking) { this.again = true; return; }
    this.looking = true;
    try {
      do {
        this.again = false;
        const live = this.live;
        if (!live || this.over()) break;
        const now = await this.read(live);
        if (this.live !== live) break;
        const next = nextStep(live.session, live.step, now, live.atStart);
        if (next === live.step) continue;
        live.atStart = now;
        this.goTo(next, live.session.steps[live.step].title);
        this.again = true;
      } while (this.again);
    } catch {
      return;
    } finally {
      this.looking = false;
    }
  }

  private async read(live: Live): Promise<GuideLook> {
    const [shot, tree] = await Promise.all([
      api.snapshot(live.doc) as Promise<unknown> as Promise<{ entities?: GuideEntity[] }>,
      live.session.template === 'part' ? part.tree(live.doc) : Promise.resolve(null),
    ]);
    const space = docStore.docs.find((d) => d.id === live.doc)?.space ?? '';
    return { space, entities: shot.entities ?? [], features: tree?.features ?? [], exports: [...live.exports] };
  }

  private goTo(step: number, was: string): void {
    const live = this.live;
    if (!live) return;
    live.step = step;
    live.exports = [];
    this.unpulse();
    if (this.over()) store(DONE_KEY, JSON.stringify([...new Set([...finishedGuides(), live.session.id])]));
    setText(q(this.root, '.cv-guide-was'), was ? `${t('Done')}: ${t(was)}` : '');
    this.keep();
    this.paint();
    document.dispatchEvent(new CustomEvent('formcad:guide', { detail: { id: live.session.id, step, done: this.over() } }));
  }

  private showTool(): void {
    const step = this.live?.session.steps[this.live.step];
    if (!step) return;
    const target = step.tool ? this.find(step.tool) : document.querySelector<HTMLElement>('[data-panel="features"] .pt-row:nth-of-type(2), [data-panel="features"]');
    const cmd = step.tool ? commands.get(step.tool) : undefined;
    if (cmd && (!target || target.matches('.cv-ts-head'))) toast(`${t(cmd.group ?? '')}: ${t(commands.label(cmd))}`);
    if (!target) return;
    this.unpulse();
    this.pulse = target;
    target.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    setClass(target, 'cv-tool-pulse', true);
    this.pulseTimer = window.setTimeout(() => this.unpulse(), 3000);
  }

  private find(cmd: string): HTMLElement | null {
    const named = labelledTools()?.toolFor(cmd);
    if (named) return named;
    for (const n of Array.from(document.querySelectorAll<HTMLElement>(`[data-cmd="${cmd}"], [data-holds~="${cmd}"]`))) if (n.offsetWidth > 0) return n;
    return null;
  }

  private unpulse(): void {
    window.clearTimeout(this.pulseTimer);
    setClass(this.pulse, 'cv-tool-pulse', false);
    this.pulse = null;
  }

  private paint(): void {
    const live = this.live;
    setHidden(this.root, !live);
    this.need();
    if (!live) return;
    const { session, step } = live;
    const total = session.steps.length;
    const away = this.away(), over = this.over();
    const s = session.steps[step];
    setClass(this.root, 'is-folded', this.folded);
    this.root.setAttribute('aria-label', t(session.title));
    setText(q(this.root, '.cv-guide-name'), t(session.title));
    setText(q(this.root, '.cv-guide-count'), over ? '' : `${step + 1} / ${total}`);
    const bar = q(this.root, '.cv-guide-bar');
    bar.setAttribute('aria-label', t('Progress'));
    bar.setAttribute('aria-valuemax', String(total));
    bar.setAttribute('aria-valuenow', String(step));
    bar.style.setProperty('--p', `${Math.round((step / total) * 100)}%`);
    setText(q(this.root, '.cv-guide-title'), away ? t('This session belongs to another document') : over ? t('Finished') : t(s.title));
    setText(q(this.root, '.cv-guide-text'), away ? t('Go back to it to carry on, or leave the session. Nothing is lost either way.') : over ? t(session.end) : t(s.text));
    this.keys.forEach((k, i) => { const text = away || over ? undefined : s.keys?.[i]; setHidden(k, !text); if (text) setText(k, text); });
    const skip = q<HTMLButtonElement>(this.root, '.cv-guide-skip');
    skip.style.visibility = away || over ? 'hidden' : '';
    setText(skip, t('Skip'));
    setText(q(this.root, '.cv-guide-show'), away ? t('Go back') : over ? t('Close') : t('Show me'));
    const fold = q(this.root, '.cv-guide-fold');
    fold.setAttribute('aria-expanded', String(!this.folded));
    for (const [node, text] of [[fold, this.folded ? 'Show the step' : 'Hide the step'], [q(this.root, '.cv-guide-leave'), 'Leave this session']] as const) {
      setTitle(node, t(text));
      if (node.getAttribute('aria-label') !== t(text)) node.setAttribute('aria-label', t(text));
    }
  }
}

let guide: Guide | null = null;

onShellMounted((ctx) => {
  const g = guide = new Guide(ctx.hosts.stage);
  for (const s of SESSIONS) commands.add({ id: `guide-${s.id}`, label: s.title, icon: s.icon, group: 'Help', description: s.line, run: () => { void g.start(s); } });
  commands.add({ id: 'guide-leave', label: 'Leave the Guided Session', group: 'Help', enabled: () => !!guide?.running, run: () => guide?.leave() });
});
