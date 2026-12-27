import { setClass, store, stored } from '../ui/dom';
import { section as plain } from '../u8/ui';

const KEY = 'formCAD.takeoffFolds';

export interface Fold { root: HTMLElement; body: HTMLElement; head: HTMLElement; open(): void; first(on: boolean): void }

function kept(): Record<string, boolean> {
  try { const v: unknown = JSON.parse(stored(KEY) ?? '{}'); return v && typeof v === 'object' ? v as Record<string, boolean> : {}; } catch { return {}; }
}

/** A part of the takeoff panel that folds. What a person folded or opened stays so; until then `first` says how it stands. */
export function section(title: string, open = false): Fold {
  const s = plain(title);
  let now = kept()[title] ?? open;
  s.root.classList.add('take-sec');
  s.head.tabIndex = 0;
  s.head.setAttribute('role', 'button');
  const put = (on: boolean): void => { now = on; setClass(s.root, 'is-folded', !on); s.head.setAttribute('aria-expanded', String(on)); };
  const flip = (): void => { put(!now); store(KEY, JSON.stringify({ ...kept(), [title]: now })); };
  s.head.addEventListener('click', flip);
  s.head.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); flip(); } });
  put(now);
  return { ...s, open: () => { if (!now) put(true); }, first: (on) => { if (kept()[title] === undefined && on !== now) put(on); } };
}
