import { el, setText } from '../ui/dom';
import { Dialog, confirmAction } from '../ui/dialogs';
import { t } from '../ui/i18n';
import { req, text } from '../u8/net';
import { button, buttons } from './kit';
import type { Json } from './store';
import { said } from './takeoff-grid';
import { options } from './takeoff-sets';

const URL = '/api/review/takeoff';
const THREE = /^[A-Z]{3}$/;

export interface Need { title: string; to: string; from: string[]; signs?: Json[]; plain?: number; had?: Json; ok: string; fixed?: boolean }
export interface Money { to: string; signs: Record<string, string>; rates: Record<string, string>; source: string }

const typed = (v: string): number => Number(v.trim().replace(/\s/g, '').replace(/,(?=\d+$)/, '.'));
const short = (v: number): string => String(Number(v.toPrecision(7)));

/** Asks which currency everything becomes, what an unclear sign stands for, and what each other currency is worth. */
class AskMoney extends Dialog {
  private readonly to = el<HTMLInputElement>('<input class="cv-input" type="text" maxlength="3" spellcheck="false" autocomplete="off">');
  private readonly rows = el('<div class="tk-money"></div>');
  private readonly rep = said();
  private readonly ok: HTMLButtonElement;
  private need: Need = { title: '', to: '', from: [], ok: '' };
  private readonly signs = new Map<string, HTMLSelectElement>();
  private readonly rates = new Map<string, HTMLInputElement>();
  private table: Json = {};
  private day = '';
  private fresh = false;
  private taken = new Map<string, string>();
  private resolve: ((v: Money | null) => void) | null = null;

  constructor() {
    super('Currency of the prices', 460);
    this.field('Change every price into', this.to);
    this.body.append(this.rows, buttons(button('Get the rates of the day...', () => void this.online())), this.rep.el);
    this.to.addEventListener('input', () => this.paint());
    this.button('Cancel', 'ghost', () => this.finish(null));
    this.ok = this.button('Go on', 'primary', () => this.take());
    this.onClose = () => this.finish(null);
  }

  async ask(need: Need): Promise<Money | null> {
    this.need = need;
    this.table = {};
    this.day = '';
    this.fresh = false;
    this.taken.clear();
    this.signs.clear();
    this.rates.clear();
    this.rows.replaceChildren();
    this.setTitle(need.title);
    setText(this.ok, t(need.ok));
    this.to.value = need.to;
    this.to.disabled = !!need.fixed;
    for (const s of need.signs ?? []) {
      const pick = el<HTMLSelectElement>('<select class="cv-input"></select>');
      options(pick, [['', t('Choose')], ...(s.could as string[]).map((c): [string, string] => [c, c])]);
      pick.addEventListener('change', () => this.paint());
      this.signs.set(String(s.sign), pick);
      this.line(`${s.sign} ${t('stands for')}`, pick, `${s.lines} ${t('lines, the first is')} ${s.first}`);
    }
    this.paint();
    this.rep.set([Number(need.plain) ? `${need.plain} ${t('prices name no currency and are taken as')} ${need.to}.` : '']);
    const done = new Promise<Money | null>((r) => { this.resolve = r; });
    this.open(this.signs.size ? [...this.signs.values()][0] : [...this.rates.values()][0] ?? this.to);
    try { const last = await req<Json>('GET', `${URL}/rates`); if (last.date) this.fill(last); } catch { /* a rate is typed then */ }
    return done;
  }

  private line(label: string, input: HTMLElement, more = ''): HTMLElement {
    const row = el('<label class="tk-money-row"><span></span></label>');
    setText(row.firstElementChild as HTMLElement, label);
    row.append(input);
    if (more) { const n = el('<small></small>'); setText(n, more); row.append(n); }
    this.rows.append(row);
    return row;
  }

  private target(): string { return this.to.value.trim().toUpperCase(); }

  private wanted(): string[] {
    const plain = Number(this.need.plain) ? [this.need.to] : [];
    return [...new Set([...this.need.from, ...plain, ...[...this.signs.values()].map((s) => s.value)])].filter((c) => THREE.test(c) && c !== this.target());
  }

