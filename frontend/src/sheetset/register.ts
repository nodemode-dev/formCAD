import { registerInterceptor } from '../ui/dialogs/intercept';
import { docStore } from '../ui/doc-store';
import { registerDockPanel } from '../ui/dock';
import { pickPath } from '../ui/file-dialogs';
import { exec, execError } from '../ui/dialogs/engine';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { typeCommand, type Packed } from './api';
import { IMAGE_FILES, PDF_FILES, PdfImportDialog } from './pdf-import';
import { setPanel } from './set-panel';
import { standardsPanel } from './standards-panel';

const reveal = (id: string): void => { document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: `panel:reveal:${id}` } })); };
let importer: PdfImportDialog | null = null;

registerDockPanel(setPanel());
registerDockPanel(standardsPanel());

async function attach(command: string, title: string, kinds: typeof PDF_FILES): Promise<void> {
  const id = docStore.activeId;
  if (!id) return;
  const path = await pickPath('open', title, '', kinds, 'Attach');
  if (!path || docStore.activeId !== id) return;
  await typeCommand(command, path);
}

const withDoc = (fn: () => void) => (): boolean => { if (!docStore.activeId) return false; fn(); return true; };

registerInterceptor(['pdfimport'], withDoc(() => { importer ??= new PdfImportDialog(); void importer.showFor(); }));
registerInterceptor(['pdfattach'], withDoc(() => void attach('pdfattach', 'Attach PDF', PDF_FILES)));
registerInterceptor(['imageattach'], withDoc(() => void attach('imageattach', 'Attach Image', IMAGE_FILES)));
registerInterceptor(['sheetset', 'ssm', 'sheetpublish', 'sheetpackage', 'sheetlist'], () => { reveal('sheetset'); return true; });

async function packDrawing(): Promise<void> {
  const doc = docStore.current();
  if (!doc) return;
  const id = doc.id;
  const path = await pickPath('save', 'Package Drawing', `${doc.name.replace(/\.[^.]+$/, '')}.zip`, [{ name: 'ZIP archive', extensions: ['zip'] }], 'Save');
  if (!path || docStore.activeId !== id) return;
  const r = (await exec('etransmit', { path }, true))?.result as unknown as Packed | undefined;
  if (!r) { toast(execError.text, 'error'); return; }
  toast(`${t('Packed')} ${r.files} ${t('files into')} ${r.path}`);
  if (r.missing.length) toast(`${t('Missing files')}: ${r.missing.map((m) => m.path).join(', ')}`, 'error');
  if (r.unsaved.length) toast(t('The package holds the drawing as it was last saved. Save it and pack again to send the latest changes.'));
}
registerInterceptor(['etransmit', 'packdrawing'], withDoc(() => void packDrawing()));
registerInterceptor(['standards','sta', 'standardsbatch'], withDoc(() => reveal('standards')));
