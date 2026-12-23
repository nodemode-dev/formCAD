import { registerInterceptor } from '../ui/dialogs/intercept';
import { docStore } from '../ui/doc-store';
import { registerDockPanel } from '../ui/dock';
import { pickPath } from '../ui/file-dialogs';
import { typeCommand } from './api';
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
registerInterceptor(['standards', 'sta', 'standardsbatch'], withDoc(() => reveal('standards')));
