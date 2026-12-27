import { Dialog } from '../ui/dialogs';
import { el, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { keep, kept } from './review-marks';

export const OWN = '\u0000own';
const FIELDS = ['date', 'time', 'user', 'sheet', 'title', 'set', 'file', 'page', 'pages', 'scale'];

/** A stamp in the person's own words, with fields that fill in themselves or ask. */
class OwnStamp extends Dialog {
  private readonly words = el<HTMLTextAreaElement>('<textarea class="cv-input rvw-stamp-words" rows="4" spellcheck="false"></textarea>');
  private readonly chips = el('<div class="bim-toolrow"></div>');
  private done: ((v: string | null) => void) | null = null;

  constructor() {
    super('Own stamp', 440);
    this.field(t('Words, the first line large'), this.words);
    for (const f of [...FIELDS.map((x) => `{${x}}`), `{?${t('Checked by')}}`]) {
      const b = el<HTMLButtonElement>('<button class="bim-mini" type="button"></button>');
      setText(b, f);
      b.addEventListener('click', () => { const w = this.words; w.setRangeText(f, w.selectionStart, w.selectionEnd, 'end'); w.focus(); });
      this.chips.append(b);
    }
    const note = el('<div class="bim-note is-long"></div>');
    setText(note, t('A field in braces fills in itself when the stamp is placed. One with a question mark asks each time.'));
    this.body.append(this.chips, note);
    this.button('Cancel', 'ghost', () => this.finish(null));
    this.button('Use the stamp', 'primary', () => {
      const v = this.words.value.trim();
      if (!v) { this.words.focus(); return; }
      keep({ stamps: [v, ...(kept.stamps ?? []).filter((x) => x !== v)].slice(0, 20) });
      this.finish(v);
    });
    this.onClose = () => this.finish(null);
  }

  ask(): Promise<string | null> { this.words.value = kept.stamps?.[0] ?? ''; this.open(this.words); return new Promise((r) => { this.done = r; }); }

  private finish(v: string | null): void {
    const done = this.done;
    this.done = null;
    if (this.isOpen) this.close();
    done?.(v);
  }
}

let dialog: OwnStamp | null = null;
export const ownStamp = (): Promise<string | null> => (dialog ??= new OwnStamp()).ask();
