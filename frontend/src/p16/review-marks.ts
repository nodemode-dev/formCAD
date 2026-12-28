import { store, stored } from '../ui/dom';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { docUrl, req, text } from '../u8/net';
import { alignShifts, boxOf, joined, keepOn, pasteShift, type Align, type Style } from './review-math';
import { bim, type Json } from './store';

export type Op = { op: 'add' | 'edit' | 'delete'; id?: string } & Json;

const KEY = 'formCAD.review';
const first = (): Style => { const k = [1, 1.4, 2, 2.8][[450, 650, 950].filter((v) => Math.max(...sheetSize()) > v).length]; return { colour: 'red', width: 0.5 * k, opacity: 1, fill: '', font_size: 3.5 * k }; };
const START: Record<string, Partial<Style>> = { highlight: { colour: 'yellow', opacity: 0.35 }, text: { colour: 'blue' }, textbox: { colour: 'blue' }, stamp: { colour: 'green' }, dimension: { colour: 'blue' }, area: { colour: 'blue' } };

interface Kept { looks: Record<string, Partial<Style>>; keep: boolean; side: string; sideOpen: boolean; list: boolean; listHigh: number; linked: boolean; stamps?: string[] }

function load(): Kept {
  const first: Kept = { looks: {}, keep: false, side: 'thumbs', sideOpen: true, list: false, listHigh: 168, linked: true };
  try { const v: unknown = JSON.parse(stored(KEY) ?? '{}'); return v && typeof v === 'object' ? { ...first, ...v as Partial<Kept> } : first; } catch { return first; }
}

export const kept = load();
export function keep(change: Partial<Kept>): void { Object.assign(kept, change); store(KEY, JSON.stringify(kept)); }

export const lookOf = (kind: string): Style => ({ ...first(), ...START[kind], ...kept.looks[kind] });
export function rememberLook(kind: string, change: Partial<Style>): void { keep({ looks: { ...kept.looks, [kind]: { ...kept.looks[kind], ...change } } }); }

export const allMarks = (): Json[] => (bim.review?.marks ?? []) as Json[];
export const markOf = (id: string): Json | undefined => allMarks().find((m) => m.id === id);
export const onSheet = (m: Json): boolean => m.set === bim.rset && Number(m.page) === bim.rpage;
export const sheetSize = (set = bim.rset, page = bim.rpage): [number, number] => { const p = bim.pageAt(set, page); return [Number(p?.w ?? 420), Number(p?.h ?? 297)]; };

class Picks {
  private all: string[] = [];

  private seen: { marks: unknown; all: string[]; one: string; ids: string[]; on: Set<string> } | null = null;

  private now(): { ids: string[]; on: Set<string> } {
    const s = bim.rsel, one = s?.kind === 'mark' ? s.id : '', marks = bim.review?.marks;
    if (this.seen && this.seen.marks === marks && this.seen.all === this.all && this.seen.one === one) return this.seen;
    const list = !one ? [] : this.all.includes(one) ? this.all : [one], want = new Set(list), live = new Set(allMarks().map((m) => String(m.id)).filter((id) => want.has(id)));
    this.seen = { marks, all: this.all, one, ids: list.filter((id) => live.has(id)), on: live };
    return this.seen;
  }

  ids(): string[] { return this.now().ids; }

  marks(): Json[] { const { on } = this.now(); return allMarks().filter((m) => on.has(String(m.id))); }

  has(id: string): boolean { return this.now().on.has(id); }

  set(ids: string[]): void {
    const known = new Set(ids.map((id) => String(markOf(id)?.group ?? '')).filter(Boolean));
    const all = [...new Set([...ids, ...allMarks().filter((m) => m.group && known.has(String(m.group)) && ids.some((id) => { const x = markOf(id); return x?.group === m.group && x?.set === m.set && x?.page === m.page; })).map((m) => String(m.id))])];
    this.all = all;
    bim.rsel = all.length ? { kind: 'mark', id: ids[ids.length - 1] ?? all[0] } : null;
    bim.emit();
  }

  toggle(id: string): void {
    const now = this.ids();
    if (!now.includes(id)) { this.set([...now, id]); return; }
    const group = markOf(id)?.group;
    this.set(now.filter((x) => x !== id && !(group && markOf(x)?.group === group)));
  }
}

export const picks = new Picks();

function merge(rows: Json[], gone: Set<string>): void {
  if (!bim.review) return;
  const list = allMarks().filter((m) => !gone.has(String(m.id)));
  for (const m of rows) { const i = list.findIndex((x) => x.id === m.id); if (i < 0) list.push(m); else list[i] = m; }
  bim.review.marks = list;
}

