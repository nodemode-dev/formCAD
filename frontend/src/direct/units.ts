import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { direct } from './api';

const MM: Record<string, number> = { mm: 1, cm: 10, dm: 100, m: 1000, km: 1e6, in: 25.4, '"': 25.4, '″': 25.4, ft: 304.8, "'": 304.8, '′': 304.8, yd: 914.4 };
const PART = /^\s*(\d+(?:\s+|\s*-\s*)\d+\/\d+|\d+\/\d+|\d*[.,]?\d+|\d+[.,])\s*-?\s*(mm|cm|dm|km|m|in|ft|yd|"|″|'|′)?\s*/i;

function plain(text: string): number {
  const [whole, over] = text.includes('/') ? (/[\s-]/.test(text) ? text.split(/[\s-]+/) : ['0', text]) : [text, ''];
  const [a, b] = over ? over.split('/').map(Number) : [0, 1];
  return Number(whole.replace(',', '.')) + a / b;
}

export function measure(text: string, mm: number): number | null {
  let rest = text.trim();
  const sign = rest.startsWith('-') ? -1 : 1;
  rest = rest.replace(/^[-+]\s*/, '');
  if (!rest) return null;
  let sum = 0;
  let last = '';
  for (let n = 0; rest; n++) {
    const got = PART.exec(rest);
    if (!got) return null;
    const unit = (got[2] ?? '').toLowerCase();
    const feet = last === "'" || last === '′' || last === 'ft';
    if (n > 0 && (!last || (!unit && !feet) || (unit && MM[unit] >= MM[last]))) return null;
    sum += plain(got[1]) * (unit ? MM[unit] / mm : feet ? 25.4 / mm : 1);
    last = unit;
    rest = rest.slice(got[0].length);
    if (unit === "'" || unit === '′' || unit === 'ft') rest = rest.replace(/^-\s*(?=\d)/, '');
  }
  return Number.isFinite(sum) ? sign * Number(sum.toPrecision(14)) : null;
}

const SCALES: Array<[string, number, boolean]> = [['mm', 1, true], ['cm', 10, true], ['m', 1000, true], ['in', 25.4, false], ['ft', 304.8, false]];

/** An area (2) or a volume (3) of the drawing in the unit that keeps the number short. */
export function amount(value: number, power: 2 | 3, mm: number): string {
  const inches = Math.abs(mm - 25.4) < 1e-6 || Math.abs(mm - 304.8) < 1e-6;
  const real = value * mm ** power;
  const rows = SCALES.filter(([, , metric]) => metric !== inches);
  const [name, size] = [...rows].reverse().find(([, k]) => real >= 0.1 * k ** power) ?? rows[0];
  return `${Number((real / size ** power).toPrecision(5))} ${name}${power === 2 ? '²' : '³'}`;
}

export const length = (text: string): number | null => measure(text, direct.state?.mm ?? 1);

/** One size or two. Null when the text cannot be read in exactly one way. */
export function two(text: string): number[] | null {
  const all = (parts: string[]): number[] | null => {
    const got = parts.map(length), named = parts.filter((p) => /[a-z"'″′]/i.test(p)).length;
    return (!named || named === parts.length) && got.every((v): v is number => v !== null) ? got : null;
  };
  if (/[x×;*]/i.test(text)) { const parts = text.split(/[x×;*]/i); return parts.length === 2 ? all(parts) : null; }
  const clean = text.trim();
  if (/^-?\d+,-?\d+$/.test(clean)) return all(clean.split(','));
  const one = length(clean);
  if (one !== null) return [one];
  const ways = [...clean.matchAll(/\s*,\s*|\s+/g)].map((m) => all([clean.slice(0, m.index), clean.slice((m.index ?? 0) + m[0].length)])).filter((v): v is number[] => v !== null);
  return ways.length === 1 ? ways[0] : null;
}

function refuse(text: string, size: boolean): null {
  const words = t(size ? 'This size could not be read, so nothing was made: {text}. Write 40 x 30 or 2-1/2in x 4in, with a unit on both sizes or on neither.' : 'This value could not be read, so nothing was changed: {text}. Write 40, 2-1/2in or 1m 20cm.');
  if (text.trim()) toast(words.replace('{text}', () => text.trim()), 'error');
  return null;
}

/** A length that was typed and confirmed. What cannot be read is refused with a message. */
export const typed = (text: string): number | null => length(text) ?? refuse(text, false);

export function typedSizes(text: string): number[] | null {
  const got = two(text);
  return got && got.every((v) => v !== 0) ? got : refuse(text, true);
}
