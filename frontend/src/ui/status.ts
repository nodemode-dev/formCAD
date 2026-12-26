import { fmtLinear } from '../canvas/interact/units';
import { api, token, type Capabilities, type CommandLineState, type KernelStatus } from '../io/api';
import { events } from '../io/events';
import type { Commands } from './commands';
import { confirmAction } from './dialogs';
import type { DocStore } from './doc-store';
import { pendingClass, q, setClass, setDisabled, setStyleVar, setText, setTitle, type Disposer } from './dom';
import { onLanguage, t } from './i18n';
import { icon } from './icons';
import { JobsList, type JobTracker } from './jobs-list';
import { loadPrefs } from './prefs';
import { DRAFT_TOGGLES, type SysvarStore } from './sysvar-store';
import { toast } from './toast';

export interface StatusDeps {
  commands: Commands;
  sysvars: SysvarStore;
  docs: DocStore;
  jobs: JobTracker;
}

export interface CursorDetail { x: number; y: number; z?: number }

type Plane = NonNullable<CommandLineState['ucs']>;

/** A world point as the person's own coordinate system counts it. */
export function inPlane(c: CursorDetail, u: Pick<Plane, 'origin' | 'angle'> | null): { x: number; y: number; z: number } {
  if (!u) return { x: c.x, y: c.y, z: c.z ?? 0 };
  const a = u.angle * Math.PI / 180, dx = c.x - (u.origin[0] ?? 0), dy = c.y - (u.origin[1] ?? 0);
  return { x: dx * Math.cos(a) + dy * Math.sin(a), y: dy * Math.cos(a) - dx * Math.sin(a), z: (c.z ?? 0) - (u.origin[2] ?? 0) };
}

const SERVICE_NOTE = 'The engine is not running, so drawings cannot be created, opened or saved. Start it with ./formCAD boot.';
const KEY_NOTE = 'This engine gave its key to the first page that opened it, so this page cannot use it. Go back to that page, or restart the engine to use this one.';

const UNIT_NAMES: Record<number, [string, string]> = {
  0: ['', 'unitless'], 1: ['in', 'inches'], 2: ['ft', 'feet'], 3: ['mi', 'miles'], 4: ['mm', 'millimetres'], 5: ['cm', 'centimetres'],
  6: ['m', 'metres'], 7: ['km', 'kilometres'], 14: ['dm', 'decimetres'],
};
const LINEAR_NAMES: Record<number, string> = { 1: 'Scientific', 2: 'Decimal', 3: 'Engineering', 4: 'Architectural', 5: 'Fractional' };

const KERNEL_ASK = 2000;

interface MemoryProbe { usedJSHeapSize?: number }

export class StatusBar {
  private readonly coord: HTMLElement;
  private readonly hint: HTMLElement;
  private readonly busy: HTMLElement;
  private readonly engineState: HTMLElement;
  private readonly kernel: HTMLButtonElement;
  private readonly mem: HTMLElement;
  private readonly anno: HTMLElement;
  private readonly units: HTMLElement;
  private readonly layer: HTMLElement;
  private readonly jobsBtn: HTMLButtonElement;
  private readonly jobsCount: HTMLElement;
  private readonly list: JobsList;
  private dismiss: Disposer | null = null;
  private caps: Capabilities | null = null;
  private offline = false;
  private checked = false;
  private readonly host: HTMLElement;
  private kernelState: Pick<KernelStatus, 'available' | 'version' | 'installing' | 'progress' | 'newer'> | null = null;
  private kernelFault = '';
  private kernelAsk = 0;
  private plane: Plane | null = null;
  private hintText = '';
  private errText = '';
  private errTimer = 0;

