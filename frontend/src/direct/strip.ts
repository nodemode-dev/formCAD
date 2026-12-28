import { el, q, setClass, setHidden, setText, setTitle } from '../ui/dom';
import { t } from '../ui/i18n';

export interface Chip { id: string; label: string; title?: string; on: boolean }

export class Strip {
  readonly root: HTMLElement;
  readonly input: HTMLInputElement;
  onValue: (text: string) => void = () => undefined;
  onTyping: (text: string) => void = () => undefined;
  onChip: (id: string) => void = () => undefined;
  onEscape: () => void = () => undefined;
  private readonly hint: HTMLElement;
  private readonly label: HTMLElement;
  private readonly unit: HTMLElement;
  private readonly field: HTMLElement;
  private readonly chips: HTMLElement;
  private sig = '';
  typing = false;

  constructor(host: HTMLElement, private readonly back: () => void) {
    this.root = el('<div class="dx-strip" role="toolbar" aria-label="Direct modelling" aria-hidden="true"><span class="dx-hint" role="status"></span><label class="dx-field"><span class="dx-label"></span><input class="dx-input" type="text" inputmode="decimal" spellcheck="false" autocomplete="off"><span class="dx-unit"></span></label><span class="dx-chips"></span></div>');
    this.hint = q(this.root, '.dx-hint');
    this.label = q(this.root, '.dx-label');
    this.unit = q(this.root, '.dx-unit');
    this.field = q(this.root, '.dx-field');
    this.chips = q(this.root, '.dx-chips');
    this.input = q<HTMLInputElement>(this.root, '.dx-input');
    host.appendChild(this.root);
    for (const type of ['pointerdown', 'pointerup', 'pointermove', 'wheel', 'click']) this.root.addEventListener(type, (e) => e.stopPropagation());
    // The strip keeps its clicks to itself, so the click that enters the field selects what it holds here, two sizes as well as one.
    let entered = false;
    this.field.addEventListener('pointerdown', () => { entered = document.activeElement !== this.input; });
    this.input.addEventListener('click', () => { if (entered && this.input.selectionStart === this.input.selectionEnd) this.input.select(); entered = false; });
    this.input.addEventListener('focus', () => { this.typing = true; });
    this.input.addEventListener('blur', () => { this.typing = false; });
    this.input.addEventListener('input', () => this.onTyping(this.input.value));
    this.input.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Enter') { e.preventDefault(); const v = this.input.value; this.leave(); this.onValue(v); }
      else if (e.key === 'Escape') { e.preventDefault(); this.leave(); this.onEscape(); }
    });
    this.chips.addEventListener('click', (e) => {
      const b = (e.target as HTMLElement).closest<HTMLElement>('[data-chip]');
      if (b) { this.onChip(b.dataset.chip ?? ''); this.back(); }
    });
  }

  leave(): void { this.typing = false; this.input.blur(); this.back(); }

  show(on: boolean): void {
    if (this.root.classList.contains('is-on') !== on) document.dispatchEvent(new CustomEvent('formcad:tool-says'));
    setClass(this.root, 'is-on', on);
    this.root.setAttribute('aria-hidden', String(!on));
  }

  words = '';

  say(text: string): void {
    setText(this.hint, t(text));
    if (text === this.words) return;
    this.words = text;
    document.dispatchEvent(new CustomEvent('formcad:tool-says'));
  }

  value(label: string | null, text = '', unit = ''): void {
    setHidden(this.field, label === null);
    if (label === null) return;
    setText(this.label, t(label));
    setText(this.unit, unit);
    if (this.input.getAttribute('aria-label') !== t(label)) this.input.setAttribute('aria-label', t(label));
    if (!this.typing && this.input.value !== text) this.input.value = text;
  }

  take(key: string): void {
    this.input.focus();
    this.input.value = key;
    this.typing = true;
    this.onTyping(key);
  }

  set(list: Chip[]): void {
    const sig = JSON.stringify(list.map((c) => c.id));
    if (sig !== this.sig) {
      this.sig = sig;
      this.chips.replaceChildren(...list.map((c) => {
        const b = el<HTMLButtonElement>('<button class="v3-seg" type="button"></button>');
        b.dataset.chip = c.id;
        return b;
      }));
    }
    list.forEach((c, i) => {
      const b = this.chips.children[i] as HTMLButtonElement;
      setText(b, t(c.label));
      if (c.title) setTitle(b, t(c.title));
      setClass(b, 'is-on', c.on);
      if (b.getAttribute('aria-pressed') !== String(c.on)) b.setAttribute('aria-pressed', String(c.on));
    });
  }
}
