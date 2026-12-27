import { el, q, setClass, setText, setValue } from '../ui/dom';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { docUrl, req, text } from '../u8/net';
import { emptyWord, keyedList } from './kit';
import { typeOn } from './review-type';
import { bim, type Json } from './store';

const enc = encodeURIComponent;
const tail = (what: string, set = bim.rset): string => `review/sets/${enc(set)}/${what}`;
const key = (what: string): string => { const s = bim.reviewSet(); return s?.kind === 'pdf' && s.here !== false ? `${bim.docId}|${s.id}|${s.path}|${s.stamp ?? ''}|${JSON.stringify(s[what] ?? null)}` : ''; };

/** The layers of the PDF at the left of the sheet. A tick changes what is shown, never the file. */
export function layersPart(): { root: HTMLElement; paint(): void } {
  const root = el('<div class="rvw-parts"><div class="rvw-parts-list bim-list" role="list"></div><button class="bim-tab" type="button"></button></div>');
  const list = emptyWord(root.firstElementChild as HTMLElement, t('This file has no layers.')), reset = root.lastElementChild as HTMLButtonElement;
  setText(reset, t('As the file has them'));
  let rows: Json[] = [], asked = '';
  const change = async (body: Json): Promise<void> => { await bim.reviewCall('PUT', `sets/${enc(bim.rset)}/layers`, body); };
  reset.addEventListener('click', () => void change({ reset: true }));
  const render = keyedList<Json>(list, (r) => {
    if (!r.id) return el('<div class="rvw-part is-head" role="listitem"><span></span></div>');
    const n = el('<label class="rvw-part" role="listitem"><input type="checkbox"><span></span></label>'), box = q<HTMLInputElement>(n, 'input');
    box.addEventListener('change', () => void change({ layers: { [String(n.dataset.id)]: box.checked } }));
    return n;
  }, (n, r) => {
    n.dataset.id = String(r.id);
    n.style.setProperty('--rvw-level', String(r.level ?? 0));
    setText(q(n, 'span'), String(r.name));
    n.title = String(r.name);
    const box = n.querySelector('input');
    if (box && box.checked !== !!r.on) box.checked = !!r.on;
  }, (r) => `${r.i}|${r.id}`);
  return {
    root,
    paint() {
      const now = key('layers');
      setClass(reset, 'is-gone', !bim.reviewSet()?.layers);
      if (now === asked) return;
      asked = now;
      if (!now) { rows = []; render(rows); return; }
      void req<Json>('GET', docUrl(bim.docId, tail('layers'))).then((r) => { if (now !== asked) return; rows = ((r.layers ?? []) as Json[]).map((x, i) => ({ ...x, i })); render(rows); }).catch((e) => toast(text(e), 'error'));
    },
  };
}

/** What the form of the set on the desk holds, for the list at the left and for the sheet itself. */
export const form = {
  fields: [] as Json[], xfa: false, asked: '', open: null as null | ((name: string) => void), changed: [] as Array<() => void>,
  load(): void {
    const now = key('form');
    if (now === this.asked) return;
    this.asked = now;
    if (!now) { this.fields = []; this.tell(); return; }
    void req<Json>('GET', docUrl(bim.docId, tail('form'))).then((r) => { if (now !== this.asked) return; this.fields = (r.fields ?? []) as Json[]; this.xfa = !!r.xfa; this.tell(); }).catch(() => undefined);
  },
  tell(): void { for (const f of this.changed) f(); },
  async set(name: string, value: unknown): Promise<void> { await bim.reviewCall('PUT', `sets/${enc(bim.rset)}/form`, { values: { [name]: value } }); },
};

/** A click on a field of the sheet: ticks it, or lets the person type in its place. */
export async function fillHere(frame: HTMLElement, name: string, at: number, size: [number, number]): Promise<void> {
  const f = form.fields.find((x) => x.name === name), place = ((f?.places ?? []) as Json[])[at];
  if (!f || !place) return;
  if (f.fixed) { toast(t('This field cannot be changed.'), 'info'); return; }
  if (f.kind === 'check') { await form.set(name, f.value ? '' : place.is); return; }
  if (f.kind === 'radio') { await form.set(name, place.is); return; }
  if (f.kind === 'signature') { toast(t('A digital signature needs a program that holds your certificate.'), 'info'); return; }
  if (f.kind !== 'text' && f.kind !== 'lines') { form.open?.(name); return; }
  const b = place.box as number[];
  const said = await typeOn(frame, { at: [b[0], b[1]], page: size, start: String(f.value ?? ''), width: b[2] - b[0], size: Math.min(5, (b[3] - b[1]) * 0.7), one: f.kind === 'text', hint: String(f.tip || f.name) });
  if (said !== null && said !== String(f.value ?? '')) await form.set(name, said);
}

