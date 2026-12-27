import { el } from '../ui/dom';
import { t } from '../ui/i18n';
import { inkOf } from './review-draw';

interface Ask { at: number[]; page: [number, number]; start?: string; width?: number; size?: number; colour?: string; one?: boolean; hint?: string;
  /** Stands over the point. */
  above?: boolean;
  /** The words may be left out: a click beside the box works at once, and a key that types nothing goes back to the sheet. */
  loose?: (key: KeyboardEvent | null) => void }

const TYPES = new Set(['Shift', 'Control', 'Alt', 'AltGraph', 'Meta', 'CapsLock', 'Enter', 'Escape', 'Tab', 'Process', 'Dead', 'Unidentified', 'Compose']);
const forSheet = (e: KeyboardEvent): boolean => (e.ctrlKey || e.metaKey) && !e.altKey ? e.key.length === 1 && e.key.toLowerCase() !== 'v' : e.key === ' ' || e.key.length > 1 && !TYPES.has(e.key);

let open: { box: HTMLTextAreaElement; end: (text: string | null) => void; loose: Ask['loose'] } | null = null;

export const typing = (): boolean => open !== null;
export function stopTyping(save: boolean): void { open?.end(save ? open.box.value : null); }

/** A press beside a box that may stay empty. One small letter in it was meant as the key of a tool. */
export function letGo(at: EventTarget | null): boolean {
  const now = open;
  if (!now?.loose || at === now.box) return false;
  const key = now.box.value;
  if (/^[a-z]$/.test(key)) { now.end(null); now.loose(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true })); } else now.end(key);
  return true;
}

/** Lets the person type straight on the sheet. Enter keeps the text, Shift+Enter starts a new line, Esc gives null. */
export function typeOn(frame: HTMLElement, a: Ask): Promise<string | null> {
  stopTyping(true);
  return new Promise((done) => {
    const box = el<HTMLTextAreaElement>('<textarea class="rvw-typer" rows="1" spellcheck="true" autocomplete="off"></textarea>');
    const label = a.hint ?? t('Type the text');
    box.placeholder = label;
    box.setAttribute('aria-label', label);
    box.value = a.start ?? '';
    const css = box.style;
    css.left = `${(a.at[0] / a.page[0]) * 100}%`;
    css.top = `${(a.at[1] / a.page[1]) * 100}%`;
    css.setProperty('--rvw-size', `${a.size ?? 5}`);
    if (a.width) css.setProperty('--rvw-wide', `${a.width}`);
    css.color = a.colour ? inkOf(a.colour) : 'var(--bim-paper-ink)';
    const grow = (): void => { css.height = 'auto'; css.height = `${box.scrollHeight + 2}px`; };
    let ended = false;
    const end = (text: string | null): void => {
      if (ended) return;
      ended = true;
      open = null;
      box.remove();
      done(text === null ? null : text.replace(/\s+$/, ''));
    };
    open = { box, end, loose: a.loose };
    box.addEventListener('input', grow);
    box.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (a.loose && !box.value && !e.isComposing && forSheet(e)) { e.preventDefault(); end(null); a.loose(new KeyboardEvent('keydown', e)); return; }
      if (e.key === 'Escape') { e.preventDefault(); end(null); a.loose?.(null); } else if (e.key === 'Enter' && (a.one || !e.shiftKey) && !e.isComposing) { e.preventDefault(); end(box.value); a.loose?.(null); }
    });
    for (const n of ['pointerdown', 'click', 'dblclick', 'wheel'] as const) box.addEventListener(n, (e) => e.stopPropagation());
    box.addEventListener('blur', () => end(box.value));
    frame.append(box);
    grow();
    if (a.above) {
      box.classList.add('is-above');
      const edge = frame.closest('.rvw-view')?.getBoundingClientRect().top ?? 0;
      if (box.getBoundingClientRect().top < edge) box.classList.remove('is-above');
    }
    box.focus({ preventScroll: true });
    box.select();
  });
}

const FEET = /^\s*(?:(\d+(?:\.\d+)?)\s*(?:'|ft|feet)\s*-?\s*)?(?:(\d+(?:\.\d+)?)?(?:\s*-?\s*(\d+)\/(\d+))?\s*(?:"|in|inch(?:es)?)?)?\s*$/i;
const METRIC: Record<string, number> = { '': 1, mm: 1, cm: 10, m: 1000, km: 1e6 };

/** A length in millimetres from what a person types: 5200, 5.2 m, 520 cm, 17', 16'-5 1/2". */
export function lengthOf(said: string): number | null {
  const s = said.trim();
  const metric = /^(\d+(?:[.,]\d+)?|[.,]\d+)\s*(mm|cm|m|km)?$/i.exec(s);
  if (metric) { const v = Number(metric[1].replace(',', '.')) * METRIC[(metric[2] ?? '').toLowerCase()]; return v > 0 ? v : null; }
  if (!/['"]|ft|feet|in/i.test(s)) return null;
  const m = FEET.exec(s);
  if (!m) return null;
  const v = (Number(m[1] ?? 0) * 12 + Number(m[2] ?? 0) + (m[3] && Number(m[4]) ? Number(m[3]) / Number(m[4]) : 0)) * 25.4;
  return v > 0 ? v : null;
}

/** The 100 of 1:100, from 100, 1:100, 1/100 or 1/4"=1'. */
export function scaleOf(said: string): number | null {
  const plain = /^\s*(?:1\s*[:/]\s*)?(\d+(?:[.,]\d+)?)\s*$/.exec(said);
  if (plain) { const v = Number(plain[1].replace(',', '.')); return v > 0 ? v : null; }
  const two = said.split('=');
  if (two.length !== 2) return null;
  const [paper, real] = two.map(lengthOf);
  return paper && real ? real / paper : null;
}