  constructor(root: HTMLElement, private readonly d: StatusDeps) {
    const toggles = DRAFT_TOGGLES.map((x) => `<button class="cv-st-tog" type="button" data-cmd="${x.id}" aria-pressed="false">${icon(x.icon, 14)}</button>`).join('');
    root.insertAdjacentHTML('beforeend',
      '<div class="cv-st-tools" role="group" aria-label="History">' +
      `<button class="cv-icon-btn cv-st-btn" type="button" data-cmd="undo">${icon('undo', 14)}</button>` +
      `<button class="cv-icon-btn cv-st-btn" type="button" data-cmd="redo">${icon('redo', 14)}</button>` +
      '</div>' +
      '<span class="cv-st-coord" aria-live="off"></span>' +
      `<div class="cv-st-togs" role="group" aria-label="Drafting aids">${toggles}</div>` +
      '<button class="cv-st-anno" type="button" data-cmd="x:scalelistedit"></button>' +
      '<button class="cv-st-units" type="button" data-cmd="x:units"></button>' +
      `<button class="cv-st-layer" type="button" data-cmd="x:layer">${icon('layers', 14)}<span class="cv-st-layer-name"></span></button>` +
      '<span class="cv-st-hint"></span>' +
      '<span class="cv-st-engine"></span>' +
      '<button class="cv-st-kernel" type="button"><i class="cv-st-kernel-bar"></i><span class="cv-st-kernel-text"></span></button>' +
      '<span class="cv-st-mem"></span>' +
      `<span class="cv-st-busy">${icon('loading', 12)}<span class="cv-st-busy-text"></span></span>` +
      `<button class="cv-icon-btn cv-st-btn cv-st-jobs" type="button">${icon('viewList', 14)}<span class="cv-st-jobs-count"></span></button>`);
    this.host = root;
    this.coord = q(root, '.cv-st-coord');
    this.hint = q(root, '.cv-st-hint');
    this.busy = q(root, '.cv-st-busy');
    this.engineState = q(root, '.cv-st-engine');
    this.kernel = q(root, '.cv-st-kernel');
    this.mem = q(root, '.cv-st-mem');
    this.anno = q(root, '.cv-st-anno');
    this.units = q(root, '.cv-st-units');
    this.layer = q(root, '.cv-st-layer-name');
    this.jobsBtn = q(root, '.cv-st-jobs');
    this.jobsCount = q(root, '.cv-st-jobs-count');
    this.list = new JobsList(d.jobs, this.jobsBtn);

    this.jobsBtn.addEventListener('click', () => this.list.toggle());
    this.busy.addEventListener('click', () => this.list.toggle());
    this.kernel.addEventListener('click', () => { if (this.kernelState?.newer) void this.offerKernel(); else void this.askInstall(); });
    d.jobs.onChange(() => this.syncJobs());
    d.sysvars.onChange(() => this.syncToggles());
    d.docs.onChange(() => this.syncToggles());
    events.on('kernel', (e) => this.takeKernel(e));
    events.onState((s) => {
      const gone = s === 'closed' || s === 'connecting' && this.offline;
      if (gone !== this.offline) { this.offline = gone; this.showEngine(); }
    });
    document.addEventListener('formcad:cursor', (e) => this.setCursor((e as CustomEvent<CursorDetail | null>).detail));
    for (const name of ['formcad:command-state', 'formcad:cmdline-applied']) document.addEventListener(name, (e) => {
      const u = (e as CustomEvent<{ state?: CommandLineState }>).detail?.state?.ucs;
      if (!u) return;
      this.plane = u.world ? null : u;
      setTitle(this.coord, u.world ? t('Cursor position') : `${t('Cursor position')}: ${u.name || t('Coordinate System')}`);
    });
    document.addEventListener('formcad:hint', (e) => this.setHint(String((e as CustomEvent<string>).detail ?? '')));
    this.syncMemory();
    window.setInterval(() => this.syncMemory(), 5000);
    this.words();
    this.syncToggles();
    this.syncJobs();
    this.showEngine();
    this.syncKernel();
    this.setCursor(null);
    onLanguage(() => {
      this.words();
      this.syncToggles();
      this.showEngine();
      this.syncKernel();
      this.syncJobs();
    });
  }

  toggleJobs(): void { this.list.toggle(); }

  get jobsOpen(): boolean { return this.list.isOpen; }

  setCapabilities(caps: Capabilities | null): void {
    this.caps = caps;
    this.checked = true;
    if (caps) this.kernelState = { available: caps.kernel.available, version: caps.kernel.version, installing: this.kernelState?.installing ?? false, progress: this.kernelState?.progress ?? 0, newer: caps.kernel.newer };
    this.showEngine();
    this.syncKernel();
  }

  setCursor(c: CursorDetail | null): void {
    if (!c) { setText(this.coord, ''); return; }
    const units = this.d.sysvars.num('LUNITS', 2);
    const prec = this.d.sysvars.num('LUPREC', loadPrefs().precision);
    const f = (n: number): string => fmtLinear(n, units, prec);
    const p = inPlane(c, this.plane);
    setText(this.coord, `X ${f(p.x)}  Y ${f(p.y)}  Z ${f(p.z)}`);
  }

  setHint(text: string): void {
    this.hintText = text;
    this.syncHint();
  }

