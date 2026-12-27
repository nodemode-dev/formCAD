import { onCapabilities } from '../app';
import { api } from '../io/api';
import { el, q, setClass } from './dom';
import { sysvars } from './sysvar-store';

const INCH_ZONES = /^(US\/.+|Pacific\/(Honolulu|Johnston|Guam|Saipan|Pago_Pago)|America\/(New_York|Detroit|Louisville|Indianapolis|Fort_Wayne|Knox_IN|Kentucky\/.+|Indiana\/.+|Chicago|Menominee|North_Dakota\/.+|Denver|Boise|Shiprock|Phoenix|Los_Angeles|Anchorage|Juneau|Sitka|Metlakatla|Yakutat|Nome|Adak|Atka|Puerto_Rico|St_Thomas|Virgin))$/;
const NO_PLACE = /^(|UTC|GMT|Universal|Zulu|UCT|Etc\/.*)$/;

/** Whether drawings in this place usually start in inches: the clock says where the computer is, the language only helps when the clock names no place. */
export function inchPlace(zone: string, langs: readonly string[]): boolean {
  if (!NO_PLACE.test(zone)) return INCH_ZONES.test(zone);
  return /^[a-z]{2,3}(-[a-z]{4})?-us\b/i.test((langs[0] ?? '').replace(/_/g, '-'));
}

export function inchesHere(): boolean {
  let zone = '';
  try { zone = Intl.DateTimeFormat().resolvedOptions().timeZone ?? ''; } catch { zone = ''; }
  return inchPlace(zone, navigator.languages?.length ? navigator.languages : [navigator.language ?? '']);
}

let settled = false;

/** The first start picks the units of new drawings by country. The start page shows them and one click changes them. */
function settle(chosen: boolean): void {
  if (settled || chosen) { settled = true; return; }
  settled = true;
  void api.setSysvar('MEASUREINIT', inchesHere() ? 0 : 1).then(() => sysvars.load(), () => { settled = false; });
}

onCapabilities((c) => { const n = (c as { newDrawings?: { chosen: boolean } } | null)?.newDrawings; if (n) settle(n.chosen); });

export function unitChoice(): HTMLElement {
  const root = el('<div class="cv-home-units" role="radiogroup" aria-label="Units of new drawings"><span class="cv-home-units-label">New drawings in</span><span class="cv-seg"><button type="button" role="radio" data-metric="1">Millimetres</button><button type="button" role="radio" data-metric="0">Inches</button></span></div>');
  const buttons = Array.from(root.querySelectorAll<HTMLButtonElement>('button'));
  const paint = (): void => {
    const now = sysvars.ready ? String(sysvars.num('MEASUREINIT', 0) ? 1 : 0) : '';
    for (const b of buttons) {
      const on = b.dataset.metric === now;
      setClass(b, 'is-active', on);
      if (b.getAttribute('aria-checked') !== String(on)) b.setAttribute('aria-checked', String(on));
      const stop = on || (!now && b === buttons[0]) ? 0 : -1;
      if (b.tabIndex !== stop) b.tabIndex = stop;
    }
  };
  const choose = (b: HTMLButtonElement): void => { void sysvars.set('MEASUREINIT', Number(b.dataset.metric)); };
  root.addEventListener('click', (e) => { const b = (e.target as Element).closest<HTMLButtonElement>('button'); if (b) choose(b); });
  q(root, '.cv-seg').addEventListener('keydown', (e) => {
    const k = (e as KeyboardEvent).key;
    if (k !== 'ArrowRight' && k !== 'ArrowLeft' && k !== 'ArrowUp' && k !== 'ArrowDown') return;
    e.preventDefault();
    const next = buttons[document.activeElement === buttons[0] ? 1 : 0];
    next.focus();
    choose(next);
  });
  sysvars.onChange(paint);
  paint();
  return root;
}
