import { buffer, docUrl } from '../u8/net';
import { boxOf, wrapWords } from './review-math';
import { itemColour, svg, unitWord } from './review-over';
import { bim, type Json } from './store';

const DONE = new Set(['Completed', 'Cancelled', 'Rejected']);
const FILLABLE = new Set(['rect', 'cloud', 'ellipse', 'polygon', 'textbox', 'callout']);
export const MARK_COLOURS = ['red', 'blue', 'green', 'amber', 'yellow', 'orange', 'black'] as const;
const HEX = /^#[0-9a-f]{6}$/i;
export const inkOf = (c: unknown): string => (HEX.test(String(c)) ? String(c) : `var(--mark-${(MARK_COLOURS as readonly string[]).includes(String(c)) ? String(c) : 'red'})`);
const DASHES: Record<string, string> = { dash: '3 1.5', dot: '0.6 1.2', dashdot: '3 1.2 0.6 1.2' };

const pictures = new Map<string, string>();

export function cloud(given: number[][], r: number): string {
  const b = boxOf(given), ring = given.length > 2 ? given : [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]], pts: string[] = [];
  const turn = ring.reduce((n, p, i) => { const q = ring[(i + 1) % ring.length]; return n + p[0] * q[1] - q[0] * p[1]; }, 0) < 0 ? 0 : 1;
  const edge = (ax: number, ay: number, bx: number, by: number): void => {
    const len = Math.hypot(bx - ax, by - ay);
    const n = Math.max(1, Math.round(len / (2 * r)));
    for (let i = 0; i < n; i++) {
      const ex = ax + ((bx - ax) * (i + 1)) / n, ey = ay + ((by - ay) * (i + 1)) / n;
      pts.push(`A ${r} ${r} 0 0 ${turn} ${ex.toFixed(2)} ${ey.toFixed(2)}`);
    }
  };
  ring.forEach((p, i) => { const q = ring[(i + 1) % ring.length]; edge(p[0], p[1], q[0], q[1]); });
  return `M ${ring[0][0]} ${ring[0][1]} ${pts.join(' ')} Z`;
}

function picture(m: Json, a: number[], b: number[], tail = 'image'): SVGElement {
  const n = svg('image', { x: Math.min(a[0], b[0]), y: Math.min(a[1], b[1]), width: Math.abs(b[0] - a[0]), height: Math.abs(b[1] - a[1]), preserveAspectRatio: 'xMidYMid meet' });
  const key = `${bim.docId}|${m.id}|${m.src?.is ?? ''}`, have = pictures.get(key);
  if (have) n.setAttribute('href', have);
  else if (have === undefined) {
    pictures.set(key, '');
    void buffer(docUrl(bim.docId, `review/marks/${encodeURIComponent(String(m.id))}/${tail}`)).then((d) => { if (!d) return; const u = URL.createObjectURL(new Blob([d])); pictures.set(key, u); for (const x of document.querySelectorAll(`[data-mark="${CSS.escape(String(m.id))}"] image`)) x.setAttribute('href', u); }).catch(() => pictures.delete(key));
  }
  return n;
}

function words(rows: string[], x: number, y: number, size: number, step = size * 1.25): SVGElement {
  const tx = svg('text', { x, y, class: 'rv-text' });
  tx.style.fontSize = `${size}px`;
  if (rows.length === 1) { tx.textContent = rows[0]; return tx; }
  tx.append(...rows.map((row, i) => { const s = svg('tspan', { x, y: y + i * step }); s.textContent = row || ' '; return s; }));
  return tx;
}

/** The lines of text under a text markup: two corners, or four points for each line. */
const lines = (p: number[][]): number[][] => (p.length < 4 ? [boxOf(p)] : Array.from({ length: Math.floor(p.length / 4) }, (_x, i) => boxOf(p.slice(i * 4, i * 4 + 4))));