  flashError(text: string): void {
    this.errText = text;
    this.syncHint();
    window.clearTimeout(this.errTimer);
    this.errTimer = window.setTimeout(() => { this.errText = ''; this.syncHint(); }, 6000);
  }

  private syncHint(): void {
    const text = this.errText || this.hintText;
    setClass(this.hint, 'is-error', !!this.errText);
    setText(this.hint, text);
    setTitle(this.hint, text);
  }

  private words(): void {
    setText(q(this.busy, '.cv-st-busy-text'), t('Working'));
    setTitle(this.busy, t('Show the running jobs'));
    setTitle(this.jobsBtn, t('Show the running jobs'));
    this.jobsBtn.setAttribute('aria-label', t('Jobs'));
    setTitle(this.coord, t('Cursor position'));
    setTitle(this.mem, t('Memory used by the interface'));
    for (const x of DRAFT_TOGGLES) {
      const b = q(this.host, `[data-cmd="${x.id}"]`);
      const cmd = this.d.commands.get(x.id);
      const key = cmd ? this.d.commands.keyLabel(cmd) : '';
      const label = `${t(x.label)}${key ? ` (${key})` : ''}`;
      setTitle(b, label);
      b.setAttribute('aria-label', label);
    }
    setTitle(q(this.host, '[data-cmd="undo"]'), t('Undo'));
    setTitle(q(this.host, '[data-cmd="redo"]'), t('Redo'));
    setTitle(q(this.host, '[data-cmd="x:scalelistedit"]'), t('Annotation scale'));
    setTitle(q(this.host, '[data-cmd="x:layer"]'), t('Active layer: open the layer manager'));
  }

  syncToggles(): void {
    const root = this.host;
    const sv = this.d.sysvars;
    for (const x of DRAFT_TOGGLES) {
      const b = q<HTMLButtonElement>(root, `[data-cmd="${x.id}"]`);
      const on = sv.ready && x.on(sv.num(x.name, x.fallback));
      setClass(b, 'is-on', on);
      if (b.getAttribute('aria-pressed') !== String(on)) b.setAttribute('aria-pressed', String(on));
      setDisabled(b, !sv.ready);
    }
    const hasDoc = !!this.d.docs.current();
    for (const id of ['undo', 'redo']) {
      const cmd = this.d.commands.get(id);
      setDisabled(q<HTMLButtonElement>(root, `[data-cmd="${id}"]`), !cmd || !this.d.commands.enabled(cmd) || !hasDoc);
    }
    setText(this.anno, sv.ready ? sv.text('CANNOSCALE', '1:1') : '');
    const unit = UNIT_NAMES[sv.num('INSUNITS', 4)] ?? ['', 'unitless'];
    setText(this.units, sv.ready ? unit[0] || '-' : '');
    setTitle(this.units, sv.ready ? `${t('Units')}: ${t(LINEAR_NAMES[sv.num('LUNITS', 2)] ?? 'Decimal')}, ${t(unit[1])}` : '');
    setText(this.layer, sv.ready ? sv.text('CLAYER', '0') : '');
  }

  private showEngine(): void {
    const off = this.offline || (this.checked && !this.caps);
    setText(this.engineState, this.caps && !off ? `${t('Engine')} ${this.caps.version}${this.caps.desktop ? ` · ${t('desktop')}` : ''}` : off ? t('Engine offline') : '');
    setTitle(this.engineState, off ? t(token() ? SERVICE_NOTE : KEY_NOTE) : '');
  }

  private syncKernel(): void {
    const k = this.kernelState;
    let text = '', title = '';
    const installing = !!k?.installing;
    if (!k) text = '';
    else if (installing) { text = `${t('Installing kernel')} ${Math.round(Math.min(1, Math.max(0, k.progress > 1 ? k.progress / 100 : k.progress)) * 100)}%`; title = t('Downloading the kernel'); }
    else if (k.available) { text = `${t('Kernel')} ${k.version ?? ''}`.trim(); title = k.newer ? `${t('A newer geometry kernel can be downloaded')}: ${k.newer}` : t('The geometry kernel is installed'); }
    else if (this.kernelFault) { text = t('Kernel not installed: try again'); title = this.kernelFault; }
    else { text = t('Install kernel'); title = t('Download the geometry kernel for 3D modeling'); }
    setText(q(this.kernel, '.cv-st-kernel-text'), text);
    setTitle(this.kernel, title);
    setClass(this.kernel, 'is-installing', installing);
    setClass(this.kernel, 'is-missing', !!k && !k.available && !installing);
    setClass(this.kernel, 'is-ready', !!k && k.available && !installing);
    setClass(this.kernel, 'is-newer', !!k?.newer && k.available && !installing);
    setDisabled(this.kernel, !k || installing || (k.available && !k.newer));
    const p = k ? Math.round(Math.min(1, Math.max(0, k.progress > 1 ? k.progress / 100 : k.progress)) * 100) : 0;
    setStyleVar(q(this.kernel, '.cv-st-kernel-bar'), '--p', `${installing ? p : 0}%`);
  }

