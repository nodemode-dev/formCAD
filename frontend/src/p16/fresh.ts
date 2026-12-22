import type { DockPanel } from '../ui/dock';
import { quietly } from '../u8/net';

type Field = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

const bodies: HTMLElement[] = [];
const lasting = new WeakSet<Element>();

const first = (s: HTMLSelectElement): string => ([...s.options].find((o) => o.defaultSelected) ?? s.options[0])?.value ?? '';

function reset(f: Field): boolean {
  if (f instanceof HTMLInputElement && f.type === 'checkbox') {
    if (f.checked === f.defaultChecked) return false;
    f.checked = f.defaultChecked;
    return true;
  }
  const v = f instanceof HTMLSelectElement ? first(f) : f.defaultValue;
  if (f.value === v) return false;
  f.value = v;
  return true;
}

export function again(f: Field): void { if (!lasting.has(f)) reset(f); }

export function watchFields(body: HTMLElement): void { bodies.push(body); }

export const watched = (p: DockPanel): DockPanel => ({ ...p, build: (body) => { watchFields(body); return p.build(body); } });

export function lasts<T extends { input: Element }>(c: T): T { lasting.add(c.input); return c; }

export function starts<T extends { input: Element }>(c: T, value: string | null = null): T {
  const f = c.input as Field;
  if (f instanceof HTMLSelectElement) for (const o of f.options) o.defaultSelected = o.value === value;
  else f.defaultValue = value ?? '';
  reset(f);
  return c;
}

export function freshFields(): void {
  const all = bodies.flatMap((b) => [...b.querySelectorAll<Field>('input, select, textarea')]).filter((f) => !lasting.has(f));
  const changed = all.filter(reset);
  quietly(() => { for (const f of changed) for (const e of ['input', 'change']) f.dispatchEvent(new Event(e, { bubbles: true })); });
  all.forEach(reset);
}