export function markNode(m: Json): SVGElement {
  const p = m.pts as number[][], kind = String(m.kind), text = String(m.text ?? '');
  const g = svg('g', { class: `rv-mark rv-${kind}${DONE.has(String(m.status)) ? ' is-done' : ''}` });
  g.dataset.mark = String(m.id);
  g.style.setProperty('--rv-ink', inkOf(m.colour));
  if (m.width) g.style.setProperty('--rv-w', `${Number(m.width)}px`);
  if (m.opacity !== undefined && m.opacity !== null && kind !== 'highlight') g.style.setProperty('--rv-see', String(m.opacity));
  if (kind === 'highlight' && m.opacity) g.style.setProperty('--rv-mark-see', String(m.opacity));
  if (m.fill && FILLABLE.has(kind)) { g.style.setProperty('--rv-inside', inkOf(m.fill)); g.classList.add('has-fill'); }
  const [a, b] = [p[0], p[p.length - 1]], box = boxOf(p), points = p.map((q) => q.join(',')).join(' ');
  const size = Number(m.font_size ?? 0) || 3.5;
  const line = 'rv-line';
  if (m.dash) g.style.strokeDasharray = Array.isArray(m.dash) ? (m.dash as number[]).join(' ') : DASHES[String(m.dash)] ?? '';
  const frame = (cls: string): SVGElement => svg('rect', { x: box[0], y: box[1], width: box[2] - box[0], height: box[3] - box[1], class: cls });
  const tick = (q: number[], ang: number): SVGElement => svg('line', { x1: q[0] - 2 * Math.cos(ang), y1: q[1] - 2 * Math.sin(ang), x2: q[0] + 2 * Math.cos(ang), y2: q[1] + 2 * Math.sin(ang), class: 'rv-line' });
  if (m.look && p.length > 1) { g.append(picture(m, [box[0], box[1]], [box[2], box[3]], 'look.png?dpi=200')); return said(g, m, box); }
  if (kind === 'ellipse') g.append(svg('ellipse', { cx: (a[0] + b[0]) / 2, cy: (a[1] + b[1]) / 2, rx: Math.abs(b[0] - a[0]) / 2, ry: Math.abs(b[1] - a[1]) / 2, class: line }));
  else if (kind === 'polygon') g.append(svg('polygon', { points, class: line }));
  else if (kind === 'area' || kind === 'volume') g.append(svg('polygon', { points, class: 'rv-line rv-areafill' }));
  else if (kind === 'perimeter' || kind === 'polyline' || kind === 'angle') g.append(svg('polyline', { points, class: line }));
  else if (kind === 'ink') { const cuts = new Set((m.cuts ?? []) as number[]); g.append(svg('path', { d: p.map((q, i) => `${!i || cuts.has(i) ? 'M' : 'L'} ${q[0]} ${q[1]}`).join(' '), class: line })); }
  else if (kind === 'count') g.append(...p.map((q) => svg('circle', { cx: q[0], cy: q[1], r: 2.2, class: 'rv-solid' })));
  else if (kind === 'dimension') {
    const across = Math.atan2(b[1] - a[1], b[0] - a[0]) + Math.PI / 2;
    g.append(svg('polyline', { points, class: 'rv-line' }), tick(a, across), tick(b, across));
  } else if (kind === 'textbox' || kind === 'image' || kind === 'link') {
    g.append(frame(kind === 'link' ? 'rv-line rv-dash' : line));
    if (kind === 'image') g.append(picture(m, a, b));
    if (kind === 'link' && m.url) g.dataset.url = String(m.url);
  } else if (kind === 'cloud') g.append(svg('path', { d: cloud(p, 3), class: line }));
  else if (kind === 'rect') g.append(frame(line));
  else if (kind === 'underline' || kind === 'squiggly' || kind === 'strikeout') { for (const q of lines(p)) { const y = kind === 'strikeout' ? (q[1] + q[3]) / 2 : q[3]; g.append(svg('line', { x1: q[0], y1: y, x2: q[2], y2: y, class: 'rv-line' })); } }
  else if (kind === 'note' || kind === 'attachment') g.append(svg('path', { d: `M ${a[0]} ${a[1]} h 6 v 5 h -3 l -2 2 v -2 h -1 Z`, class: 'rv-solid' }));
  else if (kind === 'highlight') for (const q of lines(p)) g.append(svg('rect', { x: q[0], y: q[1], width: q[2] - q[0], height: q[3] - q[1], class: 'rv-fill' }));
  else if (kind === 'line' || kind === 'arrow' || kind === 'callout') {
    let from = b;
    if (kind === 'callout' && text) {
      const rows = text.split('\n'), wide = Math.max(...rows.map((r) => r.length)) * size * 0.52 + 2, high = rows.length * size * 1.25 + 1, [l, tp] = [b[0] - 1, b[1] - 0.5];
      from = [[l, tp + high / 2], [l + wide, tp + high / 2], [l + wide / 2, tp], [l + wide / 2, tp + high]].reduce((n, q) => (Math.hypot(q[0] - a[0], q[1] - a[1]) < Math.hypot(n[0] - a[0], n[1] - a[1]) ? q : n));
      g.append(svg('rect', { x: l, y: tp, width: wide, height: high, class: line }));
    }
    g.append(svg('line', { x1: a[0], y1: a[1], x2: from[0], y2: from[1], class: line }));
    if (kind !== 'line') {
      const ang = Math.atan2(a[1] - from[1], a[0] - from[0]), long = 2.1 + 2 * Number(m.width ?? 0.5);
      const tip = (s: number): string => `${a[0] - long * Math.cos(ang + s)},${a[1] - long * Math.sin(ang + s)}`;
      g.append(svg('polygon', { points: `${a[0]},${a[1]} ${tip(0.4)} ${tip(-0.4)}`, class: 'rv-solid' }));
    }
  }
  if (kind === 'stamp') {
    const [top, ...more] = text.split('\n'), rows = [...more.slice(0, 12), `${m.author} · ${String(m.when).slice(0, 16).replace('T', ' ')}`];
    const w = Math.max(30, top.length * 2.8 + 6, ...rows.map((r) => r.length * 1.45 + 6)), t1 = svg('text', { x: a[0] + 3, y: a[1] + 6, class: 'rv-stamp' });
    t1.textContent = top.toUpperCase();
    g.append(svg('rect', { x: a[0], y: a[1], width: w, height: 9 + rows.length * 4.5, rx: 1.5, class: 'rv-line' }), t1, ...rows.map((r, i) => { const n = svg('text', { x: a[0] + 3, y: a[1] + 11.5 + i * 4.5, class: 'rv-label' }); n.textContent = r; return n; }));
  } else if (text) {
    if (kind === 'textbox') g.append(words(wrapWords(text, Math.max(size, box[2] - box[0] - 2), size), box[0] + 1, box[1] + size * 1.1, size));
    else if (kind === 'callout' || kind === 'text' || kind === 'note') {
      const tx = words(text.split('\n'), b[0] + (kind === 'note' ? 7.5 : 0), b[1] + size * 0.95, size);
      g.append(tx);
    } else if (kind === 'dimension') {
      const i = Math.floor((p.length - 1) / 2), c = p[i], d = p[i + 1];
      g.append(words([text], (c[0] + d[0]) / 2 + 1, (c[1] + d[1]) / 2 - 1.5, size));
    } else if (kind === 'angle' && p.length > 2) g.append(words([text], p[1][0] + 2, p[1][1] - 1.5, size));
    else if (kind === 'area' || kind === 'volume') { const tx = words([text], (box[0] + box[2]) / 2, (box[1] + box[3]) / 2 + size / 3, size); tx.style.textAnchor = 'middle'; g.append(tx); }
    else if (kind === 'image' || kind === 'link') g.append(words([text], box[0] + 1, box[1] + size, size));
    else g.append(words(text.split('\n'), box[0] + 1, box[1] - 1.5 - (text.split('\n').length - 1) * size * 1.25, size));
  }
  if (kind === 'callout' && m.link && (m.link.set !== m.set || Number(m.link.page) !== Number(m.page))) g.dataset.link = `${m.link.set}|${m.link.page}`;
  return said(g, m, box);
}