  private async kernelSize(): Promise<string> {
    const s = await api.kernelStatus().catch(() => null);
    return s?.downloadMb ? ` ${t('Download')}: ${s.downloadMb} MB.${s.diskMb ? ` ${t('On the disk')}: ${s.diskMb} MB.` : ''}` : '';
  }

  private async offerKernel(): Promise<void> {
    const k = this.kernelState;
    if (!k?.newer) return;
    if (await confirmAction(`${t('Kernel')} ${k.newer}`, t('Download the newer geometry kernel? The one you have keeps working until the new one is checked and running. Your drawings do not change.') + await this.kernelSize(), t('Download'))) this.installKernel();
  }

  private async askInstall(): Promise<void> {
    if (navigator.onLine === false) { this.installKernel(); return; }
    if (await confirmAction(t('Install kernel'), t('Parts, solids and STEP files need the 3D kernel. It is a separate program that is downloaded once and checked. 2D drawing works without it.') + await this.kernelSize(), t('Download'))) this.installKernel();
  }

  private takeKernel(e: Partial<KernelStatus>): void {
    const base = this.kernelState ?? { available: false, version: null, installing: false, progress: 0 };
    this.kernelState = {
      available: typeof e.available === 'boolean' ? e.available : base.available,
      version: e.version !== undefined ? e.version : base.version,
      installing: typeof e.installing === 'boolean' ? e.installing : base.installing,
      progress: typeof e.progress === 'number' ? e.progress : base.progress,
      newer: e.newer ?? base.newer,
    };
    if (this.kernelState.installing) { this.kernelFault = ''; this.askKernel(); }
    else if (base.installing) this.installEnded(e.message ?? '');
    this.syncKernel();
  }

  /** While an install runs the engine is asked too, so that a lost message cannot leave the button at some percent. */
  private askKernel(): void {
    if (this.kernelAsk) return;
    this.kernelAsk = window.setTimeout(() => {
      this.kernelAsk = 0;
      if (!this.kernelState?.installing) return;
      api.kernelStatus().then((s) => this.takeKernel(s), () => this.askKernel());
    }, KERNEL_ASK);
  }

  /** An install that ended without a kernel says so on screen: the reason is on the button and in a notice that offers another try. */
  private installEnded(message: string): void {
    const k = this.kernelState;
    this.kernelFault = !k || (k.available && !k.newer) ? '' : message || t('The kernel could not be installed');
    if (this.kernelFault) toast(this.kernelFault, 'error', { actions: [{ label: t('Try again'), run: () => this.installKernel() }] });
  }

  installKernel(): void {
    const before = this.kernelState ?? { available: false, version: null, installing: false, progress: 0 };
    if (navigator.onLine === false) {
      this.installEnded(t('This computer is offline. The kernel is a download and needs a network once; 2D drawing works without it.'));
      this.syncKernel();
      return;
    }
    this.kernelFault = '';
    this.kernelState = { ...before, installing: true, progress: 0 };
    this.syncKernel();
    api.kernelInstall().then((s) => {
      this.kernelState = { available: s.available, version: s.version, installing: s.installing, progress: s.progress, newer: s.newer };
      if (s.installing) this.askKernel();
      else if (!this.kernelFault) this.installEnded(s.message ?? '');
      this.syncKernel();
    }).catch((e: unknown) => {
      this.kernelState = before;
      this.installEnded(e instanceof Error ? e.message : '');
      this.syncKernel();
    });
  }

  private syncJobs(): void {
    const n = this.d.jobs.count;
    setText(this.jobsCount, n ? String(n) : '');
    if (n > 0) { if (!this.dismiss) this.dismiss = pendingClass(this.busy); }
    else { this.dismiss?.(); this.dismiss = null; }
  }

  private syncMemory(): void {
    const m = (performance as Performance & { memory?: MemoryProbe }).memory;
    const used = m?.usedJSHeapSize;
    setText(this.mem, used ? `${t('Memory')} ${Math.round(used / 1048576)} MB` : '');
  }
}
