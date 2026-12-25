import { live } from '../live/store';
import { el, q, setClass, setText } from '../ui/dom';
import { pickPath } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { docUrl, EngineError, req, text } from '../u8/net';
import { button } from './kit';
import { askPassword } from './review-out';
import { bim, type Json } from './store';

const MOST = 32;
const tail = (s: Json, what: string): string => `review/sets/${encodeURIComponent(String(s.id))}/${what}`;
export const mb = (bytes: unknown): string => `${Math.max(0.1, Number(bytes ?? 0) / 1048576).toFixed(1)} MB`;

export const away = (s: Json | undefined): boolean => !!s && s.here === false;
export const sendable = (s: Json): boolean => live.linked && live.status.role !== 'viewer' && s.here !== false && s.kind === 'pdf' && !s.sent;

export function chooseCopy(s: Json): void {
  const ext = String(s.kind);
  void pickPath('open', 'Choose Your Copy', String(s.file ?? ''), [{ name: `${ext.toUpperCase()}`, extensions: [ext] }], 'Choose').then((p) => { if (p) void bim.reviewCall('POST', `sets/${encodeURIComponent(String(s.id))}/relink`, { path: p }); });
}

export async function sendSet(s: Json): Promise<boolean> {
  try {
    const r = await req<{ result: Json }>('POST', docUrl(bim.docId, tail(s, 'send')));
    toast(`${s.file} · ${mb(r.result.bytes)} · ${t('The others can open it now.')}`, 'info');
    bim.schedule(0);
    return true;
  } catch (e) { toast(text(e), 'error'); return false; }
}

async function putSet(path: string, password = ''): Promise<Json | null> {
  try {
    return await req<Json>('POST', docUrl(bim.docId, 'review/sets'), { path, ...(password ? { password } : {}) });
  } catch (e) {
    if (password || !(e instanceof EngineError) || e.status !== 423) { toast(text(e), 'error'); return null; }
    const word = await askPassword();
    return word ? putSet(path, word) : null;
  }
}

export async function addSet(path: string): Promise<Json | null> {
  const r = await putSet(path);
  if (r) bim.schedule(0);
  const s = r?.result as Json | undefined;
  if (s && live.linked && live.status.role !== 'viewer' && s.kind === 'pdf') void sendSet(s);
  return r;
}

export class AwayCard {
  readonly el = el('<div class="rv-away is-off" role="status"><p class="rv-away-what"></p><p class="rv-away-how"></p><div class="rv-away-acts"></div></div>');
  private readonly own = button('Choose my copy...', () => { const s = bim.reviewSet(); if (s) chooseCopy(s); }, 'primary');
  private readonly get = button('Get it from the team server', () => { const s = bim.reviewSet(); if (s) void this.fetch(s); });
  private readonly tried = new Set<string>();
  private busy = '';
  private failed = '';

  constructor() { q(this.el, '.rv-away-acts').append(this.own, this.get); }

  paint(): boolean {
    const s = bim.rcompare ? undefined : bim.reviewSet();
    const on = away(s);
    setClass(this.el, 'is-off', !on);
    if (!on || !s) return false;
    const sent = s.sent as Json | undefined, key = `${bim.docId}|${s.id}|${sent?.sha ?? ''}`;
    if (sent && live.linked && !this.tried.has(key)) { this.tried.add(key); void this.fetch(s); }
    setText(q(this.el, '.rv-away-what'), `${s.file} ${t('is not on this computer.')}`);
    setText(q(this.el, '.rv-away-how'), this.busy === String(s.id) ? `${t('Getting it from the team server')} · ${mb(sent?.bytes)}` : this.failed || (sent ? t('Somebody sent it to the team server. Get it there, or choose your own copy.')
      : `${t('The markups are here, the file is not. Choose your own copy, or ask the person who added it to send it from the Review panel.')} ${t('PDF files up to {n} MB can be sent.').replace('{n}', String(MOST))}`));
    setClass(this.get, 'is-gone', !sent || !live.linked);
    (this.get as HTMLButtonElement).disabled = this.busy !== '';
    return true;
  }

  private async fetch(s: Json): Promise<void> {
    if (this.busy) return;
    this.busy = String(s.id);
    this.failed = '';
    queueMicrotask(() => this.paint());
    try { await req('POST', docUrl(bim.docId, tail(s, 'fetch'))); bim.schedule(0); } catch (e) { this.failed = text(e); }
    this.busy = '';
    this.paint();
  }
}
