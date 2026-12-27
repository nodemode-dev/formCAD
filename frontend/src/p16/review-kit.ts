import { el } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { ICONS } from '../ui/icons';
import { toast } from '../ui/toast';
import { bim, type Json } from './store';
import { reviewView, ropts, scaleAt } from './review-view';

export interface MarkTool { id: string; label: string; icon: string; key: string; group: 'write' | 'shape' | 'more' | 'measure' }

export const TOOLS: readonly MarkTool[] = [
  { id: 'mark:text', label: 'Text', icon: 'text', key: 'T', group: 'write' },
  { id: 'mark:textbox', label: 'Text box', icon: 'mtext', key: 'B', group: 'write' },
  { id: 'mark:callout', label: 'Callout', icon: 'mleader', key: 'Q', group: 'write' },
  { id: 'mark:cloud', label: 'Cloud', icon: 'revcloud', key: 'C', group: 'shape' },
  { id: 'mark:rect', label: 'Box', icon: 'rectangle', key: 'R', group: 'shape' },
  { id: 'mark:ellipse', label: 'Ellipse', icon: 'ellipse', key: 'E', group: 'shape' },
  { id: 'mark:polygon', label: 'Polygon', icon: 'polygon', key: 'G', group: 'shape' },
  { id: 'mark:line', label: 'Line', icon: 'line', key: 'L', group: 'shape' },
  { id: 'mark:arrow', label: 'Arrow', icon: 'gcVector', key: 'A', group: 'shape' },
  { id: 'mark:polyline', label: 'Polyline', icon: 'polyline', key: 'N', group: 'shape' },
  { id: 'mark:ink', label: 'Pen', icon: 'sketch', key: 'P', group: 'shape' },
  { id: 'mark:highlight', label: 'Highlight', icon: 'matchProp', key: 'H', group: 'shape' },
  { id: 'mark:stamp', label: 'Stamp', icon: 'success', key: 'S', group: 'more' },
  { id: 'mark:image', label: 'Image', icon: 'fileImage', key: 'I', group: 'more' },
  { id: 'mark:link', label: 'Hyperlink', icon: 'link', key: 'K', group: 'more' },
  { id: 'redact', label: 'Mark a place to remove for good', icon: 'wipeout', key: 'Y', group: 'more' },
  { id: 'known', label: 'Calibrate by a known length', icon: 'measure', key: 'Z', group: 'measure' },
  { id: 'mark:dimension', label: 'Length', icon: 'dimLinear', key: 'D', group: 'measure' },
  { id: 'mark:area', label: 'Area', icon: 'solid2d', key: 'X', group: 'measure' },
  { id: 'mark:perimeter', label: 'Perimeter', icon: 'poly3d', key: 'M', group: 'measure' },
  { id: 'mark:angle', label: 'Angle', icon: 'dimAngular', key: 'J', group: 'measure' },
  { id: 'mark:volume', label: 'Volume', icon: 'cube', key: 'U', group: 'measure' },
  { id: 'mark:count', label: 'Count', icon: 'centerMark', key: 'O', group: 'measure' },
];
export const KIND_LABEL: Record<string, string> = { note: 'Note', attachment: 'Attached file', underline: 'Underline', strikeout: 'Strikeout', squiggly: 'Squiggly line', ...Object.fromEntries(TOOLS.filter((x) => x.id.startsWith('mark:')).map((x) => [x.id.slice(5), x.label])) };
export const STATUSES = ['Open', 'Accepted', 'Rejected', 'Completed', 'Cancelled'] as const;
const IMAGES: FileKind[] = [{ name: 'Image', extensions: ['png', 'jpg', 'jpeg'] }];
const NEEDS_SCALE = new Set(['mark:dimension', 'mark:area', 'mark:perimeter', 'mark:volume']);

export function iconButton(icon: string, label: string, run: () => void, key = ''): HTMLButtonElement {
  const b = el<HTMLButtonElement>(`<button class="rvw-btn" type="button">${ICONS[icon as keyof typeof ICONS] ?? ''}</button>`);
  const say = `${t(label)}${key ? ` (${key})` : ''}`;
  b.title = say;
  b.setAttribute('aria-label', t(label));
  b.addEventListener('click', () => { run(); reviewView.focus(); });
  return b;
}

export async function useTool(id: string): Promise<void> {
  if (!bim.reviewPage()) { toast(t('Add a drawing set first.'), 'info'); return; }
  bim.rcompare = null;
  reviewView.hand = false;
  ropts.text = '';
  ropts.url = '';
  ropts.told = 0;
  if (bim.rtool === id) { bim.setTool(id); return; }
  if (id === 'mark:image') {
    const path = await pickPath('open', 'Choose Image', ropts.image, IMAGES, 'Choose');
    if (!path) return;
    ropts.image = path;
  }
  if (NEEDS_SCALE.has(id) && !scaleAt(bim.reviewPage(), [])) {
    toast(t('This sheet has no scale yet. Click both ends of a length you know, then type how long it is.'), 'info');
    if (bim.rtool !== 'known') bim.setTool('known');
    return;
  }
  bim.setTool(id);
}

export function pickHand(on: boolean): void {
  reviewView.hand = on;
  if (bim.rtool) bim.setTool(''); else bim.emit();
}

export const pagesOf = (set = bim.rset): Json[] => (((bim.review?.sets ?? []) as Json[]).find((s) => s.id === set)?.pages ?? []) as Json[];
export function step(by: number): void {
  const p = pagesOf(), i = p.findIndex((x) => Number(x.n) === bim.rpage), next = p[Math.max(0, Math.min(p.length - 1, i + by))];
  if (next) bim.setPage(bim.rset, Number(next.n));
}
export const lastPage = (): void => step(1e6);
export const firstPage = (): void => step(-1e6);
export const labelOf = (set: string, page: number): string => { const p = bim.pageAt(set, page); return String(p?.number || p?.label || page); };

export function goMark(m: Json): void {
  const pts = m.pts as number[][], xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  reviewView.goTo(String(m.set), Number(m.page), [Math.min(...xs) - 20, Math.min(...ys) - 15, Math.max(...xs) + 20, Math.max(...ys) + 15]);
}
