import { events } from '../io/events';
import { docStore } from '../ui/doc-store';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { docUrl, req } from '../u8/net';

export interface Look {
  space?: string;
  mode?: string;
  at?: number[];
  view?: number[];
  cam?: number[];
  sel?: number[];
  edit?: string[];
  doing?: string;
  agent?: { label: string; t: number; at?: number[] };
}
export interface Person { cid: string; name: string; color: number; role: string; p: Look | null }
export interface Held { name: string; mine: boolean; keep: boolean }
export interface LiveStatus {
  linked: boolean; url?: string; name?: string; user?: string; role?: string; state?: string; why?: string; rev?: number; queued?: number;
  people?: Person[]; holds?: Record<string, Held>; notes?: Array<{ text: string; tone: string; at: number }>; lag?: number; secure?: boolean; color?: number;
}
export type LiveChange = 'state' | 'people' | 'look' | 'holds' | 'versions';

const OFF: LiveStatus = { linked: false };

class LiveStore {
  status: LiveStatus = OFF;
  doc = '';
  readonly people = new Map<string, Person>();
  following = '';
  private readonly listeners = new Set<(what: LiveChange, cid: string) => void>();
  private seq = 0;
  private news = 0;

  constructor() {
    events.on('live', (e) => this.receive(e));
    docStore.onChange(() => { if ((docStore.activeId ?? '') !== this.doc) this.switchTo(docStore.activeId ?? ''); });
    events.onState((s) => { if (s === 'open' && this.doc) void this.refresh(); });
  }

  on(fn: (what: LiveChange, cid: string) => void): () => void {
    this.listeners.add(fn);
    return () => { this.listeners.delete(fn); };
  }

  private emit(what: LiveChange, cid = ''): void {
    for (const fn of this.listeners) fn(what, cid);
  }

  get linked(): boolean { return this.status.linked; }
  get company(): boolean { return this.people.size > 0; }

  private switchTo(id: string): void {
    this.doc = id;
    this.following = '';
    const had = this.status.linked;
    this.status = OFF;
    this.people.clear();
    if (had) this.emit('state');
    if (id) void this.refresh();
  }

  async refresh(): Promise<void> {
    const id = this.doc;
    const n = ++this.seq;
    if (!id) return;
    const news = this.news;
    let s: LiveStatus;
    try { s = await req<LiveStatus>('GET', docUrl(id, 'team')); } catch { return; }
    if (n !== this.seq || id !== this.doc) return;
    const was = this.status.linked;
    this.status = s;
    this.setPeople(s.people ?? []);
    if (news !== this.news) void this.refresh();
    if (was || s.linked) { this.emit('state'); this.emit('people'); this.emit('holds'); }
  }

  private setPeople(rows: Person[]): void {
    const keep = new Set(rows.map((r) => r.cid));
    for (const cid of [...this.people.keys()]) if (!keep.has(cid)) this.people.delete(cid);
    for (const r of rows) this.people.set(r.cid, { ...r, p: r.p ?? this.people.get(r.cid)?.p ?? null });
    if (this.following && !this.people.has(this.following)) this.follow('');
  }

  follow(cid: string): void {
    if (this.following === cid) return;
    this.following = cid;
    this.emit('people');
    if (cid) this.emit('look', cid);
  }

  private receive(e: { id: string; kind: string; [key: string]: unknown }): void {
    if (e.kind === 'note' && (e.id === this.doc)) toast(String(e.text), e.tone === 'warn' ? 'error' : 'info');
    if (e.id !== this.doc) return;
    if (e.kind === 'state' || e.kind === 'peers') this.news++;
    if (e.kind === 'peers' && !this.status.linked) { void this.refresh(); return; }
    if (e.kind === 'state') {
      if (e.state === 'off') { this.status = OFF; this.setPeople([]); this.emit('state'); this.emit('people'); return; }
      if (!this.status.linked) { void this.refresh(); return; }
      Object.assign(this.status, { state: e.state, why: e.why, role: e.role, queued: e.queued });
      this.emit('state');
    } else if (e.kind === 'peers') {
      this.setPeople(e.peers as Person[]);
      this.emit('people');
    } else if (e.kind === 'p') {
      const who = this.people.get(String(e.cid));
      if (who) { who.p = e.p as Look; this.emit('look', who.cid); }
    } else if (e.kind === 'holds') {
      this.status.holds = e.holds as Record<string, Held>;
      this.emit('holds');
    } else if (e.kind === 'versions') this.emit('versions');
  }
}

export const live = new LiveStore();

export const initials = (name: string): string => {
  const w = name.trim().split(/\s+/);
  return ((w[0]?.[0] ?? '?') + (w.length > 1 ? w[w.length - 1][0] : '')).toUpperCase();
};

export function stateWords(s: LiveStatus): string {
  if (!s.linked) return t('Not shared');
  if (s.state === 'live') return s.role === 'viewer' ? t('Live, view only') : t('Live');
  if (s.state === 'refused') return t('Stopped');
  if (s.state === 'offline') return s.queued ? t('Offline, {n} changes waiting').replace('{n}', String(s.queued)) : t('Offline');
  return t('Connecting');
}
