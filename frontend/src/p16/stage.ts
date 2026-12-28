import { docUrl, whenDrawn } from '../u8/net';
import { commands } from '../ui/commands';
import { docStore } from '../ui/doc-store';
import { setDockArea } from '../ui/dock';
import { el, q, setClass, setStyleVar, setText, store, stored } from '../ui/dom';
import { t } from '../ui/i18n';
import { RowMore } from '../ui/row-more';
import { view3d } from '../view3d/mount';
import type { Viewport3D } from '../view3d/viewport';
import { draws } from './draw';
import { watchFields } from './fresh';
import { placeWords } from './lengths';
import { desk } from './sheet-desk';
import { plan } from './plan-view';
import { toolOptions } from './plan-options';
import type { ModelLayer } from './model-layer';
import { reviewView } from './review-view';
import { AREAS, bim, type Json } from './store';
import { TOOLS, tools } from './tools';

type Look = 'plan' | 'both' | 'model';
const LOOKS: ReadonlyArray<readonly [Look, string, string]> = [['plan', 'Plan', 'The floor plan of one storey to draw in'], ['both', 'Plan and 3D', 'The plan with the 3D view beside it'], ['model', '3D', 'The 3D view alone']];
const LOOK_KEY = 'formCAD.buildingView', SPLIT_KEY = 'formCAD.buildingSplit', ROOM = 760;
const GROUPS: ReadonlyArray<readonly [string, readonly string[]]> = [
  ['Draw', ['wall', 'wallbox', 'arcwall', 'door', 'window', 'wallhole', 'column', 'beam', 'stair', 'stairrail', 'ramp', 'railing', 'curtain', 'object']],
  ['Rooms, floors and roofs', ['room', 'space', 'separator', 'wallfloor', 'slab', 'wallceiling', 'ceiling', 'roof', 'dormer', 'hole']],
  ['Change', ['move', 'copy', 'splitwall', 'trimwalls', 'extendwall']],
  ['Measure and grid', ['plandim', 'planrow', 'tape', 'gridline']],
];
const ORDER = GROUPS.flatMap(([, x]) => x);

class BimStage {
  readonly plan = plan;
  look: Look = 'both';
  private lookBtns = new Map<Look, HTMLButtonElement>();
  private opts!: { el: HTMLElement; paint(): void };
  private all!: HTMLElement;
  layer: ModelLayer | null = null;
  vp: Viewport3D | null = null;
  stage: HTMLElement | null = null;
  root: HTMLElement | null = null;
  readonly synced = new Set<() => void>();
  private stat!: HTMLElement;
  private tabBtns = new Map<string, HTMLButtonElement>();
  private toolBtns = new Map<string, HTMLButtonElement>();
  private rows: RowMore[] = [];
  private storeySel!: HTMLSelectElement;
  private sheetBox!: HTMLElement;
  private sheetImg!: HTMLImageElement;
  private sheetNote!: HTMLElement;
  private sheetKey = '';
  private sheetPage = '';
  private tintSig = '';
  private sheetSeq = 0;
  private sheetUrl = '';
  private turned3d = '';
  private fitted = '';
  private open = false;

