import type { MaterialRow } from './api';

export type MaterialItem = { kind: 'head'; name: string } | { kind: 'row'; row: MaterialRow };

const text = (m: MaterialRow): string => `${m.name} ${m.grade ?? ''} ${m.category ?? ''}`.toLowerCase();

/** The materials that hold every typed word, under a heading for each family. */
export function materialItems(rows: MaterialRow[], find: string, heading: (category: string) => string = (c) => c): MaterialItem[] {
  const words = find.toLowerCase().split(/\s+/).filter(Boolean);
  const out: MaterialItem[] = [];
  let family: string | null = null;
  for (const row of rows) {
    const hay = `${text(row)} ${heading(row.category ?? '').toLowerCase()}`;
    if (!words.every((w) => hay.includes(w))) continue;
    const mine = row.category ?? '';
    if (mine !== family) {
      family = mine;
      if (mine) out.push({ kind: 'head', name: mine });
    }
    out.push({ kind: 'row', row });
  }
  return out;
}
