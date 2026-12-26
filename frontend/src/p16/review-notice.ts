import { el, q, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { docUrl, req } from '../u8/net';
import { button } from './kit';
import { svg } from './review-over';
import { takeOver } from './review-out';
import { form } from './review-parts';
import { bim, type Json } from './store';

/** Says that the PDF was changed by somebody else, and offers to take that over. */
export function staleNotice(): { root: HTMLElement; paint(): void } {
  const root = el('<div class="rvw-stale is-off" role="status"><span></span></div>');
  root.append(button('Take over the changes', () => void takeOver(), 'primary'));
  return { root, paint() { const s = bim.reviewSet(), on = !!s?.stale && s.here !== false; setClass(root, 'is-off', !on); if (on) setText(q(root, 'span'), `${s?.file} ${t('was changed outside FormCAD.')}`); } };
}

/** The links that are in the PDF itself and the sheet numbers in its text: a click goes to their sheet. Fields of a form can be filled where they are. */
export class PageLinks {
  private key = '';
  private have = new Map<string, Json[]>();

  private readonly fields = svg('g', {});
  private fieldKey = '';

  constructor(private readonly host: SVGGElement) { host.after(this.fields); form.changed.push(() => this.paintFields()); }

  private paintFields(): void {
    const rows = bim.rcompare ? [] : form.fields.filter((f) => f.kind !== 'signature' && !f.fixed), key = `${form.asked}|${bim.rpage}|${rows.length}`;
    if (key === this.fieldKey) return;
    this.fieldKey = key;
    this.fields.replaceChildren(...rows.flatMap((f) => (f.places as Json[]).flatMap((p, i) => {
      if (Number(p.page) !== bim.rpage) return [];
      const b = p.box as number[], n = svg('rect', { x: b[0], y: b[1], width: b[2] - b[0], height: b[3] - b[1], class: 'rv-formfield' }), title = svg('title', {});
      Object.assign(n.dataset, { field: String(f.name), at: String(i) });
      title.textContent = String(f.tip || f.name);
      n.append(title);
      return [n];
    })));
  }

  paint(): void {
    const s = bim.reviewSet(), names = ((bim.review?.sets ?? []) as Json[]).map((x) => ((x.pages ?? []) as Json[]).length + String((x.pages as Json[] | undefined)?.[0]?.number ?? '')).join(','), key = s?.kind === 'pdf' && s.here !== false && !bim.rcompare ? `${bim.docId}|${s.id}|${s.path}|${s.stamp ?? ''}|${bim.rpage}|${names}` : '';
    if (bim.area === 'review') form.load();
    this.paintFields();
    if (key === this.key) return;
    this.key = key;
    this.host.replaceChildren();
    if (!key || !s) return;
    const got = this.have.get(key);
    if (got) { this.draw(got); return; }
    const ask = (what: string): Promise<Json[]> => req<Json>('GET', docUrl(bim.docId, `review/sets/${encodeURIComponent(String(s.id))}/pages/${bim.rpage}/${what}`)).then((r) => (r.links ?? []) as Json[]).catch(() => []);
    void ask('links').then(async (own) => {
      if (key !== this.key) return;
      this.draw(own);
      const more = await ask('found-links'), rows = [...own, ...more.filter((m) => !own.some((o) => { const [a, b] = [o.box as number[], m.box as number[]], x = (b[0] + b[2]) / 2, y = (b[1] + b[3]) / 2; return x >= a[0] && x <= a[2] && y >= a[1] && y <= a[3]; }))];
      this.have.set(key, rows);
      if (key === this.key && rows.length > own.length) this.draw(rows);
    });
  }

  private draw(rows: Json[]): void {
    this.host.replaceChildren(...rows.filter((r) => r.page || r.url).map((r) => {
      const b = r.box as number[], n = svg('rect', { x: b[0], y: b[1], width: b[2] - b[0], height: b[3] - b[1], class: `rv-pagelink${r.found ? ' is-found' : ''}` }), title = svg('title', {}), set = String(r.set || bim.rset), to = bim.pageAt(set, Number(r.page));
      if (r.page) n.dataset.link = `${set}|${r.page}`; else n.dataset.url = String(r.url);
      title.textContent = r.page ? `${t('Go to sheet')} ${to?.label ?? r.page}${to?.title ? ` · ${to.title}` : ''}` : String(r.url);
      n.append(title);
      return n;
    }));
  }
}
