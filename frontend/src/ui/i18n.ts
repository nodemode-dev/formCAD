import { loadPrefs } from './prefs';
import { FIRST, LATER, fill, hasBook } from './i18n/books';
import { Book, optionPlain, type Trust } from './i18n/match';
import { LANG_NAMES, LANG_PARENT, RTL_LANGS, isLang as isLangCode, type Lang } from './i18n/langs';

export type { Lang } from './i18n/langs';

type Table = Record<string, string>;

type Rows = Promise<{ default: Record<number, string> }>;

async function rows(...parts: Rows[]): Promise<Table> {
  const [{ KEYS }, ...loaded] = await Promise.all([import('./i18n/keys'), ...parts]);
  const table: Table = {};
  for (const part of loaded) {
    for (const [index, text] of Object.entries(part.default)) {
      const key = KEYS[Number(index)];
      if (key !== undefined && text) table[key] = text;
    }
  }
  return table;
}

const LOADERS: Record<Lang, () => Promise<Table>> = {
  'es': () => rows(import('./i18n/tables/es.a'), import('./i18n/tables/es.b'), import('./i18n/tables/es.c'), import('./i18n/tables/es.d')),
  'es-MX': () => rows(import('./i18n/tables/es-MX.a'), import('./i18n/tables/es-MX.b'), import('./i18n/tables/es-MX.c'), import('./i18n/tables/es-MX.d')),
  'pt-BR': () => rows(import('./i18n/tables/pt-BR.a'), import('./i18n/tables/pt-BR.b'), import('./i18n/tables/pt-BR.c'), import('./i18n/tables/pt-BR.d')),
  'fr': () => rows(import('./i18n/tables/fr.a'), import('./i18n/tables/fr.b'), import('./i18n/tables/fr.c'), import('./i18n/tables/fr.d')),
  'fr-CA': () => rows(import('./i18n/tables/fr-CA.a'), import('./i18n/tables/fr-CA.b'), import('./i18n/tables/fr-CA.c'), import('./i18n/tables/fr-CA.d')),
  'de': () => rows(import('./i18n/tables/de.a'), import('./i18n/tables/de.b'), import('./i18n/tables/de.c'), import('./i18n/tables/de.d')),
  'it': () => rows(import('./i18n/tables/it.a'), import('./i18n/tables/it.b'), import('./i18n/tables/it.c'), import('./i18n/tables/it.d')),
  'nl': () => rows(import('./i18n/tables/nl.a'), import('./i18n/tables/nl.b'), import('./i18n/tables/nl.c'), import('./i18n/tables/nl.d')),
  'da': () => rows(import('./i18n/tables/da.a'), import('./i18n/tables/da.b'), import('./i18n/tables/da.c'), import('./i18n/tables/da.d')),
  'fi': () => rows(import('./i18n/tables/fi.a'), import('./i18n/tables/fi.b'), import('./i18n/tables/fi.c'), import('./i18n/tables/fi.d')),
  'nb': () => rows(import('./i18n/tables/nb.a'), import('./i18n/tables/nb.b'), import('./i18n/tables/nb.c'), import('./i18n/tables/nb.d')),
  'sv': () => rows(import('./i18n/tables/sv.a'), import('./i18n/tables/sv.b'), import('./i18n/tables/sv.c'), import('./i18n/tables/sv.d')),
  'ru': () => rows(import('./i18n/tables/ru.a'), import('./i18n/tables/ru.b'), import('./i18n/tables/ru.c'), import('./i18n/tables/ru.d')),
  'pl': () => rows(import('./i18n/tables/pl.a'), import('./i18n/tables/pl.b'), import('./i18n/tables/pl.c'), import('./i18n/tables/pl.d')),
  'cs': () => rows(import('./i18n/tables/cs.a'), import('./i18n/tables/cs.b'), import('./i18n/tables/cs.c'), import('./i18n/tables/cs.d')),
  'hu': () => rows(import('./i18n/tables/hu.a'), import('./i18n/tables/hu.b'), import('./i18n/tables/hu.c'), import('./i18n/tables/hu.d')),
  'uk': () => rows(import('./i18n/tables/uk.a'), import('./i18n/tables/uk.b'), import('./i18n/tables/uk.c'), import('./i18n/tables/uk.d')),
  'tr': () => rows(import('./i18n/tables/tr.a'), import('./i18n/tables/tr.b'), import('./i18n/tables/tr.c'), import('./i18n/tables/tr.d')),
  'el': () => rows(import('./i18n/tables/el.a'), import('./i18n/tables/el.b'), import('./i18n/tables/el.c'), import('./i18n/tables/el.d')),
  'sr-Latn': () => rows(import('./i18n/tables/sr-Latn.a'), import('./i18n/tables/sr-Latn.b'), import('./i18n/tables/sr-Latn.c'), import('./i18n/tables/sr-Latn.d')),
  'zh-CN': () => rows(import('./i18n/tables/zh-CN.a'), import('./i18n/tables/zh-CN.b'), import('./i18n/tables/zh-CN.c'), import('./i18n/tables/zh-CN.d')),
  'zh-TW': () => rows(import('./i18n/tables/zh-TW.a'), import('./i18n/tables/zh-TW.b'), import('./i18n/tables/zh-TW.c'), import('./i18n/tables/zh-TW.d')),
  'ja': () => rows(import('./i18n/tables/ja.a'), import('./i18n/tables/ja.b'), import('./i18n/tables/ja.c'), import('./i18n/tables/ja.d')),
  'ko': () => rows(import('./i18n/tables/ko.a'), import('./i18n/tables/ko.b'), import('./i18n/tables/ko.c'), import('./i18n/tables/ko.d')),
  'id': () => rows(import('./i18n/tables/id.a'), import('./i18n/tables/id.b'), import('./i18n/tables/id.c'), import('./i18n/tables/id.d')),
  'th': () => rows(import('./i18n/tables/th.a'), import('./i18n/tables/th.b'), import('./i18n/tables/th.c'), import('./i18n/tables/th.d')),
  'vi': () => rows(import('./i18n/tables/vi.a'), import('./i18n/tables/vi.b'), import('./i18n/tables/vi.c'), import('./i18n/tables/vi.d')),
  'ar': () => rows(import('./i18n/tables/ar.a'), import('./i18n/tables/ar.b'), import('./i18n/tables/ar.c'), import('./i18n/tables/ar.d')),
  'hi': () => rows(import('./i18n/tables/hi.a'), import('./i18n/tables/hi.b'), import('./i18n/tables/hi.c'), import('./i18n/tables/hi.d')),
};
const MORE = import.meta.glob<{ default: Record<number, string> }>('./i18n/tables/*.e.ts');
const tables = new Map<Lang, Table>([['en', {}]]);

