import { checkCtl, numberCtl, selectCtl, textField } from '../p16/kit';
import { Dialog } from '../ui/dialogs';
import { exec, execError } from '../ui/dialogs/engine';
import { docStore } from '../ui/doc-store';
import { el, setDisabled, setHidden, setText } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';

export const PDF_FILES: FileKind[] = [{ name: 'PDF document', extensions: ['pdf'] }];
export const IMAGE_FILES: FileKind[] = [{ name: 'Pictures', extensions: ['png', 'jpg', 'jpeg', 'tif', 'tiff', 'bmp'] }];
const SCALES = ['1:1', '1:5', '1:10', '1:20', '1:25', '1:50', '1:100', '1:200', '1:250', '1:500', '1:1000'];

export class PdfImportDialog extends Dialog {
  private path = '';
  private readonly file = textField('PDF file', '');
  private readonly page = numberCtl('Page', 1);
  private readonly scale = selectCtl('Scale of the page', [...SCALES.map((s) => [s, s] as const), ['other', 'Other']], () => this.sync());
  private readonly other = textField('Other scale, such as 1:75', '');
  private readonly x = numberCtl('Insert at X', 0);
  private readonly y = numberCtl('Insert at Y', 0);
  private readonly layers = selectCtl('Layers', [['pdf', 'Layers of the PDF'], ['kind', 'One each for lines, fills and text'], ['current', 'Current layer']]);
  private readonly vectors = checkCtl('Lines and curves', true);
  private readonly fills = checkCtl('Filled areas as hatches', true);
  private readonly text = checkCtl('Text', true);
  private readonly msg = el('<p class="u2-message ss-msg" hidden></p>');
  private readonly go: HTMLButtonElement;

  constructor() {
    super('Import PDF', 420);
    const note = el('<p class="cv-note"></p>');
    setText(note, t('The lines, fills and text of one page become drawing objects. A scanned page holds only a picture; attach it as an underlay instead.'));
    this.file.input.readOnly = true;
    this.scale.set('1:50');
    this.body.append(note, this.file.el, this.page.el, this.scale.el, this.other.el, this.x.el, this.y.el, this.layers.el, this.vectors.el, this.fills.el, this.text.el, this.msg);
    this.button('Cancel', 'ghost', () => this.close());
    this.go = this.button('Import', 'primary', () => void this.run());
  }

  async showFor(): Promise<void> {
    if (!docStore.activeId) return;
    const p = await pickPath('open', 'Import PDF', '', PDF_FILES, 'Choose');
    if (!p) return;
    this.path = p;
    this.file.set(p);
    this.say('');
    this.sync();
    this.open(this.go);
  }

  private say(text: string): void { setText(this.msg, text); setHidden(this.msg, !text); }
  private sync(): void { setDisabled(this.other.input, this.scale.get() !== 'other'); }

  private async run(): Promise<void> {
    setDisabled(this.go, true);
    const scale = this.scale.get() === 'other' ? this.other.get() : this.scale.get();
    const r = await exec('pdfimport', { path: this.path, page: this.page.get() ?? 1, scale, point: [this.x.get() ?? 0, this.y.get() ?? 0], layers: this.layers.get(), vectors: this.vectors.get(), fills: this.fills.get(), text: this.text.get() }, true);
    setDisabled(this.go, false);
    if (!r) { this.say(execError.text); return; }
    const res = r.result as { count: number; notes: string[] };
    toast([`${t('Imported')} ${res.count} ${t('objects')}.`, ...res.notes].join(' '));
    this.close();
    void exec('zoom', { mode: 'extents' }, true);
  }
}
