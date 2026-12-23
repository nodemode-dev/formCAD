import * as THREE from 'three';
import { docStore } from '../ui/doc-store';
import { el, q, setClass, setHidden, setText, setTitle } from '../ui/dom';
import { t } from '../ui/i18n';
import { icon } from '../ui/icons';
import { toast } from '../ui/toast';
import type { Palette } from '../view3d/kit';
import type { Viewport3D } from '../view3d/viewport';
import { docUrl, req, text } from './net';

interface Link { id: string; label: string; of: string; kind: string; ref: string; frozen: boolean; status: string; message: string }
interface Neighbour { mesh: THREE.Mesh; key: string; triFace: Uint32Array }
type Way = '' | 'auto' | 'holes';

/** Faces of the neighbours that the edited part follows. */
export class ContextLinks {
  readonly shine: THREE.Mesh;
  readonly root: HTMLElement;
  private readonly rows = new Map<string, HTMLElement>();
  private readonly mat = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.45, depthWrite: false, side: THREE.DoubleSide });
  private readonly ray = new THREE.Raycaster();
  private near: Neighbour[] = [];
  private links: Link[] = [];
  private way: Way = '';
  private over = '';
  private open = false;
  private gen = 0;
  private busy = false;

  constructor(private readonly vp: Viewport3D, private readonly bar: HTMLElement) {
    this.shine = new THREE.Mesh(new THREE.BufferGeometry(), this.mat);
    this.shine.visible = false;
    this.root = el('<div class="u8-ctx-links" role="group" hidden><div class="u8-ctx-list" role="list"></div><p class="u8-ctx-empty"></p><div class="u8-ctx-foot"><label class="u8-ctx-all"><input type="checkbox"><span></span></label><button class="u8-ctx-update" type="button"></button></div></div>');
    bar.insertBefore(el('<button class="u8-ctx-follow" type="button" aria-pressed="false"></button>'), q(bar, '.u8-ctx-save'));
    bar.insertBefore(el('<button class="u8-ctx-holes" type="button" aria-pressed="false"></button>'), q(bar, '.u8-ctx-save'));
    bar.insertBefore(el('<button class="u8-ctx-open" type="button" aria-expanded="false"></button>'), q(bar, '.u8-ctx-save'));
    q(bar, '.u8-ctx-follow').addEventListener('click', () => this.arm(this.way === 'auto' ? '' : 'auto'));
    q(bar, '.u8-ctx-holes').addEventListener('click', () => this.arm(this.way === 'holes' ? '' : 'holes'));
    q(bar, '.u8-ctx-open').addEventListener('click', () => { this.open = !this.open; this.paint(); });
    q<HTMLInputElement>(this.root, '.u8-ctx-all input').addEventListener('change', (e) => { void this.send('POST', 'freeze', { frozen: (e.target as HTMLInputElement).checked }); });
    q(this.root, '.u8-ctx-update').addEventListener('click', () => { void this.update(); });
    q(this.root, '.u8-ctx-list').addEventListener('click', (e) => this.row(e));
    vp.host.addEventListener('pointermove', (e) => this.hover(e), true);
    vp.host.addEventListener('pointerdown', (e) => this.press(e), true);
    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape' || !this.way) return;
      e.stopPropagation();
      this.arm('');
    }, true);
    vp.host.append(this.root);
  }

  words(): void {
    setText(q(this.bar, '.u8-ctx-follow'), t('Follow a face'));
    setTitle(q(this.bar, '.u8-ctx-follow'), t('Click a face of a neighbour. A plane or an axis is made there that moves with it.'));
    setText(q(this.bar, '.u8-ctx-holes'), t('Follow its holes'));
    setTitle(q(this.bar, '.u8-ctx-holes'), t('Click a face of a neighbour. A sketch with a point at every round hole is made that moves with it.'));
    setText(q(this.root, '.u8-ctx-all span'), t('Freeze all links'));
    setText(q(this.root, '.u8-ctx-update'), t('Update now'));
    setText(q(this.root, '.u8-ctx-empty'), t('This part follows nothing in the assembly yet.'));
    this.paint();
  }

  set(near: Neighbour[]): void {
    this.near = near;
    this.dark();
    if (!near.length) this.arm('');
  }

  async load(): Promise<void> {
    const id = docStore.activeId;
    const gen = ++this.gen;
    if (!id || !docStore.current()?.in_context) { this.links = []; this.open = false; this.arm(''); this.paint(); return; }
    try {
      const r = await req<{ links: Link[] }>('GET', docUrl(id, 'assembly/context/links'));
      if (gen !== this.gen) return;
      this.links = r.links;
    } catch (e) {
      toast(text(e), 'error');
    }
    this.paint();
  }

  private arm(way: Way): void {
    this.way = way;
    for (const [cls, w] of [['.u8-ctx-follow', 'auto'], ['.u8-ctx-holes', 'holes']]) {
      const b = q(this.bar, cls);
      setClass(b, 'is-on', way === w);
      b.setAttribute('aria-pressed', String(way === w));
    }
    this.vp.canvas.style.cursor = way ? 'crosshair' : '';
    if (!way) this.dark();
  }

  private paint(): void {
    const on = this.open && !!docStore.current()?.in_context;
    setHidden(this.root, !on);
    const b = q(this.bar, '.u8-ctx-open');
    setText(b, `${t('Links')} ${this.links.length}`);
    b.setAttribute('aria-expanded', String(on));
    setHidden(q(this.root, '.u8-ctx-empty'), this.links.length > 0);
    setHidden(q(this.root, '.u8-ctx-foot'), !this.links.length);
    q<HTMLInputElement>(this.root, '.u8-ctx-all input').checked = this.links.length > 0 && this.links.every((k) => k.frozen);
    const list = q(this.root, '.u8-ctx-list');
    const seen = new Set(this.links.map((k) => k.id));
    for (const [id, r] of [...this.rows]) if (!seen.has(id)) { r.remove(); this.rows.delete(id); }
    for (const k of this.links) {
      let r = this.rows.get(k.id);
      if (!r) {
        r = el(`<div class="u8-ctx-row" role="listitem"><span class="u8-ctx-name"></span><button class="u8-mini" type="button" data-act="freeze"><span data-i="lock">${icon('lock', 12)}</span><span data-i="unlock">${icon('unlock', 12)}</span></button><button class="u8-mini" type="button" data-act="remove">${icon('close', 12)}</button></div>`);
        r.dataset.id = k.id;
        this.rows.set(k.id, r);
        list.append(r);
      }
      setText(q(r, '.u8-ctx-name'), `${k.ref} · ${k.of}`);
      setTitle(q(r, '.u8-ctx-name'), k.message || k.ref);
      setClass(r, 'is-lost', k.status === 'lost');
      setHidden(q(r, '[data-i="lock"]'), !k.frozen);
      setHidden(q(r, '[data-i="unlock"]'), k.frozen);
      const f = q(r, '[data-act="freeze"]');
      f.setAttribute('aria-pressed', String(k.frozen));
      setTitle(f, t(k.frozen ? 'Frozen: it stays where it is. Click to let it follow again.' : 'It follows the neighbour. Click to freeze it.'));
      setTitle(q(r, '[data-act="remove"]'), t('Stop following and keep the geometry'));
    }
  }

  private row(e: Event): void {
    const b = (e.target as HTMLElement).closest<HTMLElement>('[data-act]');
    const id = b?.closest<HTMLElement>('[data-id]')?.dataset.id;
    const k = this.links.find((x) => x.id === id);
    if (!b || !k) return;
    if (b.dataset.act === 'remove') void this.send('DELETE', k.id);
    else void this.send('PATCH', k.id, { frozen: !k.frozen });
  }

  private async send<T>(method: string, tail: string, body?: unknown): Promise<T | null> {
    const id = docStore.activeId;
    if (!id || this.busy) return null;
    this.busy = true;
    try {
      return await req<T>(method, docUrl(id, `assembly/context/links${tail ? `/${encodeURIComponent(tail)}` : ''}`), body);
    } catch (e) {
      toast(text(e), 'error');
      return null;
    } finally {
      this.busy = false;
      void this.load();
    }
  }

  private async update(): Promise<void> {
    const r = await this.send<{ moved: string[]; failed: Array<{ message: string }>; frozen: string[] }>('POST', 'update', {});
    if (!r) return;
    if (r.failed.length) toast(r.failed[0].message, 'error');
    else toast(r.moved.length ? `${t('Links moved')}: ${r.moved.length}` : t('Every link was up to date'), 'info');
  }

  private at(e: PointerEvent): { n: Neighbour; face: number } | null {
    const r = this.vp.canvas.getBoundingClientRect();
    const p = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2);
    this.ray.setFromCamera(p, this.vp.camera);
    const hit = this.ray.intersectObjects(this.near.map((n) => n.mesh), false)[0];
    const n = hit && this.near.find((x) => x.mesh === hit.object);
    return n && hit.faceIndex !== undefined && hit.faceIndex !== null ? { n, face: n.triFace[hit.faceIndex] } : null;
  }

  private hover(e: PointerEvent): void {
    if (!this.way || e.target !== this.vp.canvas) return;
    const got = this.at(e);
    const sig = got ? `${got.n.key}|${got.face}` : '';
    if (sig === this.over) return;
    this.over = sig;
    if (!got) { this.dark(); return; }
    const src = got.n.mesh.geometry.index;
    if (!src) return;
    const idx: number[] = [];
    got.n.triFace.forEach((f, i) => { if (f === got.face) idx.push(src.getX(i * 3), src.getX(i * 3 + 1), src.getX(i * 3 + 2)); });
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', got.n.mesh.geometry.getAttribute('position').clone());
    g.setIndex(idx);
    this.shine.geometry.dispose();
    this.shine.geometry = g;
    this.shine.visible = true;
    this.vp.invalidate();
  }

  private press(e: PointerEvent): void {
    if (!this.way || e.button !== 0 || e.altKey || e.target !== this.vp.canvas) return;
    const got = this.at(e);
    if (!got) return;
    e.stopPropagation();
    e.preventDefault();
    const take = this.way;
    this.arm('');
    void this.send<Link>('POST', '', { key: got.n.key, on: 'face', index: got.face - 1, take }).then((k) => {
      if (!k) return;
      this.open = true;
      this.paint();
      toast(`${k.ref} ${t('follows')} ${k.of}`, 'info');
    });
  }

  private dark(): void {
    this.over = '';
    if (!this.shine.visible) return;
    this.shine.visible = false;
    this.vp.invalidate();
  }

  palette(pal: Palette): void { this.mat.color.copy(pal.hover); }

  dispose(): void {
    this.shine.geometry.dispose();
    this.mat.dispose();
    this.root.remove();
  }
}
