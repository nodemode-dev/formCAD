import type { MenuDef, MenuItem } from '../../menu';

export type GuidedMode = 'off' | 'new' | 'expert';

export const GUIDED_MODES: ReadonlyArray<readonly [GuidedMode, string]> = [['off', 'Off'], ['new', 'New to CAD'], ['expert', 'I know CAD']];

export interface Region { at: string; title: string; text: string }

/** The parts of the window in the order a person meets them. What is not on the screen is left out. */
export const REGIONS: readonly Region[] = [
  { at: '.cv-menubar', title: 'Menus', text: 'Everything FormCAD can do is in these menus, sorted by kind of work.' },
  { at: '.cv-ts:not([hidden]), .cv-rail', title: 'Tools', text: 'The tools you need most. They change with the kind of document. The name under a group opens the rest of it.' },
  { at: '.cv-stage', title: 'Drawing area', text: 'Here you draw. Turn the wheel to zoom, hold the wheel down and move to shift the view.' },
  { at: '.cv-cmd', title: 'Command line', text: 'It says what the running command wants next. You can also type commands and sizes here.' },
  { at: '.cv-dock', title: 'Panels', text: 'Layers, properties and lists of what is in the document. Click a heading to open or fold it.' },
  { at: '.cv-status', title: 'Status bar', text: 'Switches for snap, grid and straight lines, and the units of the drawing.' },
];

const NEXT: Readonly<Record<string, string>> = {
  point: 'Click a place in the drawing, or type x,y and press Enter.',
  select: 'Click the objects you want, then press Enter.',
  entity: 'Click one object in the drawing.',
  number: 'Type a number and press Enter, or click to show the size.',
  text: 'Type it and press Enter.',
  keyword: 'Click one of the choices in the command line, or type its capital letters.',
};

/** What a person does to answer a prompt of this kind. */
export const nextStep = (kind: string | undefined): string => NEXT[kind ?? ''] ?? NEXT.text;

/** The menu names that lead to a command, or nothing when no menu holds it. */
export function placeOf(menus: readonly MenuDef[], id: string): string[] {
  const walk = (items: readonly MenuItem[]): string[] | null => {
    for (const i of items) {
      if (i === id) return [];
      if (typeof i !== 'object') continue;
      const below = walk(i.items);
      if (below) return [i.label, ...below];
    }
    return null;
  };
  for (const m of menus) {
    const below = walk(typeof m.items === 'function' ? m.items() : m.items);
    if (below) return [m.label, ...below];
  }
  return [];
}
