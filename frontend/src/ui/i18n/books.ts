import type { Book } from './match';

type Rows = Record<string, string>;
type Part = () => Promise<{ default: Rows }>;

export type Group = 'ui' | 'options' | 'prompts' | 'common' | 'rest';
export const FIRST: readonly Group[] = ['ui', 'options', 'prompts'];
export const LATER: readonly Group[] = ['common', 'rest'];

const PIECE = 1000;
const LISTS = import.meta.glob<{ default: Rows }>('./messages/*.ts');
const TABLES = import.meta.glob<{ default: Rows }>('./messages/*/*.ts');

const table = (code: string, group: Group): Part | undefined => TABLES[`./messages/${code}/${group}.ts`];

export const hasBook = (codes: readonly string[]): boolean => codes.some((c) => [...FIRST, ...LATER].some((g) => table(c, g)));

/** Puts the texts of some groups into the book. Later codes win, so a region comes after its parent. A group that no table has is not loaded at all. `rest` is waited for between pieces, so that a large group does not hold up the page. */
export async function fill(book: Book, codes: readonly string[], groups: readonly Group[], rest?: () => Promise<void>): Promise<void> {
  await Promise.all(groups.map(async (group) => {
    const parts = codes.map((c) => table(c, group)).filter((p) => p !== undefined);
    const list = LISTS[`./messages/${group}.ts`];
    if (!parts.length || !list) return;
    const [english, ...shown] = await Promise.all([list(), ...parts.map((p) => p())]);
    const all: Rows = Object.assign({}, ...shown.map((s) => s.default));
    const pairs = Object.entries(all).flatMap(([key, text]): Array<[string, string]> => english.default[key] && text ? [[english.default[key], text]] : []);
    for (let i = 0; i < pairs.length; i += PIECE) {
      if (rest) await rest();
      book.add(pairs.slice(i, i + PIECE), group === 'options');
    }
  }));
}
