import { onShellMounted } from '../app';
import { drawingCanvas } from '../canvas/mount';
import { commands } from '../ui/commands';
import { docStore } from '../ui/doc-store';
import { registerInterceptor } from '../ui/dialogs/intercept';
import { el, setText } from '../ui/dom';
import { onLanguage, t } from '../ui/i18n';
import { checkRow, selectRow, sliderRow, type Row } from '../ui/panels/controls';
import { buttonRow } from '../ui/panels/pref-rows';
import { prefExtras } from '../ui/pref-extras';
import { DEFAULT_PREFS, loadPrefs, updatePrefs, type Prefs } from '../ui/prefs';
import { toast } from '../ui/toast';
import { onView3d, view3d } from './mount';
import { NAV_PRESETS, navPreset } from './nav';
import { hidOf, padsOffered, Puck } from './puck';
import '../touch/register';

const listeners = new Set<() => void>();

const puck = new Puck({
  speed: () => { const p = loadPrefs(); return { move: p.puckMove, zoom: p.puckZoom, turn: p.puckTurn, dominant: p.puckDominant }; },
  step: (s) => { const c = view3d(); if (c?.on) c.vp?.rig.drive(s); },
  button: (n) => { const c = view3d(); if (c?.on) commands.run(n === 0 ? 'v3-extents' : 'v3-home'); },
  changed: () => { for (const fn of listeners) fn(); },
});

const offered = (): boolean => hidOf() !== null || padsOffered();

async function connect(): Promise<void> {
  if (!offered()) { toast(t('This window has no interface for a 3D mouse.'), 'error'); return; }
  try {
    const found = await puck.connect();
    updatePrefs({ puckOn: true });
    if (!found) toast(t('Waiting for a 3D mouse. Move it or press one of its buttons.'));
  } catch (e) {
    toast(e instanceof Error ? e.message : t('The 3D mouse did not answer.'), 'error');
  }
}

async function disconnect(): Promise<void> {
  updatePrefs({ puckOn: false });
  await puck.stop();
}

prefExtras.navigation = (sync) => {
  const bind = <T>(row: Row<T>, read: (p: Prefs) => T): HTMLElement => { sync(() => row.set(read(loadPrefs()))); return row.el; };
  const words = (text: () => string): HTMLElement => {
    const n = el('<p class="cv-note"></p>');
    const paint = (): void => setText(n, text());
    paint();
    onLanguage(paint);
    return n;
  };
  const speed = (label: string, key: 'puckMove' | 'puckZoom' | 'puckTurn'): HTMLElement =>
    bind(sliderRow(label, 0.1, 4, 0.1, (v) => { updatePrefs({ [key]: v }); }, { def: DEFAULT_PREFS[key] }), (p) => p[key]);
  const state = el('<p class="cv-note cv-prefs-reserve" role="status"></p>');
  const link = buttonRow('3D mouse', 'Connect...', () => { void (loadPrefs().puckOn ? disconnect() : connect()); });
  const paint = (): void => {
    const on = loadPrefs().puckOn;
    setText(link.button, t(on ? 'Disconnect' : 'Connect...'));
    link.button.disabled = !offered();
    setText(state, !offered() ? t('This window has no interface for a 3D mouse.') : !on ? t('Off. Nothing is read from a 3D mouse until you connect it here.') : puck.connected ? `${t('Connected')}: ${puck.name || t('3D mouse')}` : t('Waiting for a 3D mouse. Move it or press one of its buttons.'));
  };
  listeners.add(paint);
  sync(paint);
  onLanguage(paint);
  return {
    mouse: [
      bind(selectRow('Mouse buttons in the 3D view', NAV_PRESETS.map((p) => [p.id, p.label] as const), (v) => { updatePrefs({ navPreset: v }); }), (p) => navPreset(p.navPreset).id),
      bind(checkRow('Reverse the zoom direction of the wheel', (on) => { updatePrefs({ zoomReversed: on }); }), (p) => p.zoomReversed),
      bind(checkRow('Zoom towards the cursor', (on) => { updatePrefs({ zoomToCursor: on }); }), (p) => p.zoomToCursor),
      words(() => t('A click still selects. With the view focused, the arrow keys orbit, Shift with an arrow key pans, and plus and minus zoom. The wheel settings also apply to drawings.')),
    ],
    puck: [
      link.el, state,
      speed('Pan speed', 'puckMove'), speed('Zoom speed', 'puckZoom'), speed('Orbit speed', 'puckTurn'),
      bind(checkRow('Follow only the strongest axis', (on) => { updatePrefs({ puckDominant: on }); }), (p) => p.puckDominant),
    ],
  };
};

function applyNav(): void {
  const p = loadPrefs();
  view3d()?.vp?.rig.setNav({ preset: p.navPreset, reversed: p.zoomReversed, toCursor: p.zoomToCursor });
}

for (const p of NAV_PRESETS) {
  commands.add({ id: `nav-${p.id}`, label: p.label, group: 'View', checked: () => navPreset(loadPrefs().navPreset).id === p.id, run: () => { updatePrefs({ navPreset: p.id }); } });
}
commands.add(
  { id: 'zoom-fit', label: 'Zoom to Fit', icon: 'fitView', group: 'View', enabled: () => !!docStore.current(), run: () => { const c = view3d(); if (c?.on) c.vp?.zoomExtents(true); else drawingCanvas()?.zoomExtents(); } },
  { id: 'nav-zoom-reversed', label: 'Reverse Wheel Zoom', group: 'View', checked: () => loadPrefs().zoomReversed, run: () => { updatePrefs({ zoomReversed: !loadPrefs().zoomReversed }); } },
  { id: 'nav-zoom-cursor', label: 'Zoom Towards the Cursor', group: 'View', checked: () => loadPrefs().zoomToCursor, run: () => { updatePrefs({ zoomToCursor: !loadPrefs().zoomToCursor }); } },
);
registerInterceptor(['mouse3d'], () => commands.run('settings', { section: '3D Navigation' }));

document.addEventListener('formcad:prefs-changed', applyNav);
document.addEventListener('formcad:view3d-created', () => queueMicrotask(applyNav));
onView3d(applyNav);
onShellMounted(() => { if (loadPrefs().puckOn) void puck.resume(); });

if (import.meta.env.DEV) Object.assign(window, { formcadPuck: puck });
