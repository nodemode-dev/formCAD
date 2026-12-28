import { measure } from '../direct/units';

/** A typed length in the given unit, a millimetre unless said otherwise: 6250, 6.25 m, 20'6", 20' 6 1/2", 8 1/2 in. Null when it cannot be read. */
export const lengthOf = (text: string, unit = 1): number | null => measure(text.replace(/[’‘´`]/g, "'").replace(/[”“]|''/g, '"').replace(/(['"′″]|ft|in)\s*-\s*(?=\d)/gi, '$1 '), unit);

/** One length with a point or a comma before its decimals. */
export const oneLength = (typed: string): number | null => lengthOf(typed.replace(',', '.'));

/** Two sides typed with a comma between them, such as 6000,4000. Null when either cannot be read. */
export function sidesOf(typed: string): [number, number] | null {
  const two = typed.split(',').map((s) => lengthOf(s) ?? 0);
  return two.length === 2 && two.every((v) => v > 0) ? [two[0], two[1]] : null;
}

/** A place typed as x,y from the origin or as @x,y from the last point, each side as a length. Null when it cannot be read. */
export function placeOf(typed: string): { x: number; y: number; by: boolean } | null {
  const by = typed.startsWith('@'), two = typed.slice(by ? 1 : 0).split(',').map((s) => (s.trim() ? lengthOf(s) : null));
  return two.length === 2 && two[0] !== null && two[1] !== null ? { x: two[0], y: two[1], by } : null;
}

/** What belongs to a length while it is typed in the view: it starts with a digit, then marks, fractions and unit letters follow. */
export const isLengthKey = (key: string, typed: string): boolean => (typed ? /^[0-9.,'"’”′″/ -]$|^[cdfikmnty]$/i : /^[0-9.,]$/).test(key);

const round = (v: number): number => Math.round(v * 1000) / 1000;

export function typedLabel(typed: string, sides = false): string {
  const two = sides && typed.includes(',') ? sidesOf(typed) : null;
  if (two) return `${round(two[0])} x ${round(two[1])} mm · Enter to place`;
  const v = oneLength(typed);
  if (v === null || v <= 0) return typed;
  return /^[\d.]+$/.test(typed) ? `${typed} mm typed · Enter to place` : `${typed} = ${round(v)} mm · Enter to place`;
}

export const unitOf = (label: string): number => { const m = /\((mm|m)(?=[\s,)])/.exec(label); return m ? (m[1] === 'm' ? 1000 : 1) : 0; };
export const rounded = round;
