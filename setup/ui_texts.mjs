import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const SRC = path.join(ROOT, 'frontend', 'src');
const I18N = path.join(SRC, 'ui', 'i18n');
const { parseSync } = await import(pathToFileURL(createRequire(path.join(ROOT, 'frontend', 'package.json')).resolve('rolldown/utils')).href);

const NOT_SHOWN = /^(querySelector|querySelectorAll|closest|matches|q|addEventListener|removeEventListener|dispatchEvent|getAttribute|hasAttribute|removeAttribute|getElementById|createElement|createElementNS|import|require|RegExp|test|match|replace|replaceAll|split|startsWith|endsWith|includes|indexOf|lastIndexOf|join|icon|setStyleVar|getPropertyValue|setProperty|setClass|toggle|add|remove|contains|store|stored|getItem|setItem|removeItem|call|fetch|send|log|warn|error|debug|now|get|has|delete|localeCompare|getContext|observe|encodeURIComponent|parse|CustomEvent|Event|KeyboardEvent|setHeader|append_url)$/;
const SHOWN = /^(t|tn|tt|toast|tellNotes|tell|say|told|flash|flashError|setText|setTitle|hint|note|notice|ask|confirm|alert|label|title|message|Dialog|super)$/;
const DROP_PROPS = /^(id|kind|type|cls|className|class|icon|key|route|path|method|url|href|group|mode|event|font|fontFamily|color|colour|fill|stroke|background|transform|transition|animation|gridTemplateColumns|width|height|display|position|inset|padding|margin|cursor|accept|mime|pattern|format|code|selector|tag|op|field|unit|units|d|dataset|value)$/;
const SHOWN_PROPS = /^(label|title|text|hint|why|note|description|desc|help|tip|placeholder|message|name|heading|caption|empty|question|body|sub|detail|ariaLabel|textContent|innerText|meta|summary|intro|about)$/;
const SHOWN_ATTRS = ['title', 'aria-label', 'placeholder', 'alt', 'data-tip', 'label'];

function files(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) return p === I18N ? [] : files(p);
    return /\.ts$/.test(e.name) && !/\.d\.ts$|dev-hooks\.ts$/.test(e.name) ? [p] : [];
  }).sort();
}

const entity = (s) => s.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&nbsp;/g, ' ').replace(/&middot;/g, '·');
const tidy = (s) => entity(s).replace(/\s+/g, ' ').trim();

const GAP = '\u0000';
const number = (s) => { let n = 0; return s.replace(/\u0000+/g, () => `{${++n}}`); };