export function formPart(go: (page: number, box: number[]) => void): { root: HTMLElement; paint(): void } {
  const root = el('<div class="rvw-parts"><div class="rvw-parts-list bim-list" role="list"></div><button class="bim-tab" type="button"></button></div>');
  const list = emptyWord(root.firstElementChild as HTMLElement, t('This file has no form fields.')), clear = root.lastElementChild as HTMLButtonElement;
  setText(clear, t('Take back what I filled in'));
  clear.addEventListener('click', () => void bim.reviewCall('PUT', `sets/${enc(bim.rset)}/form`, { clear: true }));
  const render = keyedList<Json>(list, (f) => {
    const n = el('<div class="rvw-field" role="listitem"><button class="rvw-field-name" type="button"></button></div>'), name = n.firstElementChild as HTMLButtonElement;
    const jump = (): void => { const x = form.fields.find((y) => y.name === n.dataset.name), p = (x?.places as Json[] | undefined)?.[0]; if (p) go(Number(p.page), p.box as number[]); };
    name.addEventListener('click', jump);
    let c: HTMLElement;
    if (f.kind === 'check') { c = el('<input type="checkbox">'); c.addEventListener('change', () => void form.set(String(n.dataset.name), (c as HTMLInputElement).checked)); } else if (f.kind === 'radio' || f.kind === 'choice' || f.kind === 'list') {
      const rows = f.kind === 'radio' ? (f.places as Json[]).map((p) => [String(p.is), String(p.is)]) : f.options as string[][];
      c = el('<select class="bim-select"></select>');
      (c as HTMLSelectElement).append(new Option('', ''), ...rows.map((o) => new Option(o[1], o[0])));
      c.addEventListener('change', () => void form.set(String(n.dataset.name), (c as HTMLSelectElement).value));
    } else if (f.kind === 'signature') c = el('<em></em>');
    else {
      c = el(f.kind === 'lines' ? '<textarea class="cv-input" rows="3"></textarea>' : '<input class="cv-input" type="text" autocomplete="off">');
      c.addEventListener('keydown', (e) => { e.stopPropagation(); if ((e as KeyboardEvent).key === 'Enter' && f.kind !== 'lines') c.blur(); });
      c.addEventListener('change', () => void form.set(String(n.dataset.name), (c as HTMLInputElement).value));
    }
    c.classList.add('rvw-field-in');
    n.append(c);
    return n;
  }, (n, f) => {
    n.dataset.name = String(f.name);
    setText(n.firstElementChild, `${f.tip || f.name}${f.needed ? ' *' : ''}`);
    (n.firstElementChild as HTMLElement).title = String(f.name);
    const c = n.lastElementChild as HTMLInputElement;
    c.setAttribute('aria-label', String(f.tip || f.name));
    if (f.kind === 'signature') { setText(c, t(f.value ? 'Signed' : 'Not signed')); return; }
    c.disabled = !!f.fixed;
    const v = Array.isArray(f.value) ? String(f.value[0] ?? '') : String(f.value ?? '');
    if (f.kind === 'check') { if (c.checked !== !!v) c.checked = !!v; } else if (document.activeElement !== c) { if (c instanceof HTMLSelectElement) setValue(c, v); else if (c.value !== v) c.value = v; }
  }, (f) => `${bim.docId}|${bim.rset}|${f.name}|${f.kind}`);
  form.changed.push(() => render(form.fields));
  form.open = (name) => { const c = [...list.children].find((x) => (x as HTMLElement).dataset.name === name)?.lastElementChild as HTMLElement | undefined; c?.scrollIntoView({ block: 'nearest' }); c?.focus(); };
  return { root, paint() { setClass(clear, 'is-gone', !bim.reviewSet()?.form); form.load(); } };
}
