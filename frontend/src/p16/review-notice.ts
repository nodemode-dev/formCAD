import { el, q, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { docUrl, req } from '../u8/net';
import { button } from './kit';
import { svg } from './review-over';
import { takeOver } from './review-out';
import { bim, type Json } from './store';

/** Says that the PDF was changed by somebody else, and offers to take that over. */
export function staleNotice(): { root: HTMLElement; paint(): void } {
  const root = el('<div class="rvw-stale is-off" role="status"><span></span></div>');
  root.append(button('Take over the changes', () => void takeOver(), 'primary'));
  return { root, paint() { const s = bim.reviewSet(), on = !!s?.stale && s.here !== false; setClass(root, 'is-off', !on); if (on) setText(q(root, 'span'), `${s?.file} ${t('was changed outside FormCAD.')}`); } };
}

/** The links that are in the PDF itself: a click goes to their sheet. */
export class PageLinks {
  private key = '';
  private have = new Map<string, Json[]>();

  constructor(private readonly host: SVGGElement) {}

  paint(): void {
    const s = bim.reviewSet(), key = s?.kind === 'pdf' && s.here !== false && !bim.rcompare ? `${bim.docId}|${s.id}|${s.stamp ?? ''}|${bim.rpage}` : '';
    if (key === this.key) return;
    this.key = key;
    this.host.replaceChildren();
    if (!key || !s) return;
    const got = this.have.get(key);
    if (got) { this.draw(got); return; }
    void req<Json>('GET', docUrl(bim.docId, `review/sets/${encodeURIComponent(String(s.id))}/pages/${bim.rpage}/links`)).then((r) => { const rows = (r.links ?? []) as Json[]; this.have.set(key, rows); if (key === this.key) this.draw(rows); }).catch(() => undefined);
  }

  private draw(rows: Json[]): void {
    this.host.replaceChildren(...rows.filter((r) => r.page || r.url).map((r) => {
      const b = r.box as number[], n = svg('rect', { x: b[0], y: b[1], width: b[2] - b[0], height: b[3] - b[1], class: 'rv-pagelink' }), title = svg('title', {});
      if (r.page) n.dataset.link = `${bim.rset}|${r.page}`; else n.dataset.url = String(r.url);
      title.textContent = r.page ? `${t('Go to sheet')} ${bim.pageAt(bim.rset, Number(r.page))?.label ?? r.page}` : String(r.url);
      n.append(title);
      return n;
    }));
  }
}