function wordy(s, sure) {
  const bare = s.replace(/\u0000/g, ' ').replace(/\{[A-Za-z0-9]+\}/g, ' ');
  if (!/[A-Za-z]{2}/.test(bare) || s.length > 1200) return false;
  if (/^(https?:|\/|\.|#|--|data:|var\(|calc\(|rgba?\(|M ?-?\d|[a-z]+:\/\/)/.test(bare.trim())) return false;
  if (/[{}<>]|=>|\batan\(|&&|\|\||\w=\S|;\S|\$\{|\bvar\(|\w\(\w*\)\.|__/.test(bare)) return false;
  if (/^[a-z]+[A-Z]\w*$|^\(?prefers-|dppx|^[\w-]+\.(png|jpg|svg|pdf|dxf|json|csv|txt|html)$/.test(bare.trim())) return false;
  if (!/[A-Za-z]/.test(bare.replace(/\b(mm[23²³]?|cm|m|px|dpi|ms|min|kg|deg|rad|ha|l|s|h|d|x|y|z|rz|to|by|of|R|K|BA|BD|MB|KB|kN|MPa)\b|\/m\b|\/s\b/g, ''))) return false;
  if (/:\/\/|^[A-Z][a-z]+[A-Z]\w*Error$|^\w+Error$/.test(bare.trim())) return false;
  if (sure) return true;
  const words = bare.match(/[A-Za-z][A-Za-z'’-]*/g) ?? [];
  if (/^[A-Z][a-z]+$/.test(s)) return !/^(Enter|Escape|Tab|Shift|Control|Alt|Meta|Delete|Backspace|Insert|Home|End|Space|Clear|Arrow|Boolean|Number|String|Object|Accept)$/.test(s);
  if (/^[\w./:-]+$/.test(bare.trim())) return false;
  if (/\b\d*(px|em|rem|fr|ms)\b|\bcv-|\bu\d+-|\bp\d+[a-z]?-|\bis-/.test(bare)) return false;
  if (/^[A-Z][A-Za-z]*([ -][A-Za-z0-9(\u0000][\w()/.+-]*)+(\.\.\.|:|\.)?$|^[A-Z][a-z]+(\.\.\.|:|\.)$/.test(s)) return !/^(Bearer|Microsoft|Segoe|Helvetica|Arial|Noto|SF|Content|X|Grok|Claude) ?/.test(s);
  return words.length >= 2 && /^[A-Z"'\u0000\d(]/.test(s) && words.some((w) => /^[a-z]{2,}$/.test(w));
}

function htmlTexts(s) {
  const out = [];
  const attr = new RegExp(`\\b(${SHOWN_ATTRS.join('|')})="([^"]*)"`, 'g');
  for (const m of s.matchAll(attr)) out.push(m[2]);
  const bare = s.replace(/<(style|script|svg)\b[\s\S]*?<\/\1>/g, '<x>').replace(/<!--[\s\S]*?-->/g, '');
  for (const m of bare.replace(/^[^<]*(?=<)/, '').matchAll(/>([^<>]+)(?=<|$)/g)) out.push(m[1]);
  const lead = /^[^<>]+(?=<\w)/.exec(bare);
  if (lead) out.push(lead[0]);
  return out;
}

const nameOf = (e) => e.type === 'Identifier' ? e.name : e.type === 'MemberExpression' && !e.computed ? e.property.name ?? '' : e.type === 'Super' ? 'super' : '';
const text = (n) => n?.type === 'Literal' && typeof n.value === 'string' ? n.value : null;
const plus = (n) => n.type === 'BinaryExpression' && n.operator === '+';
const THROUGH = new Set(['ParenthesizedExpression', 'TSAsExpression', 'TSSatisfiesExpression', 'TSNonNullExpression', 'ArrayExpression']);
const NOWHERE = new Set(['ImportDeclaration', 'ExportNamedDeclaration', 'ExportAllDeclaration', 'ImportExpression', 'TSLiteralType', 'MemberExpression', 'SwitchCase', 'TSEnumMember', 'BinaryExpression', 'Directive']);

function flat(node) {
  if (text(node) !== null) return node.value;
  if (node.type === 'TemplateLiteral') return node.quasis.map((q) => q.value.cooked ?? '').join(GAP);
  if (node.type === 'ParenthesizedExpression') return flat(node.expression);
  if (!plus(node)) return null;
  const a = flat(node.left), b = flat(node.right);
  return a === null && b === null ? null : (a ?? GAP) + (b ?? GAP);
}

function use(node, parent) {
  let n = node;
  for (let p = parent.get(n); p; n = p, p = parent.get(p)) {
    if (THROUGH.has(p.type) || (p.type === 'ConditionalExpression' && p.test !== n) || p.type === 'LogicalExpression' || plus(p)) continue;
    if (NOWHERE.has(p.type) || p.type === 'ConditionalExpression') return 'no';
    if (p.type === 'AssignmentExpression') return SHOWN_PROPS.test(nameOf(p.left)) ? 'sure' : DROP_PROPS.test(nameOf(p.left)) ? 'no' : 'maybe';
    if (p.type === 'CallExpression' || p.type === 'NewExpression') {
      if (p.callee === n) return 'no';
      const f = nameOf(p.callee), at = p.arguments.indexOf(n);
      if (f === 'setAttribute') return at === 1 && SHOWN_ATTRS.includes(text(p.arguments[0])) ? 'sure' : 'no';
      if (f === 'el' || f === 'setHtml') return 'html';
      if (SHOWN.test(f)) return at <= 1 || f === 'tn' ? 'sure' : 'maybe';
      return NOT_SHOWN.test(f) ? 'no' : 'maybe';
    }
    if (p.type === 'Property') {
      if (p.key === n) return 'no';
      const name = p.key.name ?? p.key.value ?? '';
      return SHOWN_PROPS.test(name) ? 'sure' : DROP_PROPS.test(name) ? 'no' : 'maybe';
    }
    return 'maybe';
  }
  return 'maybe';
}

const kids = (node) => Object.values(node).flatMap((v) => Array.isArray(v) ? v : [v]).filter((v) => v && typeof v === 'object' && typeof v.type === 'string');

const doubt = new Map();

export function scan() {
  const found = new Map();
  const put = (raw, sure, where) => {
    const s = tidy(raw).replace(/^[·•|,;)\u2026\s]+(?=\S)/, '').replace(/[·•|(\s]+$/, '');
    if (!wordy(s, sure)) { if (!sure && /[A-Za-z]{3}/.test(s)) doubt.set(number(s), where); return; }
    const base = number(s).replace(/(\.\.\.|:)$/, '').trim();
    if (!base || /^\{\d+\}$/.test(base)) return;
    if (!found.has(base)) found.set(base, where);
  };
  for (const file of files(SRC)) {
    const rel = path.relative(SRC, file).replace(/\\/g, '/');
    const source = fs.readFileSync(file, 'utf8'), { program } = parseSync(file, source);
    const parent = new Map(), link = (n) => { for (const k of kids(n)) { parent.set(k, n); link(k); } };
    link(program);
    const visit = (node) => {
      if (/^TS(Type|Literal|Union|Interface|Function|Tuple|Array)/.test(node.type)) return;
      const s = flat(node);
      if (s !== null) {
        const where = `${rel}:${source.slice(0, node.start).split('\n').length}`;
        const how = use(node, parent);
        if (how !== 'no') {
          if (/<\/?[a-z][^<>]*>|<[a-z]\w*[ >]/i.test(s)) for (const x of htmlTexts(s)) put(x.replace(/^\s*\u0000+(?=[A-Z])/, ''), !x.includes(GAP), where);
          else if (how === 'sure') { if (!/^[a-z0-9_.-]+$/.test(s) && !/^[A-Z0-9_]+$/.test(s)) put(s, true, where); }
          else put(s, false, where);
        }
        inside(node);
        return;
      }
      kids(node).forEach(visit);
    };
    const inside = (node) => {
      if (node.type === 'TemplateLiteral') node.expressions.forEach(visit);
      else if (node.type === 'ParenthesizedExpression') inside(node.expression);
      else if (plus(node)) for (const part of [node.left, node.right]) { if (flat(part) === null) visit(part); else inside(part); }
    };
    visit(program);
  }
  return found;
}

const rowsOf = (file) => [...fs.readFileSync(file, 'utf8').matchAll(/^  (?:m[0-9a-z]+: )?("(?:[^"\\]|\\.)*"),$/gm)].map((m) => JSON.parse(m[1]));
const LIST = path.join(I18N, 'messages', 'ui.ts');
const SKIP = path.join(ROOT, 'setup', 'ui_texts_left_out.txt');
const shape = (s) => s.replace(/\{[A-Za-z0-9]+\}/g, '{}');

export function missing() {
  const known = new Set(['keys.ts', 'keys-more.ts'].flatMap((n) => rowsOf(path.join(I18N, n))).map((s) => shape(s.replace(/(\.\.\.|:)$/, ''))));
  if (fs.existsSync(LIST)) for (const s of rowsOf(LIST)) known.add(shape(s));
  if (fs.existsSync(SKIP)) for (const s of fs.readFileSync(SKIP, 'utf8').split('\n')) known.add(shape(s));
  return [...scan()].filter(([s]) => !known.has(shape(s)));
}

const rows = missing();
for (const [s, where] of rows) console.log(process.argv[2] === 'plain' ? s : `${where}|${s}`);
console.error(`${rows.length} texts without a key, ${rows.reduce((n, [s]) => n + s.length, 0)} characters.`);
if (process.argv[2] === 'doubt') for (const [s, where] of doubt) console.log(`${where}|${s}`);
process.exitCode = process.argv[2] === 'check' && rows.length ? 1 : 0;
