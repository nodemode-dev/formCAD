import { el, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { bim, type Json } from './store';

const NS = 'http://www.w3.org/2000/svg';
export const TAKE_COLOURS = 8;

export function svg<K extends keyof SVGElementTagNameMap>(tag: K, attrs: Record<string, string | number>): SVGElementTagNameMap[K] {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
  return n;
}

export const unitWord = (u: unknown): string => String(u ?? '').replace(/^m([23])$/, (_s, n: string) => (n === '2' ? 'm²' : 'm³'));

export function takeNames(): string[] {
  const out: string[] = [];
  for (const it of (bim.review?.takeoff?.items ?? []) as Json[]) if (it.source !== 'model' && !out.includes(String(it.name))) out.push(String(it.name));
  return out;
}

export const takeColour = (name: string, names = takeNames()): string => `var(--take-${(Math.max(0, names.indexOf(name)) % TAKE_COLOURS) + 1})`;

/** An item's own colour, 1 to 8; without one its name gives the colour. */
export const itemColour = (it: Json, names?: string[]): string => (/^[1-8]$/.test(String(it.colour ?? '')) ? `var(--take-${it.colour})` : takeColour(String(it.name), names));

const rect = (b: number[], cls: string, pad: number): SVGRectElement => svg('rect', { x: b[0] - pad, y: b[1] - pad, width: b[2] - b[0] + 2 * pad, height: b[3] - b[1] + 2 * pad, class: cls });

export function overNodes(): SVGElement[] {
  const out: SVGElement[] = [];
  for (const l of bim.rlit) if (!l.laid && l.set === bim.rset && l.page === bim.rpage) out.push(rect(l.box, `rv-lit is-${l.what}`, 1));
  const f = bim.rfinds;
  if (f && f.set === bim.rset) f.list.forEach((x, i) => {
    if (x.page !== bim.rpage) return;
    const g = rect(x.box, `rv-find${x.keep ? ' is-kept' : ' is-left'}${x.sure ? '' : ' is-unsure'}`, 0.6);
    g.dataset.find = String(i);
    const title = svg('title', {});
    title.textContent = `${Math.round(x.score * 100)}%${x.angle ? ` · ${x.angle}°` : ''}${x.mirrored ? ` · ${t('mirrored')}` : ''}${x.reads ? ` · ${x.reads}` : ''}`;
    g.append(title);
    out.push(g);
  });
  const r = bim.reviewPage();
  if (bim.area === 'takeoff') for (const g of (r?.regions ?? []) as Json[]) {
    out.push(rect(g.box as number[], 'rv-region', 0));
    const tx = svg('text', { x: Number(g.box[0]) + 1, y: Number(g.box[1]) + 3.4, class: 'rv-label' });
    tx.textContent = `${g.name ? `${g.name} ` : ''}1:${Number(g.scale).toFixed(Number(g.scale) < 10 ? 2 : 0)}`;
    out.push(tx);
  }
  const pair = bim.rpair;
  const mine = pair ? (pair.a.set === bim.rset && pair.a.page === bim.rpage && !pair.b ? pair.a.pts : pair.b && pair.b.set === bim.rset && pair.b.page === bim.rpage ? pair.b.pts : []) : [];
  mine.forEach((p, i) => { out.push(svg('circle', { cx: p[0], cy: p[1], r: 1.6, class: 'rv-pairdot' })); const tx = svg('text', { x: p[0] + 2, y: p[1] - 1.5, class: 'rv-label' }); tx.textContent = String(i + 1); out.push(tx); });
  return out;
}

export class Legend {
  readonly el = el('<div class="rv-legend is-off" aria-label="Quantities on this sheet"></div>');
  private sig = '';

  paint(): void {
    const names = takeNames();
    const rows = new Map<string, { q: number; unit: string; ink: string }>();
    if (bim.area === 'takeoff' && !bim.rcompare) for (const it of (bim.review?.takeoff?.items ?? []) as Json[]) {
      if (it.set !== bim.rset || Number(it.page) !== bim.rpage) continue;
      const k = `${it.name}|${it.unit}`;
      const r = rows.get(k) ?? { q: 0, unit: String(it.unit), ink: itemColour(it, names) };
      r.q += Number(it.quantity ?? 0);
      rows.set(k, r);
    }
    setClass(this.el, 'is-off', !rows.size);
    const sig = JSON.stringify([...rows.entries()]) + names.join('|');
    if (sig === this.sig) return;
    this.sig = sig;
    this.el.replaceChildren(...[...rows.entries()].slice(0, 14).map(([k, r]) => {
      const name = k.slice(0, k.lastIndexOf('|'));
      const row = el('<div class="rv-legend-row"><i></i><span></span><b></b></div>');
      (row.firstElementChild as HTMLElement).style.setProperty('--rv-ink', r.ink);
      setText(row.children[1], name);
      setText(row.children[2], `${r.q.toFixed(r.unit === 'each' ? 0 : 2)} ${unitWord(r.unit)}`);
      return row;
    }));
  }
}
