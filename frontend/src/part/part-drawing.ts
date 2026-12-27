import { api } from '../io/api';
import { docStore } from '../ui/doc-store';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { messageOf } from './store';

interface Made { message: string }

let busy = false;

/** Makes a finished sheet of the open part; the engine places the views, sizes and notes and opens the sheet. */
export async function makeDrawing(): Promise<void> {
  const id = docStore.activeId;
  if (!id || busy) return;
  busy = true;
  try {
    const got = await api.runCommand(id, 'partdrawing', {}) as unknown as { error?: string; result?: Made };
    if (got.error) toast(t(got.error), 'error');
    else if (got.result) toast(got.result.message);
  } catch (e) {
    toast(messageOf(e), 'error');
  } finally {
    busy = false;
  }
}
