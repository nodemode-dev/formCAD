import { events } from '../io/events';
import { docStore } from '../ui/doc-store';
import { toast } from '../ui/toast';
import { docUrl, req, text } from '../u8/net';
import { freshFields } from './fresh';

export type Json = Record<string, any>;

export const AREAS: ReadonlyArray<readonly [string, string]> = [
  ['coordinate', 'Coordinate'],
  ['model', 'Model'],
  ['sheets', 'Sheets'],
  ['data', 'Data'],
  ['review', 'Review'],
  ['takeoff', 'Takeoff'],
  ['steel', 'Steel'],
  ['site', 'Site'],
  ['concept', 'Concept'],
  ['systems', 'Systems'],
  ['perform', 'Perform'],
];

export type TintSource = '' | 'find' | 'compare' | 'clash';

export const NATIVE = 'B';

export interface Pick { model: string; id: number; guid: string; cls: string }
export interface Find { page: number; at: number[]; box: number[]; score: number; angle: number; mirrored: boolean; sure: boolean; keep: boolean; reads?: string }
export interface Lit { set: string; page: number; box: number[]; what: 'added' | 'removed' | 'hit'; laid?: boolean }

class BimStore {
  docId = '';
  sum: Json | null = null;
  worker: Json | null = null;
  loaded = false;
  error = '';
  refused = '';
  area = 'model';
  pick: Pick | null = null;
  props: Json | null = null;
  trees = new Map<string, Json>();
  building: Json | null = null;
  storey = '';
  colour: 'material' | 'renovation' = 'material';
  hiddenKinds = new Set<string>(['space']);
  sheets: Json | null = null;
  sheet = '';
  coord: Json | null = null;
  review: Json | null = null;
  site: Json | null = null;
  concept: Json | null = null;
  systems: Json | null = null;
  electrical: Json | null = null;
  perform: Json | null = null;
  rset = '';
  rpage = 1;
  rtool = '';
  rdraft: number[][] = [];
  rcompare: { a_set: string; a_page: number; b_set: string; b_page: number; m?: number[] } | null = null;
  rsel: { kind: 'mark' | 'item'; id: string } | null = null;
  rfinds: { set: string; how: string; list: Find[]; box: number[]; page: number; any: boolean; scales: number[] } | null = null;
  rlit: Lit[] = [];
  rpair: { a: { set: string; page: number; pts: number[][] }; b: { set: string; page: number; pts: number[][] } | null; done: () => void } | null = null;
  upto = 0;
  explode = 0;
  found: string[] = [];
  tintSource: TintSource = '';
  lead: (() => Promise<void>) | null = null;
  private coordSig = '';
  private poll = 0;
  private readonly subs = new Set<() => void>();
  private readonly pickSubs = new Set<() => void>();
  private readonly switchSubs = new Set<() => void>();
  private wanted: ((p: Pick) => boolean) | null = null;
  more: Pick[] = [];
  bars = false;
  private timer = 0;
  private due = 0;
  private seq = 0;
  private propSeq = 0;
  private asked = 0;
  private answered = 0;
  private revs: number[] = [];
  private readonly mine = new Set<number>();

  onChange(fn: () => void): void { this.subs.add(fn); }
  onPick(fn: () => void): void { this.pickSubs.add(fn); }
  onSwitch(fn: () => void): void { this.switchSubs.add(fn); }
  emit(): void { for (const f of this.subs) f(); }

  want(fn: ((p: Pick) => boolean) | null): void { this.wanted = fn; }
  get wanting(): boolean { return !!this.wanted; }
  setBars(on: boolean): void { if (this.bars !== on) { this.bars = on; this.emit(); } }

  clicked(p: Pick | null, add: boolean): void {
    if (this.wanted && p) { if (this.wanted(p)) this.wanted = null; return; }
    if (!add) { this.more = []; this.setPick(p, true); return; }
    if (!p) return;
    const same = (x: Pick | null): boolean => !!x && x.model === p.model && x.guid === p.guid;
    const all = [...(this.pick ? [this.pick] : []), ...this.more];
    const left = all.filter((x) => !same(x));
    const next = left.length < all.length ? left : [p, ...left];
    this.more = next.slice(1);
    this.setPick(next[0] ?? null, true);
  }

  picked(): string[] { return [...(this.pick ? [this.pick] : []), ...this.more].filter((p) => p.model === NATIVE).map((p) => p.guid); }

  isBim(): boolean { return docStore.current()?.kind === 'bim'; }
  url(tail = ''): string { return docUrl(this.docId, tail ? `bim/${tail}` : 'bim'); }
  private byId = new Map<string, Json>();
  private byIdOf: unknown = null;
  element(id: string): Json | undefined {
    const all = this.building?.elements as Json[] | undefined;
    if (this.byIdOf !== all) { this.byIdOf = all; this.byId = new Map((all ?? []).map((e) => [String(e.id), e])); }
    return this.byId.get(id);
  }
  models(): Json[] { return (this.sum?.models ?? []) as Json[]; }
  model(id: string): Json | undefined { return this.models().find((m) => m.id === id); }

