import '../styles/manual.css';
import { Dialog } from './dialogs';
import { el, patchList, q, setClass, setHidden, setText } from './dom';
import { t } from './i18n';
import { manualPage, type Chapter } from './manual-text';
import { openAddress, REPOSITORY } from './report-issue';
import { toast } from './toast';

const MOST = 60;
const ONLINE = `${REPOSITORY}/blob/main/docs/MANUAL.md`;

interface Entry { key: string; title: string; line: string; level: number; at: HTMLElement }

const flat = (s: string): string => s.toLowerCase().replace(/\s+/g, ' ').trim();

class ManualWindow extends Dialog {
  private readonly find = el<HTMLInputElement>('<input class="cv-input mn-find" type="search" spellcheck="false" autocomplete="off">');
  private readonly list = el('<nav class="mn-list"></nav>');
  private readonly none = el('<p class="cv-note mn-none" hidden></p>');
  private readonly page = el('<article class="mn-page" tabindex="0" translate="no" lang="en"></article>');
  private chapters: Entry[] = [];
  private shown: Entry[] = [];
  private blocks: Array<{ node: HTMLElement; text: string; chapter: Entry }> = [];
  private marked: HTMLElement | null = null;

  constructor(source: string) {
    super('FormCAD Manual', 1040);
    q(this.scrim, '.cv-dialog').classList.add('mn-window');
    const made = manualPage(source);
    this.page.innerHTML = made.html;
    this.find.placeholder = t('Search the manual');
    this.find.setAttribute('aria-label', t('Search the manual'));
    this.list.setAttribute('aria-label', t('Chapters'));
    setText(this.none, t('Nothing in the manual matches.'));
    const side = el('<div class="mn-side"></div>');
    side.append(this.find, this.none, this.list);
    const box = el('<div class="mn"></div>');
    box.append(side, this.page);
    this.body.append(box);
    this.chapters = made.chapters.map((c: Chapter) => ({ key: c.id, title: c.title, line: '', level: c.level, at: q(this.page, `#${CSS.escape(`mn-${c.id}`)}`) }));
    let here = this.chapters[0];
    const byNode = new Map(this.chapters.map((c) => [c.at, c]));
    for (const node of Array.from(this.page.children) as HTMLElement[]) {
      here = byNode.get(node) ?? here;
      const parts = node.matches('ul, ol') ? Array.from(node.children) as HTMLElement[] : node.matches('table') ? Array.from(node.querySelectorAll<HTMLElement>('tr')) : [node];
      if (here) for (const n of parts) this.blocks.push({ node: n, text: flat(n.textContent ?? ''), chapter: here });
    }
    this.find.addEventListener('input', () => this.fill());
    this.find.addEventListener('keydown', (e) => { if (e.key === 'Enter' && this.shown[0]) { e.preventDefault(); this.go(this.shown[0]); } });
    this.list.addEventListener('click', (e) => {
      const key = (e.target as Element).closest<HTMLElement>('[data-key]')?.dataset.key;
      const entry = this.shown.find((x) => x.key === key);
      if (entry) this.go(entry);
    });
    this.page.addEventListener('click', (e) => {
      const a = (e.target as Element).closest('a');
      if (!a) return;
      e.preventDefault();
      if (a.hasAttribute('data-out')) { void openAddress(a.href); return; }
      this.page.querySelector(`#${CSS.escape(`mn-${decodeURIComponent(a.hash.slice(1))}`)}`)?.scrollIntoView();
    });
    this.button('Open Online', 'ghost', () => { void openAddress(ONLINE).catch(() => toast(t('The browser could not be opened.'), 'error')); });
    this.button('Close', 'primary', () => this.close());
    this.fill();
  }

  look(words = ''): void {
    this.find.value = words;
    this.fill();
    this.open(this.find);
    if (words && this.shown[0]) this.go(this.shown[0]);
  }

  private fill(): void {
    const typed = flat(this.find.value).split(' ').filter(Boolean);
    if (!typed.length) this.shown = this.chapters;
    else {
      this.shown = this.chapters.filter((c) => typed.every((w) => flat(c.title).includes(w)));
      for (let i = 0; i < this.blocks.length && this.shown.length < MOST; i++) {
        const b = this.blocks[i];
        if (b.node === b.chapter.at || !typed.every((w) => b.text.includes(w))) continue;
        const plain = (b.node.textContent ?? '').replace(/\s+/g, ' ').trim(), at = b.text.indexOf(typed[0]);
        const from = at > 24 ? plain.lastIndexOf(' ', at - 16) + 1 : 0;
        this.shown.push({ key: `b${i}`, title: b.chapter.title, line: `${from ? '...' : ''}${plain.slice(from, from + 110)}`, level: 0, at: b.node });
      }
    }
    patchList(this.list, this.shown, {
      key: (x) => x.key,
      create: () => el('<button class="mn-item" type="button" translate="no"><span class="mn-title"></span><span class="mn-line"></span></button>'),
      update: (n, x) => {
        setText(q(n, '.mn-title'), x.title);
        setText(q(n, '.mn-line'), x.line);
        setHidden(q(n, '.mn-line'), !x.line);
        setClass(n, 'is-sub', x.level === 3);
      },
    });
    setHidden(this.none, this.shown.length > 0);
    this.list.scrollTop = 0;
  }

  private go(x: Entry): void {
    setClass(this.marked, 'is-found', false);
    this.marked = x.line ? x.at : null;
    setClass(this.marked, 'is-found', true);
    this.page.scrollTop += x.at.getBoundingClientRect().top - this.page.getBoundingClientRect().top - 16;
  }
}

let view: ManualWindow | null = null;

/** The manual of this version, from inside the app, so it opens without a network too. */
export async function showManual(words = ''): Promise<void> {
  try {
    view ??= new ManualWindow((await import('../../../docs/MANUAL.md?raw')).default);
  } catch {
    toast(t('The manual is not in this build. It opens in your browser.'), 'error');
    void openAddress(ONLINE);
    return;
  }
  view.look(words);
}
