import type { FileKind } from './output/path-dialog';
import { docStore } from './doc-store';
import { t } from './i18n';
import { toast } from './toast';

export const IFC_OUT: FileKind[] = [{ name: 'IFC model', extensions: ['ifc'] }, { name: 'Compressed IFC model', extensions: ['ifczip'] }];

export const isIfc = (path: string): boolean => /\.ifc(zip)?$/i.test(path.trim());
export const isProject = (): boolean => docStore.current()?.kind === 'bim';

/** Whether this project has building elements of its own, so that IFC is the file people expect. */
export async function hasBuilding(): Promise<boolean> {
  if (!isProject()) return false;
  const { bim } = await import('../p16/store');
  const id = docStore.activeId as string;
  if (bim.docId === id && ((bim.building?.elements ?? []) as unknown[]).length) return true;
  const { docUrl, req } = await import('../u8/net');
  return req<{ elements?: unknown[] }>('GET', docUrl(id, 'building')).then((r) => (r.elements ?? []).length > 0, () => false);
}

export async function exportIfc(path: string): Promise<void> {
  const id = docStore.activeId;
  if (!id) return;
  const [{ docUrl, req }, { trackWork }] = await Promise.all([import('../u8/net'), import('./output/job-feed')]);
  const name = path.split(/[\\/]/).pop() ?? path;
  try {
    const r = await trackWork(`${t('Export')} ${name}`, () => req<{ path: string; elements: number }>('POST', docUrl(id, 'bim/shared-export'), { path, schema_name: 'IFC4', mvd: 'reference', mapping: '' }));
    toast(`${t('Exported')} ${r.path}: ${r.elements} ${t('elements')}`);
  } catch (e) {
    toast(e instanceof Error ? e.message : String(e), 'error');
  }
}
