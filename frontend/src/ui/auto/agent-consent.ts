import type { ConsentHost } from '../../dock/adapter';
import { Consent } from '../../dock/consent';
import { agentsApi, type AgentAnswer, type AgentQuestion } from '../../io/api-agents';
import { events } from '../../io/events';
import { el, q, setHidden, setText } from '../dom';
import { language, t } from '../i18n';

const BUTTONS: ReadonlyArray<readonly [AgentAnswer, string, string]> = [
  ['deny', 'Decline', 'cv-btn'],
  ['once', 'Allow once', 'cv-btn cv-btn-primary'],
  ['session', 'Allow until FormCAD closes', 'cv-btn'],
  ['always', 'Always allow this agent', 'cv-btn'],
];

const PROOF: Record<AgentQuestion['proof'], string> = {
  key: 'It shows the key it was set up with. A lasting permission holds for this name with this key only.',
  connection: 'The name is what the program says about itself. Until FormCAD closes, a permission holds for this connection only. Always allow holds for every program that uses this name.',
  name: 'The name is only what the program says about itself. A lasting permission holds for every program on this computer that uses this name.',
  none: 'It gave no name and no key, so it can be allowed only once.',
};

export class AgentConsent extends Consent {
  private box: HTMLDialogElement | null = null;
  private readonly asked: AgentQuestion[] = [];
  private sending = false;
  private clock = 0;
  private readonly keys = (e: KeyboardEvent): void => {
    const at = e.target as Node;
    if (this.box && (this.box.contains(at) || at === document.body || at === document.documentElement)) e.stopPropagation();
  };

  constructor(host: ConsentHost) {
    super(host);
    events.on('consent', (e) => {
      if (e.event === 'asked') this.put(e.request);
      else if (e.event === 'withdrawn' || e.event === 'answered') this.drop(e.id);
    });
    events.onState((s) => { if (s === 'open') void this.recover(); });
    void this.recover();
  }

  override get waiting(): number { return this.asked.length; }

  override isOpen(): boolean { return this.box?.open === true; }

  private async recover(): Promise<void> {
    let live: AgentQuestion[];
    try { live = (await agentsApi.get()).requests ?? []; } catch { return; }
    for (const r of [...this.asked]) if (!live.some((x) => x.id === r.id)) this.drop(r.id);
    for (const r of live) this.put(r);
  }

  private put(question: AgentQuestion): void {
    if (this.asked.some((r) => r.id === question.id)) return;
    this.asked.push(question);
    this.show();
  }

  private drop(id: string): void {
    const at = this.asked.findIndex((r) => r.id === id);
    if (at < 0) return;
    this.asked.splice(at, 1);
    this.show();
  }

  private make(): HTMLDialogElement {
    if (this.box) return this.box;
    const box = el<HTMLDialogElement>(`<dialog class="ft-consent ac" data-dock-part="consent" aria-labelledby="ac-title" aria-describedby="ac-what">
      <div class="ac-box">
        <h2 class="ac-title" id="ac-title"></h2>
        <p class="ac-count cv-note"></p>
        <p class="ac-what" id="ac-what"></p>
        <p class="ac-folder"><b></b><span dir="ltr" translate="no"></span></p>
        <p class="ac-proof cv-note"></p>
        <div class="ac-notes" dir="ltr" translate="no" tabindex="0"></div>
        <p class="ac-error" role="alert" hidden></p>
        <div class="ac-buttons"></div>
      </div>
    </dialog>`);
    const row = q(box, '.ac-buttons');
    for (const [answer, , cls] of BUTTONS) {
      const b = el<HTMLButtonElement>(`<button type="button" class="${cls}" data-answer="${answer}" data-dock-part="consent.${answer}"></button>`);
      b.addEventListener('click', () => void this.reply(answer));
      row.append(b);
    }
    box.addEventListener('cancel', (e) => { e.preventDefault(); void this.reply('deny'); });
    box.addEventListener('close', () => { window.removeEventListener('keydown', this.keys, true); this.onChange(false); });
    document.body.append(box);
    this.box = box;
    return box;
  }

  private show(): void {
    window.clearTimeout(this.clock);
    const now = Date.now();
    for (const r of [...this.asked]) if (r.expires !== undefined && r.expires <= now) this.asked.splice(this.asked.indexOf(r), 1);
    const next = Math.min(...this.asked.map((r) => r.expires ?? Infinity));
    if (Number.isFinite(next)) this.clock = window.setTimeout(() => this.show(), Math.max(50, next - now));
    const r = this.asked[0];
    if (!r) { if (this.box?.open) this.box.close(); return; }
    const box = this.make();
    const files = r.level === 'files';
    const who = r.agent || t('A program without a name');
    setText(q(box, '.ac-title'), t(files ? '{agent} asks to write files' : '{agent} asks to change your drawing').replace('{agent}', who));
    setText(q(box, '.ac-count'), t('Request {n} of {total}').replace('{n}', '1').replace('{total}', String(this.asked.length)));
    setHidden(q(box, '.ac-count'), this.asked.length < 2);
    setText(q(box, '.ac-what'), t('It asked to {what}.').replace('{what}', language() === 'en' ? r.what : `\u2068“${r.what}”\u2069`));
    const folder = q(box, '.ac-folder');
    setHidden(folder, !files);
    setText(q(folder, 'b'), t('Write files in this folder and the folders in it'));
    setText(q(folder, 'span'), r.folder ?? '');
    setText(q(box, '.ac-proof'), t(PROOF[r.proof] ?? PROOF.name));
    const notes = q(box, '.ac-notes');
    setText(notes, (r.notes ?? []).join('\n'));
    setHidden(notes, !r.notes?.length);
    setHidden(q(box, '.ac-error'), true);
    for (const [answer, label] of BUTTONS) {
      const b = q<HTMLButtonElement>(box, `[data-answer="${answer}"]`);
      setText(b, t(label));
      setHidden(b, !r.offers.includes(answer));
    }
    if (box.open) return;
    window.addEventListener('keydown', this.keys, true);
    box.showModal();
    q<HTMLButtonElement>(box, '[data-answer="deny"]').focus();
    this.onChange(true);
  }

  private async reply(answer: AgentAnswer): Promise<void> {
    const r = this.asked[0];
    if (this.sending || !r || !this.box || !r.offers.includes(answer)) return;
    this.sending = true;
    try {
      await agentsApi.answer(r.id, answer);
    } catch (err) {
      setText(q(this.box, '.ac-error'), err instanceof Error ? err.message : t('The engine did not answer'));
      setHidden(q(this.box, '.ac-error'), false);
      return;
    } finally {
      this.sending = false;
    }
    this.drop(r.id);
  }
}