  mount(stage: HTMLElement): void {
    this.stage = stage;
    const root = el(
      '<section class="bim-root" aria-label="BIM"><div class="bim-head">' +
      '<div class="bim-tabs" role="tablist"></div><span class="bim-sep"></span>' +
      '<button class="bim-btn" type="button" data-a="open"></button>' +
      '<button class="bim-btn" type="button" data-a="fit"></button>' +
      '<button class="bim-btn" type="button" data-a="clear"></button>' +
      '<span class="bim-grow"></span><span class="bim-stat"></span></div>' +
      '<div class="bim-modelbar"><span class="bim-looks" role="group"></span><span class="row-more-pair"><select class="bim-select bim-storey" aria-label="Storey"></select></span>' +
      '<span class="row-more-pair"><select class="bim-select bim-colour" aria-label="Colour by"><option value="material"></option><option value="renovation"></option></select></span>' +
      '<span class="bim-sep"></span><span class="bim-tools"></span><button class="bim-btn" type="button" data-a="all" aria-expanded="false"></button><button class="bim-btn" type="button" data-a="finish"></button></div>' +
      '<p class="bim-start is-off" role="status"></p></section>',
    );
    this.root = root;
    stage.appendChild(root);
    this.sheetBox = el('<div class="bim-sheet is-off" aria-label="Sheet preview"><img class="bim-sheet-img" alt=""><span class="bim-sheet-note"></span></div>');
    this.sheetImg = q<HTMLImageElement>(this.sheetBox, 'img');
    this.sheetNote = q(this.sheetBox, '.bim-sheet-note');
    desk.mount(this.sheetBox, this.sheetImg);
    stage.appendChild(this.sheetBox);
    reviewView.mount(stage);
    this.stat = q(root, '.bim-stat');
    const tabs = q(root, '.bim-tabs');
    for (const [id, label] of AREAS) {
      const b = el<HTMLButtonElement>('<button class="bim-tab" type="button" role="tab"></button>');
      b.dataset.area = id;
      setText(b, t(label));
      b.addEventListener('click', () => void this.setArea(id));
      tabs.appendChild(b);
      this.tabBtns.set(id, b);
    }
    setText(q(root, '[data-a="open"]'), t('Add IFC model...'));
    setText(q(root, '[data-a="fit"]'), t('Fit'));
    setText(q(root, '[data-a="clear"]'), t('Clear selection'));
    setText(q(root, '[data-a="finish"]'), t('Finish'));
    const colour = q<HTMLSelectElement>(root, '.bim-colour');
    setText(colour.options[0], t('By material'));
    setText(colour.options[1], t('By renovation status'));
    watchFields(q(root, '.bim-modelbar'));
    colour.addEventListener('change', () => bim.setView({ colour: colour.value === 'renovation' ? 'renovation' : 'material' }));
    this.storeySel = q<HTMLSelectElement>(root, '.bim-storey');
    this.storeySel.addEventListener('change', () => bim.setView({ storey: this.storeySel.value }));
    plan.mount(stage);
    this.opts = toolOptions();
    root.appendChild(this.opts.el);
    const looks = q(root, '.bim-looks');
    looks.setAttribute('aria-label', t('View'));
    const kept = stored(LOOK_KEY) as Look | null;
    if (kept && LOOKS.some(([x]) => x === kept)) this.look = kept;
    for (const [id, label, title] of LOOKS) {
      const b = el<HTMLButtonElement>('<button class="bim-tab bim-look" type="button"></button>');
      b.dataset.look = id;
      b.title = t(title);
      setText(b, t(label));
      b.addEventListener('click', () => this.setLook(id));
      looks.append(b);
      this.lookBtns.set(id, b);
    }
    this.splitter(stage);
    new ResizeObserver(() => { if (this.open) this.arrange(); }).observe(stage);
    const host = q(root, '.bim-tools');
    const rank = (id: string): number => { const i = ORDER.indexOf(id); return i < 0 ? ORDER.length : i; };
    const known = [...TOOLS.map(([i, l]) => [i, l, 'model'] as const), ...draws().map((d) => [d.id, d.label, d.area] as const)].sort((a, b) => rank(a[0]) - rank(b[0]));
    this.palette(known);
    setText(q(root, '[data-a="all"]'), t('All tools'));
    for (const [id, label, area] of known) {
      const b = el<HTMLButtonElement>('<button class="bim-tab bim-tool" type="button"></button>');
      b.dataset.tool = id;
      b.dataset.area = area;
      setText(b, t(label));
      b.addEventListener('click', () => tools.set(id));
      host.appendChild(b);
      this.toolBtns.set(id, b);
    }
    const lit = (n: HTMLElement): boolean => n.classList.contains('is-on');
    const made = [...this.toolBtns.values()], tool = (n: HTMLElement): boolean => n.classList.contains('bim-tool');
    const [storeys, colours] = Array.from(root.querySelectorAll<HTMLElement>('.row-more-pair'));
    const first = made.filter((b) => made.filter((x) => x.dataset.area === b.dataset.area).indexOf(b) < 2);
    this.rows = [
      new RowMore(q(root, '.bim-head'), { items: [q(root, '[data-a="clear"]'), q(root, '[data-a="fit"]'), q(root, '[data-a="open"]'), ...[...this.tabBtns.values()].reverse()], lines: '.bim-sep', stays: lit }),
      new RowMore(q(root, '.bim-modelbar'), { items: [...made.filter((b) => !first.includes(b)).reverse(), colours, q(root, '[data-a="finish"]'), ...first.reverse(), q(root, '[data-a="all"]'), storeys], lines: '.bim-sep', stays: lit, instead: (out) => bim.area === 'model' && out.every(tool) }),
    ];
    tools.onChange(() => { if (plan.measuring && !plan.on) this.setLook('both'); this.paint(); });
    root.addEventListener('click', (e) => {
      const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a;
      if (a === 'all') { this.showAll(this.all.classList.contains('is-off')); return; }
      if (a === 'open') commands.run('p16-add-model');
      else if (a === 'fit') { this.vp?.fitLayers(); if (plan.on) plan.fit(); }
      else if (a === 'clear') bim.setPick(null);
      else if (a === 'finish') tools.finish();
    });
    bim.onChange(() => { this.paint(); void plan.load(); this.layer?.showBars(bim.area === 'steel' && bim.bars); void this.sync(); void this.loadSheet(); this.applyTint(); void reviewView.sync(); });
    bim.onPick(() => { this.layer?.select(bim.pick, bim.more); this.paint(); });
    bim.lead = async () => {
      if (!this.open) return;
      const drawn = plan.on ? plan.load(true) : null;
      await (plan.on && this.look === 'plan' ? drawn : this.layer?.hurry());
    };
    this.paint();
  }

