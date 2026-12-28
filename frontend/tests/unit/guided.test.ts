import { describe, expect, it } from 'vitest';
import type { MenuDef } from '../../src/ui/menu';
import { nextStep, placeOf } from '../../src/ui/guide/guided/words';

const MENUS: MenuDef[] = [
  { label: 'File', items: ['open', '-', { label: 'Recent', items: ['recent-1'] }] },
  { label: 'Modify', items: () => ['x:move', { label: 'Object', items: ['x:break', { label: 'Text', items: ['x:textedit'] }] }] },
];

describe('Guided', () => {
  it('names the menus that lead to a command', () => {
    expect(placeOf(MENUS, 'open')).toEqual(['File']);
    expect(placeOf(MENUS, 'x:textedit')).toEqual(['Modify', 'Object', 'Text']);
    expect(placeOf(MENUS, 'nowhere')).toEqual([]);
  });

  it('says how to answer every kind of prompt', () => {
    for (const kind of ['point', 'select', 'entity', 'number', 'text', 'keyword']) expect(nextStep(kind).length).toBeGreaterThan(10);
    expect(nextStep(undefined)).toBe(nextStep('text'));
  });
});
