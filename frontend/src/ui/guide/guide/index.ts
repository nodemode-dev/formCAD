import { onShellMounted } from '../../../app';
import { drawingCanvas } from '../../../canvas/mount';
import { events } from '../../../io/events';
import { view3d } from '../../../view3d/mount';
import { commands } from '../../commands';
import { docStore } from '../../doc-store';
import { el, patchList, q, setClass, setHidden, setText, setTitle } from '../../dom';
import { onLanguage, t } from '../../i18n';
import { icon } from '../../icons';
import { noticeHistory, onNoticeHistory, toast } from '../../toast';
import { awaitArea } from '../../trade/trades';
import '../../trade/register';
import { findTool } from '../find-tool';
import { kernelOffer } from '../kernel-offer';
import { lessonsApi, type Looked, type Mark } from '../lessons-api';
import { fitBeside, MovePointer } from '../pointer';
import { finishLesson, keepPlace, lessonsDone, placeIn, sessionOf, SESSIONS, type CourseInfo, type GuideId, type LessonInfo } from '../sessions';

const LIVE_KEY = 'formCAD.guide';
const MOST_KEYS = 8;
const FILE_LOOK = 1500;
const SOLID = new Set(['part', 'bim', 'civil', 'steel']);

interface Live { course: CourseInfo; lesson: LessonInfo; doc: string; step: number; mark: Mark; waiting: boolean; made: string[]; said: number }

const why = (e: unknown): string => (e instanceof Error ? e.message : String(e));
const lastNotice = (): number => noticeHistory()[noticeHistory().length - 1]?.id ?? 0;

class Guide {
  private readonly root = el<HTMLElement>(
    '<section class="cv-guide" role="complementary" hidden>' +
    `<header class="cv-guide-head"><button class="cv-icon-btn cv-guide-lessons" type="button" aria-expanded="false">${icon('viewList', 14)}</button><span class="cv-guide-name"></span><span class="cv-guide-count"></span><button class="cv-icon-btn cv-guide-fold" type="button" aria-expanded="true">${icon('chevronDown', 14)}</button><button class="cv-icon-btn cv-guide-leave" type="button">${icon('close', 14)}</button></header>` +
    '<div class="cv-guide-bar" role="progressbar" aria-valuemin="0"><i></i></div>' +
    '<div class="cv-guide-body"><div class="cv-guide-list" role="list" hidden></div><div class="cv-guide-now" aria-live="polite"><h2 class="cv-guide-title"></h2><p class="cv-guide-text"></p></div><div class="cv-guide-need" role="status" hidden><span></span><button class="cv-btn cv-btn-primary" type="button"></button></div><div class="cv-guide-keys"></div>' +
    '<div class="cv-guide-was" role="status"></div><footer class="cv-guide-foot"><button class="cv-btn cv-btn-ghost cv-guide-skip" type="button"></button><button class="cv-btn cv-guide-show" type="button"></button><button class="cv-btn cv-guide-do" type="button"></button></footer></div></section>');
  private readonly keys: HTMLButtonElement[] = [];
  private readonly pointer: MovePointer;
  private live: Live | null = null;
  private timer = 0;
  private looking = false;
  private again = false;
  private busy = false;
  private listing = false;
  private pulse: HTMLElement | null = null;
  private pulseTimer = 0;
  private folded = false;
  private needed = -1;
  private resuming = false;
  private was = '';

