import { docStore } from '../ui/doc-store';
import { readSections, showIssue } from '../ui/report-issue';
import { button, buttons } from './kit';
import { bim } from './store';

const NAMED = /^(?:name|title|label|mark|number|client|project|author|user|owner|address|postcode|path|file|set|tag|description|note|text)$/i;
const DEEP = 9;

function gather(value: unknown, out: Set<string>, depth: number): void {
  if (!value || typeof value !== 'object' || depth > DEEP || out.size > 20000) return;
  if (Array.isArray(value)) { for (const v of value) gather(v, out, depth + 1); return; }
  for (const [key, v] of Object.entries(value)) {
    if (typeof v === 'string') { if (NAMED.test(key) && v.trim() && v.length < 200) out.add(v); } else gather(v, out, depth + 1);
  }
}

/** Every name the open project holds, so that none of them leaves with a review. */
export function projectNames(roots: readonly HTMLElement[]): string[] {
  const out = new Set<string>();
  const doc = docStore.current();
  for (const given of [doc?.name, doc?.path, doc?.path?.split(/[\\/]/).pop()?.replace(/\.[^.]+$/, '')]) if (given) out.add(given);
  gather([bim.sum, bim.building, bim.sheets, bim.coord, bim.review, bim.site, bim.concept, bim.systems, bim.electrical, bim.perform], out, 0);
  for (const root of roots) {
    for (const f of root.querySelectorAll<HTMLInputElement>('input[type="text"]:not([inputmode]), textarea')) if (f.value.trim()) out.add(f.value);
    for (const o of root.querySelectorAll<HTMLOptionElement>('option:not([data-fixed])')) if (o.value) out.add(o.text);
  }
  return [...out];
}

export function sendReview(subject: string, roots: () => readonly HTMLElement[]): HTMLElement {
  return buttons(button('Send a review', () => { const from = roots(); showIssue(readSections(subject, from, projectNames(from))); }));
}
