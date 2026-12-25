/** Fills a chooser only when its rows changed, and keeps it on the asked value. */
export function grabWords(sel: HTMLSelectElement, rows: Array<readonly [string, string]>, value: string): void {
  const sig = JSON.stringify(rows);
  if (sel.dataset.sig !== sig) { sel.dataset.sig = sig; sel.replaceChildren(...rows.map(([v, name]) => new Option(name, v))); }
  if (sel.value !== value) sel.value = value;
}