  constructor(private readonly stage: HTMLElement) {
    this.pointer = new MovePointer(stage);
    const list = q(this.root, '.cv-guide-keys');
    for (let i = 0; i < MOST_KEYS; i++) {
      const k = el<HTMLButtonElement>('<button class="cv-key" type="button" hidden></button>');
      k.addEventListener('click', () => { void this.copy(k.textContent ?? ''); });
      this.keys.push(k);
      list.append(k);
    }
    stage.append(this.root);
    this.on('.cv-guide-leave', () => this.leave());
    this.on('.cv-guide-fold', () => { this.folded = !this.folded; this.paint(); });
    this.on('.cv-guide-lessons', () => { this.listing = !this.listing; this.folded = false; this.paint(); });
    this.on('.cv-guide-skip', () => { const l = this.live; if (l) { l.mark = null; this.goTo(l.step + 1, null, ''); this.look(); } });
    this.on('.cv-guide-show', () => { if (this.away()) docStore.switchTo(this.live?.doc ?? ''); else if (this.over()) this.leave(); else this.showMove(); });
    this.on('.cv-guide-do', () => { if (this.over()) this.next(); else void this.act(); });
    this.on('.cv-guide-need button', () => kernelOffer.install());
    q(this.root, '.cv-guide-list').addEventListener('click', (e) => {
      const row = (e.target as HTMLElement).closest<HTMLElement>('[data-lesson]'), l = this.live;
      if (row && l) void this.start(l.course, row.dataset.lesson ?? '', 0);
    });
    events.on('doc', (e) => { if (e.id === this.live?.doc) this.look(); });
    events.on('job', (e) => { if (this.live && !this.away() && e.state === 'done' && e.label) { this.live.made.push(`done:${String(e.label)}`); this.look(); } });
    onNoticeHistory(() => { if (this.live && !this.away()) this.look(); });
    docStore.onChange(() => this.follow());
    onLanguage(() => this.paint());
    window.setInterval(() => { const l = this.live; if (l?.lesson.steps[l.step]?.writes && !document.hidden && !this.away()) this.look(); }, FILE_LOOK);
    kernelOffer.onChange(() => { this.need(); this.last(); if (!kernelOffer.missing) void this.prepare(); });
  }

  /** The line on the missing geometry kernel stays through the step it was installed in, so that the card keeps its place. */
  private need(): void {
    const live = this.live, k = kernelOffer;
    const asks = !!live?.lesson.kernel && !this.away() && !this.over() && !this.listing;
    if (asks && k.missing) this.needed = live.step;
    const on = asks && (k.missing || this.needed === live.step);
    const box = q(this.root, '.cv-guide-need');
    setHidden(box, !on);
    setClass(this.root, 'is-needing', on);
    if (!on) return;
    const button = q<HTMLButtonElement>(box, 'button');
    setText(q(box, 'span'), !k.missing ? t('The geometry kernel is installed. Carry on.') : k.installing ? `${t('Installing kernel')} ${Math.round(k.progress * 100)}%` : t('Solid shapes need the geometry kernel: about 180 MB to download once, 700 MB on disk.'));
    setText(button, t('Install kernel'));
    button.style.visibility = k.missing && !k.installing ? '' : 'hidden';
  }

  /** The small line of the card: the step that was just done, or what the first step on solids stands on. */
  private last(): void {
    const l = this.live, k = kernelOffer, solid = !!l?.lesson.kernel && !this.away() && !this.over();
    const kernel = solid && k.missing && k.said ? t(k.said) : solid && !k.missing && l.step === 0 ? t('Geometry kernel installed, 700 MB on disk') : '';
    const line = q(this.root, '.cv-guide-was');
    setText(line, kernel || (this.was ? `${t('Done')}: ${t(this.was)}` : ''));
    setTitle(line, kernel);
  }

  get running(): string | null { return this.live?.course.id ?? null; }

  /** A course goes on where it was left. */
  async open(id: GuideId): Promise<void> {
    if (this.busy) return;
    const live = this.live;
    if (live?.course.id === id && !this.over() && docStore.docs.some((d) => d.id === live.doc)) { this.folded = false; this.listing = false; docStore.switchTo(live.doc); this.paint(); return; }
    try {
      const course = (await lessonsApi.courses()).find((c) => c.id === id);
      if (!course) return;
      const at = placeIn(course);
      await this.start(course, at.lesson, at.step, at.path);
    } catch (e) { toast(why(e), 'error'); }
  }

