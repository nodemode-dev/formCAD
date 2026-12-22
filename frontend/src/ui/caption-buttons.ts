import { q, setClass, setHidden, setTitle, stored } from './dom';
import { icon } from './icons';

export const wantsCustomTitleBar = (): boolean => '__TAURI_INTERNALS__' in window && !/Mac/.test(navigator.platform);

export const wantsOverlayTitleBar = (): boolean => '__TAURI_INTERNALS__' in window && /Mac/.test(navigator.platform);

type Win = ReturnType<typeof import('@tauri-apps/api/window').getCurrentWindow>;

const DESKTOP_TITLE_BAR_KEY = 'formCAD.desktopTitleBar';

export const onLinuxShell = (): boolean => '__TAURI_INTERNALS__' in window && /Linux/.test(navigator.platform) && !/Android/.test(navigator.userAgent);

let frame: string | null = null;

const builtFrame = (): string => (window as { __FORMCAD_TITLEBAR?: string }).__FORMCAD_TITLEBAR ?? 'own';

export const usesDesktopTitleBar = (): boolean => onLinuxShell() && (frame ?? builtFrame()) === 'desktop';

export async function setDesktopTitleBar(on: boolean): Promise<void> {
  if (!onLinuxShell()) return;
  const { invoke } = await import('@tauri-apps/api/core');
  frame = (await invoke<boolean>('titlebar_set', { desktop: on })) ? 'desktop' : 'own';
}

export const movesOldTitleBarChoice = (): boolean => onLinuxShell() && builtFrame() === 'unset' && stored(DESKTOP_TITLE_BAR_KEY) === '1';

const EDGES = ['North', 'South', 'East', 'West', 'NorthEast', 'NorthWest', 'SouthEast', 'SouthWest'] as const;

export class CaptionButtons {
  private readonly box = document.createElement('div');
  private readonly edges = document.createElement('div');
  private win: Promise<Win> | null = null;
  private on = false;
  private maximized = false;

  constructor(private readonly header: HTMLElement, private readonly wanted: () => boolean) {
    this.box.className = 'cv-caption';
    this.box.hidden = true;
    this.box.innerHTML =
      `<button class="cv-caption-btn" type="button" data-cap="min" title="Minimize" aria-label="Minimize">${icon('capMin', 16)}</button>` +
      `<button class="cv-caption-btn" type="button" data-cap="max" title="Maximize" aria-label="Maximize">${icon('capMax', 16)}</button>` +
      `<button class="cv-caption-btn is-close" type="button" data-cap="close" title="Close" aria-label="Close">${icon('close', 16)}</button>`;
    header.append(this.box);
    this.edges.className = 'cv-resize-edges';
    this.edges.hidden = true;
    for (const dir of EDGES) {
      const edge = document.createElement('div');
      edge.className = `cv-resize-edge is-${dir.toLowerCase()}`;
      edge.addEventListener('pointerdown', (e) => {
        if (e.button !== 0 || this.maximized) return;
        e.preventDefault();
        void this.use((w) => w.startResizeDragging(dir));
      });
      this.edges.appendChild(edge);
    }
    document.body.appendChild(this.edges);
    if (wantsOverlayTitleBar()) {
      document.documentElement.classList.add('has-overlay-titlebar');
      for (const n of [header, ...header.querySelectorAll('.cv-tb-doc, .cv-tb-app, .cv-zoom, .cv-title-tools')]) n.setAttribute('data-tauri-drag-region', '');
    }
    this.box.addEventListener('click', (e) => {
      const b = e.target instanceof Element ? e.target.closest<HTMLElement>('[data-cap]') : null;
      if (b) void this.act(b.dataset.cap ?? '');
    });
    header.addEventListener('pointerdown', (e) => {
      if (this.on && e.button === 0 && this.empty(e) && e.detail === 1) void this.use((w) => w.startDragging());
    });
    header.addEventListener('dblclick', (e) => { if (this.on && this.empty(e)) void this.act('max'); });
    window.addEventListener('resize', () => { if (this.on) void this.look(); });
    this.sync();
  }

  get active(): boolean { return this.on; }

  sync(): void {
    const want = wantsCustomTitleBar() && this.wanted();
    if (want === this.on) return;
    this.on = want;
    setHidden(this.box, !want);
    setHidden(this.edges, !want);
    setClass(document.documentElement, 'has-caption-buttons', want);
    void this.look();
  }

  private empty(e: Event): boolean {
    const n = e.target;
    return n === this.header || (n instanceof HTMLElement && (n.classList.contains('cv-menubar') || n.classList.contains('cv-zoom') || n.classList.contains('cv-title-tools')));
  }

  private async use<T>(run: (w: Win) => Promise<T>): Promise<T | undefined> {
    try {
      this.win ??= import('@tauri-apps/api/window').then((m) => m.getCurrentWindow());
      return await run(await this.win);
    } catch {
      return undefined;
    }
  }

  private async act(what: string): Promise<void> {
    if (what === 'min') await this.use((w) => w.minimize());
    else if (what === 'max') {
      await this.use((w) => w.toggleMaximize());
      await this.look();
    } else if (what === 'close') await this.use((w) => w.close());
  }

  private async look(): Promise<void> {
    const now = !!(await this.use((w) => w.isMaximized()));
    if (now === this.maximized && this.box.dataset.shown) return;
    this.maximized = now;
    setClass(this.edges, 'is-off', now);
    this.box.dataset.shown = '1';
    const b = q<HTMLElement>(this.box, '[data-cap="max"]');
    b.innerHTML = icon(now ? 'capRestore' : 'capMax', 16);
    setTitle(b, now ? 'Restore' : 'Maximize');
    b.setAttribute('aria-label', now ? 'Restore' : 'Maximize');
  }
}
