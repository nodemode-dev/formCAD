const FREE: Promise<boolean> = Promise.resolve(true);
let now = FREE;

/** What is typed waits while the window moves into or out of a sketch, so that it lands where the person sees it. False when the move failed. */
export const entered = (): Promise<boolean> => now;

export function entering(work: () => Promise<boolean>): Promise<boolean> {
  const mine = now.then(work).catch(() => false);
  now = mine;
  void mine.then(() => { if (now === mine) now = FREE; });
  return mine;
}