  private paint(): void {
    const want = this.wanted(), to = this.target();
    for (const [c, input] of this.rates) if (!want.includes(c)) { input.closest('.tk-money-row')?.remove(); this.rates.delete(c); }
    for (const c of want) {
      if (!this.rates.has(c)) {
        const input = el<HTMLInputElement>('<input class="cv-input" type="text" inputmode="decimal" spellcheck="false" autocomplete="off">');
        input.addEventListener('input', () => { this.taken.delete(c); this.check(); });
        this.rates.set(c, input);
        this.line('', input);
      }
      const input = this.rates.get(c) as HTMLInputElement;
      setText(input.closest('.tk-money-row')?.firstElementChild as HTMLElement, `1 ${c} ${t('is worth, in')} ${to || '?'}`);
      const now = this.worth(c, to);
      if (now && (!input.value || this.taken.has(c))) { input.value = now; this.taken.set(c, now); }
    }
    this.check();
  }

  private banked(from: string, to: string): string {
    const a = Number(this.table[from]), b = Number(this.table[to]);
    return a > 0 && b > 0 ? short(b / a) : '';
  }

  /** The rate of the job goes before one that the bank gave on another day; only rates that a person asks for now take its place. */
  private worth(from: string, to: string): string {
    const had = to === this.need.to ? Number(this.need.had?.[from]) : 0, own = had > 0 ? short(had) : '';
    return this.fresh ? this.banked(from, to) || own : own || this.banked(from, to);
  }

  private source(): string {
    const to = this.target(), all = [...this.rates.keys()], today = new Date().toISOString().slice(0, 10);
    const bank = all.filter((c) => this.banked(c, to) === this.rates.get(c)?.value), own = all.filter((c) => !bank.includes(c));
    if (!bank.length) return today;
    return own.length ? `European Central Bank, ${this.day} (${bank.join(', ')}); typed ${today} (${own.join(', ')})` : `European Central Bank, ${this.day}`;
  }

  private fill(got: Json, fresh = false): void {
    this.fresh = fresh;
    this.table = got.rates as Json;
    this.day = String(got.date);
    this.paint();
    const to = this.target(), none = this.wanted().filter((c) => !Number(this.table[c]));
    const kept = this.wanted().filter((c) => this.banked(c, to) && this.taken.has(c) && this.rates.get(c)?.value !== this.banked(c, to));
    this.rep.set([`${t('Rates of')} ${this.day}, ${t('European Central Bank')}. ${t('They are for information only. When a contract names a rate, type that one.')}`,
      kept.length ? `${t('The rate this job had stays for')} ${kept.join(', ')}.` : '', none.length ? `${t('The bank has no rate for')} ${none.join(', ')}.` : '']);
  }

  private check(): void {
    const good = THREE.test(this.target()) && [...this.signs.values()].every((s) => s.value) && [...this.rates.values()].every((r) => typed(r.value) > 0);
    this.ok.disabled = !good;
  }

  private async online(): Promise<void> {
    const yes = await confirmAction(t('FormCAD goes online for this'), t('FormCAD will pull the rates of the day from the web: one small file of the European Central Bank, www.ecb.europa.eu. Nothing of your drawing, your prices or your name is sent. As with every web page, the bank sees your internet address.'), t('Get the rates'));
    if (!yes) return;
    this.rep.set([t('Asking the European Central Bank...')]);
    try { this.fill(await req<Json>('POST', `${URL}/rates/online`, { agree: true }), true); } catch (e) { this.rep.set([text(e)], true); }
  }

  private take(): void {
    this.check();
    if (this.ok.disabled) return;
    const rates = Object.fromEntries([...this.rates].map(([c, r]) => [c, String(typed(r.value))]));
    this.finish({ to: this.target(), signs: Object.fromEntries([...this.signs].map(([s, p]) => [s, p.value])), rates, source: this.source() });
  }

  private finish(v: Money | null): void {
    const done = this.resolve;
    this.resolve = null;
    if (this.isOpen) this.close();
    done?.(v);
  }
}

let dialog: AskMoney | null = null;
export const askMoney = (need: Need): Promise<Money | null> => (dialog ??= new AskMoney()).ask(need);
