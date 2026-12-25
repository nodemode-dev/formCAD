import { ropts } from '../../p16/review-view';
import { bim, type Json } from '../../p16/store';
import { el, q, setHidden, setText } from '../dom';
import { onLanguage, t } from '../i18n';

const MM: Readonly<Record<string, number>> = { m: 1000, mm: 1, ft: 304.8, in: 25.4 };
const UNIT_KEY = 'formCAD.takeoffUnit';

/** A small box under the tool that asked for it. */
class Pop {
  readonly root: HTMLElement;
  protected at: string;

  constructor(html: string, tool: string) {
    this.at = tool;
    this.root = el(`<div class="tr-pop" role="dialog" hidden>${html}</div>`);
    this.root.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Escape') { this.close(); this.anchor()?.focus(); } });
    document.addEventListener('pointerdown', (e) => {
      const at = e.target as Element;
      if (!this.root.hidden && !this.root.contains(at) && !at.closest?.(`[data-tool="${this.at}"]`)) this.close();
    }, true);
    window.addEventListener('resize', () => this.close());
  }

  protected anchor(): HTMLElement | null { return [...document.querySelectorAll<HTMLElement>(`.tr-ts [data-tool="${this.at}"]`)].find((n) => n.offsetWidth > 0) ?? null; }

  protected show(focus: HTMLElement): void {
    if (!this.root.isConnected) (document.getElementById('overlay-root') ?? document.body).append(this.root);
    const r = this.anchor()?.getBoundingClientRect() ?? new DOMRect(window.innerWidth / 2 - 130, 120, 0, 0);
    setHidden(this.root, false);
    this.root.style.left = `${Math.round(Math.max(8, Math.min(r.left, window.innerWidth - this.root.offsetWidth - 8)))}px`;
    this.root.style.top = `${Math.round(r.bottom + 6)}px`;
    focus.focus({ preventScroll: true });
    if (focus instanceof HTMLInputElement) focus.select();
  }

  close(): void { setHidden(this.root, true); }
}

export class ScalePop extends Pop {
  private readonly ratio: HTMLInputElement;
  private readonly length: HTMLInputElement;
  private readonly unit: HTMLSelectElement;
  private readonly all: HTMLInputElement;
  private readonly now: HTMLElement;

  constructor() {
    super('<p class="tr-pop-now"></p>' +
      '<form data-f="ratio"><label><span data-t="Scale"></span><span class="tr-pop-row"><b>1 :</b><input class="cv-input" type="text" inputmode="decimal" autocomplete="off" value="100"></span></label><button class="cv-btn cv-btn-primary" type="submit" data-t="Set"></button></form>' +
      '<form data-f="known"><label><span data-t="Or a length you know"></span><span class="tr-pop-row"><input class="cv-input" type="text" inputmode="decimal" autocomplete="off" value="1"><select class="cv-input" data-native><option>m</option><option>mm</option><option>ft</option><option>in</option></select></span></label><button class="cv-btn" type="submit" data-t="Click its ends"></button></form>' +
      '<label class="tr-pop-all"><input type="checkbox" checked><span data-t="Use for every sheet of the set"></span></label>', 'tr-scale');
    const [ratio, known] = [q(this.root, '[data-f="ratio"]'), q(this.root, '[data-f="known"]')];
    this.now = q(this.root, '.tr-pop-now');
    this.ratio = q(ratio, 'input');
    this.length = q(known, 'input');
    this.unit = q(known, 'select');
    this.all = q(this.root, '.tr-pop-all input');
    try { this.unit.value = localStorage.getItem(UNIT_KEY) ?? 'm'; } catch { this.unit.value = 'm'; }
    this.words();
    onLanguage(() => this.words());
    ratio.addEventListener('submit', (e) => { e.preventDefault(); const n = this.read(this.ratio); if (n) { void bim.reviewCall('POST', `sets/${encodeURIComponent(bim.rset)}/pages/${bim.rpage}/calibrate`, { scale: n, all_pages: this.all.checked }); this.close(); } });
    known.addEventListener('submit', (e) => {
      e.preventDefault();
      const n = this.read(this.length);
      if (!n) return;
      try { localStorage.setItem(UNIT_KEY, this.unit.value); } catch { void 0; }
      ropts.distance = n * (MM[this.unit.value] ?? 1);
      ropts.all = this.all.checked;
      if (bim.rtool !== 'calibrate') bim.setTool('calibrate');
      this.close();
    });
  }

  private words(): void { for (const n of this.root.querySelectorAll<HTMLElement>('[data-t]')) setText(n, t(n.dataset.t ?? '')); this.root.setAttribute('aria-label', t('Set Scale...')); }

  private read(i: HTMLInputElement): number {
    const n = Number(i.value.trim().replace(/^1\s*:\s*/, '').replace(',', '.'));
    if (Number.isFinite(n) && n > 0) return n;
    i.focus();
    i.select();
    return 0;
  }

  open(): void {
    if (!this.root.hidden) { this.close(); return; }
    if (bim.rtool === 'calibrate') { bim.setTool(''); return; }
    const pg = bim.reviewPage() as Json | undefined;
    const n = Number(pg?.scale ?? 0);
    if (n) this.ratio.value = String(Math.round(n * 1000) / 1000);
    setText(this.now, n ? `${t('This sheet is')} 1:${Math.round(n * 100) / 100}` : t('This sheet has no scale yet.'));
    this.show(this.ratio);
  }
}

export class TextPop extends Pop {
  private readonly input: HTMLInputElement;
  private mark = '';
  private last = '';

  constructor() {
    super('<form><label><span data-t="Text of the markup"></span><input class="cv-input" type="text" autocomplete="off" maxlength="400"></label><button class="cv-btn cv-btn-primary" type="submit" data-t="Place it"></button></form>', 'tr-text');
    this.input = q(this.root, 'input');
    const words = (): void => { for (const n of this.root.querySelectorAll<HTMLElement>('[data-t]')) setText(n, t(n.dataset.t ?? '')); this.root.setAttribute('aria-label', t('Text of the markup')); };
    words();
    onLanguage(words);
    q(this.root, 'form').addEventListener('submit', (e) => {
      e.preventDefault();
      if (!this.input.value.trim()) { this.input.focus(); return; }
      ropts.text = this.last = this.input.value.trim();
      this.close();
      if (bim.rtool !== this.mark) bim.setTool(this.mark);
    });
  }

  /** Words typed here belong to the text or callout they were typed for, not to the next cloud. */
  drop(): void { if (this.last && ropts.text === this.last) ropts.text = ''; }

  ask(tool: string, mark: string): void {
    if (bim.rtool === mark) { bim.setTool(''); return; }
    this.at = tool;
    this.mark = mark;
    this.input.value = ropts.text;
    this.show(this.input);
  }
}
