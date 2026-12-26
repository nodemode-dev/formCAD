import { onShellMounted } from '../app';
import type { CommandLineState } from '../io/api';
import { commands } from '../ui/commands';
import { docStore } from '../ui/doc-store';
import { el, q, setClass, setText, setTitle } from '../ui/dom';
import { onLanguage, t } from '../ui/i18n';
import { icon } from '../ui/icons';
import { onView3d, view3d } from '../view3d/mount';
import { byTouch, form, onForm } from './form';
import { lookOnly, onLookOnly, setLookOnly } from './pointers';

const BUTTONS: Array<[id: string, glyph: string, label: string, title: string]> = [
  ['cancel', 'close', 'Cancel', 'Stop the command or clear the selection'],
  ['done', 'check', 'Done', 'Finish the step, like the Enter key'],
  ['undo', 'undo', 'Undo', 'Undo, or tap with two fingers'],
  ['redo', 'redo', 'Redo', 'Redo, or tap with three fingers'],
  ['view', 'cube', '3D', 'Switch between the drawing and the 3D view'],
  ['fit', 'fitView', 'Fit', 'Zoom to the whole model'],
  ['look', 'hand', 'Look', 'One finger only moves or turns the view'],
  ['panels', 'panelProps', 'Panels', 'Show or hide the panels'],
];

const press = (key: string): void => {
  const at = view3d()?.on ? view3d()?.vp?.canvas : document.querySelector<HTMLElement>('.cv-cmd-input');
  const typing = document.activeElement;
  const target = typing instanceof HTMLInputElement ? typing : at ?? document.body;
  target.dispatchEvent(new KeyboardEvent('keydown', { key, code: key, bubbles: true, cancelable: true }));
};

onShellMounted((ctx) => {
  const root = ctx.hosts.root;
  const bar = el(`<nav class="tc-bar" aria-label="${t('Touch tools')}">${BUTTONS.map(([id, glyph]) => `<button class="tc-btn" type="button" data-tc="${id}">${icon(glyph, 20)}<span class="tc-name"></span></button>`).join('')}</nav>`);
  root.appendChild(bar);
  const button = (id: string): HTMLButtonElement => q<HTMLButtonElement>(bar, `[data-tc="${id}"]`);
  const line = ctx.hosts.cmdline;

  const words = (): void => {
    for (const [id, , label, title] of BUTTONS) {
      const b = button(id);
      setText(b.querySelector('.tc-name'), t(id === 'view' && view3d()?.on ? '2D' : label));
      setTitle(b, t(title));
    }
  };
  const mark = (id: string, on: boolean): void => {
    setClass(button(id), 'is-on', on);
    if (button(id).getAttribute('aria-pressed') !== String(on)) button(id).setAttribute('aria-pressed', String(on));
  };
  const sheet = (on: boolean): void => {
    setClass(root, 'is-sheet-open', on);
    mark('panels', on);
  };
  const panels = (): void => {
    if (form() === 'tablet') commands.run('toggle-dock');
    else sheet(!root.classList.contains('is-sheet-open'));
    paint();
  };
  const paint = (): void => {
    words();
    mark('panels', form() === 'tablet' ? !root.classList.contains('is-dock-hidden') : root.classList.contains('is-sheet-open'));
    mark('look', lookOnly());
    mark('view', !!view3d()?.on);
  };

  bar.addEventListener('pointerdown', (e) => { if (document.activeElement instanceof HTMLInputElement) e.preventDefault(); });
  bar.addEventListener('click', (e) => {
    const id = (e.target as Element).closest<HTMLElement>('[data-tc]')?.dataset.tc;
    if (id === 'undo' || id === 'redo') commands.run(id);
    else if (id === 'fit') commands.run('zoom-fit');
    else if (id === 'view') { commands.run('v3-toggle'); }
    else if (id === 'look') setLookOnly(!lookOnly());
    else if (id === 'panels') panels();
    else if (id === 'cancel') press('Escape');
    else if (id === 'done') press('Enter');
  });

  const expects = (e: Event): void => {
    const d = (e as CustomEvent<{ doc: string; state: CommandLineState }>).detail;
    if (d.doc !== docStore.activeId) return;
    setClass(bar, 'is-asking', d.state.active);
    if (d.state.active && root.classList.contains('is-sheet-open')) sheet(false);
    const input = line.querySelector<HTMLInputElement>('.cv-cmd-input');
    if (!input || !byTouch()) return;
    const mode = d.state.active && (d.state.expect === 'distance' || d.state.expect === 'angle') ? 'decimal' : 'text';
    if (input.inputMode !== mode) input.inputMode = mode;
    input.autocapitalize = 'off';
  };
  document.addEventListener('formcad:command-state', expects);
  document.addEventListener('formcad:cmdline-applied', expects);
  document.addEventListener('formcad:ui', (e) => {
    const action = String((e as CustomEvent<{ action?: string }>).detail?.action ?? '');
    if (form() === 'phone' && /^(palette|panel):/.test(action)) sheet(true);
  });

  const host = ctx.hosts.stage;
  new MutationObserver(paint).observe(host, { attributes: true, attributeFilter: ['class'] });
  onView3d(paint);
  onLookOnly(paint);
  onLanguage(paint);
  onForm(() => { setClass(root, 'is-sheet-open', false); if (!byTouch()) setLookOnly(false); paint(); });
  paint();

  const vv = window.visualViewport;
  const above = (): void => {
    const hidden = byTouch() && vv ? Math.max(0, Math.round(window.innerHeight - vv.height - vv.offsetTop)) : 0;
    const want = hidden > 80 ? `${hidden}px` : '0px';
    if (root.style.getPropertyValue('--tc-keys') !== want) root.style.setProperty('--tc-keys', want);
  };
  vv?.addEventListener('resize', above);
  vv?.addEventListener('scroll', above);
});
