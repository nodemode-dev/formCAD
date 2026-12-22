import * as THREE from 'three';
import { drawingCanvas } from '../canvas/mount';
import { docStore } from '../ui/doc-store';
import { el, setClass, setText, setTitle, setHidden } from '../ui/dom';
import { t } from '../ui/i18n';
import type { Vec3 } from '../view3d/types';
import { view3d } from '../view3d/mount';
import type { Viewport3D } from '../view3d/viewport';
import { initials, live, stateWords, type Person } from './store';

const MAX_BOXES = 24;
const ARROW = '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M2 1.500l11 5.500-5 1.500-2.500 5z" fill="currentColor" stroke="var(--bg-primary)" stroke-width="1" stroke-linejoin="round"/></svg>';

interface Marks { point: HTMLElement; tag: HTMLElement; bot: HTMLElement; boxes: HTMLElement[]; used: number; x: number; y: number; shown: boolean }

export class LiveOverlay {
  private readonly layer = el('<div class="lv-layer" aria-hidden="true"></div>');
  private readonly strip = el('<div class="lv-strip is-off" role="group"></div>');
  private readonly chip = el('<span class="lv-chip"><i class="lv-dot"></i><span class="lv-state"></span></span>');
  private readonly faces = el('<span class="lv-faces"></span>');
  private readonly marks = new Map<string, Marks>();
  private readonly face = new Map<string, HTMLButtonElement>();
  private frame = 0;

  constructor(private readonly stage: HTMLElement) {
    this.strip.setAttribute('aria-label', t('People in this drawing'));
    this.strip.append(this.chip, this.faces);
    stage.append(this.layer, this.strip);
    live.on((what, cid) => {
      if (what === 'state') this.paintState();
      else if (what === 'people') { this.paintPeople(); this.ask(); }
      else if (what === 'look') { if (cid === live.following) this.follow(cid); this.ask(); this.paintFace(cid); }
      else if (what === 'holds') this.ask();
    });
    drawingCanvas()?.on('view', () => this.ask());
    drawingCanvas()?.on('display', () => this.ask());
    const letGo = (e: Event): void => { if (live.following && e.isTrusted && !(e.target as Element).closest('.lv-strip')) live.follow(''); };
    stage.addEventListener('wheel', letGo, { passive: true, capture: true });
    stage.addEventListener('pointerdown', letGo, { capture: true });
    stage.addEventListener('dblclick', letGo, { capture: true });
  }

  watch(vp: Viewport3D): void {
    vp.addLayer({ group: new THREE.Group(), frame: () => this.ask(), dispose: () => undefined });
  }

  ask(): void {
    if (this.frame || (!live.company && !this.marks.size)) return;
    this.frame = requestAnimationFrame(() => { this.frame = 0; this.paint(); });
  }

  private paintState(): void {
    const s = live.status;
    setClass(this.strip, 'is-off', !s.linked);
    if (!s.linked) return;
    setText(this.chip.querySelector('.lv-state'), stateWords(s));
    setTitle(this.chip, s.why || `${s.name ?? ''} · ${s.url ?? ''}`);
    setClass(this.chip, 'is-live', s.state === 'live');
    setClass(this.chip, 'is-away', s.state === 'offline' || s.state === 'connecting');
    setClass(this.chip, 'is-stopped', s.state === 'refused');
  }

  private paintPeople(): void {
    this.paintState();
    for (const [cid, b] of this.face) if (!live.people.has(cid)) { b.remove(); this.face.delete(cid); }
    for (const [cid, m] of this.marks) if (!live.people.has(cid)) { m.point.remove(); m.bot.remove(); for (const b of m.boxes) b.remove(); this.marks.delete(cid); }
    for (const p of live.people.values()) {
      if (!this.face.has(p.cid)) {
        const b = el<HTMLButtonElement>('<button class="lv-face" type="button"></button>');
        b.style.setProperty('--peer', `var(--peer-${p.color % 8})`);
        b.addEventListener('click', () => live.follow(live.following === p.cid ? '' : p.cid));
        this.face.set(p.cid, b);
        this.faces.append(b);
      }
      this.paintFace(p.cid);
    }
  }

  private paintFace(cid: string): void {
    const p = live.people.get(cid);
    const b = this.face.get(cid);
    if (!p || !b) return;
    setText(b, initials(p.name));
    setClass(b, 'is-followed', live.following === cid);
    b.setAttribute('aria-pressed', String(live.following === cid));
    const doing = [p.name, p.role === 'viewer' ? t('looking only') : '', p.p?.doing ?? '', p.p?.agent ? `${t('agent')}: ${p.p.agent.label}` : ''].filter(Boolean).join(' · ');
    setTitle(b, `${doing}\n${live.following === cid ? t('Click to stop following') : t('Click to follow this view')}`);
  }

