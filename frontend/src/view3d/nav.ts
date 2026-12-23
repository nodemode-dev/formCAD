import { hand } from '../canvas/hand';

export type NavAct ='orbit' | 'pan' | 'zoom';
export type NavMod = '' | 'shift' | 'ctrl' | 'alt';
export interface NavBinding { button: 0 | 1 | 2; mod: NavMod; act: NavAct }
export interface NavPreset { id: string; label: string; bindings: readonly NavBinding[] }
export interface NavKeys { shift: boolean; ctrl: boolean; alt: boolean }
export interface NavSettings { preset: string; reversed: boolean; toCursor: boolean }

const b = (button: 0 | 1 | 2, act: NavAct, mod: NavMod = ''): NavBinding => ({ button, mod, act });

export const NAV_PRESETS: readonly NavPreset[] = [
  { id: 'left-orbit', label: 'Left drag orbits, middle or right drag pans', bindings: [b(0, 'orbit'), b(0, 'pan', 'shift'), b(0, 'pan', 'ctrl'), b(1, 'pan'), b(1, 'orbit', 'shift'), b(1, 'orbit', 'ctrl'), b(2, 'pan'), b(2, 'orbit', 'shift'), b(2, 'orbit', 'ctrl')] },
  { id: 'middle-orbit-shift-pan', label: 'Middle drag orbits, Shift pans, Ctrl zooms', bindings: [b(1, 'orbit'), b(1, 'pan', 'shift'), b(1, 'zoom', 'ctrl'), b(2, 'pan')] },
  { id: 'middle-orbit-ctrl-pan', label: 'Middle drag orbits, Ctrl pans, Shift zooms', bindings: [b(1, 'orbit'), b(1, 'pan', 'ctrl'), b(1, 'zoom', 'shift'), b(2, 'pan')] },
  { id: 'middle-pan', label: 'Middle drag pans, Shift with middle drag orbits', bindings: [b(1, 'pan'), b(1, 'orbit', 'shift'), b(1, 'zoom', 'ctrl'), b(2, 'orbit', 'shift')] },
  { id: 'right-orbit', label: 'Right drag orbits, Shift pans, Ctrl zooms', bindings: [b(2, 'orbit'), b(2, 'pan', 'shift'), b(2, 'zoom', 'ctrl'), b(1, 'pan')] },
  { id: 'alt-drag', label: 'Alt with left drag orbits, Alt with middle pans, Alt with right zooms', bindings: [b(0, 'orbit', 'alt'), b(1, 'pan', 'alt'), b(2, 'zoom', 'alt'), b(1, 'pan')] },
];

export const DEFAULT_NAV: NavSettings = { preset: 'left-orbit', reversed: false, toCursor: true };

export const navPreset = (id: string): NavPreset => NAV_PRESETS.find((p) => p.id === id) ?? NAV_PRESETS[0];

export function navAct(preset: string, button: number, keys: NavKeys): NavAct | null {
  const held = [keys.shift && 'shift', keys.ctrl && 'ctrl', keys.alt && 'alt'].filter(Boolean) as NavMod[];
  if (held.length > 1) return null;
  const mod = held[0] ?? '';
  if (button === 0 && !mod && hand()) return hand();
  return navPreset(preset).bindings.find((x) => x.button === button && x.mod === mod)?.act ?? null;
}