/** Sends the changes as one step, so one undo takes all of them back. */
export async function send(ops: Op[]): Promise<Json[] | null> {
  if (!ops.length) return [];
  const doc = bim.docId;
  try {
    const out = await req<{ rev: number; result: { marks: Json[] } }>('POST', docUrl(doc, 'review/marks/batch'), { ops }), done = out.result.marks, made = done.filter((_m, i) => ops[i].op !== 'delete');
    if (doc !== bim.docId) return made;
    bim.own(out.rev);
    merge(made, new Set(ops.filter((o) => o.op === 'delete').map((o) => String(o.id))));
    bim.emit();
    bim.schedule(200, true);
    return made;
  } catch (e) {
    toast(text(e), 'error');
    bim.schedule(0);
    return null;
  }
}

const KEEPS = ['kind', 'pts', 'text', 'colour', 'subject', 'width', 'opacity', 'fill', 'font_size', 'dash', 'link', 'url', 'image'] as const;
let held: Json[] = [];
let pasted = { place: '', times: 0 };

const bare = (m: Json): Json => Object.fromEntries(KEEPS.filter((k) => m[k] !== undefined && m[k] !== null).map((k) => [k, m[k]]));

export function copyPicked(): number {
  const rows = picks.marks();
  if (!rows.length) return 0;
  held = rows.map((m) => ({ ...bare(m), group: m.group, from: `${m.set}|${m.page}` }));
  pasted = { place: String(held[0].from), times: 0 };
  return held.length;
}

export const canPaste = (): boolean => held.length > 0 && !!bim.reviewPage();

export async function paste(at: number[] | null): Promise<void> {
  if (!canPaste()) return;
  const place = `${bim.rset}|${bim.rpage}`;
  pasted = { place, times: pasted.place === place ? pasted.times + 1 : place === held[0].from ? 1 : 0 };
  const by = pasteShift(joined(held.map((m) => boxOf(m.pts as number[][]))), sheetSize(), at, pasted.times > 0, pasted.times);
  const groups = new Map<string, string>();
  const ops = held.map(({ from: _from, group, ...m }): Op => {
    if (group && !groups.has(String(group))) groups.set(String(group), newGroup());
    return { op: 'add', ...m, set: bim.rset, page: bim.rpage, custom: m.kind === 'stamp' ? true : undefined, ...(group ? { group: groups.get(String(group)) } : {}), pts: (m.pts as number[][]).map((p) => [p[0] + by[0], p[1] + by[1]]) };
  });
  const made = await send(ops);
  if (made?.length) picks.set(made.map((m) => String(m.id)));
}

const newGroup = (): string => `g${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`;

export async function duplicatePicked(): Promise<void> { if (copyPicked()) await paste(null); }

export async function removePicked(): Promise<void> {
  const ids = picks.ids();
  if (!ids.length) return;
  picks.set([]);
  await send(ids.map((id) => ({ op: 'delete', id })));
}

export const changePicked = (body: Json): Promise<Json[] | null> => send(picks.ids().map((id) => ({ op: 'edit', id, ...body })));

export async function shiftMarks(rows: Json[], by: number[][]): Promise<void> {
  const ops = rows.map((m, i): Op => ({ op: 'edit', id: String(m.id), pts: (m.pts as number[][]).map((p) => [p[0] + by[i][0], p[1] + by[i][1]]) })).filter((_o, i) => Math.abs(by[i][0]) > 1e-6 || Math.abs(by[i][1]) > 1e-6);
  await send(ops);
}

export async function nudge(dx: number, dy: number): Promise<void> {
  const rows = picks.marks().filter(onSheet);
  if (!rows.length) return;
  const by = keepOn(joined(rows.map((m) => boxOf(m.pts as number[][]))), [dx, dy], sheetSize());
  await shiftMarks(rows, rows.map(() => by));
}

export async function alignPicked(how: Align): Promise<void> {
  const rows = picks.marks().filter(onSheet);
  if (rows.length < 2) { toast(t('Select two markups or more to line them up.'), 'info'); return; }
  await shiftMarks(rows, alignShifts(rows.map((m) => boxOf(m.pts as number[][])), how));
}

export async function groupPicked(on: boolean): Promise<void> {
  const ids = picks.ids();
  if (on && ids.length < 2) { toast(t('Select two markups or more to group them.'), 'info'); return; }
  await changePicked({ group: on ? newGroup() : '' });
  picks.set(on ? ids : ids.slice(-1));
}

export function pickSheet(): void { picks.set(allMarks().filter(onSheet).map((m) => String(m.id))); }

export async function addMark(kind: string, pts: number[][], more: Json = {}): Promise<Json | null> {
  const look = lookOf(kind);
  const made = await send([{ op: 'add', set: bim.rset, page: bim.rpage, kind, pts, ...look, ...more }]);
  return made?.[0] ?? null;
}