  private follow(cid: string): void {
    const look = live.people.get(cid)?.p;
    const c = view3d();
    if (!look) return;
    if (look.mode === '3d' && look.cam?.length === 10) {
      if (!c?.on || !c.vp) return;
      const k = look.cam;
      c.vp.setCamera({ position: [k[0], k[1], k[2]], target: [k[3], k[4], k[5]], up: [k[6], k[7], k[8]], projection: c.vp.projection, fov: 45, height: k[9] }, false);
    } else if (look.view?.length === 3 && !c?.on) {
      drawingCanvas()?.setView(look.view[0], look.view[1], look.view[2]);
    }
  }

  private marksOf(p: Person): Marks {
    let m = this.marks.get(p.cid);
    if (m) return m;
    const point = el(`<div class="lv-point is-off">${ARROW}<span class="lv-name"></span></div>`);
    const bot = el(`<div class="lv-point lv-bot is-off">${ARROW}<span class="lv-name"></span></div>`);
    for (const n of [point, bot]) n.style.setProperty('--peer', `var(--peer-${p.color % 8})`);
    this.layer.append(point, bot);
    m = { point, tag: point.querySelector('.lv-name') as HTMLElement, bot, boxes: [], used: 0, x: -1, y: -1, shown: false };
    this.marks.set(p.cid, m);
    return m;
  }

  private project(at: number[], flat: boolean): [number, number] | null {
    const c = view3d();
    if (c?.on && c.vp) {
      const s = c.vp.project([at[0], at[1], at[2] ?? 0] as Vec3);
      return s ? [s.x, s.y] : null;
    }
    if (!flat) return null;
    const s = drawingCanvas()?.screenFromWorld(at[0], at[1]);
    return s ? [s[0], s[1]] : null;
  }

  private paint(): void {
    const w = this.stage.clientWidth;
    const h = this.stage.clientHeight;
    const here = docStore.current()?.space ?? 'model';
    const three = !!view3d()?.on;
    for (const p of live.people.values()) {
      const m = this.marksOf(p);
      const look = p.p;
      const same = !!look && (look.space ?? 'model') === here;
      this.place(m.point, m.tag, same && look?.at ? this.project(look.at, look.mode !== '3d') : null, look?.doing ? `${p.name} · ${look.doing}` : p.name, w, h);
      const a = same ? look?.agent : undefined;
      const fresh = !!a?.at && Date.now() / 1000 - a.t < 60;
      this.place(m.bot, m.bot.querySelector('.lv-name') as HTMLElement, fresh && a?.at ? this.project(a.at, true) : null, `${p.name} · ${t('agent')}`, w, h);
      this.boxes(m, same && !three ? look?.sel ?? [] : [], p, w, h);
    }
  }

  private place(node: HTMLElement, tag: HTMLElement, at: [number, number] | null, words: string, w: number, h: number): void {
    const on = !!at && at[0] > -20 && at[1] > -20 && at[0] < w + 20 && at[1] < h + 20;
    setClass(node, 'is-off', !on);
    if (!on || !at) return;
    setText(tag, words);
    const to = `translate3d(${at[0].toFixed(1)}px,${at[1].toFixed(1)}px,0)`;
    if (node.style.transform !== to) node.style.transform = to;
  }

  private boxes(m: Marks, sel: number[], p: Person, w: number, h: number): void {
    const cv = drawingCanvas();
    let n = 0;
    if (cv) {
      for (const handle of sel) {
        if (n >= MAX_BOXES) break;
        const box = cv.item(handle)?.bounds;
        if (!box) continue;
        const a = cv.screenFromWorld(box[0], box[3]);
        const b = cv.screenFromWorld(box[2], box[1]);
        if (b[0] < 0 || b[1] < 0 || a[0] > w || a[1] > h) continue;
        let node = m.boxes[n];
        if (!node) {
          node = el('<div class="lv-box"></div>');
          node.style.setProperty('--peer', `var(--peer-${p.color % 8})`);
          m.boxes.push(node);
          this.layer.append(node);
        }
        const held = live.status.holds?.[`e/${handle}`];
        setClass(node, 'is-held', !!held && !held.mine);
        const x = Math.max(-8, a[0] - 3), y = Math.max(-8, a[1] - 3);
        node.style.transform = `translate3d(${x.toFixed(1)}px,${y.toFixed(1)}px,0)`;
        node.style.width = `${Math.min(w + 16, b[0] - a[0] + 6).toFixed(1)}px`;
        node.style.height = `${Math.min(h + 16, b[1] - a[1] + 6).toFixed(1)}px`;
        setHidden(node, false);
        n++;
      }
    }
    for (let i = n; i < m.used; i++) setHidden(m.boxes[i], true);
    m.used = n;
  }
}