  private async start(course: CourseInfo, id: string, step: number, path?: string): Promise<void> {
    const lesson = course.lessons.find((l) => l.id === id);
    if (!lesson || this.busy) return;
    this.setBusy(true);
    try {
      let doc = docStore.docs.find((d) => path && d.path === path) ?? null;
      let mark: Mark = null, waiting = false;
      if (doc) docStore.switchTo(doc.id);
      else {
        if (lesson.area) awaitArea(lesson.area);
        const made = await lessonsApi.start(course.id, lesson.id, step, this.beside());
        ({ step, mark, waiting } = made);
        doc = made.doc;
        this.place(lesson);
        docStore.take(doc);
        if (lesson.template === 'bim' || lesson.area) commands.run('workspace-bim');
      }
      this.folded = false;
      this.listing = false;
      this.needed = -1;
      this.was = '';
      this.live = { course, lesson, doc: doc.id, step, mark, waiting, made: [], said: lastNotice() };
      this.keep();
      this.paint();
      this.fit();
      if (waiting && !kernelOffer.missing) void this.prepare();
      this.look();
    } catch (e) { toast(why(e), 'error'); } finally { this.setBusy(false); }
  }

  private async prepare(): Promise<void> {
    const live = this.live;
    if (!live?.waiting) { this.look(); return; }
    try {
      const got = await lessonsApi.prepare(live.course.id, live.lesson.id, live.doc, live.step);
      if (this.live !== live) return;
      live.waiting = got.waiting;
      live.mark = got.mark;
      this.fit();
      this.look();
    } catch (e) { toast(why(e), 'error'); }
  }

  /** Half of what the card covers, in heights of the drawing area, where there is room beside it. */
  private beside(): number {
    const box = this.stage.getBoundingClientRect();
    return box.width > 640 && box.height > 0 ? 160 / box.height : 0;
  }

  /** A new drawing is fitted to its limits when it has arrived; the place of the lesson takes over before that is painted. */
  private place(lesson: LessonInfo): void {
    const v = lesson.view, c = drawingCanvas();
    if (!v || !c) return;
    const stop = c.on('view', () => { stop(); queueMicrotask(() => c.setView(v.x + this.beside() * v.height, v.y, v.height)); });
  }

  private fit(): void {
    const live = this.live;
    if (live && SOLID.has(live.lesson.template)) window.setTimeout(() => { if (this.live === live && !this.away()) fitBeside(this.root); }, 900);
  }

  private next(): void {
    const l = this.live;
    if (!l) return;
    const after = l.course.lessons[l.course.lessons.indexOf(l.lesson) + 1];
    if (after) void this.start(l.course, after.id, 0); else { this.listing = true; this.paint(); }
  }

  leave(): void {
    this.live = null;
    this.was = '';
    this.listing = false;
    this.keep();
    this.unpulse();
    this.pointer.stop();
    this.paint();
  }

  async resume(): Promise<void> {
    if (this.live || this.resuming) return;
    this.resuming = true;
    try {
      const v = JSON.parse(sessionStorage.getItem(LIVE_KEY) ?? 'null') as { course?: string; lesson?: string; doc?: string; step?: number; mark?: Mark; waiting?: boolean } | null;
      if (!v?.doc || !sessionOf(v.course) || !docStore.docs.some((d) => d.id === v.doc)) return;
      const course = (await lessonsApi.courses()).find((c) => c.id === v.course), lesson = course?.lessons.find((l) => l.id === v.lesson);
      if (!course || !lesson || this.live) return;
      this.live = { course, lesson, doc: v.doc, step: Math.max(0, Math.min(lesson.steps.length, Number(v.step) || 0)), mark: v.mark ?? null, waiting: !!v.waiting, made: [], said: lastNotice() };
      this.paint();
      this.look();
    } catch {
      return;
    } finally { this.resuming = false; }
  }

  private on(sel: string, fn: () => void): void { q(this.root, sel).addEventListener('click', fn); }
  private away(): boolean { return !!this.live && docStore.activeId !== this.live.doc; }
  private over(): boolean { return !!this.live && this.live.step >= this.live.lesson.steps.length; }

  private setBusy(on: boolean): void {
    this.busy = on;
    this.root.setAttribute('aria-busy', String(on));
    q<HTMLButtonElement>(this.root, '.cv-guide-do').disabled = on;
  }

  private async copy(text: string): Promise<void> {
    try { await navigator.clipboard.writeText(text); toast(`${t('Copied')}: ${text}`); } catch { return; }
  }