function said(g: SVGGElement, m: Json, box: number[]): SVGElement {
  const count = ((m.replies ?? []) as Json[]).filter((r) => !r.status).length;
  if (count) {
    const badge = svg('g', { class: 'rv-said' }), n = svg('text', { x: box[2] + 2.6, y: box[1] + 0.9, class: 'rv-said-n' });
    n.textContent = String(count);
    badge.append(svg('circle', { cx: box[2] + 2.6, cy: box[1], r: 2.2 }), n);
    g.append(badge);
  }
  return g;
}

export function itemNode(it: Json): SVGElement {
  const p = (it.pts ?? []) as number[][];
  const g = svg('g', { class: `rv-item rv-${it.kind}${it.flag === 'check' ? ' is-check' : ''}${it.superseded ? ' is-old' : ''}` });
  g.dataset.item = String(it.id);
  g.style.setProperty('--rv-ink', itemColour(it));
  if (it.kind === 'length') g.append(svg('polyline', { points: p.map((q) => q.join(',')).join(' '), class: 'rv-take' }));
  else if (it.kind === 'area') {
    const d = [p, ...((it.holes ?? []) as number[][][])].map((r) => `M ${r.map((q) => q.join(' ')).join(' L ')} Z`).join(' ');
    g.append(svg('path', { d, 'fill-rule': 'evenodd', class: 'rv-take rv-take-fill' }));
  } else for (const q of p) g.append(svg('circle', { cx: q[0], cy: q[1], r: 2.2, class: 'rv-take-dot' }));
  if (p.length) {
    const tx = svg('text', { x: p[0][0] + 2, y: p[0][1] - 2, class: 'rv-label' });
    tx.textContent = `${it.name}${it.quantity != null ? ` ${Number(it.quantity).toFixed(it.unit === 'each' ? 0 : 2)} ${unitWord(it.unit)}` : ''}`;
    g.append(tx);
  }
  return g;
}