  setLook(id: Look): void {
    this.look = id;
    store(LOOK_KEY, id);
    this.paint();
    if (id !== 'plan') void this.layer?.hurry();
  }

  /** Lays the plan and the 3D view out side by side, or the plan alone where there is no room for both. */
  private arrange(): void {
    const stage = this.stage;
    if (!stage || !this.root) return;
    const on = this.open && bim.area === 'model' && this.look !== 'model';
    const split = on && this.look === 'both' && stage.clientWidth >= ROOM;
    const top = this.rowsHigh();
    setStyleVar(stage, '--bim-top', `${top}px`);
    setClass(stage, 'is-split', split);
    setClass(stage, 'is-planned', on);
    plan.show(on);
    for (const [k, b] of this.lookBtns) { const now = k === this.look; setClass(b, 'is-on', now); b.setAttribute('aria-pressed', String(now)); setClass(b, 'is-gone', bim.area !== 'model'); }
  }

  /** The two rows stand below each other, and side by side on a phone that lies on its side. */
  private rowsHigh(): number {
    if (!this.open || !this.root) return 0;
    const [head, bar] = ['.bim-head', '.bim-modelbar'].map((s) => q(this.root as HTMLElement, s));
    return Math.max(head.offsetTop + head.offsetHeight, bar.offsetHeight ? bar.offsetTop + bar.offsetHeight : 0);
  }

  private splitter(stage: HTMLElement): void {
    const bar = el('<div class="bim-split" role="separator" aria-orientation="vertical" tabindex="0"></div>');
    bar.setAttribute('aria-label', t('Width of the plan'));
    const put = (v: number): void => { const p = Math.max(20, Math.min(80, v)); setStyleVar(stage, '--bim-split', `${p.toFixed(1)}%`); bar.setAttribute('aria-valuenow', String(Math.round(p))); store(SPLIT_KEY, p.toFixed(1)); };
    put(Number(stored(SPLIT_KEY)) || 50);
    let id = -1;
    bar.addEventListener('pointerdown', (e) => { id = e.pointerId; bar.setPointerCapture(id); });
    bar.addEventListener('pointermove', (e) => { if (e.pointerId !== id) return; const r = stage.getBoundingClientRect(); put(((e.clientX - r.left) / r.width) * 100); });
    const end = (): void => { id = -1; };
    bar.addEventListener('pointerup', end);
    bar.addEventListener('pointercancel', end);
    bar.addEventListener('dblclick', () => put(50));
    bar.addEventListener('keydown', (e) => { if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return; e.preventDefault(); e.stopPropagation(); put(Number(bar.getAttribute('aria-valuenow')) + (e.key === 'ArrowLeft' ? -2 : 2)); });
    stage.appendChild(bar);
  }

