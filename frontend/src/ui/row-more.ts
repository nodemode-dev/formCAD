import '../styles/row-more.css';
import { el, setClass } from './dom';
import { t } from './i18n';
import { icon } from './icons';

interface Item { node: HTMLElement; mark: Comment }

const gone = (n: HTMLElement): boolean => !!n.hidden || n.classList.contains('is-gone');

export interface RowOptions {
  /** What may leave the row, the first to go first. */
  items: readonly HTMLElement[];
  /** Lines between groups. One that divides nothing any more is taken out of sight. */
  lines?: string;
  /** What must stay in the row now, such as the tool in hand. */
  stays?: (node: HTMLElement) => boolean;
  /** Another button of the row already leads to all that left. */
  instead?: (out: readonly HTMLElement[]) => boolean;
}

/** A tool row that is never cut: what does not fit stands in a panel under its last button. The controls themselves move, so they keep what they do and show. */
export class RowMore {
  readonly button = el<HTMLButtonElement>(`<button class="row-more" type="button" aria-expanded="false" hidden>${icon('more3', 16)}</button>`);
  private readonly panel = el('<div class="row-more-panel" role="group" hidden></div>');
  private readonly items: Item[];
  private out: Item[] = [];
  private key = '';
  private readonly came: MutationObserver;

  constructor(private readonly row: HTMLElement, private readonly o: RowOptions) {
    this.items = o.items.map((node) => { const mark = document.createComment(''); node.before(mark); return { node, mark }; });
    row.append(this.button);
    this.button.addEventListener('click', () => (this.panel.hidden ? this.open() : this.close()));
    this.panel.addEventListener('click', (e) => { if ((e.target as Element).closest('button') && !(e.target as Element).closest('.cv-dd, [role="group"] [role="group"]')) this.close(); });
    document.addEventListener('pointerdown', (e) => {
      const at = e.target as Element;
      if (!this.panel.hidden && !this.panel.contains(at) && !this.button.contains(at) && !at.closest?.('.cv-dd-pop')) this.close();
    }, true);
    this.panel.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); this.close(); this.button.focus(); } });
    const sizes = new ResizeObserver(() => this.fit());
    const watch = (): void => { sizes.observe(row); for (const n of Array.from(row.children)) if (n !== this.button) sizes.observe(n); };
    watch();
    this.came = new MutationObserver(() => { watch(); this.fit(); });
    this.came.observe(row, { childList: true });
    void document.fonts?.ready.then(() => this.fit());
  }

  private sign(): string {
    return `${this.row.clientWidth}|${this.row.textContent?.length ?? 0}|${this.items.map((x) => (gone(x.node) ? '-' : `${x.node.textContent?.length ?? 0}${this.o.stays?.(x.node) ? '!' : ''}`)).join()}`;
  }

  /** Call it when a control of the row came, went or changed its width. */
  fit(): void {
    const { row, items, o } = this;
    if (row.clientWidth < 2) return;
    if (this.panel.previousSibling !== row) row.after(this.panel);
    const over = (): boolean => row.scrollWidth > row.clientWidth + 1;
    if (this.sign() === this.key && !over()) return;
    const held = document.activeElement;
    for (const x of this.out) x.mark.after(x.node);
    this.out = [];
    this.button.hidden = true;
    this.divide();
    for (const x of items) {
      if (!over()) break;
      if (!x.node.offsetWidth || o.stays?.(x.node)) continue;
      this.panel.prepend(x.node);
      this.out.push(x);
      this.button.hidden = !!o.instead?.(this.out.map((y) => y.node));
      this.divide();
    }
    if (!this.out.length) this.close();
    this.key = this.sign();
    this.came.takeRecords();
    const say = t('More tools');
    if (this.button.title !== say) { this.button.title = say; for (const n of [this.button, this.panel]) n.setAttribute('aria-label', say); }
    if (held instanceof HTMLElement && document.activeElement !== held && held.isConnected && held.offsetParent) held.focus({ preventScroll: true });
  }

  private divide(): void {
    if (!this.o.lines) return;
    let open = false, last: HTMLElement | null = null;
    for (const n of Array.from(this.row.children) as HTMLElement[]) {
      if (n.matches(this.o.lines)) { setClass(n, 'is-parted', !open || !!last); if (open && !last) last = n; continue; }
      if (n === this.button || !n.offsetWidth || n.matches('.rvw-grow, .bim-grow')) continue;
      open = true;
      last = null;
    }
    if (last) setClass(last, 'is-parted', true);
  }

  private open(): void {
    this.panel.hidden = false;
    const b = this.button.getBoundingClientRect(), w = this.panel.getBoundingClientRect().width;
    this.panel.style.top = `${Math.round(b.bottom + 4)}px`;
    this.panel.style.setProperty('--row-top', this.panel.style.top);
    this.panel.style.left = `${Math.round(Math.max(8, b.right - w))}px`;
    this.button.setAttribute('aria-expanded', 'true');
    this.panel.querySelector<HTMLElement>('button:not(:disabled), select, input')?.focus({ preventScroll: true });
  }

  private close(): void {
    if (this.panel.hidden) return;
    this.panel.hidden = true;
    this.button.setAttribute('aria-expanded', 'false');
  }
}