  private keep(): void {
    const l = this.live;
    try {
      if (l) sessionStorage.setItem(LIVE_KEY, JSON.stringify({ course: l.course.id, lesson: l.lesson.id, doc: l.doc, step: l.step, mark: l.mark, waiting: l.waiting }));
      else sessionStorage.removeItem(LIVE_KEY);
    } catch { void 0; }
    if (!l) return;
    const path = docStore.docs.find((d) => d.id === l.doc)?.path;
    keepPlace(l.course.id, this.over() ? null : { lesson: l.lesson.id, step: l.step, ...(path ? { path } : {}) });
  }

  private follow(): void {
    if (!this.live) { void this.resume(); return; }
    if (!docStore.docs.some((d) => d.id === this.live?.doc)) { if (!this.busy) this.leave(); return; }
    if (this.away()) this.pointer.stop();
    this.keep();
    this.paint();
    this.look();
  }

  private look(): void {
    if (this.timer || !this.live || this.over() || this.live.waiting) return;
    this.timer = window.setTimeout(() => { this.timer = 0; void this.check(); }, 150);
  }

  private async check(): Promise<void> {
    if (this.looking || this.busy) { this.again = true; return; }
    this.looking = true;
    try {
      do {
        this.again = false;
        const live = this.live;
        if (!live || this.over() || live.waiting) break;
        const step = live.step;
        const told = noticeHistory().filter((n) => n.id > live.said).map((n) => n.text);
        const got = await lessonsApi.look(live.course.id, live.lesson.id, live.doc, step, live.mark, [...live.made, ...told].slice(-40));
        if (this.live !== live || live.step !== step) continue;
        this.take(live, got);
      } while (this.again);
    } catch {
      return;
    } finally {
      this.looking = false;
    }
  }

  private take(live: Live, got: Looked): void {
    if (got.step <= live.step) { live.mark = got.mark; return; }
    this.goTo(got.step, got.mark, live.lesson.steps[got.step - 1].title);
  }

  private async act(): Promise<void> {
    const live = this.live;
    if (!live || this.busy || this.away()) return;
    if (live.waiting) { kernelOffer.install(); return; }
    this.setBusy(true);
    this.pointer.stop();
    try {
      const step = live.step, empty = !view3d()?.vp?.bodyViews.size;
      const got = await lessonsApi.act(live.course.id, live.lesson.id, live.doc, step, live.mark);
      if (this.live !== live || live.step !== step) return;
      if (got.files?.length) toast(`${t('Saved')}: ${got.files[0]}`);
      if (got.step === step) toast(t('That did not finish the step. Undo it, or start the lesson again.'), 'error');
      this.take(live, got);
      if (step < 2 || empty) this.fit();
    } catch (e) { toast(why(e), 'error'); } finally {
      this.setBusy(false);
      if (this.again) this.look();
    }
  }

  private goTo(step: number, mark: Mark, was: string): void {
    const live = this.live;
    if (!live) return;
    live.step = step;
    live.mark = mark;
    live.made = [];
    live.said = lastNotice();
    this.unpulse();
    this.pointer.stop();
    if (this.over()) finishLesson(live.course, live.lesson.id);
    this.was = was;
    this.keep();
    this.paint();
    document.dispatchEvent(new CustomEvent('formcad:guide', { detail: { id: live.course.id, lesson: live.lesson.id, step, done: this.over() } }));
  }

  private showMove(): void {
    const step = this.live?.lesson.steps[this.live.step];
    if (!step) return;
    const target = findTool(step.tool);
    const cmd = commands.get(step.tool);
    if (cmd && (!target || target.matches('.cv-ts-head'))) toast(`${t(cmd.group ?? '')}: ${t(commands.label(cmd))}`);
    if (target) {
      this.unpulse();
      this.pulse = target;
      target.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      setClass(target, 'cv-tool-pulse', true);
      this.pulseTimer = window.setTimeout(() => this.unpulse(), 4000);
    }
    this.pointer.play(target, step.path, step.keys);
  }

  private unpulse(): void {
    window.clearTimeout(this.pulseTimer);
    setClass(this.pulse, 'cv-tool-pulse', false);
    this.pulse = null;
  }