  private palette(known: ReadonlyArray<readonly [string, string, string]>): void {
    this.all = el('<div class="bim-all is-off" role="menu"></div>');
    this.all.setAttribute('aria-label', t('All tools'));
    for (const [name, ids] of GROUPS) {
      const box = el('<div class="bim-all-group"><h4></h4></div>');
      setText(q(box, 'h4'), t(name));
      for (const id of ids) {
        const row = known.find((k) => k[0] === id);
        if (!row) continue;
        const b = el<HTMLButtonElement>('<button class="bim-tab" type="button" role="menuitem"></button>');
        setText(b, t(row[1]));
        b.addEventListener('click', () => { this.showAll(false); if (tools.tool !== id) tools.set(id); });
        box.append(b);
      }
      this.all.append(box);
    }
    this.root?.appendChild(this.all);
    document.addEventListener('pointerdown', (e) => { if (!(e.target as Element).closest?.('.bim-all, [data-a="all"]')) this.showAll(false); }, true);
    this.all.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); this.showAll(false); q<HTMLElement>(this.root as HTMLElement, '[data-a="all"]').focus(); } });
  }

  private showAll(on: boolean): void {
    if (this.all.classList.contains('is-off') === !on) return;
    setClass(this.all, 'is-off', !on);
    q(this.root as HTMLElement, '[data-a="all"]').setAttribute('aria-expanded', String(on));
    if (on) q<HTMLElement>(this.all, 'button').focus({ preventScroll: true });
  }

  isOpen(): boolean { return this.open; }

  async show(): Promise<void> {
    if (!this.stage || !bim.isBim()) return;
    bim.switchDoc();
    this.open = true;
    setClass(this.stage, 'is-bim', true);
    const on = this.stage.classList.contains('is-3d');
    if (!on) {
      this.turned3d = docStore.activeId ?? '';
      commands.run('v3-toggle');
      for (let i = 0; i < 100 && this.open && !this.stage.classList.contains('is-3d'); i += 1) await new Promise((r) => setTimeout(r, 40));
      if (!this.open) return;
    }
    this.layer?.setShown(true);
    if (!bim.loaded) await bim.refresh();
    await this.sync();
    this.paint();
  }

  async hide(): Promise<void> {
    if (!this.stage || !this.open) return;
    this.open = false;
    this.layer?.setShown(false);
    if (this.turned3d && this.stage.classList.contains('is-3d') && !view3d()?.keeps(this.turned3d)) commands.run('v3-toggle');
    this.turned3d = '';
    this.fitted = '';
    this.paint();
    this.vp?.setTopInset(0);
    setClass(this.stage, 'is-bim', false);
  }

  async setArea(id: string): Promise<void> {
    if (id === bim.area) return;
    if (tools.tool) tools.cancel();
    bim.area = id;
    setDockArea(id);
    this.paint();
    void this.loadSheet();
    await bim.call('POST', 'area', { area: id });
  }

  private applyTint(): void {
    if (!this.layer) return;
    const map = bim.tintMap();
    const sig = map ? `${bim.tintSource}|${[...map.entries()].map((e) => e.join(':')).join(',')}` : '';
    if (sig === this.tintSig) return;
    this.tintSig = sig;
    this.layer.tint(map);
  }

  private async loadSheet(): Promise<void> {
    if (!this.open || bim.area !== 'sheets') return;
    const sh = bim.sheets;
    if (!bim.sheet || !sh) {
      this.sheetKey = '';
      setText(this.sheetNote, t('No sheets yet. Make the sheet set in the Sheets panel.'));
      void desk.load('');
      setClass(this.sheetImg, 'is-off', true);
      return;
    }
    const key = `${bim.docId}|${bim.sheet}|${sh.building}|${JSON.stringify([sh.views, sh.sheets, sh.rules, sh.titles, sh.templates, sh.keynotes])}`;
    if (key === this.sheetKey) return;
    this.sheetKey = key;
    const seq = ++this.sheetSeq;
    const page = `${bim.docId}|${bim.sheet}`;
    try {
      const data = await whenDrawn(docUrl(bim.docId, `sheets/sheets/${encodeURIComponent(bim.sheet)}/preview.svg?progress=1`), (w) => {
        if (seq !== this.sheetSeq) return false;
        if (!this.open || bim.area !== 'sheets') { this.sheetKey = ''; return false; }
        if (page !== this.sheetPage) {
          this.sheetPage = '';
          setClass(this.sheetImg, 'is-off', true);
          void desk.load('');
        }
        setClass(this.sheetImg, 'is-old', true);
        setText(this.sheetNote, `${t('Drawing the views')}: ${w.working} / ${w.of} · ${Math.round(w.part * 100)} %`);
        return true;
      });
      if (seq !== this.sheetSeq || !data) return;
      void desk.load(bim.sheet);
      const url = URL.createObjectURL(new Blob([data], { type: 'image/svg+xml' }));
      const probe = new Image();
      probe.src = url;
      await probe.decode();
      if (seq !== this.sheetSeq) { URL.revokeObjectURL(url); return; }
      this.sheetImg.src = url;
      if (this.sheetUrl) URL.revokeObjectURL(this.sheetUrl);
      this.sheetUrl = url;
      this.sheetPage = page;
      setClass(this.sheetImg, 'is-old', false);
      setClass(this.sheetImg, 'is-off', false);
      setText(this.sheetNote, '');
    } catch (e) {
      if (seq !== this.sheetSeq) return;
      this.sheetKey = '';
      setText(this.sheetNote, e instanceof Error ? e.message : String(e));
    }
  }

  private async sync(): Promise<void> {
    if (!this.open || !this.layer) return;
    if (!bim.sum) { this.lateClear(); return; }
    this.layer.setShown(true);
    await this.layer.sync(bim.models());
    await this.layer.clouds(((bim.site?.clouds ?? []) as Json[]).filter((c) => !c.lod), bim.model('S')?.visible !== false);
    for (const f of this.synced) f();
    this.layer.setWhite(bim.concept?.style === 'white');
    const key = bim.docId;
    this.vp?.updateBounds();
    if (this.fitted !== key && (this.layer.parts.size || this.empty())) { this.fitted = key; this.vp?.fitLayers(); }
  }

  /** A project that takes long to open must not stand under the picture of the one before it. */
  private lateClear(): void {
    const id = bim.docId;
    window.setTimeout(() => { if (id === bim.docId && !bim.sum) void this.layer?.sync([]); }, 400);
  }

  private empty(): boolean {
    return bim.loaded && !!bim.building && !bim.models().length && !((bim.building.elements ?? []) as unknown[]).length;
  }

  private paint(): void {
    const root = this.root;
    if (!root) return;
    for (const [id, b] of this.tabBtns) { setClass(b, 'is-on', id === bim.area); b.setAttribute('aria-selected', String(id === bim.area)); }
    root.dataset.area = bim.area;
    const hasTools = bim.area === 'model' || draws().some((d) => d.area === bim.area);
    setClass(q(root, '.bim-modelbar'), 'is-off', !hasTools);
    for (const b of this.toolBtns.values()) setClass(b, 'is-gone', b.dataset.area !== bim.area);
    setClass(q(root, '[data-a="all"]'), 'is-gone', bim.area !== 'model');
    this.opts.paint();
    this.arrange();
    this.vp?.setTopInset(this.rowsHigh());
    const start = q(root, '.bim-start');
    setClass(start, 'is-off', !tools.tool && (bim.area !== 'model' || !this.empty()));
    setText(start, tools.placing ? `${placeWords(tools.typed)} · ${t('Enter to place')}` : tools.tool ? `${t(tools.hint())}${tools.tool === 'wall' ? ` ${t('Or type a length, or a place such as 8000,6000.')}` : ''}` : t('To draw the first wall, choose Wall, then click where it starts and where it ends.'));
    setClass(this.sheetBox, 'is-off', bim.area !== 'sheets' || !this.open);
    const paper = this.open && (bim.area === 'review' || bim.area === 'takeoff');
    if (paper !== !reviewView.box.classList.contains('is-off')) { reviewView.show(paper); void reviewView.sync(); }
    for (const [id, b] of this.toolBtns) setClass(b, 'is-on', tools.tool === id);
    const storeys = (bim.building?.storeys ?? []) as Array<{ id: string; name: string }>;
    const sig = storeys.map((s) => `${s.id}|${s.name}`).join(',');
    if (this.storeySel.dataset.sig !== sig) {
      this.storeySel.dataset.sig = sig;
      const all = document.createElement('option');
      all.value = '';
      all.textContent = t('All storeys');
      this.storeySel.replaceChildren(all, ...storeys.map((s) => { const o = document.createElement('option'); o.value = s.id; o.textContent = s.name; return o; }));
    }
    if (this.storeySel.value !== bim.storey) this.storeySel.value = bim.storey;
    const models = bim.models();
    const edits = models.reduce((n, m) => n + Number(m.edits ?? 0), 0);
    const parts = [`${models.length} ${t(models.length === 1 ? 'model' : 'models')}`];
    if (edits) parts.push(`${edits} ${t('unsaved edits')}`);
    const topics = ((bim.sum?.bcf?.topics ?? []) as unknown[]).length;
    if (topics) parts.push(`${topics} ${t('topics')}`);
    if (bim.more.length) parts.push(`${bim.more.length + 1} ${t('picked')}`);
    else if (bim.pick) parts.push(`${bim.pick.cls} #${bim.pick.id}`);
    if (bim.worker && !bim.worker.available) parts.push(t('BIM worker not installed'));
    setText(this.stat, parts.join(' · '));
    for (const r of this.rows) r.fit();
  }
}

export const bimStage = new BimStage();
