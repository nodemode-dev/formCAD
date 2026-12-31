import { WEB } from '../web/host';
import type { Commands } from './commands';
import { el, q, setClass, setHidden, stored, store } from './dom';
import { enhanceSelect } from './dropdown';
import { t } from './i18n';
import { icon } from './icons';
import { onAndroid } from './platform';
import { loadPrefs } from './prefs';
import { readChoice, setTheme } from './themes';

export interface Workspace { id: string; label: string }

export const WORKSPACES: readonly Workspace[] = [
  { id: 'drafting', label: 'Drafting' },
  { id: 'part', label: 'Part' },
  { id: 'assembly', label: 'Assembly' },
  { id: 'surface', label: 'Surface' },
  { id: 'form', label: 'Form' },
  { id: 'drawing', label: 'Drawing' },
  { id: 'graph', label: 'Graph' },
  { id: 'manufacture', label: 'Manufacture' },
  { id: 'simulate', label: 'Simulate' },
  { id: 'render', label: 'Render' },
  { id: 'electronics', label: 'Electronics' },
  { id: 'bim', label: 'BIM' },
];

export const WORKSPACE_KEY = 'formCAD.workspace';
export const WORKSPACE_LOCK_KEY = 'formCAD.workspaceLock';

export interface TitleToolsDeps {
  commands: Commands;
  arrange: (w: Workspace, byHand: boolean) => void;
  locked: () => boolean;
  setLocked: (on: boolean) => void;
}

export function savedWorkspace(): Workspace {
  const id = stored(WORKSPACE_KEY);
  return WORKSPACES.find((w) => w.id === id) ?? WORKSPACES[0];
}

export class TitleTools {
  readonly root = el('<div class="cv-title-tools"></div>');
  private readonly ws: HTMLSelectElement;
  private readonly lock: HTMLButtonElement;

  constructor(host: HTMLElement, private readonly d: TitleToolsDeps) {
    const theme = el<HTMLButtonElement>(`<button class="cv-tt-btn" type="button" title="Light or dark" aria-label="Light or dark"><span class="cv-tt-sun">${icon('sun', 16)}</span><span class="cv-tt-moon">${icon('moon', 16)}</span></button>`);
    const search = el<HTMLButtonElement>(`<button class="cv-tt-btn" type="button" title="Search commands" aria-label="Search commands">${icon('search', 16)}</button>`);
    const ws = el<HTMLSelectElement>(`<select class="cv-tt-select" aria-label="Workspace">${WORKSPACES.map((w) => `<option value="${w.id}">${w.label}</option>`).join('')}</select>`);
    this.lock = el<HTMLButtonElement>('<button class="cv-tt-btn" type="button"></button>');
    this.ws = ws;

    const syncTheme = (): void => {
      const light = readChoice().theme === 'light';
      setHidden(q(theme, '.cv-tt-sun'), light);
      setHidden(q(theme, '.cv-tt-moon'), !light);
      theme.setAttribute('aria-pressed', String(light));
    };
    theme.addEventListener('click', () => { setTheme(readChoice().theme === 'light' ? loadPrefs().themeDark : 'light'); syncTheme(); });
    document.addEventListener('nm:ui-settings-changed', syncTheme);
    syncTheme();

    ws.value = savedWorkspace().id;
    ws.addEventListener('change', () => this.choose(ws.value));
    this.lock.addEventListener('click', () => { d.setLocked(!d.locked()); this.syncLock(); });
    this.syncLock();

    search.addEventListener('click', () => { d.commands.run('command-palette'); });
    this.root.append(theme, search, ...this.dockButtons(), ws, this.lock);
    enhanceSelect(ws);
    host.insertBefore(this.root, host.querySelector('.cv-zoom'));
  }

  /** Claude Code and the terminal of the agent dock, where the family has them. A button is lit while its tab is in front. */
  private dockButtons(): HTMLButtonElement[] {
    if (WEB || onAndroid()) return [];
    const claude = el<HTMLButtonElement>(`<button class="cv-tt-btn cv-tt-dock" type="button" title="Claude Code" aria-label="Claude Code" aria-pressed="false">${icon('agent', 16)}</button>`);
    const shell = el<HTMLButtonElement>(`<button class="cv-tt-btn cv-tt-dock" type="button" title="Terminal" aria-label="Terminal" aria-pressed="false">${icon('terminal', 16)}</button>`);
    claude.addEventListener('click', () => { this.d.commands.run('agent-dock-claude'); });
    shell.addEventListener('click', () => { this.d.commands.run('agent-dock-shell'); });
    document.addEventListener('formcad:agent-dock', (e) => {
      const front = (e as CustomEvent<{ front: string | null }>).detail.front;
      for (const [kind, button] of [['claude', claude], ['shell', shell]] as const) {
        setClass(button, 'is-on', front === kind);
        if (button.getAttribute('aria-pressed') !== String(front === kind)) button.setAttribute('aria-pressed', String(front === kind));
      }
    });
    return [claude, shell];
  }

  currentId(): string { return this.ws.value; }

  choose(id: string, byHand = true): void {
    const w = WORKSPACES.find((x) => x.id === id);
    if (!w) return;
    if (this.ws.value !== id) this.ws.value = id;
    store(WORKSPACE_KEY, id);
    this.d.arrange(w, byHand);
  }

  syncLock(): void {
    const on = this.d.locked();
    const label = on ? 'This workspace is kept for every document. Click to follow the document again' : 'Keep this workspace for every document';
    if (this.lock.dataset.on !== String(on)) {
      this.lock.dataset.on = String(on);
      this.lock.innerHTML = icon(on ? 'lock' : 'unlock', 16);
    }
    setClass(this.lock, 'is-on', on);
    this.lock.setAttribute('aria-pressed', String(on));
    this.lock.title = t(label);
    this.lock.setAttribute('aria-label', t(label));
  }
}
