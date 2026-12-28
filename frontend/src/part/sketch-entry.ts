import { docStore } from '../ui/doc-store';
import { el, q, setClass, setDisabled, setText } from '../ui/dom';
import { runEngineText } from '../ui/panels/engine-run';
import { t } from '../ui/i18n';
import { icon } from '../ui/icons';
import { layoutState } from '../ui/layout-state';
import { toast } from '../ui/toast';
import { view3d } from '../view3d/mount';
import type { ConstraintStatus } from '../io/api-param';
import { entering } from '../io/entering';
import '../styles/sketch-bar.css';
import { part, type RefGeoItem } from './api';
import { sketchRelations } from './relations-api';
import { messageOf, partStore } from './store';

const WORLD: Array<[string, string]> = [['XZ', 'Front plane'], ['XY', 'Top plane'], ['YZ', 'Right plane']];

export class SketchEntry {
  private readonly bar: HTMLElement;
  private readonly menu: HTMLElement;
  private busy = false;
  private opened = '';

  constructor(stage: HTMLElement) {
    this.bar = el<HTMLElement>(
      `<div class="pt-sketchbar" aria-hidden="true"><span class="pt-sk-ico">${icon('sketch', 16)}</span><span class="pt-sk-name"></span><span class="pt-sk-plane"></span><span class="pt-sk-state" aria-live="polite"></span>` +
      '<button class="cv-btn pt-sk-rel" type="button"></button><button class="cv-btn pt-sk-rest" type="button" disabled></button><button class="cv-btn cv-btn-primary pt-sk-done" type="button"></button></div>');
    stage.appendChild(this.bar);
    setText(q(this.bar, '.pt-sk-done'), t('Finish Sketch'));
    q(this.bar, '.pt-sk-done').addEventListener('click', () => { void this.finish(); });
    const rel = q(this.bar, '.pt-sk-rel');
    setText(rel, t('Relations'));
    rel.title = t('New sketch geometry keeps what it is drawn with: level, upright, joined, tangent. Click to turn this on or off.');
    rel.addEventListener('click', () => { void this.toggleRelations(); });
    const rest = q(this.bar, '.pt-sk-rest');
    setText(rest, t('Size the Rest'));
    rest.title = t('Add the dimensions this sketch still lacks, so that nothing in it can move.');
    rest.addEventListener('click', () => { void runEngineText('SKETCHDEFINE'); });
    document.addEventListener('formcad:sketch-state', (e) => this.showState((e as CustomEvent<ConstraintStatus | null>).detail));
    this.menu = el<HTMLElement>('<div class="pt-menu pt-planes" role="menu" hidden></div>');
    (document.getElementById('overlay-root') ?? document.body).appendChild(this.menu);
    document.addEventListener('pointerdown', (e) => { if (!this.menu.hidden && !this.menu.contains(e.target as Node)) this.menu.hidden = true; }, true);
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !this.menu.hidden) { this.menu.hidden = true; e.stopPropagation(); } }, true);
    docStore.onChange(() => this.paint());
    document.addEventListener('formcad:part-sketch-edit', (e) => { void this.edit((e as CustomEvent<string>).detail); });
    this.paint();
  }

  get name(): string {
    const space = docStore.current()?.space ?? docStore.current()?.tab ?? '';
    return space.startsWith('sketch:') ? space.slice(7) : '';
  }

  private paint(): void {
    const name = this.name;
    const on = name !== '';
    setClass(this.bar, 'is-on', on);
    this.bar.setAttribute('aria-hidden', String(!on));
    if (!on) return;
    setText(q(this.bar, '.pt-sk-name'), `${t('Sketch')}: ${name}`);
    const f = partStore.features.find((x) => x.type === 'sketch' && x.params.sketch === name);
    const plane = f ? (f.params.plane === 'face' ? t('on a face') : f.params.plane === 'source' ? t('on a reference plane') : `${t('on plane')} ${String(f.params.plane)}`) : '';
    setText(q(this.bar, '.pt-sk-plane'), plane);
    const key = `${docStore.activeId}:${name}`;
    if (key !== this.opened) { this.opened = key; this.showState(null); void this.relations(); }
  }

  private showState(s: ConstraintStatus | null): void {
    const box = q(this.bar, '.pt-sk-state');
    const mine = s && s.sketch === this.name ? s : null;
    setDisabled(q<HTMLButtonElement>(this.bar, '.pt-sk-rest'), !this.canSize(mine));
    for (const k of ['fully', 'over']) setClass(box, `is-${k}`, mine?.status === k);
    setText(box, !mine ? '' : mine.status === 'fully' ? t('Fully constrained') : mine.status === 'over' ? t('Over-constrained') : `${t('Degrees of freedom')}: ${mine.dof}`);
  }

  private canSize(s: ConstraintStatus | null): boolean {
    return s !== null && s.status === 'under';
  }

  private async relations(want?: boolean): Promise<void> {
    const id = docStore.activeId;
    if (!id) return;
    try {
      const on = await sketchRelations(id, want);
      const rel = q(this.bar, '.pt-sk-rel');
      setClass(rel, 'is-on', on);
      rel.setAttribute('aria-pressed', String(on));
    } catch (e) {
      toast(messageOf(e), 'error');
    }
  }

  private toggleRelations(): Promise<void> {
    return this.relations(!q(this.bar, '.pt-sk-rel').classList.contains('is-on'));
  }

  async start(anchor?: HTMLElement): Promise<void> {
    const id = docStore.activeId;
    if (!id) return;
    const c = view3d();
    if (c && !c.on) await c.enter();
    const face = c?.vp?.sel.faces[0];
    if (face) {
      await this.create({ face: { pid: face.face, body: face.body } });
      return;
    }
    await this.choosePlane(anchor);
  }

  private async choosePlane(anchor?: HTMLElement): Promise<void> {
    const id = docStore.activeId;
    if (!id) return;
    let refs: RefGeoItem[] = [];
    try { refs = (await part.refgeo(id)).items.filter((i) => i.kind === 'plane' && i.status !== 'error'); } catch { refs = []; }
    this.menu.replaceChildren();
    const title = el<HTMLElement>('<div class="pt-menu-title"></div>');
    setText(title, t('Sketch on which plane? You can also pick a flat face first.'));
    this.menu.appendChild(title);
    const add = (label: string, body: Record<string, unknown>): void => {
      const b = el<HTMLButtonElement>('<button type="button" role="menuitem"></button>');
      setText(b, label);
      b.addEventListener('click', () => { this.menu.hidden = true; void this.create(body); });
      this.menu.appendChild(b);
    };
    for (const [plane, label] of WORLD) add(t(label), { plane });
    for (const r of refs) add(`${t('Reference')}: ${r.name}`, { source: { kind: 'refgeo', name: r.name } });
    this.menu.style.visibility = 'hidden';
    this.menu.hidden = false;
    const w = this.menu.offsetWidth, h = this.menu.offsetHeight;
    const button = Array.from(document.querySelectorAll<HTMLElement>('[data-tool="pt-sketch"], .pt-tools3d [data-cmd="pt-sketch"]')).find((n) => n.offsetWidth > 0);
    const r = (anchor ?? button)?.getBoundingClientRect() ?? { left: 80, top: 80, bottom: 120 };
    this.menu.style.left = `${Math.max(4, Math.min(r.left, window.innerWidth - w - 4))}px`;
    this.menu.style.top = `${Math.max(4, Math.min('bottom' in r ? r.bottom + 4 : 80, window.innerHeight - h - 4))}px`;
    this.menu.style.visibility = '';
    this.menu.querySelector('button')?.focus({ preventScroll: true });
  }

  private async create(body: Record<string, unknown>): Promise<void> {
    const id = docStore.activeId;
    if (!id || this.busy) return;
    this.busy = true;
    try {
      await entering(async () => {
        try {
          const f = await part.sketch(id, body as Parameters<typeof part.sketch>[1]);
          return await this.go(id, f.id);
        } catch (e) {
          toast(messageOf(e), 'error');
          return false;
        }
      });
    } finally {
      this.busy = false;
    }
  }

  async edit(fid: string): Promise<void> {
    const id = docStore.activeId;
    if (id) await entering(() => this.go(id, fid));
  }

  private async go(id: string, fid: string): Promise<boolean> {
    try {
      await part.enter(id, fid);
      await view3d()?.leave();
      await docStore.refresh();
      layoutState.schedule();
      partStore.refresh(0);
      return true;
    } catch (e) {
      toast(messageOf(e), 'error');
      return false;
    }
  }

  async finish(): Promise<void> {
    await entering(() => this.out());
  }

  private async out(): Promise<boolean> {
    const id = docStore.activeId;
    if (!id || this.busy) return true;
    this.busy = true;
    try {
      await part.exit(id);
      await part.rebuild(id, false);
      await docStore.refresh();
      layoutState.schedule();
      partStore.refresh(0);
      await view3d()?.enter();
      await view3d()?.refresh();
      return true;
    } catch (e) {
      toast(messageOf(e), 'error');
      return false;
    } finally {
      this.busy = false;
    }
  }
}
