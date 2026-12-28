import { anyDialogOpen } from '../ui/dialogs';
import { firstPage, lastPage, pickHand, step, TOOLS, useTool } from './review-kit';
import { copyPicked, duplicatePicked, groupPicked, nudge, paste, picks, pickSheet, removePicked } from './review-marks';
import { dropPicked } from './review-menu';
import { reviewView } from './review-view';
import { bim } from './store';

const BY_KEY = new Map(TOOLS.map((x) => [x.key.toLowerCase(), x.id]));
const inField = (e: KeyboardEvent): boolean => e.target instanceof Element && !!e.target.closest('input, textarea, select, [contenteditable="true"], .cv-dd-pop');

/** What a key does on the sheet; null leaves it to the rest of the window. */
export function reviewKey(e: KeyboardEvent, own: { chest(n: number): boolean; find(): void }): (() => void) | null {
  const key = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey;
  if (mod && !e.altKey) {
    if (key === 'z' && !e.shiftKey && bim.rdraft.length) return () => { reviewView.stepBack(); };
    if (key === 'z' && !e.shiftKey && reviewView.canBringBack) return () => { reviewView.bringBack(); };
    if (key === 'f' && !e.shiftKey) return () => own.find();
    if (key === 'a') return pickSheet;
    if (key === 'c' && picks.ids().length) return () => { copyPicked(); };
    if (key === 'x' && picks.ids().length) return () => { if (copyPicked()) void removePicked(); };
    if (key === 'v') return () => void paste(null);
    if (key === 'd' && picks.ids().length) return () => void duplicatePicked();
    if (key === 'g' && picks.ids().length) return () => void groupPicked(!e.shiftKey);
    return null;
  }
  if (e.altKey) return null;
  const z = reviewView.zoom, far = e.shiftKey ? 10 : 1;
  switch (e.key) {
    case 'Escape': return reviewView.engaged || reviewView.hand ? () => { if (!reviewView.cancel()) pickHand(false); } : null;
    case 'Enter': return bim.rtool ? () => void reviewView.finish() : null;
    case 'Backspace': case 'Delete': return bim.rdraft.length ? () => { reviewView.stepBack(); } : bim.rsel && !bim.rtool ? () => void dropPicked() : null;
    case 'PageDown': return () => step(1);
    case 'PageUp': return () => step(-1);
    case 'Home': return firstPage;
    case 'End': return lastPage;
    case 'ArrowRight': return picks.ids().length ? () => void nudge(far, 0) : () => step(1);
    case 'ArrowLeft': return picks.ids().length ? () => void nudge(-far, 0) : () => step(-1);
    case 'ArrowDown': return picks.ids().length ? () => void nudge(0, far) : null;
    case 'ArrowUp': return picks.ids().length ? () => void nudge(0, -far) : null;
    case '+': case '=': return () => z.by(1.4);
    case '-': return () => z.by(1 / 1.4);
    default:
  }
  if (e.shiftKey) return null;
  if (key === 'f') return () => z.fit();
  if (key === 'w') return () => z.fitWidth();
  if (bim.area !== 'review') return null;
  if (key === 'v') return () => pickHand(false);
  if (/^[1-9]$/.test(key)) return own.chest(Number(key)) ? () => undefined : null;
  const tool = BY_KEY.get(key);
  return tool ? () => void useTool(tool) : null;
}

export function bindKeys(own: { chest(n: number): boolean; find(): void }): void {
  const stop = (e: Event): void => { e.preventDefault(); e.stopImmediatePropagation(); };
  document.addEventListener('keydown', (e) => {
    if (!reviewView.shown || anyDialogOpen() || inField(e) || e.isComposing || document.querySelector('.cv-menu:not([hidden])')) return;
    if (e.key === ' ' && !e.ctrlKey && !e.metaKey && !(e.target as Element).closest?.('.bim-panel')) {
      reviewView.zoom.space = true;
      reviewView.view.classList.add('is-panning');
      stop(e);
      return;
    }
    if (/^(Arrow|Home|End)/.test(e.key) && (e.target as Element).closest?.('.rvw-list, .rvw-side, .bim-panel')) return;
    const run = reviewKey(e, own);
    if (!run) return;
    stop(e);
    run();
  }, true);
  const drop = (): void => { reviewView.zoom.space = false; reviewView.view.classList.remove('is-panning'); };
  document.addEventListener('keyup', (e) => { if (e.key === ' ' && reviewView.zoom?.space) { drop(); stop(e); } }, true);
  window.addEventListener('blur', () => { if (reviewView.zoom) drop(); });
}
