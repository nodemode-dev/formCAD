import { onShellMounted } from '../app';
import { commands } from '../ui/commands';
import { docStore } from '../ui/doc-store';
import { registerDockPanel } from '../ui/dock';
import { onView3d } from '../view3d/mount';
import type { Viewport3D } from '../view3d/viewport';
import { issuesPanel } from './issues-panel';
import { pickIfc } from './kit';
import { ModelLayer } from './model-layer';
import { modelPanel } from './model-panel';
import { coordPanel } from './coord-panel';
import './cost-status';
import { reviewPanel } from './review-panel';
import { conceptPanel } from './concept-panel';
import { performPanel } from './perform-panel';
import { systemsPanel } from './systems-panel';
import { teamPanel } from './team-panel';
import { sitePanel } from './site-panel';
import { steelPanel } from './steel-panel';
import { takeoffPanel } from './takeoff-panel';
import { dataPanel } from './data-panel';
import { sheetsPanel } from './sheets-panel';
import { addModel, modelsPanel } from './models-panel';
import { propsPanel } from './props-panel';
import { bimStage } from './stage';
import { bim } from './store';
import { treePanel } from './tree-panel';

const reveal = (id: string): void => { document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: `panel:reveal:${id}` } })); };
const isB = (): boolean => !!docStore.current() && bim.isBim();
const PANELS = ['bimmodels', 'bimtree', 'bimprops', 'bimissues', 'bimbuild', 'bimsheets', 'bimdata', 'bimcoord', 'bimreview', 'bimtakeoff', 'bimsteel', 'bimsite', 'bimconcept', 'bimsystems', 'bimperform', 'bimteam'];

function attach(vp: Viewport3D): void {
  if (bimStage.layer) return;
  const layer = new ModelLayer(vp);
  bimStage.layer = layer;
  bimStage.vp = vp;
  vp.addLayer(layer);
  if (import.meta.env.DEV) Object.assign(window, { formcadP16: { bim, bimStage, layer, vp } });
}

document.addEventListener('formcad:view3d-created', (e) => { attach((e as CustomEvent<{ vp: Viewport3D }>).detail.vp); });
onView3d((c) => { if (c.vp) attach(c.vp); });

registerDockPanel(modelsPanel());
registerDockPanel(treePanel());
registerDockPanel(propsPanel());
registerDockPanel(issuesPanel());
registerDockPanel(modelPanel());
registerDockPanel(sheetsPanel());
registerDockPanel(dataPanel());
registerDockPanel(coordPanel());
registerDockPanel(reviewPanel());
registerDockPanel(takeoffPanel());
registerDockPanel(steelPanel());
registerDockPanel(sitePanel());
registerDockPanel(conceptPanel());
registerDockPanel(systemsPanel());
registerDockPanel(performPanel());
registerDockPanel(teamPanel());

async function addToProject(): Promise<void> {
  if (isB()) { await addModel(); return; }
  const path = await pickIfc();
  if (!path) return;
  await docStore.openPath(path);
}

commands.add(
  { id: 'p16-add-model', label: 'Add IFC Model...', group: 'BIM', run: () => { void addToProject(); } },
  { id: 'p16-new-project', label: 'New BIM Project', group: 'BIM', run: () => { void docStore.create('bim'); } },
  { id: 'p16-models-panel', label: 'BIM Models Panel', group: 'Window', run: () => reveal('bimmodels'), enabled: isB },
  { id: 'p16-tree-panel', label: 'Model Tree Panel', group: 'Window', run: () => reveal('bimtree'), enabled: isB },
  { id: 'p16-props-panel', label: 'IFC Properties Panel', group: 'Window', run: () => reveal('bimprops'), enabled: isB },
  { id: 'p16-issues-panel', label: 'Issues and Checks Panel', group: 'Window', run: () => reveal('bimissues'), enabled: isB },
  { id: 'p16-install-worker', label: 'Install BIM Worker', group: 'BIM', run: () => { void bim.installWorker(); } },
  { id: 'p16-clear-pick', label: 'Clear BIM Selection', group: 'BIM', run: () => bim.setPick(null), enabled: () => isB() && !!bim.pick },
);

onShellMounted((ctx) => {
  const root = ctx.hosts.root;
  bimStage.mount(ctx.hosts.stage);
  const seen = new Set<string>();
  let shown = '';
  const apply = (): void => {
    const ws = root.dataset.workspace;
    const id = String(docStore.activeId ?? '');
    if (isB() && ws !== 'bim' && !seen.has(id)) {
      seen.add(id);
      const sel = root.querySelector<HTMLSelectElement>('.cv-tt-select');
      if (sel) { sel.value = 'bim'; sel.dispatchEvent(new Event('change', { bubbles: true })); }
    }
    if (root.dataset.workspace === 'bim' && isB()) {
      void bimStage.show();
      if (shown !== id) { shown = id; for (const p of PANELS) reveal(p); }
    } else {
      shown = '';
      if (bimStage.isOpen()) void bimStage.hide();
    }
  };
  new MutationObserver(apply).observe(root, { attributes: true, attributeFilter: ['data-workspace'] });
  docStore.onChange(() => { bim.switchDoc(); apply(); });
  apply();
});
