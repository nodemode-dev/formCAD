import '../../styles/routine-dialog.css';
import { api, ApiError, type CommandLineState } from '../../io/api';
import { Dialog } from '../dialogs';
import { el, patchList, setClass, setDisabled, setText } from '../dom';
import { t } from '../i18n';
import { aciHex } from '../panels/pref-rows';
import { toast } from '../toast';

export interface TilePicture {
  id: number; type: string; key: string; label: string; value: string; enabled: boolean;
  list: string[]; draw: Array<[string, ...number[]]>; attrs: Record<string, string | number | boolean>; tiles: TilePicture[];
}
export interface DialogPicture { name: string; round: number; focus: string; root: TilePicture }

const GROUPS = new Set(['row', 'column', 'boxed_row', 'boxed_column', 'radio_row', 'radio_column', 'boxed_radio_row', 'boxed_radio_column', 'concatenation', 'paragraph', 'cluster', 'dialog']);
const CH = 7.5, LINE = 15;

const bare = (s: string): string => s.replace(/&(.)/g, '$1');
const num = (v: unknown, d: number): number => (typeof v === 'number' && Number.isFinite(v) ? v : d);
const shape = (n: TilePicture): string => `${n.id}${n.type}(${n.tiles.map(shape).join()})`;

function paint(n: TilePicture): string {
  return n.draw.map((d) => {
    const c = Number(d[5]);
    const css = c === -15 || c === -2 || c === 0 ? 'var(--bg-primary)' : c < 0 ? 'var(--text-primary)' : aciHex(Math.min(255, c));
    return `${d[0]};${d.slice(1, 5).join(' ')};${css}`;
  }).join('|');
}

export class RoutineDialog extends Dialog {
  private doc = '';
  private picture: DialogPicture | null = null;
  private drawn = '';
  private quiet = false;
  private busy: Promise<void> = Promise.resolve();
  private waiting = 0;
  private readonly nodes = new Map<number, HTMLElement>();
  private readonly fields = new Map<string, HTMLInputElement | HTMLSelectElement>();
  private readonly sent = new Map<string, string>();

