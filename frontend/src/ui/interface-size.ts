import { loadPrefs } from './prefs';
import { bootScale, setScale, syncScale } from './ui-scale';

const KEY = 'formai.uiScale';

function kept(): boolean {
  try { return localStorage.getItem(KEY) !== null; } catch { return true; }
}

export function startScale(): void {
  bootScale();
  const older = loadPrefs().uiScale;
  if (!kept() && older !== 100) void setScale(older / 100);
  else void syncScale();
}
