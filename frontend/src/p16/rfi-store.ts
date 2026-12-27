import { store, stored } from '../ui/dom';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { docUrl, req, text } from '../u8/net';
import { bim, type Json } from './store';

const NAME = 'formCAD.myName';
const enc = encodeURIComponent;
const SYNC_AFTER = 1500, LOOK_EVERY = 15000;

export type Kind = 'rfi' | 'submittal' | 'round' | 'transmittal';

/** The requests, submittals, rounds and transmittals of the open project as this window knows them. */
class Desk {
  all: Json[] = [];
  sum: Json = {};
  setup: Json = {};
  words: Json = {};
  people: string[] = [];
  share: Json = {};
  me = stored(NAME) ?? '';
  computer = '';
  picked = '';
  state = '';
  bad = false;
  seen: () => boolean = () => false;
  private doc = '';
  private review: unknown = null;
  private seq = 0;
  private busy = false;
  private again = false;
  private timer = 0;
  private readonly subs = new Set<() => void>();

  constructor() {
    bim.onSwitch(() => { this.forget(); this.emit(); });
    bim.onChange(() => { if (bim.review !== this.review) this.heard(); });
    window.setInterval(() => { if (this.share.path && !document.hidden) void this.look(); }, LOOK_EVERY);
  }

  onChange(fn: () => void): void { this.subs.add(fn); }
  emit(): void { for (const f of this.subs) f(); }

  private forget(): void {
    this.all = []; this.sum = {}; this.share = {}; this.people = []; this.picked = ''; this.state = ''; this.bad = false; this.doc = ''; this.review = null;
    this.seq++;
    window.clearTimeout(this.timer);
  }

  private heard(): void {
    this.review = bim.review;
    if (!bim.review || !(this.seen() || this.share.path || bim.area === 'review' && this.doc !== bim.docId)) return;
    void this.load();
  }

  name(): string { return this.me || this.computer; }
  setName(v: string): void { this.me = v.trim(); store(NAME, this.me); void this.load(); }
  get(id = this.picked): Json | undefined { return this.all.find((x) => x.id === id); }

  async load(): Promise<void> {
    const id = bim.docId;
    if (!id || !bim.isBim()) return;
    const seq = ++this.seq;
    try {
      const r = await req<Json>('GET', docUrl(id, `requests${this.me ? `?me=${enc(this.me)}` : ''}`));
      if (seq !== this.seq || id !== bim.docId) return;
      const first = this.doc !== id;
      this.doc = id;
      this.take(r);
      this.emit();
      if (this.share.path) this.later(first || this.share.news ? 0 : SYNC_AFTER);
    } catch (e) { if (seq === this.seq) { this.state = text(e); this.bad = true; this.emit(); } }
  }

  private take(r: Json): void {
    this.all = (r.items ?? []) as Json[];
    this.sum = r.summary ?? {}; this.setup = r.setup ?? {}; this.words = r.words ?? {}; this.people = (r.people ?? []) as string[]; this.share = r.share ?? {};
    if (!this.me) this.computer = String(r.me ?? '');
    if (this.picked && !this.get()) this.picked = '';
  }

  async call(method: string, tail: string, body?: Json): Promise<Json | null> {
    try {
      const out = await req<Json>(method, docUrl(bim.docId, `requests${tail}`), method === 'DELETE' ? undefined : { ...(this.me ? { who: this.me } : {}), ...(body ?? {}) });
      bim.own(out.rev);
      bim.schedule(0, true);
      await this.load();
      return out;
    } catch (e) {
      toast(text(e), 'error');
      return null;
    }
  }

  async add(v: Json): Promise<Json | null> {
    const r = await this.call('POST', '', v);
    if (r) this.pick(String((r.result as Json).id));
    return r;
  }

  act(what: string, v: Json = {}, id = this.picked): Promise<Json | null> { return this.call('POST', `/${enc(id)}/do/${what}`, v); }
  edit(v: Json, id = this.picked): Promise<Json | null> { return this.call('PATCH', `/${enc(id)}`, v); }
  file(id: string, fid: string): string { return docUrl(bim.docId, `requests/${enc(id)}/files/${enc(fid)}`); }

  pick(id: string): void { this.picked = id; this.emit(); }

  async write(path: string, filter: Json, title = ''): Promise<Json | null> {
    try { return await req<Json>('POST', docUrl(bim.docId, 'requests/export'), { path, filter, title, me: this.name() }); } catch (e) { toast(text(e), 'error'); return null; }
  }

  private async look(): Promise<void> {
    try {
      const s = await req<Json>('GET', docUrl(bim.docId, 'requests/share/state'));
      if (s.path && s.news) void this.sync();
    } catch { return; }
  }

  private later(ms: number): void {
    window.clearTimeout(this.timer);
    this.timer = window.setTimeout(() => void this.sync(), ms);
  }

  /** Lays this project over the shared file. One at a time; what changes meanwhile goes along in the next. */
  async sync(path = ''): Promise<Json | null> {
    if (this.busy) { this.again = true; return null; }
    const id = bim.docId;
    this.busy = true;
    let out: Json | null = null;
    try {
      const r = await req<Json>('POST', docUrl(id, 'requests/share'), { ...(this.me ? { who: this.me } : {}), ...(path ? { path } : {}) });
      if (id !== bim.docId) return null;
      out = r.result as Json;
      const more = [(out.new as string[]).length ? `${(out.new as string[]).length} ${t('new')}` : '', (out.changed as string[]).length ? `${(out.changed as string[]).length} ${t('changed')}` : '', out.marks_in ? `${out.marks_in} ${t('markups')}` : '', out.sheets_in ? `${out.sheets_in} ${t('drawing sets')}` : ''].filter(Boolean).join(', ');
      for (const [a, b] of (out.renumbered ?? []) as string[][]) toast(`${a} ${t('is now')} ${b}. ${t('Somebody else had taken the number.')}`, 'info');
      if (more) toast(`${t('From the others')}: ${more}`, 'info');
      const large = (out.too_large ?? []) as string[];
      this.state = `${t('Up to date')} · ${new Date().toTimeString().slice(0, 5)}${large.length ? ` · ${t('Too large for the shared file, give it to the others yourself')}: ${large.join(', ')}` : ''}`;
      this.bad = false;
      if (r.rev !== bim.review?.rev) { bim.schedule(0, !out.sheets_in); await this.load(); }
      this.share = { path: out.path, there: true, news: false, seen: true };
    } catch (e) {
      if (id === bim.docId) { this.state = text(e); this.bad = true; if (path) toast(text(e), 'error'); }
    } finally {
      this.busy = false;
      window.clearTimeout(this.timer);
    }
    if (this.again) { this.again = false; this.later(200); }
    this.emit();
    return out;
  }

  async leave(): Promise<void> {
    window.clearTimeout(this.timer);
    await this.call('DELETE', '/share/link');
    this.state = '';
    this.emit();
  }
}

export const desk = new Desk();
