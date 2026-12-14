import { t } from '../ui/i18n';
import type { Json } from './store';

const CHECK_EN: Record<string, string> = {
  tension: 'Tension', compression: 'Compression', bending: 'Bending', bending_y: 'Bending, strong axis', bending_z: 'Bending, weak axis', bending_strong: 'Bending, strong axis',
  bending_weak: 'Bending, weak axis', bending_biaxial: 'Bending, both axes', shear_z: 'Shear', shear_y: 'Shear, weak axis', torsion: 'Torsion', section: 'Section, combined',
  buckling_y: 'Buckling, strong axis', buckling_z: 'Buckling, weak axis', lateral_torsional: 'Lateral torsional buckling', lateral_torsional_compression: 'Lateral torsional buckling with compression',
  interaction_y: 'Buckling interaction (6.61)', interaction_z: 'Buckling interaction (6.62)', bending_tension: 'Bending with tension', bending_compression: 'Bending with compression',
  bending_compression_limit: 'Bending with compression, limit', slenderness: 'Slenderness', deflection_inst: 'Deflection, instantaneous', deflection_fin: 'Deflection, final',
};
const ID = /^[a-z0-9_]+$/;
const WORD = /^[a-z][a-z_]*$/;
const slug = (s: string): string => s.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
const cap = (s: string): string => (s ? s[0].toUpperCase() + s.slice(1) : s);

export function keyed(key: string, english: string): string {
  const s = t(key);
  return s !== key ? s : t(english);
}

export function checkLabel(id: unknown, name: unknown): string {
  const n = String(name ?? '').trim();
  const i = String(id ?? '') || (ID.test(n) ? n : slug(n));
  if (!i && !n) return '';
  return keyed(`struct.check.${i}`, CHECK_EN[i] ?? cap((n || i).replace(/_/g, ' ')));
}

export function checkRows(r: Json): Json[] {
  if (Array.isArray(r.check_rows)) return r.check_rows as Json[];
  if (Array.isArray(r.checks)) return r.checks as Json[];
  if (r.checks && typeof r.checks === 'object') return Object.entries(r.checks as Record<string, unknown>).map(([k, v]) => ({ id: k, name: k, ratio: v }));
  return [];
}

export function governingLabel(r: Json): string {
  const g = String(r.governing ?? '');
  const id = r.governing_id ?? checkRows(r).find((c) => String(c.name) === g)?.id;
  return checkLabel(id, g);
}

export function optionLabel(mat: string, key: string, label: string, family: string): string {
  if (family === 'US') {
    const us = `struct.opt.${mat}.${key}.us`;
    const s = t(us);
    if (s !== us) return s;
  }
  return keyed(`struct.opt.${mat}.${key}`, label);
}

export function choiceLabel(mat: string, key: string, id: string | undefined, value: string, label: string): string {
  const i = id ?? (WORD.test(value) ? value : '');
  return i ? keyed(`struct.choice.${mat}.${key}.${i}`, label) : t(label);
}

export const fill = (key: string, v: Record<string, unknown>): string => t(key).replace(/\{([a-z0-9]+)\}/g, (m, k: string) => (v[k] === undefined || v[k] === null ? m : String(v[k])));

export function barsText(s: string): string {
  const lay = /^(\d+) x ([\d.]+) mm in (\d+) layers \(([^)]*)\)$/.exec(s);
  if (lay) return fill('{n} x {d} mm in {k} layers ({list})', { n: lay[1], d: lay[2], k: lay[3], list: lay[4] });
  const legs = /^([\d.]+) mm, (\d+) legs at ([\d.]+) mm$/.exec(s);
  if (legs) return fill('{d} mm, {n} legs at {s} mm', { d: legs[1], n: legs[2], s: legs[3] });
  return s;
}

export const unitLabel =(u: string): string => (u ? t(u) : '');

const SECOND: [RegExp, string][] = [
  [/Under (.+?) the compression exceeds the elastic critical load: the structure is unstable and the second-order analysis does not converge\. The results shown for it are first order\./g,
    'Under {case} the compression exceeds the elastic critical load: the structure is unstable and the second-order analysis does not converge. The results shown for it are first order.'],
  [/The second-order analysis of (.+?) did not settle within (\d+) iterations; the results shown for it are first order\./g,
    'The second-order analysis of {case} did not settle within {n} iterations; the results shown for it are first order.'],
];

export function secondMessage(msg: string): string {
  let out = msg;
  for (const [re, key] of SECOND) out = out.replace(re, (_m, c: string, n?: string) => t(key).replace('{case}', c).replace('{n}', n ?? ''));
  return out;
}