  switchDoc(): void {
    const id = docStore.activeId ?? '';
    if (id === this.docId) { if (!this.loaded && this.isBim()) this.schedule(0); return; }
    freshFields();
    this.docId = id;
    this.mine.clear(); this.revs = []; this.asked++;
    this.sum = null; this.loaded = false; this.error = ''; this.pick = null; this.more = []; this.wanted = null; this.props = null;
    this.building = null; this.sheets = null; this.coord = null; this.review = null; this.site = null; this.concept = null;
    this.systems = null; this.electrical = null; this.perform = null;
    this.storey = ''; this.sheet = ''; this.colour = 'material'; this.hiddenKinds = new Set(['space']);
    this.rset = ''; this.rpage = 1; this.rtool = ''; this.rdraft = []; this.rcompare = null; this.rsel = null; this.rfinds = null; this.rlit = []; this.rpair = null;
    this.upto = 0; this.explode = 0; this.found = []; this.tintSource = '';
    this.trees.clear();
    for (const f of this.switchSubs) f();
    this.emit();
    for (const f of this.pickSubs) f();
    if (this.isBim()) this.schedule(0);
  }

  /** Remembers a change that this window made to the review alone, so that only the review is read again. */
  own(rev: unknown): void { if (typeof rev === 'number') this.mine.add(rev); }

  heard(rev: number): void {
    this.revs.push(rev);
    if (!this.mine.has(rev)) this.trees.clear();
    this.schedule(80, true);
  }

  schedule(delay = 80, review = false): void {
    if (!this.isBim()) return;
    if (!review) this.asked++;
    const due = performance.now() + delay;
    if (this.timer && this.due <= due) return;
    window.clearTimeout(this.timer);
    this.due = due;
    this.timer = window.setTimeout(() => {
      this.timer = 0;
      if (this.revs.some((r) => !this.mine.has(r))) { this.trees.clear(); this.asked++; }
      this.revs = [];
      void (this.loaded && this.asked === this.answered ? this.readReview() : this.refresh());
    }, delay);
  }

  private takeReview(review: Json): void {
    this.review = review;
    const rs = (review.sets ?? []) as Json[];
    if (!rs.some((s) => s.id === this.rset)) { this.rset = String(rs[0]?.id ?? ''); this.rpage = 1; }
  }

  private async readReview(): Promise<void> {
    if (!this.docId || !this.isBim()) return;
    const seq = ++this.seq, id = this.docId;
    try {
      const review = await req<Json>('GET', docUrl(id, 'review'));
      if (seq !== this.seq || id !== this.docId) return;
      this.takeReview(review);
      this.error = '';
    } catch (e) { this.error = text(e); }
    this.emit();
  }

  async refresh(): Promise<void> {
    if (!this.docId || !this.isBim()) return;
    const seq = ++this.seq, asked = Math.max(this.asked, this.answered + 1);
    this.asked = asked;
    const id = this.docId;
    if (this.loaded && this.lead) await this.lead();
    if (seq !== this.seq || id !== this.docId) return;
    try {
      const [sum, building, sheets, coord, review, site, concept] = await Promise.all([req<Json>('GET', this.url()), req<Json>('GET', docUrl(id, 'building')), req<Json>('GET', docUrl(id, 'sheets')), req<Json>('GET', this.url('state')), req<Json>('GET', docUrl(id, 'review')), req<Json>('GET', docUrl(id, 'site')), req<Json>('GET', docUrl(id, 'concept'))]);
      const now = String(sum?.area);
      const [systems, electrical, perform] = await Promise.all([
        now === 'systems' ? req<Json>('GET', docUrl(id, 'systems')) : this.systems, now === 'systems' ? req<Json>('GET', docUrl(id, 'electrical')) : this.electrical, now === 'perform' ? req<Json>('GET', docUrl(id, 'perform')) : this.perform]);
      if (seq !== this.seq || id !== this.docId) return;
      this.sum = sum;
      this.site = site;
      this.concept = concept;
      this.systems = systems;
      this.electrical = electrical;
      this.perform = perform;
      this.takeReview(review);
      this.answered = asked;
      this.coord = coord;
      this.coordSig = JSON.stringify(coord.links ?? []);
      this.watch();
      this.building = building;
      this.sheets = sheets;
      const list = (sheets.sheets ?? []) as Json[];
      if (!list.some((s) => s.id === this.sheet)) this.sheet = String(list[0]?.id ?? '');
      if (this.storey && !((building.storeys ?? []) as Json[]).some((s) => s.id === this.storey)) this.storey = '';
      this.worker = sum.worker ?? null;
      this.area = String(sum.area ?? 'coordinate');
      this.error = '';
      if (this.pick && !this.model(this.pick.model)) this.setPick(null);
    } catch (e) {
      this.error = text(e);
    }
    this.loaded = true;
    this.emit();
    if (this.pick) void this.loadProps();
  }

