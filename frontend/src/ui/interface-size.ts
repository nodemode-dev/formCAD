import { onShellMounted } from '../app';
import { commands } from './commands';
import { loadPrefs } from './prefs';
import { bootScale, scaleChord, setScale, syncScale, zoomIn, zoomOut, zoomReset } from './ui-scale';

const KEY = 'formai.uiScale';

function kept(): boolean {
  try { return localStorage.getItem(KEY) !== null; } catch { return true; }
}

export function startScale(): void {
  bootScale();
  const older = loadPrefs().uiScale;
  if (!kept() && older !== 100) void setScale(older / 100);
  else void syncScale();
  window.addEventListener('keydown', (e) => { if (!e.defaultPrevented && scaleChord(e)) e.preventDefault(); }, true);
}

onShellMounted(() => {
  commands.add(
    { id: 'ui-zoom-in', label: 'Zoom In', keys: ['Mod+='], group: 'View', description: 'Make the whole interface larger, up to 200 %.', run: () => { void zoomIn(); } },
    { id: 'ui-zoom-out', label: 'Zoom Out', keys: ['Mod+-'], group: 'View', description: 'Make the whole interface smaller, down to 50 %.', run: () => { void zoomOut(); } },
    { id: 'ui-zoom-reset', label: 'Actual Size', keys: ['Mod+0'], group: 'View', description: 'Show the interface at 100 %.', run: () => { void zoomReset(); } },
  );
});