const saved = loadPrefs().language;
let current: Lang = 'en';
let wanted: Lang = saved;
const listeners = new Set<() => void>();

export const languages = (): ReadonlyArray<readonly [Lang, string]> => LANG_NAMES;
export const language = (): Lang => current;
export const isLang = isLangCode;

async function load(l: Lang): Promise<void> {
  for (const code of [LANG_PARENT[l], l]) {
    if (!code || tables.has(code) || code === 'en') continue;
    const loader = LOADERS[code];
    if (!loader) throw new Error(`no table for ${code}`);
    const more = MORE[`./i18n/tables/${code}.e.ts`];
    const [table, extra] = await Promise.all([loader(), more ? rows(more()) : {}]);
    tables.set(code, { ...table, ...extra });
  }
  const codes = codesOf(l);
  if (l === 'en' || books.has(l) || !hasBook(codes)) return;
  const book = new Book();
  await fill(book, codes, FIRST);
  books.set(l, book);
}

const books = new Map<Lang, Book>();
const complete = new Set<Lang>();
const codesOf = (l: Lang): Lang[] => [LANG_PARENT[l], l].filter((c): c is Lang => !!c);
const whenIdle = (fn: () => void): void => { if (typeof requestIdleCallback === 'function') requestIdleCallback(fn, { timeout: 4000 }); else setTimeout(fn, 300); };

/** The refusals and reports come after the start, when the page has nothing else to do. */
function loadLater(l: Lang): void {
  const book = books.get(l);
  if (!book || complete.has(l)) return;
  complete.add(l);
  whenIdle(() => {
    fill(book, codesOf(l), LATER, () => new Promise((done) => whenIdle(done))).then(() => whenIdle(() => {
      book.warm();
      if (current !== l) return;
      for (const fn of messageListeners) fn();
      translatePage();
    }), () => complete.delete(l));
  });
}

const messageListeners = new Set<() => void>();
/** Called when the language changes and when the later part of its messages has come. */
export function onMessages(fn: () => void): void { messageListeners.add(fn); listeners.add(fn); }

const inBook = (text: string, trust: Trust): string | undefined => books.get(current)?.find(text, trust);

/** A text of the engine: a refusal, a report, a label. Only for places where no text of the person can stand. */
export function message(english: string): string {
  if (current === 'en' || !english) return english;
  const known = t(english);
  return known !== english ? known : inBook(english, 'message') ?? english;
}

/** A command prompt or a line of the command history. Options, defaults and what was typed stay as they are. */
export function promptText(english: string): string {
  if (current === 'en' || !english) return english;
  const book = books.get(current);
  return book ? book.prompt(english, message, (s) => book.has(s) || inTables(s)) ?? english : t(english);
}

const inTables = (s: string): boolean => codesOf(current).some((c) => tables.get(c)?.[s] !== undefined);

