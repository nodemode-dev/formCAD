import { plain } from './ask';

/** The words of a language that say what somebody wants to do, each with its English one. */
export interface Tongue { forms: ReadonlyMap<string, string>; most: number; run: boolean }

const FILES = import.meta.glob<{ default: string }>('./ask-words/*.ts');
const RUN = /[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0e00-\u0e7f]/;
const AMOUNT = /^\d+(mm|cm|m)?$/;

export function learnTongue(rows: string): Tongue {
  const forms = new Map<string, string>(), run = RUN.test(rows);
  for (const row of rows.split('\n')) {
    const at = row.indexOf('=');
    if (at > 0) for (const f of row.slice(at + 1).split(',')) { const k = run ? plain(f).replace(/ /g, '') : plain(f); if (k && !forms.has(k)) forms.set(k, row.slice(0, at)); }
  }
  return { forms, most: Math.max(1, ...[...forms.keys()].map((k) => k.split(' ').length)), run };
}

export async function loadTongue(code: string, parent = ''): Promise<Tongue | null> {
  const file = FILES[`./ask-words/${code}.ts`] ?? FILES[`./ask-words/${parent}.ts`];
  return file ? learnTongue((await file()).default) : null;
}

/** How many letters two words share from the start. */
const shared = (a: string, b: string): number => { let n = 0; while (n < a.length && a[n] === b[n]) n += 1; return n; };

/** A known word that this one begins or ends with, or that differs from it only at the end: endings and joined words. */
function within(t: Tongue, word: string): string {
  let head = '', tail = '', near = '';
  for (const f of t.forms.keys()) {
    const same = shared(f, word);
    if (same >= 5 && same > shared(near, word) && f.length - same <= 3 && word.length - same <= 3) near = f;
    if (f.length < 3 || f.includes(' ')) continue;
    if (f.length > head.length && word.startsWith(f) && word.length - f.length <= (f.length < 4 ? 2 : f.length < 6 ? 3 : 5)) head = f;
    if (f.length >= 4 && f.length > tail.length && word.length > f.length && word.endsWith(f)) tail = f;
  }
  return [head || near, tail === head ? '' : tail].filter(Boolean).map((f) => t.forms.get(f)).join(' ');
}

/** What was said, word for word in English as far as it is known, with its numbers. Text without spaces is read by its longest known words. */
export function inEnglish(t: Tongue, said: string): string {
  const out: string[] = [];
  if (t.run) {
    const s = plain(said).replace(/ /g, '');
    for (let i = 0; i < s.length;) {
      let n = Math.min(14, s.length - i);
      while (n > 0 && !t.forms.has(s.slice(i, i + n))) n -= 1;
      if (n) out.push(t.forms.get(s.slice(i, i + n)) ?? '');
      i += Math.max(1, n);
    }
    return out.join(' ');
  }
  const w = plain(said).split(' ');
  for (let i = 0; i < w.length;) {
    let n = Math.min(t.most, w.length - i);
    while (n > 0 && !t.forms.has(w.slice(i, i + n).join(' '))) n -= 1;
    const word = n ? t.forms.get(w.slice(i, i + n).join(' ')) ?? '' : AMOUNT.test(w[i]) ? w[i] : within(t, w[i]);
    if (word) out.push(word);
    i += Math.max(1, n);
  }
  return out.join(' ');
}