  constructor() {
    super('Dialog', 460);
    this.scrim.classList.add('rd-scrim');
    this.onClose = () => {
      if (this.quiet || !this.picture) return;
      const cancel = this.find((n) => n.attrs.is_cancel === true) ?? this.find((n) => n.key === 'cancel');
      void this.send(cancel ? { tile: cancel.key, reason: 1 } : null);
    };
    this.body.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' || e.target instanceof HTMLButtonElement) return;
      const ok = this.find((n) => n.attrs.is_default === true) ?? this.find((n) => n.key === 'accept');
      if (ok?.enabled) { e.preventDefault(); void this.send({ tile: ok.key, reason: 1 }); }
    });
  }

  private find(test: (n: TilePicture) => boolean, n = this.picture?.root): TilePicture | null {
    if (!n) return null;
    if (test(n)) return n;
    for (const k of n.tiles) { const hit = this.find(test, k); if (hit) return hit; }
    return null;
  }

  show(doc: string, picture: DialogPicture): void {
    const fresh = shape(picture.root) !== this.drawn || doc !== this.doc;
    this.doc = doc;
    this.picture = picture;
    this.setTitle(picture.root.label || picture.name);
    if (fresh) {
      this.nodes.clear();
      this.fields.clear();
      this.sent.clear();
      this.drawn = shape(picture.root);
      this.body.replaceChildren(this.make(picture.root));
    }
    this.fill(picture.root);
    if (!this.isOpen) { this.quiet = false; this.open(this.fields.get(picture.focus) ?? null); }
  }

  done(doc: string): void {
    if (doc !== this.doc || !this.isOpen) return;
    this.quiet = true;
    this.picture = null;
    this.drawn = '';
    this.sent.clear();
    this.close();
  }

  private send(what: { tile: string; value?: string; reason: number } | null): Promise<void> {
    const round = this.picture?.round ?? 0, doc = this.doc;
    const values = what ? this.values() : {};
    this.waiting++;
    this.busy = this.busy.then(async () => {
      try {
        const now = this.picture?.round ?? round;
        const state: CommandLineState = what ? await api.sendInput(doc, JSON.stringify({ ...what, values, round: now })) : await api.cancelCommand(doc);
        document.dispatchEvent(new CustomEvent('formcad:command-state', { detail: { doc, state } }));
      } catch (e) { toast(e instanceof ApiError || e instanceof Error ? e.message : t('The engine did not answer'), 'error'); }
      this.waiting--;
    });
    return this.busy;
  }

  private values(): Record<string, string> {
    const out: Record<string, string> = {};
    for (const [key, f] of this.fields) {
      if (f instanceof HTMLInputElement && f.type === 'radio') { if (f.checked) out[key] = '1'; }
      else out[key] = this.read(f);
    }
    return out;
  }

  private read(f: HTMLInputElement | HTMLSelectElement): string {
    if (f instanceof HTMLSelectElement) return Array.from(f.selectedOptions).map((o) => String(o.index)).join(' ');
    return f.type === 'checkbox' || f.type === 'radio' ? (f.checked ? '1' : '0') : f.value;
  }

  private changed(key: string, f: HTMLInputElement | HTMLSelectElement, reason = 1): void {
    const v = this.read(f);
    if (reason === 1 && this.sent.get(key) === v) return;
    this.sent.set(key, v);
    void this.send({ tile: key, value: v, reason });
  }

  private make(n: TilePicture, set = 0): HTMLElement {
    const a = n.attrs, w = num(a.width, 0), h = num(a.height, 0);
    let node: HTMLElement;
    if (GROUPS.has(n.type)) {
      const across = n.type.endsWith('row') || n.type === 'concatenation';
      node = el(`<div class="rd-group ${across ? 'is-row' : 'is-column'}" role="group"></div>`);
      if (n.type.startsWith('boxed')) {
        node.classList.add('is-boxed');
        const head = el('<div class="rd-legend"></div>');
        setText(head, bare(n.label));
        node.setAttribute('aria-label', bare(n.label));
        if (n.label) node.appendChild(head);
      }
      const own = n.type.includes('radio') || !set ? n.id : set;
      for (const k of n.tiles) node.appendChild(this.make(k, own));
    } else if (n.type === 'button') {
      node = el<HTMLButtonElement>('<button class="cv-btn rd-button" type="button"></button>');
      setClass(node, 'cv-btn-primary', a.is_default === true);
      setClass(node, 'cv-btn-ghost', a.is_default !== true);
      node.addEventListener('click', () => void this.send({ tile: n.key, reason: 1 }));
    } else if (n.type === 'image' || n.type === 'image_button') {
      node = el(n.type === 'image' ? '<div class="rd-image"><canvas></canvas></div>' : '<button class="rd-image" type="button"><canvas></canvas></button>');
      const c = node.querySelector('canvas') as HTMLCanvasElement;
      c.width = Math.round((w || 20) * CH);
      c.height = Math.round((h || (a.aspect_ratio ? ((w || 20) * 0.5) / Number(a.aspect_ratio) : 5)) * LINE);
      if (n.type === 'image_button') node.addEventListener('click', () => void this.send({ tile: n.key, reason: 1 }));
    } else if (n.type === 'text') {
      node = el('<div class="rd-text"></div>');
      setClass(node, 'is-error', n.key === 'error');
    } else if (n.type === 'spacer') node = el('<div class="rd-space"></div>');
    else node = this.input(n, set);
    if (w && n.type !== 'image' && n.type !== 'image_button' && !GROUPS.has(n.type)) node.style.minWidth = `min(100%, ${Math.round(w * CH)}px)`;
    if (a.alignment === 'centered') node.classList.add('is-centered');
    if (a.alignment === 'right') node.classList.add('is-right');
    this.nodes.set(n.id, node);
    return node;
  }

  private input(n: TilePicture, set: number): HTMLElement {
    const a = n.attrs, tick = n.type === 'toggle' || n.type === 'radio_button';
    const node = el<HTMLLabelElement>(`<label class="rd-field ${tick ? 'is-tick' : n.type === 'list_box' ? 'is-stack' : ''}"></label>`);
    const name = el('<span></span>');
    let f: HTMLInputElement | HTMLSelectElement;
    if (n.type === 'popup_list' || n.type === 'list_box') {
      f = el<HTMLSelectElement>('<select class="cv-input"></select>');
      if (n.type === 'list_box') { f.size = Math.max(3, Math.round(num(a.height, 8))); f.multiple = a.multiple_select === true; }
      f.addEventListener('change', () => this.changed(n.key, f));
      f.addEventListener('dblclick', () => { if (n.type === 'list_box') this.changed(n.key, f, 4); });
    } else {
      f = el<HTMLInputElement>('<input class="cv-input" spellcheck="false" autocomplete="off">');
      if (tick) { f.type = n.type === 'toggle' ? 'checkbox' : 'radio'; f.className = ''; if (n.type === 'radio_button') f.name = `rd-${set}`; }
      else if (n.type === 'slider') {
        f.type = 'range';
        f.className = '';
        f.min = String(num(a.min_value, 0));
        f.max = String(num(a.max_value, 10000));
        f.step = String(num(a.small_increment, 1));
      } else {
        f.type = a.password_char ? 'password' : 'text';
        if (typeof a.edit_limit === 'number') f.maxLength = a.edit_limit;
        if (typeof a.edit_width === 'number') f.style.width = `${Math.round(a.edit_width * CH + 18)}px`;
      }
      f.addEventListener('change', () => this.changed(n.key, f));
    }
    this.fields.set(n.key, f);
    if (tick) node.append(f, name); else node.append(name, f);
    return node;
  }

  private fill(n: TilePicture): void {
    const node = this.nodes.get(n.id);
    if (!node) return;
    if (n.type === 'button') { setText(node, bare(n.label)); setDisabled(node as HTMLButtonElement, !n.enabled); }
    else if (n.type === 'text') setText(node, n.value);
    else if (n.type === 'image' || n.type === 'image_button') this.draw(node, n);
    const f = this.fields.get(n.key);
    if (f && node.contains(f)) {
      setText(node.querySelector('span') as HTMLElement, bare(n.label));
      setClass(node, 'is-off', !n.enabled);
      f.disabled = !n.enabled;
      const known = this.sent.get(n.key);
      const newer = known !== undefined && (this.waiting > 1 || (document.activeElement === f && this.read(f) !== known));
      if (newer) return;
      if (f instanceof HTMLSelectElement) {
        patchList(f, n.list.map((text, i) => ({ text, i })), {
          key: (x) => String(x.i),
          create: (x) => { const o = document.createElement('option'); o.textContent = x.text; return o; },
          update: (o, x) => setText(o, x.text),
        });
        const on = new Set(n.value.split(' ').filter(Boolean).map(Number));
        if (n.type === 'popup_list' && n.value === '') on.add(0);
        Array.from(f.options).forEach((o, i) => { if (o.selected !== on.has(i)) o.selected = on.has(i); });
      } else if (f.type === 'checkbox' || f.type === 'radio') f.checked = n.value === '1';
      else if (f.value !== n.value) f.value = n.value;
      this.sent.set(n.key, this.read(f));
    }
    for (const k of n.tiles) this.fill(k);
  }

  private draw(node: HTMLElement, n: TilePicture): void {
    if (node instanceof HTMLButtonElement) setDisabled(node, !n.enabled);
    const c = node.querySelector('canvas') as HTMLCanvasElement, g = c.getContext('2d'), key = paint(n);
    if (!g || node.dataset.drawn === key) return;
    node.dataset.drawn = key;
    const css = (v: string): string => (v.startsWith('var(') ? getComputedStyle(node).getPropertyValue(v.slice(4, -1)).trim() : v);
    g.clearRect(0, 0, c.width, c.height);
    for (const part of key ? key.split('|') : []) {
      const [kind, at, color] = part.split(';');
      const [x1, y1, x2, y2] = at.split(' ').map(Number);
      if (kind === 'fill') { g.fillStyle = css(color); g.fillRect(x1, y1, x2, y2); continue; }
      g.strokeStyle = css(color);
      g.beginPath();
      g.moveTo(x1 + 0.5, y1 + 0.5);
      g.lineTo(x2 + 0.5, y2 + 0.5);
      g.stroke();
    }
  }
}
