import { ApiError, call, token } from '../io/api';
import { el, q, setHidden, setText } from './dom';
import { onLanguage, t } from './i18n';
import { selectRow, toggleRow } from './panels/controls';
import { buttonRow, textRow } from './panels/pref-rows';
import { registerDockPanel } from './dock';
import { toast } from './toast';

export interface Provider { id: string; kind: 'preset' | 'custom'; name: string; base_url: string; model: string; key_ref: string }
interface KeyView { id: string; present: boolean; last4: string | null }
interface Preset { id: string; name: string; base_url: string; local: boolean }
export interface ProviderState { providers: { active: string; list: Provider[] }; assistant: { enabled: boolean }; keys: KeyView[]; presets: Preset[] }

const ASK_TIMEOUT_MS = 300000;
let state: ProviderState | null = null;
const listeners = new Set<(s: ProviderState) => void>();

const publish = (s: ProviderState): ProviderState => { state = s; for (const fn of listeners) fn(s); return s; };
export const providerState = (): ProviderState | null => state;
export const onProviders = (fn: (s: ProviderState) => void): void => { listeners.add(fn); if (state) fn(state); };

export const loadProviders = async (): Promise<ProviderState> => publish(await call<ProviderState>('GET', '/api/providers'));
const saveProviders = async (body: Partial<{ providers: ProviderState['providers']; assistant: { enabled: boolean } }>): Promise<ProviderState> =>
  publish(await call<ProviderState>('PUT', '/api/providers', body));

const fail = (e: unknown): void => { toast(e instanceof ApiError ? e.message : String(e), 'error'); };

function active(s: ProviderState): Provider | undefined {
  return s.providers.list.find((p) => p.id === s.providers.active);
}

function patchActive(change: Partial<Provider>): void {
  const s = state;
  if (!s) return;
  const list = s.providers.list.map((p) => (p.id === s.providers.active ? { ...p, ...change } : p));
  void saveProviders({ providers: { active: s.providers.active, list } }).catch(fail);
}

export function providerRows(): HTMLElement[] {
  const enabled = toggleRow('Turn on the assistant', (on) => { void saveProviders({ assistant: { enabled: on } }).catch(fail); });
  const chooser = selectRow('Provider', [], (id) => {
    const s = state;
    if (s) void saveProviders({ providers: { active: id, list: s.providers.list } }).catch(fail);
  });
  const address = textRow('Address', (v) => patchActive({ base_url: v.trim() }), 'https://');
  const name = textRow('Name', (v) => patchActive({ name: v.trim() }));
  const model = textRow('Model', (v) => patchActive({ model: v.trim() }));
  const picks = selectRow('Models the provider lists', [], (v) => { if (v) patchActive({ model: v }); });
  const load = buttonRow('Model list', 'Load Models', () => {
    const p = state && active(state);
    if (!p) return;
    load.button.disabled = true;
    void call<{ models: { id: string }[] }>('GET', `/api/providers/models?id=${encodeURIComponent(p.id)}`)
      .then((r) => {
        const sel = q<HTMLSelectElement>(picks.el, 'select');
        sel.replaceChildren(...[{ id: '' }, ...r.models].map((m) => { const o = document.createElement('option'); o.value = m.id; o.textContent = m.id || t('Choose a model'); return o; }));
        sel.value = r.models.some((m) => m.id === p.model) ? p.model : '';
        setHidden(picks.el, r.models.length === 0);
      })
      .catch(fail)
      .finally(() => { load.button.disabled = false; });
  }, 'ghost');
  const key = textRow('Key', () => undefined, '');
  const keyBox = q<HTMLInputElement>(key.el, 'input');
  keyBox.type = 'password';
  const keyNote = el('<p class="cv-note cv-prefs-reserve" role="status"></p>');
  const saveKey = buttonRow('Store the key', 'Save Key', () => {
    const p = state && active(state);
    if (!p || !keyBox.value.trim()) return;
    void call<ProviderState>('POST', '/api/providers/key', { id: p.id, key: keyBox.value }).then((s) => { keyBox.value = ''; publish(s); }).catch(fail);
  });
  const clearKey = buttonRow('Forget the key', 'Clear Key', () => {
    const p = state && active(state);
    if (p) void call<ProviderState>('POST', '/api/providers/key', { id: p.id, key: '' }).then(publish).catch(fail);
  }, 'ghost');
  const custom = buttonRow('Your own provider', 'Add Custom Provider', () => {
    const s = state;
    if (!s) return;
    const n = s.providers.list.filter((p) => p.kind === 'custom').length + 1;
    const id = `custom-${n}`;
    const row: Provider = { id, kind: 'custom', name: `${t('My provider')} ${n}`, base_url: 'https://', model: '', key_ref: `provider:${id}` };
    void saveProviders({ providers: { active: id, list: [...s.providers.list, row] } }).catch(fail);
  }, 'ghost');
  const note = el('<p class="cv-note"></p>');
  const paintNote = (): void => setText(note, t('Keys are kept in this computer\'s secret store, never in a drawing, and are sent only to the provider\'s own address. The assistant uses FormCAD\'s own commands through the model\'s tool calls.'));
  paintNote();
  onLanguage(paintNote);
  setHidden(picks.el, true);

  onProviders((s) => {
    enabled.set(s.assistant.enabled);
    const sel = q<HTMLSelectElement>(chooser.el, 'select');
    if (sel.options.length !== s.providers.list.length || s.providers.list.some((p, i) => sel.options[i]?.value !== p.id || sel.options[i]?.textContent !== p.name)) {
      sel.replaceChildren(...s.providers.list.map((p) => { const o = document.createElement('option'); o.value = p.id; o.textContent = p.name; return o; }));
    }
    sel.value = s.providers.active;
    const p = active(s);
    if (!p) return;
    const preset = s.presets.find((x) => x.id === p.id);
    const editable = p.kind === 'custom' || !!preset?.local;
    address.set(p.base_url);
    q<HTMLInputElement>(address.el, 'input').readOnly = !editable;
    setHidden(name.el, p.kind !== 'custom');
    name.set(p.name);
    model.set(p.model);
    const k = s.keys.find((x) => x.id === p.id);
    setText(keyNote, k?.present ? (k.last4 ? t('A key ending in {last4} is stored.').replace('{last4}', k.last4) : t('A key is stored.')) : t('No key is stored for this provider.'));
    clearKey.button.disabled = !k?.present;
  });
  void loadProviders().catch(() => undefined);
  return [enabled.el, chooser.el, name.el, address.el, model.el, load.el, picks.el, key.el, saveKey.el, keyNote, clearKey.el, custom.el, note];
}

