import { onCapabilities } from '../../app';
import { api } from '../../io/api';
import { events } from '../../io/events';
import { commands } from '../commands';
import { docStore } from '../doc-store';
import { t } from '../i18n';
import { noticeHistory, onNoticeHistory, toast } from '../toast';

const NEEDS = /No kernel is installed|geometry kernel is not installed/i;
const ASK_EVERY = 1500;

/** Whether the geometry kernel is here, and one place to install it from wherever it is missed. */
class KernelOffer {
  missing = false;
  installing = false;
  progress = 0;
  said = '';
  private timer = 0;
  private asked = false;
  private readonly subs = new Set<() => void>();

  constructor() {
    onCapabilities((c) => { if (c) this.take({ available: c.kernel.available }); });
    events.on('kernel', (e) => this.take(e));
    onNoticeHistory(() => {
      const last = noticeHistory()[noticeHistory().length - 1];
      if (this.asked || last?.kind !== 'error' || !NEEDS.test(last.text)) return;
      this.missing = true;
      queueMicrotask(() => this.offer(last.text));
    });
  }

  onChange(fn: () => void): void { this.subs.add(fn); }

  install(): void {
    if (this.installing) return;
    if (!commands.run('install-kernel')) void api.kernelInstall().then((s) => this.take(s)).catch((e: unknown) => toast(e instanceof Error ? e.message : String(e), 'error'));
    this.installing = true;
    this.said = '';
    this.progress = 0;
    this.tell();
    this.ask();
  }

  private ask(): void {
    window.clearTimeout(this.timer);
    this.timer = window.setTimeout(() => { void api.kernelStatus().then((s) => this.take(s)).catch(() => undefined).finally(() => { if (this.installing) this.ask(); }); }, ASK_EVERY);
  }

  private take(k: { available?: boolean; installing?: boolean; progress?: number; message?: string }): void {
    const was = this.missing, busy = this.installing;
    if (typeof k.available === 'boolean') this.missing = !k.available;
    if (typeof k.installing === 'boolean') this.installing = k.installing;
    if (typeof k.progress === 'number') this.progress = k.progress > 1 ? k.progress / 100 : k.progress;
    if (!this.missing) this.installing = false;
    this.said = busy && !this.installing && this.missing ? k.message ?? '' : this.installing || !this.missing ? '' : this.said;
    if (was && !this.missing && docStore.current()?.kind === 'part') commands.run('pt-rebuild');
    this.tell();
  }

  private offer(text: string): void {
    for (const n of document.querySelectorAll<HTMLElement>('#toast-root .cv-toast.is-error')) if (n.dataset.text === text) n.querySelector<HTMLElement>('.cv-toast-close')?.click();
    this.asked = true;
    try { toast(text, 'error', { ms: 20000, actions: this.installing ? [] : [{ label: t('Install kernel'), run: () => this.install() }] }); } finally { this.asked = false; }
  }

  private tell(): void { for (const f of this.subs) f(); }
}

export const kernelOffer = new KernelOffer();
