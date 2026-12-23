/** How freely a text may be translated: 'page' for any text on the page, 'message' for places where only the engine or the interface speaks. */
export type Trust = 'page' | 'message';

interface Pattern { parts: string[]; order: number[]; shown: string[]; weight: number; safe: boolean }

const MARK = /\{(\d+|[A-Za-z_]\w*)\}/;
const WORD = /[\p{L}\p{N}]+/gu;
const KEEP = 1000;
const LONGEST = 1200;

const words = (s: string): string[] => s.match(WORD) ?? [];

function wholeWords(parts: string[]): string[] {
  const out: string[] = [];
  parts.forEach((part, i) => {
    for (const m of part.matchAll(WORD)) {
      const opens = m.index === 0 && i > 0, ends = m.index + m[0].length === part.length && i < parts.length - 1;
      if (!opens && !ends) out.push(m[0]);
    }
  });
  return out;
}

function split(text: string): { parts: string[]; names: string[] } {
  const bits = text.split(MARK);
  return { parts: bits.filter((_b, i) => i % 2 === 0), names: bits.filter((_b, i) => i % 2 === 1) };
}

function values(p: Pattern, text: string, least = 1): string[] | null {
  const { parts } = p, last = parts[parts.length - 1];
  if (!text.startsWith(parts[0]) || !text.endsWith(last)) return null;
  const end = text.length - last.length, out: string[] = [];
  let at = parts[0].length;
  for (let i = 1; i < parts.length - 1; i++) {
    const next = text.indexOf(parts[i], at + least);
    if (next < 0 || next + parts[i].length > end) return null;
    out.push(text.slice(at, next));
    at = next + parts[i].length;
  }
  if (at + least > end) return null;
  out.push(text.slice(at, end));
  return out;
}

const tailOf = (s: string): string => s.endsWith('...') ? '...' : s.endsWith(':') ? ':' : '';

/** An option as an ordinary word. The engine marks its short form with capitals, as in eXit, moveUp and bottom Right; setup/messages.py lists the same form. */
export function optionPlain(word: string): string {
  if (/^[A-Z0-9]+$/.test(word)) return word;
  const apart = word.replace(/^([a-z]{3,}|[A-Z][a-z]{2,})(?=[A-Z][a-z]+$)/, '$1 ');
  return apart.charAt(0).toUpperCase() + apart.slice(1).toLowerCase();
}

/** The messages of one language: whole texts by key, and texts with inserted values by pattern. */
export class Book {
  private readonly exact = new Map<string, string>();
  private readonly loose = new Map<string, string>();
  private readonly pending: Array<{ words: string[]; pattern: Pattern }> = [];
  private readonly known = new Set<string>();
  private index: Map<string, Pattern[]> | null = null;
  private readonly recent: Record<Trust, Map<string, string | null>> = { page: new Map(), message: new Map() };

  /** Texts in `narrow` lists (single option words) are used only where the engine speaks. */
  add(rows: Iterable<readonly [string, string]>, narrow = false): void {
    for (const [english, shown] of rows) {
      (narrow ? this.loose : this.exact).set(english, shown);
      const { parts, names } = split(english);
      if (!names.length) continue;
      const target = split(shown), found = wholeWords(parts);
      const letters = parts.join('').replace(/[^\p{L}]/gu, '').length;
      this.pending.push({
        words: found,
        pattern: {
          parts, shown: target.parts, order: target.names.map((n) => names.indexOf(n)), weight: letters,
          safe: found.length >= 2 && letters >= 10 && found.some((w) => /^\p{Ll}{3,}$/u.test(w)),
        },
      });
    }
    this.index = null;
    this.recent.page.clear();
    this.recent.message.clear();
  }

  private build(): Map<string, Pattern[]> {
    const often = new Map<string, number>();
    for (const p of this.pending) for (const w of new Set(p.words)) often.set(w, (often.get(w) ?? 0) + 1);
    const index = new Map<string, Pattern[]>();
    for (const p of this.pending) {
      const key = p.words.reduce((best, w) => best === '' || often.get(w)! < often.get(best)! ? w : best, '');
      const list = index.get(key);
      if (list) list.push(p.pattern); else index.set(key, [p.pattern]);
    }
    this.known.clear();
    for (const k of index.keys()) this.known.add(k);
    return index;
  }