  async call<T = Json>(method: string, tail: string, body?: unknown): Promise<T | null> {
    try {
      const out = await req<T>(method, this.url(tail), body);
      this.schedule(0);
      return out;
    } catch (e) {
      toast(text(e), 'error');
      return null;
    }
  }

  async workerStatus(): Promise<void> {
    try { this.worker = await req<Json>('GET', '/api/bim/worker'); this.emit(); } catch { /* keep the last status */ }
  }

  async installWorker(): Promise<void> {
    try { this.worker = await req<Json>('POST', '/api/bim/worker/install'); this.emit(); } catch (e) { toast(text(e), 'error'); }
  }

  async workerJob(job: 'install/cancel' | 'remove'): Promise<void> {
    try { this.worker = await req<Json>('POST', `/api/bim/worker/${job}`); this.emit(); } catch (e) { toast(text(e), 'error'); }
  }

  setPick(p: Pick | null, many = false): void {
    const same = (p === null && this.pick === null) || (p && this.pick && p.model === this.pick.model && p.id === this.pick.id);
    const alone = !many && this.more.length > 0;
    if (!many) this.more = [];
    if (same && !alone && !many) return;
    this.pick = p;
    this.props = null;
    for (const f of this.pickSubs) f();
    if (p) void this.loadProps();
  }

  async loadProps(): Promise<void> {
    const p = this.pick;
    if (!p) return;
    const seq = ++this.propSeq;
    try {
      const r = await req<Json>('POST', this.url(`models/${encodeURIComponent(p.model)}/props`), { ids: [p.guid || p.id] });
      if (seq !== this.propSeq) return;
      this.props = ((r.elements ?? []) as Json[])[0] ?? null;
    } catch (e) {
      if (seq !== this.propSeq) return;
      this.props = null;
      this.error = text(e);
    }
    for (const f of this.pickSubs) f();
  }

  async tree(model: string, force = false): Promise<Json | null> {
    if (!force && this.trees.has(model)) return this.trees.get(model) ?? null;
    try {
      const r = await req<Json>('GET', this.url(`models/${encodeURIComponent(model)}/tree`));
      this.trees.set(model, r);
      return r;
    } catch (e) {
      toast(text(e), 'error');
      return null;
    }
  }

  meshQuery(model: string): string {
    if (model !== NATIVE) return '';
    const kinds = ((this.building?.kinds ?? []) as string[]).filter((k) => !this.hiddenKinds.has(k));
    const p = new URLSearchParams({ mode: this.colour, storey: this.storey });
    if (this.hiddenKinds.size) p.set('kinds', kinds.join(','));
    if (this.upto > 0) p.set('upto', String(this.upto));
    if (this.explode > 0) p.set('explode', String(this.explode));
    return `?${p.toString()}`;
  }

  async build<T = Json>(method: string, tail: string, body?: unknown): Promise<T | null> {
    try {
      const out = await req<T>(method, docUrl(this.docId, tail ? `building/${tail}` : 'building'), body);
      this.schedule(0);
      return out;
    } catch (e) {
      toast(text(e), 'error');
      return null;
    }
  }

  async siteCall<T = Json>(method: string, tail: string, body?: unknown): Promise<T | null> {
    try {
      const out = await req<T>(method, docUrl(this.docId, tail ? `site/${tail}` : 'site'), body);
      this.schedule(0);
      return out;
    } catch (e) {
      toast(text(e), 'error');
      return null;
    }
  }

  async docCall<T = Json>(method: string, tail: string, body?: unknown, refresh = true): Promise<T | null> {
    try {
      const out = await req<T>(method, docUrl(this.docId, tail), body);
      if (refresh) this.schedule(0);
      return out;
    } catch (e) {
      toast(text(e), 'error');
      return null;
    }
  }

  async conceptCall<T = Json>(method: string, tail: string, body?: unknown, refresh = true): Promise<T | null> {
    try {
      const out = await req<T>(method, docUrl(this.docId, tail ? `concept/${tail}` : 'concept'), body);
      if (refresh) this.schedule(0);
      return out;
    } catch (e) {
      toast(text(e), 'error');
      return null;
    }
  }

  async siteGet<T = Json>(tail: string): Promise<T | null> {
    try { return await req<T>('GET', docUrl(this.docId, `site/${tail}`)); } catch (e) { toast(text(e), 'error'); return null; }
  }

