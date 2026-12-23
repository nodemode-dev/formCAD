import { docUrl, whenDrawn } from '../u8/net';
import { commands } from '../ui/commands';
import { setDockArea } from '../ui/dock';
import { el, q, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import type { Viewport3D } from '../view3d/viewport';
import { draws } from './draw';
import { watchFields } from './fresh';
import { desk } from './sheet-desk';
import type { ModelLayer } from './model-layer';
import { reviewView } from './review-view';
import { AREAS, bim, type Json } from './store';
import { TOOLS, tools } from './tools';

class BimStage {
  layer: ModelLayer | null = null;
  vp: Viewport3D | null = null;
  stage: HTMLElement | null = null;
  root: HTMLElement | null = null;
  readonly synced = new Set<() => void>();
  private stat!: HTMLElement;
  private tabBtns = new Map<string, HTMLButtonElement>();
  private toolBtns = new Map<string, HTMLButtonElement>();
  private storeySel!: HTMLSelectElement;
  private sheetBox!: HTMLElement;
  private sheetImg!: HTMLImageElement;
  private sheetNote!: HTMLElement;
  private sheetKey = '';
  private sheetPage = '';
  private tintSig = '';
  private sheetSeq = 0;
  private sheetUrl = '';
  private turned3d = false;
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
      '<div class="bim-modelbar"><select class="bim-select bim-storey" aria-label="Storey"></select>' +
      '<select class="bim-select bim-colour" aria-label="Colour by"><option value="material"></option><option value="renovation"></option></select>' +
      '<span class="bim-sep"></span><span class="bim-tools"></span><button class="bim-btn" type="button" data-a="finish"></button></div>' +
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
    const host = q(root, '.bim-tools');
    for (const [id, label, area] of [...TOOLS.map(([i, l]) => [i, l, 'model'] as const), ...draws().map((d) => [d.id, d.label, d.area] as const)]) {
      const b = el<HTMLButtonElement>('<button class="bim-tab bim-tool" type="button"></button>');
      b.dataset.tool = id;
      b.dataset.area = area;
      setText(b, t(label));
      b.addEventListener('click', () => tools.set(id));
      host.appendChild(b);
      this.toolBtns.set(id, b);
    }
    tools.onChange(() => this.paint());
    root.addEventListener('click', (e) => {
      const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a;
      if (a === 'open') commands.run('p16-add-model');
      else if (a === 'fit') this.vp?.fitLayers();
      else if (a === 'clear') bim.setPick(null);
      else if (a === 'finish') tools.finish();
    });
    bim.onChange(() => { this.paint(); this.layer?.showBars(bim.area === 'steel' && bim.bars); void this.sync(); void this.loadSheet(); this.applyTint(); void reviewView.sync(); });
    bim.onPick(() => { this.layer?.select(bim.pick, bim.more); this.paint(); });
    bim.lead = async () => { if (this.open) await this.layer?.hurry(); };
    this.paint();
  }

  isOpen(): boolean { return this.open; }

  async show(): Promise<void> {
    if (!this.stage || !bim.isBim()) return;
    bim.switchDoc();
    this.open = true;
    setClass(this.stage, 'is-bim', true);
    const on = this.stage.classList.contains('is-3d');
    if (!on) {
      this.turned3d = true;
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
    if (this.turned3d && this.stage.classList.contains('is-3d')) commands.run('v3-toggle');
    this.turned3d = false;
    this.fitted = '';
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
    if (!this.open || !this.layer || !bim.sum) return;
    this.layer.setShown(true);
    await this.layer.sync(bim.models());
    await this.layer.clouds(((bim.site?.clouds ?? []) as Json[]).filter((c) => !c.lod), bim.model('S')?.visible !== false);
    for (const f of this.synced) f();
    this.layer.setWhite(bim.concept?.style === 'white');
    const key = bim.docId;
    this.vp?.updateBounds();
    if (this.fitted !== key && (this.layer.parts.size || this.empty())) { this.fitted = key; this.vp?.fitLayers(); }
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
    this.vp?.setTopInset(this.open ? q(root, '.bim-head').offsetHeight + q(root, '.bim-modelbar').offsetHeight : 0);
    const start = q(root, '.bim-start');
    setClass(start, 'is-off', !tools.tool && (bim.area !== 'model' || !this.empty()));
    setText(start, tools.tool ? t(tools.hint()) : t('To draw the first wall, choose Wall, then click where it starts and where it ends.'));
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
  }
}

export const bimStage = new BimStage();
