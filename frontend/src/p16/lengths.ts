import { measure } from '../direct/units';
import { t } from '../ui/i18n';

/** A typed length in the given unit, a millimetre unless said otherwise: 6250, 6.25 m, 20'6", 20' 6 1/2", 8 1/2 in. Null when it cannot be read. */
export const lengthOf = (text: string, unit = 1): number | null => measure(text.replace(/[’‘´`]/g, "'").replace(/[”“]|''/g, '"').replace(/(['"′″]|ft|in)\s*-\s*(?=\d)/gi, '$1 '), unit);

/** One length with a point or a comma before its decimals. */
export const oneLength = (typed: string): number | null => lengthOf(typed.replace(',', '.'));

/** One length with a comma before its decimals and a unit at the end, such as 6,5 m. In millimetres the comma parts two sides. */
export const oneSide = (typed: string): boolean => /^\s*\d+,\d+\s*(cm|dm|m|in|ft|yd)\s*$/i.test(typed);

/** Signs that part two sizes beyond doubt; a comma may also stand before decimals. */
const PARTS = /[;x×*]/i;

/** Whether two sizes are typed and not one. */
export const isTwo = (typed: string): boolean => PARTS.test(typed) || (typed.includes(',') && !oneSide(typed));

/** Two sides typed with a comma, a semicolon or an x between them, such as 6000,4000 or 6000x4000. Null when either cannot be read. */
export function sidesOf(typed: string): [number, number] | null {
  if (PARTS.test(typed)) {
    const got = typed.split(PARTS).map((s) => oneLength(s) ?? 0);
    return got.length === 2 && got.every((v) => v > 0) ? [got[0], got[1]] : null;
  }
  // A comma after a unit parts the sides, the others stand before decimals.
  const sides = typed.split(/(?<=[a-z'"\u2019\u201d\u2032\u2033]\s*),/i);
  if (sides.length < 2 && oneSide(typed)) return null;
  const two = (sides.length < 2 ? typed.split(',') : sides).map((s) => (sides.length < 2 ? lengthOf(s) : oneLength(s)) ?? 0);
  return two.length === 2 && two.every((v) => v > 0) ? [two[0], two[1]] : null;
}

/** A place typed as x,y or x;y from the origin, or from the last point as @x,y or @length<angle in degrees. Null when it cannot be read. */
export function placeOf(typed: string): { x: number; y: number; by: boolean } | null {
  const by = typed.startsWith('@'), body = typed.slice(by ? 1 : 0), polar = body.split('<');
  if (by && polar.length === 2) {
    const far = oneLength(polar[0]), a = /^\s*-?\d+([.,]\d+)?\s*$/.test(polar[1]) ? (Number(polar[1].replace(',', '.')) * Math.PI) / 180 : null;
    return far !== null && far > 0 && a !== null ? { x: round(far * Math.cos(a)), y: round(far * Math.sin(a)), by } : null;
  }
  const two = body.includes(';') ? body.split(';').map((s) => (s.trim() ? oneLength(s) : null)) : body.split(',').map((s) => (s.trim() ? lengthOf(s) : null));
  return two.length === 2 && two[0] !== null && two[1] !== null ? { x: two[0], y: two[1], by } : null;
}

/** A typed place in words, so that 4250,5 is seen to be a place and not a length with a comma. As typed while it is not complete. */
export function placeWords(typed: string): string {
  const v = placeOf(typed);
  return v ? `${v.by ? '@ ' : ''}X ${round(v.x)} · Y ${round(v.y)}` : typed;
}

/** What belongs to a length while it is typed in the view: it starts with a digit, then marks, fractions and unit letters follow. */
export const isLengthKey = (key: string, typed: string): boolean => (typed ? /^[0-9.,;<×*'"’”′″/ -]$|^[cdfikmntxy]$/i : /^[0-9.,]$/).test(key);

const round = (v: number): number => Math.round(v * 1000) / 1000;

export function typedLabel(typed: string, sides = false): string {
  const two = sides && isTwo(typed) ? sidesOf(typed) : null;
  if (two) return `${round(two[0])} x ${round(two[1])} mm · ${t('Enter to place')}`;
  const v = oneLength(typed);
  if (v === null || v <= 0) return typed;
  return `${/^[\d.]+$/.test(typed) ? `${typed} mm` : `${typed} = ${round(v)} mm`} · ${t('Enter to place')}`;
}

export const unitOf = (label: string): number => { const m = /\((mm|m)(?=[\s,)])/.exec(label); return m ? (m[1] === 'm' ? 1000 : 1) : 0; };
export const rounded = round;
