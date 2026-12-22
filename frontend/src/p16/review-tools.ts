import { el, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { bim } from './store';

export function toolButtons(host: HTMLElement, list: ReadonlyArray<readonly [string, string]>): () => void {
  const btns = new Map<string, HTMLButtonElement>();
  for (const [id, label] of list) {
    const b = el<HTMLButtonElement>('<button class="bim-tab bim-tool" type="button"></button>');
    setText(b, t(label));
    b.addEventListener('click', () => bim.setTool(id));
    btns.set(id, b);
    host.appendChild(b);
  }
  return () => { for (const [id, b] of btns) { setClass(b, 'is-on', bim.rtool === id); b.setAttribute('aria-pressed', String(bim.rtool === id)); } };
}
