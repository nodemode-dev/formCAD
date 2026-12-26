import { measure } from '../direct/units';

/** A typed length in the given unit, a millimetre unless said otherwise: 6250, 6.25 m, 20'6", 20' 6 1/2", 8 1/2 in. Null when it cannot be read. */
export const lengthOf = (text: string, unit = 1): number | null => measure(text.replace(/[’‘´`]/g, "'").replace(/[”“]|''/g, '"').replace(/(['"′″]|ft|in)\s*-\s*(?=\d)/gi, '$1 '), unit);

/** What belongs to a length while it is typed in the view: it starts with a digit, then marks, fractions and unit letters follow. */
export const isLengthKey = (key: string, typed: string): boolean => (typed ? /^[0-9.,'"’”′″/ -]$|^[cdfikmnty]$/i : /^[0-9.,]$/).test(key);

const round = (v: number): number => Math.round(v * 1000) / 1000;

export function typedLabel(typed: string): string {
  const v = lengthOf(typed);
  if (v === null || v <= 0) return typed;
  return /^[\d.]+$/.test(typed) ? `${typed} mm typed · Enter to place` : `${typed} = ${round(v)} mm · Enter to place`;
}

export const unitOf = (label: string): number => { const m = /\((mm|m)(?=[\s,)])/.exec(label); return m ? (m[1] === 'm' ? 1000 : 1) : 0; };
export const rounded = round;