async function ask(question: string): Promise<{ text: string; steps: { tool: string; ok: boolean }[] }> {
  const ctl = new AbortController();
  const timer = window.setTimeout(() => ctl.abort(), ASK_TIMEOUT_MS);
  try {
    const tok = token();
    const res = await fetch('/api/assistant', { method: 'POST', headers: { 'Content-Type': 'application/json', ...(tok ? { 'X-FormCAD-Token': tok } : {}) }, body: JSON.stringify({ question }), signal: ctl.signal });
    const body = await res.json().catch(() => ({})) as { detail?: string; text?: string; steps?: { tool: string; ok: boolean }[] };
    if (!res.ok) throw new ApiError(res.status, body.detail ?? res.statusText);
    return { text: body.text ?? '', steps: body.steps ?? [] };
  } finally {
    window.clearTimeout(timer);
  }
}

registerDockPanel({
  id: 'assistant',
  label: 'Assistant',
  icon: 'agentChat',
  order: 90,
  build: (body) => {
    const off = el('<div class="cv-assistant-off"><p class="cv-note"></p><button class="cv-btn" type="button"></button></div>');
    const on = el('<div class="cv-assistant"><div class="cv-assistant-log" role="log" aria-live="polite"></div><div class="cv-assistant-ask"><textarea class="cv-input" rows="3" spellcheck="true"></textarea><button class="cv-btn cv-btn-primary" type="button"></button></div><p class="cv-note cv-prefs-reserve" role="status"></p></div>');
    const log = q(on, '.cv-assistant-log');
    const box = q<HTMLTextAreaElement>(on, 'textarea');
    const send = q<HTMLButtonElement>(on, '.cv-btn-primary');
    const status = q(on, 'p.cv-note');
    const paint = (): void => {
      setText(q(off, 'p'), t('The assistant is off. It answers through the provider you choose and changes the drawing only with FormCAD\'s own commands.'));
      setText(q(off, 'button'), t('Open Assistant Settings'));
      setText(send, t('Ask'));
      box.placeholder = t('Ask the assistant to change this drawing');
    };
    paint();
    onLanguage(paint);
    q(off, 'button').addEventListener('click', () => { void import('./commands').then((m) => m.commands.run('settings', { section: 'Assistant' })); });
    const line = (who: 'you' | 'model', text: string): void => {
      const row = el(`<p class="cv-assistant-line is-${who}"></p>`);
      setText(row, text);
      log.append(row);
      log.scrollTop = log.scrollHeight;
    };
    const go = (): void => {
      const question = box.value.trim();
      if (!question || send.disabled) return;
      send.disabled = true;
      line('you', question);
      box.value = '';
      setText(status, t('Waiting for the provider...'));
      void ask(question)
        .then((r) => {
          line('model', r.text || t('Done.'));
          setText(status, r.steps.length ? `${t('Commands run')}: ${r.steps.map((s) => s.tool + (s.ok ? '' : ' (failed)')).join(', ')}` : '');
        })
        .catch((e: unknown) => { setText(status, e instanceof ApiError ? e.message : String(e)); })
        .finally(() => { send.disabled = false; });
    };
    send.addEventListener('click', go);
    box.addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); go(); } });
    body.append(off, on);
    setHidden(on, true);
    onProviders((s) => { setHidden(off, s.assistant.enabled); setHidden(on, !s.assistant.enabled); });
    void loadProviders().catch(() => undefined);
  },
});
