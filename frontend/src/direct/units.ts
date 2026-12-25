import { direct } from './api';

const MM: Record<string, number> = { mm: 1, cm: 10, dm: 100, m: 1000, km: 1e6, in: 25.4, '"': 25.4, '″': 25.4, ft: 304.8, "'": 304.8, '′': 304.8, yd: 914.4 };
const PART = /^\s*(\d+\s+\d+\/\d+|\d+\/\d+|\d*[.,]?\d+|\d+[.,])\s*-?\s*(mm|cm|dm|km|m|in|ft|yd|"|″|'|′)?\s*/i;

function plain(text: string): number {
  const [whole, over] = text.includes('/') ? (/\s/.test(text) ? text.split(/\s+/) : ['0', text]) : [text, ''];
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
    if (n > 0 && (!last || (!unit && !feet))) return null;
    sum += plain(got[1]) * (unit ? MM[unit] / mm : feet ? 25.4 / mm : 1);
    last = unit;
    rest = rest.slice(got[0].length);
  }
  return Number.isFinite(sum) ? sign * Number(sum.toPrecision(14)) : null;
}

export const length = (text: string): number | null => measure(text, direct.state?.mm ?? 1);

export function two(text: string): number[] {
  const parts = /[x;*]/i.test(text) ? text.split(/[x;*]/i) : /[a-z"'″′/]/i.test(text) ? [text] : text.trim().split(/\s+|,/);
  return parts.map(length).filter((v): v is number => v !== null && v !== 0);
}
