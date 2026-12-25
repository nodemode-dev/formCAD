import { commands } from '../ui/commands';
import { PopupMenu, type MenuItem } from '../ui/menu';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { req, text } from '../u8/net';
import { goMark, KIND_LABEL, STATUSES } from './review-kit';
import { alignPicked, canPaste, changePicked, copyPicked, duplicatePicked, groupPicked, markOf, paste, picks, pickSheet, removePicked } from './review-marks';
import type { Align } from './review-math';
import { reviewView } from './review-view';
import { bim, type Json } from './store';

let place: number[] | null = null;
const some = (): boolean => picks.ids().length > 0;
const many = (): boolean => picks.ids().length > 1;
const one = (): Json | undefined => { const m = picks.marks(); return m.length === 1 ? m[0] : undefined; };
const locked = (): boolean => { const m = picks.marks(); return m.length > 0 && m.every((x) => x.locked); };

export const toolChest: { changed: (() => void) | null } = { changed: null };

/** Puts the picked markup, with its look and words, in the person's own tools. */
export async function saveAsTool(): Promise<void> {
  const m = one();
  if (!m) return;
  try {
    const now = ((await req<Json>('GET', '/api/review/tools')).tools ?? []) as Json[];
    const name = `${m.text || t(KIND_LABEL[String(m.kind)] ?? String(m.kind))}`.slice(0, 60);
    const look = Object.fromEntries(['colour', 'width', 'opacity', 'fill', 'font_size', 'dash'].filter((k) => m[k] !== undefined).map((k) => [k, m[k]]));
    await req('PUT', '/api/review/tools', { tools: [...now, { name, kind: m.kind, text: m.text ?? '', subject: m.subject ?? '', ...look }] });
    toolChest.changed?.();
    toast(`${name}: ${t('added to your tools')}`, 'info');
  } catch (e) { toast(text(e), 'error'); }
}

const ALIGN: ReadonlyArray<readonly [Align, string]> = [['left', 'Left edges'], ['centre', 'Centres, left to right'], ['right', 'Right edges'], ['top', 'Top edges'], ['middle', 'Centres, top to bottom'], ['bottom', 'Bottom edges'], ['spread-x', 'Spread left to right'], ['spread-y', 'Spread top to bottom']];

commands.add(
  { id: 'rvw-words', label: 'Change the Text', group: 'Review', run: () => { const m = one(); if (m) void reviewView.editText(String(m.id)); }, enabled: () => !!one() && !locked() },
  { id: 'rvw-goto', label: 'Zoom to the Markup', group: 'Review', run: () => { const m = one(); if (m) goMark(m); }, enabled: () => !!one() },
  { id: 'rvw-cut', label: 'Cut', group: 'Review', run: () => { if (copyPicked()) void removePicked(); }, enabled: some },
  { id: 'rvw-copy', label: 'Copy', group: 'Review', run: () => { copyPicked(); }, enabled: some },
  { id: 'rvw-paste', label: 'Paste Here', group: 'Review', run: () => void paste(place), enabled: canPaste },
  { id: 'rvw-double', label: 'Duplicate', group: 'Review', run: () => void duplicatePicked(), enabled: some },
  { id: 'rvw-delete', label: 'Delete', group: 'Review', run: () => void removePicked(), enabled: () => some() && !locked() },
  { id: 'rvw-all', label: 'Select All on the Sheet', group: 'Review', run: pickSheet, enabled: () => reviewView.shown },
  { id: 'rvw-group', label: 'Group', group: 'Review', run: () => void groupPicked(true), enabled: many },
  { id: 'rvw-ungroup', label: 'Ungroup', group: 'Review', run: () => void groupPicked(false), enabled: () => picks.marks().some((m) => m.group) },
  { id: 'rvw-lock', label: 'Lock', group: 'Review', run: () => void changePicked({ locked: !locked() }), enabled: some, checked: locked },
  { id: 'rvw-tool', label: 'Add to My Tools', group: 'Review', run: () => void saveAsTool(), enabled: () => !!one() },
  { id: 'rvw-follow', label: 'Open the Link', group: 'Review', run: () => { const m = one(); if (m?.url) window.open(String(m.url), '_blank', 'noopener'); else if (m?.link) bim.setPage(String(m.link.set), Number(m.link.page)); }, enabled: () => !!(one()?.url || (one()?.link && one()?.link.page !== one()?.page)) },
  ...STATUSES.map((s) => ({ id: `rvw-status-${s.toLowerCase()}`, label: s, group: 'Review', run: () => void changePicked({ status: s }), enabled: some, checked: () => some() && picks.marks().every((m) => (m.status ?? 'Open') === s) })),
  ...ALIGN.map(([how, label]) => ({ id: `rvw-align-${how}`, label, group: 'Review', run: () => void alignPicked(how), enabled: how.startsWith('spread') ? (): boolean => picks.ids().length > 2 : many })),
);

let menu: PopupMenu | null = null;

export function menuAt(e: MouseEvent, at: number[] | null, row = ''): void {
  if (!row && (bim.rtool || bim.rcompare)) return;
  place = at;
  const id = row || (e.target as Element).closest<SVGElement>('[data-mark]')?.dataset.mark;
  if (id && !picks.has(id)) picks.set([id]);
  const m = id ? markOf(id) : undefined;
  const items: MenuItem[] = id ? ['rvw-words', ...(m?.url || m?.link && m.link.page !== m.page ? ['rvw-follow'] : []), { label: 'Status', items: STATUSES.map((s) => `rvw-status-${s.toLowerCase()}`) }, '-', 'rvw-cut', 'rvw-copy', 'rvw-paste', 'rvw-double', 'rvw-delete', '-',
    { label: 'Line up', items: ALIGN.map(([how]) => `rvw-align-${how}`) }, 'rvw-group', 'rvw-ungroup', 'rvw-lock', '-', 'rvw-goto', 'rvw-tool'] : ['rvw-paste', 'rvw-all'];
  menu ??= new PopupMenu(commands, null, true);
  menu.setItems(items);
  menu.openAt(e.clientX, e.clientY);
}

export async function dropPicked(): Promise<void> {
  const s = bim.rsel;
  if (s?.kind === 'item') { bim.select(null); await bim.reviewCall('DELETE', `takeoff/items/${encodeURIComponent(s.id)}`); } else if (!locked()) await removePicked();
}