  warm(): void { this.index ??= this.build(); }

  private pattern(text: string, trust: Trust): string | undefined {
    const index = this.index ??= this.build();
    let best: Pattern | null = null, put: string[] = [];
    const tried = new Set<string>();
    const look = (word: string): void => {
      if (tried.has(word) || !this.known.has(word)) return;
      tried.add(word);
      for (const p of index.get(word)!) {
        if ((trust === 'page' && !p.safe) || (best && p.weight <= best.weight)) continue;
        const got = values(p, text) ?? (trust === 'message' ? values(p, text, 0) : null);
        if (got) { best = p; put = got; }
      }
    };
    for (const w of words(text)) look(w);
    if (trust === 'message') look('');
    if (!best) return undefined;
    const { shown, order } = best as Pattern;
    return shown.map((s, i) => i < order.length ? s + (put[order[i]] ?? '') : s).join('');
  }

  private one(text: string, trust: Trust): string | undefined {
    const plain = (s: string): string | undefined => this.exact.get(s) ?? (trust === 'message' ? this.loose.get(s) : undefined);
    const hit = plain(text);
    if (hit !== undefined) return hit;
    const tail = tailOf(text), base = tail ? text.slice(0, -tail.length) : '';
    const short = base ? plain(base) : undefined;
    if (short !== undefined) return short + tail;
    const got = this.pattern(text, trust);
    if (got !== undefined || !base) return got;
    const inner = this.pattern(base, trust);
    return inner === undefined ? undefined : inner + tail;
  }

  /** Several sentences or lines at once. On the page all of them must be known, or the text is left alone. */
  private several(text: string, trust: Trust): string | undefined {
    const bits = text.split(/(\n+|(?<=[.!?]) +(?=[\p{Lu}\p{N}"]))/u);
    if (bits.length < 3) return undefined;
    let found = 0, missed = 0;
    const out = bits.map((b, i) => {
      if (i % 2 === 1 || !b.trim()) return b;
      const got = this.one(b, trust);
      if (got === undefined) missed++; else found++;
      return got ?? b;
    });
    return found && (trust === 'message' || !missed) ? out.join('') : undefined;
  }

  find(text: string, trust: Trust): string | undefined {
    if (text.length > LONGEST) return undefined;
    const kept = this.recent[trust], old = kept.get(text);
    if (old !== undefined) return old ?? undefined;
    const got = this.one(text, trust) ?? this.several(text, trust);
    if (kept.size >= KEEP) kept.delete(kept.keys().next().value!);
    kept.set(text, got ?? null);
    return got;
  }

  has(text: string): boolean { return this.exact.has(text); }

  /**
   * A command prompt as the engine writes it, 'message or [Option/Option] <default>: typed'. Options, default and typed text stay as they are.
   * `say` translates a message and `fixed` knows whole texts, both with the older tables too. The prompt shape is tried first where options,
   * a default or a known whole message prove it; a message that only looks like one is read as a whole before that.
   */
  prompt(text: string, say: (english: string) => string, fixed: (english: string) => boolean): string | undefined {
    const shaped = (sure: boolean): string | undefined => {
      for (let end = text.indexOf(':'), n = 0; end > 0 && n < 6; end = text.indexOf(':', end + 1), n++) {
        const m = /^(.*?)( or)?( \[[^\]]*\])?( <[^>]*>)?$/s.exec(text.slice(0, end));
        if (!m?.[1] || (sure && !m[3] && !m[4] && !fixed(m[1]))) continue;
        if (!m[3] && !m[4] && end + 1 < text.length && !m[1].includes(' ') && m[1] !== 'Command') continue;
        const got = say(m[1]);
        if (got !== m[1]) return `${got}${m[2] ? ` ${say('or')}` : ''}${m[3] ?? ''}${m[4] ?? ''}${text.slice(end)}`;
      }
      return undefined;
    };
    const got = shaped(true);
    if (got !== undefined) return got;
    const whole = say(text);
    if (whole !== text) return whole;
    const at = text.indexOf(': '), rest = at > 0 && /^[A-Z0-9.-]+$| error$/.test(text.slice(0, at)) ? this.find(text.slice(at + 2), 'message') : undefined;
    return rest === undefined ? shaped(false) : text.slice(0, at + 2) + rest;
  }
}
