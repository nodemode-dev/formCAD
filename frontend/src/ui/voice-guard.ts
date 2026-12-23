import { holdPageWhile, isReloadOrBack } from './reload-guard';

let waits = (): boolean => false;

export const voiceWaits = (): boolean => waits();

export const heldForVoice = (e: KeyboardEvent): boolean => isReloadOrBack(e) && waits();

export function guardVoice(unpinned: () => boolean): void {
  waits = unpinned;
  holdPageWhile(unpinned);
}
