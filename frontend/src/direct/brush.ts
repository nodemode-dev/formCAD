import { MEDIA } from '../canvas/media';
import { library, type Appearance } from '../render/net';
import { swatch } from '../render/materials';
import { commands } from '../ui/commands';
import { el, q, setClass, setDisabled, setText, setValue } from '../ui/dom';
import { docStore } from '../ui/doc-store';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { button, buttons, numberCtl } from '../u8/ui';
import type { PictureSet } from '../render/looks';
import { direct, type Args, type Made } from './api';

const PICTURE: FileKind[] = [{ name: 'Picture', extensions: ['png', 'jpg', 'jpeg', 'webp'] }];

export type Brush = { kind: 'colour'; colour: string } | { kind: 'material'; name: string } | { kind: 'picture'; path: string; name: string } | { kind: 'look'; look: Args } | { kind: 'none' };

const tail = (path: string): string => path.split(/[\\/]/).pop() ?? path;

class BrushStore {
  now: Brush = { kind: 'colour', colour: MEDIA.paints[4] };
  rows: Appearance[] = [];
  last: { doc: string; body: number; face: number | null; args: Args; picture: PictureSet | null } | null = null;
  picking = false;
  private asked = false;
  private readonly listeners = new Set<() => void>();
  run: ((command: string, args: Args) => Promise<Made | null>) | null = null;

  constructor() { direct.onChange(() => this.follow()); }

  onChange(fn: () => void): () => void { this.listeners.add(fn); return () => { this.listeners.delete(fn); }; }
  emit(): void { for (const fn of this.listeners) fn(); }

  private follow(): void {
    const at = this.last;
    if (!at) return;
    const rows = at.doc === direct.doc ? direct.state?.looks?.[String(at.body)] ?? [] : [];
    const row = rows.find((r) => r.set && (at.face === null || !r.faces.length || r.faces.includes(at.face)));
    const next = row?.set ?? null;
    if (JSON.stringify(next) === JSON.stringify(at.picture)) return;
    at.picture = next;
    this.emit();
  }

  take(b: Brush): void { this.now = b; this.picking = false; this.emit(); }

  get words(): string {
    const b = this.now;
    if (b.kind === 'colour') return b.colour;
    if (b.kind === 'material') return b.name;
    if (b.kind === 'picture') return b.name;
    if (b.kind === 'none') return t('Take off');
    const look = b.look as { material?: { name?: string }; picture?: { name?: string } };
    return look.picture?.name || look.material?.name || t('Picked up');
  }

  args(): Args {
    const b = this.now;
    if (b.kind === 'colour') return { colour: b.colour };
    if (b.kind === 'material') return { material: b.name };
    if (b.kind === 'picture') return { path: b.path };
    if (b.kind === 'look') return { look: b.look };
    return { colour: 'none' };
  }

  applied(args: Args, made: Made | null): void {
    if (!made) return;
    const face = Array.isArray(args.faces) ? Number(args.faces[0]) : null;
    this.last = { doc: docStore.activeId ?? '', body: Number(args.body ?? (args.handles as number[] | undefined)?.[0] ?? 0), face, args, picture: null };
    this.follow();
    this.emit();
  }

  async adjust(change: Partial<PictureSet>): Promise<void> {
    const at = this.last;
    if (!at?.picture || at.doc !== docStore.activeId || !this.run) return;
    await this.run('paintface', { ...at.args, ...change });
  }

  async picture(): Promise<boolean> {
    const path = await pickPath('open', 'Picture for Faces', '', PICTURE, 'Use');
    if (!path) return false;
    this.take({ kind: 'picture', path, name: tail(path) });
    return true;
  }

  async load(force = false): Promise<void> {
    if (this.asked && !force) return;
    this.asked = true;
    try { this.rows = (await library()).appearances; this.emit(); } catch { this.asked = false; }
  }
}

export const brush = new BrushStore();

