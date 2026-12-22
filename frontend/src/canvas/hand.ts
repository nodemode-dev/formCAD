export type Hand = 'pan' | 'zoom';

const VIEWS = '.cv-canvas-host, .v3-canvas';
let act: Hand | null = null;

export const hand = (): Hand | null => act;

export function stopHand(): void {
  if (!act) return;
  act = null;
  document.body.classList.remove('is-hand-pan', 'is-hand-zoom');
  window.removeEventListener('keydown', onKey, true);
  window.removeEventListener('pointerdown', onPress, true);
}

export function startHand(next: Hand): void {
  stopHand();
  act = next;
  document.body.classList.add(`is-hand-${next}`);
  window.addEventListener('keydown', onKey, true);
  window.addEventListener('pointerdown', onPress, true);
}

function onKey(e: KeyboardEvent): void {
  if (['Shift', 'Control', 'Alt', 'Meta'].includes(e.key)) return;
  stopHand();
  if (e.key !== 'Escape' && e.key !== 'Enter') return;
  e.preventDefault();
  e.stopImmediatePropagation();
}

function onPress(e: PointerEvent): void {
  if (e.button === 1) return;
  if (e.button === 0 && e.target instanceof Element && e.target.closest(VIEWS)) return;
  stopHand();
  if (e.button !== 2 || !(e.target instanceof Element) || !e.target.closest(VIEWS)) return;
  e.preventDefault();
  e.stopImmediatePropagation();
}
