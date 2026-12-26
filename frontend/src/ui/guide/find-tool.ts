import { t } from '../i18n';
import { labelledTools } from '../shell-part1';

const seen = (n: Element | null | undefined): n is HTMLElement => n instanceof HTMLElement && n.offsetWidth > 0;
const reveal = (id: string): void => { document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: `panel:reveal:${id}` } })); };
const panelOf = (id: string): HTMLElement | null => document.querySelector<HTMLElement>(`.cv-group[data-panel="${id}"]`);

/** A button, a field or a table of a panel by its words; the tab and the section it lies in are opened first. */
function inPanel(id: string, words: string): HTMLElement | null {
  reveal(id);
  const panel = panelOf(id);
  if (!panel) return null;
  if (!words) return panel;
  const named = [words, t(words)];
  const find = (): HTMLElement[] => Array.from(panel.querySelectorAll<HTMLElement>('button, .cv-field > span, th')).filter((b) => named.includes((b.textContent ?? '').trim())).map((b) => b.closest<HTMLElement>('.cv-field, thead') ?? b);
  const open = (): HTMLElement | null => {
    for (const b of find()) {
      for (let s = b.parentElement; s && s !== panel; s = s.parentElement) {
        const head = s.querySelector<HTMLElement>(':scope > [aria-expanded="false"]');
        if (head && !head.contains(b)) head.click();
      }
      if (seen(b)) return b;
    }
    return null;
  };
  const first = open();
  if (first) return first;
  const tabs = Array.from(panel.querySelectorAll<HTMLElement>('[role="tab"]'));
  const was = tabs.find((x) => x.getAttribute('aria-selected') === 'true');
  for (const tab of tabs) {
    if (tab === was) continue;
    tab.click();
    const found = open();
    if (found) return found;
  }
  was?.click();
  return panel;
}

/** The control a step is about: a tool of the bars, a sheet tab, or a button of a panel. */
export function findTool(tool: string): HTMLElement | null {
  if (!tool) return document.querySelector<HTMLElement>('.cv-cmd');
  if (tool.startsWith('panel:')) { const [id, words] = tool.slice(6).split('#'); return inPanel(id, words ?? ''); }
  if (tool === 'layout:scale') return document.querySelector<HTMLElement>('.cv-vpc-scale');
  if (tool.startsWith('area:')) return document.querySelector<HTMLElement>(`.bim-tab[data-area="${tool.slice(5)}"]`);
  if (tool.startsWith('tab:')) return Array.from(document.querySelectorAll<HTMLElement>('[data-tab]')).find((n) => (n.textContent ?? '').trim() === tool.slice(4) && seen(n)) ?? null;
  const name = tool.startsWith('tool:') ? tool.slice(5) : tool;
  const visible = (): HTMLElement | null => labelledTools()?.toolFor(name) ?? Array.from(document.querySelectorAll<HTMLElement>(`[data-cmd="${name}"], [data-tool="${name}"], [data-holds~="${name}"]`)).find((n) => seen(n) && !n.closest('.cv-home, .cv-guide')) ?? null;
  if (tool.startsWith('tool:') && !visible()) reveal('bimbuild');
  return visible();
}