export function materialRow(onTake: () => void): { el: HTMLElement; paint: () => void } {
  const root = el('<label class="cv-field dx-matrow"><span></span><span class="dx-mat"><i class="dx-swatch is-flat"></i><select class="cv-input"></select></span></label>');
  setText(q(root, 'span'), t('Material'));
  const sel = q<HTMLSelectElement>(root, 'select');
  const dot = q<HTMLElement>(root, 'i');
  const first = document.createElement('option');
  first.value = '';
  sel.appendChild(first);
  let sig = '';
  sel.addEventListener('change', () => { if (sel.value) { brush.take({ kind: 'material', name: sel.value }); onTake(); } });
  const paint = (): void => {
    setText(first, t('Choose a material'));
    const now = brush.rows.map((r) => r.name).join('|');
    if (now !== sig) {
      sig = now;
      const groups = new Map<string, HTMLOptGroupElement>();
      sel.replaceChildren(first);
      for (const r of brush.rows) {
        let g = groups.get(r.category);
        if (!g) { g = document.createElement('optgroup'); g.label = t(r.category.charAt(0).toUpperCase() + r.category.slice(1)); groups.set(r.category, g); sel.appendChild(g); }
        const o = document.createElement('option');
        o.value = r.name;
        o.textContent = r.name;
        g.appendChild(o);
      }
    }
    const name = brush.now.kind === 'material' ? brush.now.name : '';
    setValue(sel, name);
    const row = brush.rows.find((r) => r.name === name);
    const c = row ? swatch(row) : 'transparent';
    if (dot.style.getPropertyValue('--dx-swatch') !== c) dot.style.setProperty('--dx-swatch', c);
  };
  return { el: root, paint };
}

export function pictureRows(onTake: () => void): { el: HTMLElement; paint: () => void } {
  const root = el('<div class="dx-pic"></div>');
  const choose = button('Picture...', () => { void brush.picture().then((ok) => { if (ok) onTake(); }); });
  const name = el('<p class="u8-note dx-picname"></p>');
  const w = numberCtl('Width', 0, () => { const v = w.get(), p = brush.last?.picture; if (v && v > 0 && p) void brush.adjust({ size: keep.checked ? [v, (v * p.px[1]) / p.px[0]] : [v, p.size[1]] }); });
  const h = numberCtl('Height', 0, () => { const v = h.get(), p = brush.last?.picture; if (v && v > 0 && p) void brush.adjust({ size: keep.checked ? [(v * p.px[0]) / p.px[1], v] : [p.size[0], v] }); });
  const ratio = el('<label class="cv-field cv-check"><span></span><input type="checkbox" checked></label>');
  setText(q(ratio, 'span'), t('Keep the proportions'));
  const keep = q<HTMLInputElement>(ratio, 'input');
  const turn = numberCtl('Turn (degrees)', 0, () => { const v = turn.get(); if (v !== null) void brush.adjust({ turn: v }); });
  const x = numberCtl('Offset right', 0, () => { const p = brush.last?.picture, v = x.get(); if (p && v !== null) void brush.adjust({ offset: [v, p.offset[1]] }); });
  const y = numberCtl('Offset up', 0, () => { const p = brush.last?.picture, v = y.get(); if (p && v !== null) void brush.adjust({ offset: [p.offset[0], v] }); });
  root.append(buttons(choose), name, w.el, h.el, ratio, turn.el, x.el, y.el);
  const show = (n: number): number => Number(n.toFixed(4));
  const paint = (): void => {
    const p = brush.last && brush.last.doc === docStore.activeId ? brush.last.picture : null;
    setText(name, p ? `${p.name || t('Picture')} · ${p.px[0]} x ${p.px[1]}` : brush.now.kind === 'picture' ? `${brush.now.name} · ${t('click a face')}` : t('Put a picture on a face, then set its size, turn and offset here.'));
    for (const c of [w, h, turn, x, y]) setDisabled(c.input as HTMLInputElement, !p);
    if (!p) return;
    if (document.activeElement !== w.input) w.set(show(p.size[0]));
    if (document.activeElement !== h.input) h.set(show(p.size[1]));
    if (document.activeElement !== turn.input) turn.set(show(p.turn));
    if (document.activeElement !== x.input) x.set(show(p.offset[0]));
    if (document.activeElement !== y.input) y.set(show(p.offset[1]));
  };
  return { el: root, paint };
}

export function brushButtons(armed: () => boolean, arm: (on: boolean) => void): { el: HTMLElement; paint: () => void } {
  const go = button('Paint faces', () => arm(!armed()), 'primary');
  const pick = button('Pick up', () => { brush.picking = true; arm(true); brush.emit(); });
  const off = button('Take off', () => { brush.take({ kind: 'none' }); arm(true); });
  const root = buttons(go, pick, off);
  root.classList.add('dx-brush');
  return {
    el: root,
    paint: () => {
      const on = armed();
      setText(go, on ? t('Stop painting') : t('Paint faces'));
      setClass(go, 'is-on', on);
      setClass(pick, 'is-on', on && brush.picking);
      setClass(off, 'is-on', on && !brush.picking && brush.now.kind === 'none');
    },
  };
}

export const paintsNow = (): boolean => !!commands.get('dx-paint')?.checked?.();
export function arm(on: boolean): void { if (on !== paintsNow()) commands.run('dx-paint'); }