  async sheetCall<T = Json>(method: string, tail: string, body?: unknown): Promise<T | null> {
    try {
      const out = await req<T>(method, docUrl(this.docId, tail ? `sheets/${tail}` : 'sheets'), body);
      this.schedule(0);
      return out;
    } catch (e) {
      this.refused = text(e);
      toast(text(e), 'error');
      return null;
    }
  }

  private watch(): void {
    if (this.poll) return;
    this.poll = window.setInterval(() => {
      if (!this.isBim() || !this.docId || document.hidden) return;
      const id = this.docId;
      void req<Json>('GET', this.url('state')).then((st) => {
        if (id !== this.docId) return;
        const sig = JSON.stringify(st.links ?? []);
        if (sig === this.coordSig) return;
        this.coordSig = sig;
        this.coord = { ...(this.coord ?? {}), links: st.links };
        if (((st.links ?? []) as Json[]).some((l) => l.changed)) this.schedule(0); else this.emit();
      }).catch(() => undefined);
    }, 8000);
  }

  setTint(source: TintSource, found?: string[]): void {
    if (found) this.found = found;
    this.tintSource = source;
    this.emit();
  }

  tintMap(): Map<string, string> | null {
    const m = new Map<string, string>();
    if (this.tintSource === 'find') for (const g of this.found) m.set(g, '--bim-select');
    else if (this.tintSource === 'compare') {
      const c = this.coord?.compare as Json | undefined;
      for (const g of (c?.added ?? []) as string[]) m.set(g, '--bim-added');
      for (const g of (c?.changed ?? []) as string[]) m.set(g, '--bim-changed');
    } else if (this.tintSource === 'clash') {
      for (const r of ((this.coord?.clash as Json | undefined)?.results ?? []) as Json[]) { m.set(String(r.a), '--bim-clash'); m.set(String(r.b), '--bim-clash'); }
    }
    return m.size ? m : null;
  }

  async reviewCall<T = Json>(method: string, tail: string, body?: unknown): Promise<T | null> {
    try {
      const out = await req<T>(method, docUrl(this.docId, tail ? `review/${tail}` : 'review'), body), alone = tail !== 'punch/issues';
      if (alone) this.own((out as { rev?: unknown } | undefined)?.rev);
      this.schedule(0, alone);
      return out;
    } catch (e) {
      toast(text(e), 'error');
      return null;
    }
  }

  setPage(set: string, page: number): void {
    if (set === this.rset && page === this.rpage && !this.rcompare) return;
    this.rset = set;
    this.rpage = page;
    this.rcompare = null;
    this.rdraft = [];
    this.rsel = null;
    this.emit();
  }

  setTool(tool: string): void {
    this.rtool = this.rtool === tool ? '' : tool;
    this.rdraft = [];
    if (this.rtool && this.rtool !== 'hole') this.rsel = null;
    this.emit();
  }

  select(sel: { kind: 'mark' | 'item'; id: string } | null): void {
    if (sel?.id === this.rsel?.id && sel?.kind === this.rsel?.kind) return;
    this.rsel = sel;
    this.emit();
  }

  selected(): Json | undefined {
    if (!this.rsel) return undefined;
    const rows = (this.rsel.kind === 'mark' ? this.review?.marks : this.review?.takeoff?.items) as Json[] | undefined;
    return rows?.find((x) => x.id === this.rsel?.id);
  }

  pageAt(set: string, page: number): Json | undefined {
    const s = ((this.review?.sets ?? []) as Json[]).find((x) => x.id === set);
    return ((s?.pages ?? []) as Json[]).find((p) => p.n === page);
  }

  reviewSet(): Json | undefined { return ((this.review?.sets ?? []) as Json[]).find((s) => s.id === this.rset); }

  reviewPage(): Json | undefined { return ((this.reviewSet()?.pages ?? []) as Json[]).find((p) => p.n === this.rpage); }

  setSheet(id: string): void {
    if (id === this.sheet) return;
    this.sheet = id;
    this.emit();
  }

  setView(v: { storey?: string; colour?: 'material' | 'renovation'; hide?: string; show?: string }): void {
    if (v.storey !== undefined) this.storey = v.storey;
    if (v.colour) this.colour = v.colour;
    if (v.hide) this.hiddenKinds.add(v.hide);
    if (v.show) this.hiddenKinds.delete(v.show);
    this.emit();
  }

  async edit(model: string, body: Json): Promise<boolean> {
    const r = await this.call('POST', `models/${encodeURIComponent(model)}/edit`, body);
    if (r) { this.trees.delete(model); if (this.pick?.model === model) void this.loadProps(); }
    return !!r;
  }
}

export const bim = new BimStore();

events.on('doc', (e) => { if (e.id === docStore.activeId && bim.isBim()) bim.heard(e.rev); });
events.on('bimworker', (e) => { bim.worker = e; bim.emit(); if (e.available) bim.schedule(0); });
