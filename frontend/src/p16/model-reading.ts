import { events } from '../io/events';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { req, text } from '../u8/net';

export interface Progress { done: number; total: number }
interface State extends Progress { held: boolean; busy: boolean; name: string; reload: () => Promise<void> }

const SHOW_EVERY = 6000;

/** Asks for the shapes that a large model still lacks, step by step, until all are read or the person stops it. */
export class ModelReading {
  private readonly states = new Map<string, State>();
  private readonly subs = new Set<() => void>();

  onChange(fn: () => void): void { this.subs.add(fn); }
  of(url: string): (Progress & { held: boolean }) | null { return this.states.get(url) ?? null; }

  /** What the engine says about a model that was just loaded; null when it is whole. */
  heard(url: string, name: string, now: Progress | null, reload: () => Promise<void>): void {
    const s = this.states.get(url);
    if (!now) { if (s && !s.busy) this.end(url, s); return; }
    if (s) { s.done = now.done; s.total = now.total; s.reload = reload; } else this.states.set(url, { ...now, held: false, busy: false, name, reload });
    this.tell(url);
    void this.run(url);
  }

  hold(url: string): void { const s = this.states.get(url); if (s) { s.held = true; this.tell(url); } }
  goOn(url: string): void { const s = this.states.get(url); if (s) { s.held = false; this.tell(url); void this.run(url); } }

  /** Forgets every model that is not shown any more. */
  only(urls: Set<string>): void { for (const [url, s] of [...this.states]) if (!urls.has(url)) this.end(url, s); }

  private end(url: string, s: State): void {
    this.states.delete(url);
    events.inject({ type: 'job', id: url, state: 'done', label: s.name });
    for (const f of this.subs) f();
  }

  private tell(url: string): void {
    const s = this.states.get(url);
    if (s) events.inject({ type: 'job', id: url, state: s.held ? 'done' : 'running', label: `${s.name}: ${t('reading shapes')}`, message: `${s.done} / ${s.total}`, progress: s.total ? Math.min(0.999, s.done / s.total) : 0 });
    for (const f of this.subs) f();
  }

  private async run(url: string): Promise<void> {
    const s = this.states.get(url);
    if (!s || s.busy || s.held) return;
    s.busy = true;
    let shown = performance.now(), from = s.done;
    try {
      while (this.states.get(url) === s && !s.held) {
        const r = await req<{ reading: Progress | null }>('POST', `${url}/read`, {});
        if (this.states.get(url) !== s) return;
        if (!r.reading) { await s.reload(); this.end(url, s); return; }
        s.done = r.reading.done;
        s.total = r.reading.total;
        this.tell(url);
        if (performance.now() - shown > SHOW_EVERY && s.done > from) { await s.reload(); shown = performance.now(); from = s.done; }
      }
      if (this.states.get(url) === s && s.done > from) await s.reload();
    } catch (e) {
      if (this.states.get(url) === s) { s.held = true; this.tell(url); toast(text(e), 'error'); }
    } finally {
      s.busy = false;
    }
  }
}

export const modelReading = new ModelReading();
