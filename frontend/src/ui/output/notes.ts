import { message, t } from '../i18n';
import { toast } from '../toast';
import type { Notes } from './output-api';

export function tellNotes(prefix: string, n?: Notes | null): void {
  const lines = [...(n?.warnings ?? []), ...(n?.notes ?? [])];
  const lost = Object.keys(n?.dropped ?? {}).length > 0;
  if (!lines.length) { toast(prefix, 'info'); return; }
  const more = lines.length > 2 ? ` ${t('and {n} more').replace('{n}', String(lines.length - 2))}` : '';
  toast(`${message(prefix)} ${lines.slice(0, 2).map(message).join(' ')}${more}`, lost ? 'error' : 'info');
}