function pinNode(p: Json): SVGElement {
  const g = svg('g', { class: 'rv-pin' }), tx = svg('text', { x: p.at[0] + 4, y: p.at[1] + 1.5, class: 'rv-label' });
  tx.textContent = `${p.id} ${p.title}`;
  g.append(svg('circle', { cx: p.at[0], cy: p.at[1], r: 3.2, class: 'rv-pin-dot' }), tx);
  return g;
}

function voiceNode(v: Json): SVGElement {
  const g = svg('g', { class: 'rv-voice' });
  g.dataset.voice = String(v.id);
  g.append(svg('circle', { cx: v.at[0], cy: v.at[1], r: 3.2 }), svg('path', { d: `M ${v.at[0] - 1.2} ${v.at[1] - 1.8} L ${v.at[0] + 1.8} ${v.at[1]} L ${v.at[0] - 1.2} ${v.at[1] + 1.8} Z`, class: 'rv-play' }));
  return g;
}

/** Draws what lies on one sheet and leaves alone every node whose record is unchanged. */
export class SheetInk {
  private had = new Map<string, { sig: string; node: SVGElement }>();
  private order = '';

  constructor(private readonly host: SVGGElement) {}

  clear(): void { this.had.clear(); this.order = ''; this.host.replaceChildren(); }

  paint(set: string, page: number): { fresh: SVGElement[]; changed: boolean } {
    const R = bim.review, here = (x: Json): boolean => x.set === set && Number(x.page) === page;
    const next = new Map<string, { sig: string; node: SVGElement }>(), fresh: SVGElement[] = [];
    const put = (key: string, rec: Json, make: (r: Json) => SVGElement, more = ''): void => {
      const sig = JSON.stringify(rec) + more, was = this.had.get(key);
      if (was && was.sig === sig) { next.set(key, was); return; }
      const node = make(rec);
      fresh.push(node);
      next.set(key, { sig, node });
    };
    for (const m of (R?.marks ?? []) as Json[]) if (here(m)) put(`m${m.id}`, m, markNode);
    for (const it of (R?.takeoff?.items ?? []) as Json[]) if (here(it)) put(`i${it.id}`, it, itemNode, itemColour(it));
    for (const p of (R?.punch ?? []) as Json[]) if (here(p) && p.at) put(`p${p.id}`, p, pinNode);
    for (const v of (R?.voice ?? []) as Json[]) if (here(v)) put(`v${v.id}`, v, voiceNode);
    const order = [...next.keys()].join('|'), changed = fresh.length > 0 || order !== this.order;
    if (changed) {
      const list = [...next.values()].map((x) => x.node), now = new Set<Node>(list);
      for (const n of [...this.host.childNodes]) if (!now.has(n)) n.remove();
      list.forEach((n, i) => { const at = this.host.childNodes[i] ?? null; if (at !== n) this.host.insertBefore(n, at); });
    }
    this.had = next;
    this.order = order;
    return { fresh, changed };
  }
}
