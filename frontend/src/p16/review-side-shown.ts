import { form, onForm } from '../touch/form';
import { keep, kept } from './review-marks';
import { bim } from './store';

let over = false;

/** On a phone the thumbnails lie over the sheet until one is chosen; elsewhere they stand beside it and stay as they were left. */
export const sideShown = (): boolean => (form() === 'phone' ? over : kept.sideOpen);

export function showSide(on: boolean): void {
  if (form() === 'phone') over = on;
  else keep({ sideOpen: on });
}

export function leaveSide(): void {
  if (form() !== 'phone' || !over) return;
  over = false;
  bim.emit();
}

onForm(() => { over = false; bim.emit(); });
