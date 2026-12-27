import '../styles/review.css';
import '../styles/review-pdf.css';
import { el } from '../ui/dom';
import { reviewBars } from './review-bar';
import { bindKeys } from './review-keys';
import { reviewList } from './review-list';
import { menuAt } from './review-menu';
import { searchSection } from './review-search';
import { reviewSide } from './review-side';
import { twin } from './review-twin';
import { reviewView } from './review-view';
import { bim } from './store';

/** What the panel at the right gives the sheet: the person's own tools, run by the keys 1 to 9. */
export const chest: { run: (n: number) => boolean } = { run: () => false };

reviewView.whenMounted(() => {
  const bars = reviewBars(), side = reviewSide(searchSection().root), list = reviewList();
  const main = el('<div class="rvw-main"></div>'), sheets = el('<div class="rvw-sheets"></div>');
  twin.mount();
  sheets.append(reviewView.view, twin.root);
  main.append(side.root, sheets);
  reviewView.box.append(bars.top, bars.tools, main, list.root);
  reviewView.view.addEventListener('contextmenu', (e) => { e.preventDefault(); e.stopPropagation(); menuAt(e, reviewView.at(e)); });
  bindKeys({ chest: (n) => chest.run(n), find: () => side.open('find') });
  window.addEventListener('focus', () => { if (reviewView.shown) bim.schedule(0, true); });
  const paint = (): void => {
    if (!reviewView.shown) return;
    reviewView.box.dataset.area = bim.area;
    reviewView.view.classList.toggle('is-hand', reviewView.hand && !bim.rtool);
    twin.paint();
    bars.paint(); side.paint(); list.paint();
  };
  bim.onChange(paint);
  reviewView.onShow = paint;
});

if (import.meta.env.DEV) Object.assign(window, { formcadReview: reviewView });