/** What an option word of a prompt means, or nothing when the word is not known. The word to type stays English. */
export function optionMeaning(word: string): string {
  if (current === 'en') return '';
  const plain = optionPlain(word), shown = message(plain);
  return shown === plain || shown.toLowerCase() === word.toLowerCase() ? '' : shown;
}

export function t(english: string): string {
  if (current === 'en') return english;
  const tail = english.endsWith('...') ? '...' : english.endsWith(':') && !english.endsWith('::') ? ':' : '';
  const base = tail ? english.slice(0, -tail.length) : english;
  const parent = LANG_PARENT[current];
  const look = (k: string): string | undefined => tables.get(current)?.[k] ?? (parent ? tables.get(parent)?.[k] : undefined);
  const found = look(base) ?? (tail ? look(english) : undefined);
  if (found === undefined) return inBook(english, 'page') ?? english;
  return tail && look(base) !== undefined ? `${found}${tail}` : found;
}

export function tn(n: number, one: string, other: string): string {
  const lang = current;
  let cat: Intl.LDMLPluralRule = n === 1 ? 'one' : 'other';
  try { if (lang !== 'en') cat = new Intl.PluralRules(lang).select(n); } catch { cat = n === 1 ? 'one' : 'other'; }
  const hit = (key: string): string | undefined => { const f = t(key); return f === key ? undefined : f; };
  const form = lang === 'en' ? (n === 1 ? one : other) : hit(`${other}#${cat}`) ?? hit(cat === 'one' ? one : other) ?? hit(other) ?? (n === 1 ? one : other);
  let shown = String(n);
  try { shown = new Intl.NumberFormat(lang === 'en' ? 'en' : lang).format(n); } catch { shown = String(n); }
  return form.replace('{n}', shown);
}

let back: Map<string, string> | null = null;

function reverse(l: Lang): Map<string, string> | null {
  if (l === 'en') return null;
  const m = new Map<string, string>();
  for (const code of [LANG_PARENT[l], l]) {
    const table = code ? tables.get(code) : undefined;
    if (table) for (const [en, shown] of Object.entries(table)) if (!en.startsWith('struct.')) m.set(shown, en);
  }
  return m;
}

const backOf = (s: string): string | undefined => {
  if (!back) return undefined;
  const hit = back.get(s);
  if (hit !== undefined) return hit;
  const tail = s.endsWith('...') ? '...' : s.endsWith(':') ? ':' : '';
  const base = tail ? back.get(s.slice(0, -tail.length)) : undefined;
  return base === undefined ? undefined : base + tail;
};

export async function setLanguage(l: Lang): Promise<void> {
  wanted = l;
  try { await load(l); } catch { return; }
  if (wanted !== l || l === current) return;
  const was = current;
  current = l;
  document.documentElement.lang = l;
  document.documentElement.dir = RTL_LANGS.has(l) ? 'rtl' : 'ltr';
  for (const fn of listeners) fn();
  back = reverse(was);
  translatePage();
  back = null;
  loadLater(l);
}

export async function startLanguage(): Promise<void> {
  if (saved === 'en') return;
  try { await load(saved); } catch { return; }
  if (wanted !== saved) return;
  current = saved;
  document.documentElement.lang = saved;
  document.documentElement.dir = RTL_LANGS.has(saved) ? 'rtl' : 'ltr';
  loadLater(saved);
}

export function onLanguage(fn: () => void): () => void {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}

const ATTRS = ['title', 'aria-label', 'placeholder'] as const;
const SKIP = 'textarea, input, script, style, canvas, [contenteditable], [data-no-i18n], [translate="no"], .cv-tab-name, .cv-tb-doc, .cv-cmd-bar, .cv-cmd-history, .cv-cmd-pop-body, .cv-dyn,.cv-layer-name, .cv-home-name, .cv-st-layer-name, .dx-name, .rg-name, .lp-combo-name, .lm-lt-name, .cv-sv-name, .bim-prop-name, .p11-comments, .bim-topic-comments, .bim-topic-title, .bim-topic-desc, .bim-node-name, .lm-name, .lm-c-description > span, .ss-title, .cv-hf-name, .al-start-name, .lp-name, .cv-home-open-name, .lm-filter-name, .cv-list-name, .op-name, .gp-rname, .pp-chip-t, .ft-dock-tab-title, .cv-cmd-ac-text';
/** Places that hold only what the engine says, and rows that mostly hold names given by people. */
const SPOKEN = '.cv-toast-text, .cv-st-hint, .cv-cmd-ac-label';
const NAMES = '.u8-row-name, .bim-name, .ec-row-name, .dw-row-name, .ap-name';
const LONGEST = 1200;
const say = (e: Element | null, s: string): string => books.has(current) && e?.closest(SPOKEN) ? promptText(s) : t(s);
/** A row of names keeps a short text as it is: 'Wall' can be the name of a body there. Choices that are their own value and table cells take short texts from the older tables only. */
function isName(n: Text, s: string): boolean {
  const e = n.parentElement;
  if (!e || s.split(/\s+/, 4).length > 3) return false;
  if (e.closest(NAMES)) return true;
  const data = e instanceof HTMLOptionElement ? e.value === s : !!e.closest('td, [role="cell"], [role="gridcell"]');
  return data && books.has(current) && !inTables(s);
}
const textEn = new WeakMap<Text, { en: string; shown: string }>();
const attrEn = new WeakMap<Element, Map<string, { en: string; shown: string }>>();
let observer: MutationObserver | null = null;

