import { commands } from '../ui/commands';
import { el, q, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import type { Viewport3D } from '../view3d/viewport';
import type { ModelLayer } from './model-layer';
import { AREAS, bim } from './store';
import { TOOLS, tools } from './tools';

class BimStage {
  layer: ModelLayer | null = null;
  vp: Viewport3D | null = null;
  stage: HTMLElement | null = null;
  root: HTMLElement | null = null;
  private stat!: HTMLElement;
  private tabBtns = new Map<string, HTMLButtonElement>();
  private toolBtns = new Map<string, HTMLButtonElement>();
  private storeySel!: HTMLSelectElement;
  private turned3d = false;
  private fitted = new Set<string>();
  private open = false;

  mount(stage: HTMLElement): void {
    this.stage = stage;
    const root = el(
      '<section class="bim-root" aria-label="BIM"><div class="bim-head">' +
      '<div class="bim-tabs" role="tablist"></div><span class="bim-sep"></span>' +
      '<button class="bim-btn" type="button" data-a="open"></button>' +
      '<button class="bim-btn" type="button" data-a="fit"></button>' +
      '<button class="bim-btn" type="button" data-a="clear"></button>' +
      '<span class="bim-modelbar"><span class="bim-sep"></span><select class="bim-select bim-storey" aria-label="Storey"></select>' +
      '<select class="bim-select bim-colour" aria-label="Colour by"><option value="material"></option><option value="renovation"></option></select>' +
      '<span class="bim-tools"></span><button class="bim-btn" type="button" data-a="finish"></button></span>' +
      '<span class="bim-grow"></span><span class="bim-stat"></span></div></section>',
    );
    this.root = root;
    stage.appendChild(root);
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
    colour.addEventListener('change', () => bim.setView({ colour: colour.value === 'renovation' ? 'renovation' : 'material' }));
    this.storeySel = q<HTMLSelectElement>(root, '.bim-storey');
    this.storeySel.addEventListener('change', () => bim.setView({ storey: this.storeySel.value }));
    const host = q(root, '.bim-tools');
    for (const [id, label] of TOOLS) {
      const b = el<HTMLButtonElement>('<button class="bim-tab bim-tool" type="button"></button>');
      b.dataset.tool = id;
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
    bim.onChange(() => { this.paint(); void this.sync(); });
    bim.onPick(() => { this.layer?.select(bim.pick); this.paint(); });
    this.paint();
  }

  isOpen(): boolean { return this.open; }

  async show(): Promise<void> {
    if (!this.stage || !bim.isBim()) return;
    bim.switchDoc();
    this.open = true;
    setClass(this.stage, 'is-bim', true);
    const on = this.stage.classList.contains('is-3d');
    if (!on) { this.turned3d = true; commands.run('v3-toggle'); await new Promise((r) => setTimeout(r, 400)); }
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
    setClass(this.stage, 'is-bim', false);
  }

  async setArea(id: string): Promise<void> {
    if (id === bim.area) return;
    if (tools.tool) tools.cancel();
    bim.area = id;
    this.paint();
    await bim.call('POST', 'area', { area: id });
  }

  private async sync(): Promise<void> {
    if (!this.open || !this.layer || !bim.sum) return;
    await this.layer.sync(bim.models());
    const key = bim.docId;
    if (!this.fitted.has(key) && this.layer.parts.size) { this.fitted.add(key); this.vp?.fitLayers(); }
  }

  private paint(): void {
    const root = this.root;
    if (!root) return;
    for (const [id, b] of this.tabBtns) { setClass(b, 'is-on', id === bim.area); b.setAttribute('aria-selected', String(id === bim.area)); }
    root.dataset.area = bim.area;
    setClass(q(root, '.bim-modelbar'), 'is-off', bim.area !== 'model');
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
    if (bim.pick) parts.push(`${bim.pick.cls} #${bim.pick.id}`);
    if (bim.worker && !bim.worker.available) parts.push(t('BIM worker not installed'));
    setText(this.stat, parts.join(' · '));
  }
}

export const bimStage = new BimStage();
