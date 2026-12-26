import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import type { Ctl } from '../u8/ui';

/** An amount as people type it, read as the engine reads it: 1,234.50 or 1.234,50 or 12,5. Null when it is not a number. */
export function readAmount(text: string): number | null {
  const s = text.replace(/[\s'’€$£]/g, '');
  if (!s) return 0;
  if (/^[1-9]\d{0,2}(,\d{3})+(\.\d*)?$/.test(s)) return Number(s.replace(/,/g, ''));
  if (/^[1-9]\d{0,2}(\.\d{3})+,\d*$|^[1-9]\d{0,2}(\.\d{3}){2,}$/.test(s)) return Number(s.replace(/\./g, '').replace(',', '.'));
  return /^(\d+[.,]?\d*|[.,]\d+)$/.test(s) ? Number(s.replace(',', '.')) : null;
}

/** The amount in a field. What cannot be read is said, and the field goes back to the last amount. */
export function amountIn(c: Ctl<number | null>, last: number): number {
  const v = readAmount(c.input.value);
  if (v !== null) return v;
  toast(`${c.input.value.trim().slice(0, 40)} ${t('is not a number.')}`, 'error');
  c.set(last);
  return last;
}