const skipped = (n: Node | null): boolean => {
  const e = n instanceof Element ? n : n?.parentElement ?? null;
  return !e || !!e.closest(SKIP);
};

function translateText(node: Text): void {
  const raw = node.data, rec = textEn.get(node);
  if (rec && raw === rec.shown) {
    const bare = rec.en.trim(), next = rec.en.replace(bare, () => say(node.parentElement, bare));
    if (next !== raw) { rec.shown = next; node.data = next; }
    if (current === 'en' || next === rec.en) textEn.delete(node);
    return;
  }
  const trimmed = raw.trim();
  const source = trimmed ? backOf(trimmed) : undefined;
  if (source !== undefined && !skipped(node) && !isName(node, trimmed)) {
    const en = raw.replace(trimmed, source), next = raw.replace(trimmed, t(source));
    if (next === en) textEn.delete(node); else textEn.set(node, { en, shown: next });
    node.data = next;
    return;
  }
  const shown = !trimmed || trimmed.length > LONGEST ? trimmed : say(node.parentElement, trimmed);
  if (shown === trimmed || skipped(node) || isName(node, trimmed)) { if (rec) textEn.delete(node); return; }
  const next = raw.replace(trimmed, () => shown);
  textEn.set(node, { en: raw, shown: next });
  node.data = next;
}

const SKIP_ATTR = SKIP.replace('textarea, input, ', '');
const skippedAttr = (e: Element): boolean => !!e.closest(SKIP_ATTR);

function translateAttrs(node: Element): void {
  for (const a of ATTRS) {
    const v = node.getAttribute(a);
    if (v === null) continue;
    let recs = attrEn.get(node);
    const rec = recs?.get(a);
    if (rec && v === rec.shown) {
      const next = say(node, rec.en);
      if (next !== v) { rec.shown = next; node.setAttribute(a, next); }
      continue;
    }
    const source = backOf(v);
    if (source !== undefined && !skippedAttr(node)) {
      const next = t(source);
      if (next === source) recs?.delete(a);
      else { if (!recs) { recs = new Map(); attrEn.set(node, recs); } recs.set(a, { en: source, shown: next }); }
      node.setAttribute(a, next);
      continue;
    }
    const next = say(node, v);
    if (next === v || skippedAttr(node)) { recs?.delete(a); continue; }
    if (!recs) { recs = new Map(); attrEn.set(node, recs); }
    recs.set(a, { en: v, shown: next });
    node.setAttribute(a, next);
  }
}

function walk(root: Node): void {
  if (root instanceof Text) { translateText(root); return; }
  if (!(root instanceof Element)) return;
  if (root.closest(SKIP)) { if (root.matches('input, textarea')) translateAttrs(root); return; }
  translateAttrs(root);
  const it = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
    acceptNode: (n) => {
      if (!(n instanceof Element) || !n.matches(SKIP)) return NodeFilter.FILTER_ACCEPT;
      if (n.matches('input, textarea')) translateAttrs(n);
      return NodeFilter.FILTER_REJECT;
    },
  });
  for (let n = it.nextNode(); n; n = it.nextNode()) {
    if (n instanceof Text) translateText(n);
    else if (n instanceof Element) translateAttrs(n);
  }
}

const WATCH = { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: [...ATTRS] };

function translatePage(): void {
  if (typeof document === 'undefined') return;
  observer?.disconnect();
  walk(document.body);
  observer?.observe(document.body, WATCH);
}

export function startPageTranslator(): void {
  if (observer || typeof MutationObserver === 'undefined') return;
  observer = new MutationObserver((records) => {
    if (current === 'en') return;
    observer?.disconnect();
    for (const r of records) {
      if (r.type === 'childList') r.addedNodes.forEach((n) => walk(n));
      else if (r.type === 'characterData' && r.target instanceof Text) translateText(r.target);
      else if (r.type === 'attributes' && r.target instanceof Element) translateAttrs(r.target);
    }
    observer?.observe(document.body, WATCH);
  });
  translatePage();
}
