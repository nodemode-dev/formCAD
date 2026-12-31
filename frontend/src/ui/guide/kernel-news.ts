import { call, type KernelStatus } from '../../io/api';
import { confirmAction } from '../dialogs';
import { t } from '../i18n';
import { toast } from '../toast';

export interface KernelState extends Partial<KernelStatus> { running?: boolean; removable?: boolean; downloadMb?: number; diskMb?: number }

const TOLD = 'formCAD.kernelNews';
const AGAIN = 7 * 24 * 3600 * 1000;

export const megabytes = (mb: number | undefined): string => (mb ? ` (${mb} MB)` : '');

/** Whether a newer release is offered now: once for each release, and once more after a week. */
export function isNews(release: string, now: number, store: Pick<Storage, 'getItem' | 'setItem'>, place = TOLD): boolean {
  if (!release) return false;
  try {
    const [told, at] = (store.getItem(place) ?? '').split('|');
    if (told === release && now - Number(at) < AGAIN) return false;
    store.setItem(place, `${release}|${now}`);
  } catch {
    return true;
  }
  return true;
}

export const cancelInstall = (): Promise<KernelState> => call<KernelState>('POST', '/api/kernel/install/cancel');

export function offerUpdate(k: KernelState, install: () => void): void {
  toast(`${t('A newer 3D kernel can be downloaded. It corrects results and opens heavy files faster. The one you have keeps working until the new one runs.')} ${k.newer}${megabytes(k.downloadMb)}`,
    'info', { ms: 0, actions: [{ label: t('Update kernel'), run: install }, { label: t('Later'), run: () => undefined }] });
}

/** A notice that stays while the kernel comes, with the way to stop it. */
export function showDownload(k: KernelState): () => void {
  return toast(`${t('The 3D kernel is being downloaded. You can go on working.')}${megabytes(k.downloadMb)}`, 'info', {
    ms: 0, actions: [{ label: t('Cancel'), run: () => { void cancelInstall().catch((e: unknown) => toast(e instanceof Error ? e.message : String(e), 'error')); } }],
  });
}

export async function removeKernel(k: KernelState): Promise<void> {
  const text = t('Remove the 3D kernel from this computer? Your drawings do not change. Solid shapes can be made and changed again after installing it anew.');
  if (!(await confirmAction(t('Remove the 3D kernel'), `${text}${megabytes(k.diskMb)}`, t('Remove'), true))) return;
  try {
    toast(t((await call<KernelState>('POST', '/api/kernel/remove')).message ?? ''));
  } catch (e) {
    toast(e instanceof Error ? e.message : String(e), 'error');
  }
}