  private paintList(course: CourseInfo, lesson: LessonInfo): void {
    const done = lessonsDone();
    patchList(q(this.root, '.cv-guide-list'), course.lessons, {
      key: (l) => l.id,
      create: () => el(`<button class="cv-guide-row" type="button" role="listitem"><span class="cv-guide-dot">${icon('check', 12)}</span><span><b></b><small></small></span></button>`),
      update: (n, l: LessonInfo) => {
        n.dataset.lesson = l.id;
        setClass(n, 'is-done', done.includes(`${course.id}/${l.id}`));
        setClass(n, 'is-current', l === lesson);
        setText(q(n, 'b'), t(l.title));
        setText(q(n, 'small'), t(l.line));
      },
    });
  }

  private paint(): void {
    const live = this.live;
    setHidden(this.root, !live);
    this.need();
    this.last();
    if (!live) return;
    const { course, lesson, step } = live;
    const total = lesson.steps.length;
    const away = this.away(), over = this.over(), list = this.listing;
    const s = lesson.steps[step];
    const after = course.lessons[course.lessons.indexOf(lesson) + 1];
    setClass(this.root, 'is-folded', this.folded);
    setClass(this.root, 'is-listing', list);
    setClass(this.root, 'is-aside', lesson.template === 'part');
    this.root.setAttribute('aria-label', t(lesson.title));
    setText(q(this.root, '.cv-guide-name'), t(list ? course.title : lesson.title));
    setText(q(this.root, '.cv-guide-count'), over || list ? '' : `${step + 1} / ${total}`);
    const bar = q(this.root, '.cv-guide-bar');
    bar.setAttribute('aria-label', t('Progress'));
    bar.setAttribute('aria-valuemax', String(total));
    bar.setAttribute('aria-valuenow', String(step));
    bar.style.setProperty('--p', `${Math.round((step / total) * 100)}%`);
    if (list) this.paintList(course, lesson);
    setHidden(q(this.root, '.cv-guide-list'), !list);
    setText(q(this.root, '.cv-guide-title'), away ? t('This session belongs to another document') : over ? t('Finished') : t(s.title));
    setText(q(this.root, '.cv-guide-text'), away ? t('Go back to it to carry on, or leave the session. Nothing is lost either way.') : !over ? t(s.text) : after ? `${t('Next lesson')}: ${t(after.title)}. ${t(after.line)}` : t(course.end));
    this.keys.forEach((k, i) => { const text = away || over ? undefined : s.keys[i]; setHidden(k, !text); if (text) { setText(k, text); setTitle(k, t('Copy')); } });
    const skip = q<HTMLButtonElement>(this.root, '.cv-guide-skip'), act = q<HTMLButtonElement>(this.root, '.cv-guide-do');
    skip.style.visibility = away || over ? 'hidden' : '';
    setText(skip, t('Skip'));
    setText(q(this.root, '.cv-guide-show'), away ? t('Go back') : over ? t('Close') : t('Show me'));
    act.style.visibility = away ? 'hidden' : '';
    setText(act, over ? t(after ? 'Next lesson' : 'Lessons') : t('Do it for me'));
    const fold = q(this.root, '.cv-guide-fold'), lessons = q(this.root, '.cv-guide-lessons');
    fold.setAttribute('aria-expanded', String(!this.folded));
    lessons.setAttribute('aria-expanded', String(list));
    for (const [node, text] of [[fold, this.folded ? 'Show the step' : 'Hide the step'], [q(this.root, '.cv-guide-leave'), 'Leave this session'], [lessons, list ? 'Back to the step' : 'Lessons']] as const) {
      setTitle(node, t(text));
      if (node.getAttribute('aria-label') !== t(text)) node.setAttribute('aria-label', t(text));
    }
  }
}

let guide: Guide | null = null;

onShellMounted((ctx) => {
  const g = guide = new Guide(ctx.hosts.stage);
  for (const s of SESSIONS) commands.add({ id: `guide-${s.id}`, label: s.title, icon: s.icon, group: 'Help', description: s.line, run: () => { void g.open(s.id); } });
  commands.add({ id: 'guide-leave', label: 'Leave the Guided Session', group: 'Help', enabled: () => !!guide?.running, run: () => guide?.leave() });
});
