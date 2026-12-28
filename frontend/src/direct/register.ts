import { commands } from '../ui/commands';
import { registerInterceptor } from '../ui/dialogs/intercept';
import { registerDockPanel } from '../ui/dock';
import { docStore } from '../ui/doc-store';
import { el, setClass, setDisabled, setText, setTitle } from '../ui/dom';
import { onLanguage, t } from '../ui/i18n';
import { icon } from '../ui/icons';
import { bim } from '../p16/store';
import { onView3d, view3d } from '../view3d/mount';
import '../view3d/sketch-backdrop';
import type { Viewport3D } from '../view3d/viewport';
import { direct } from './api';
import { brush } from './brush';
import { DrawTool, type ShapeKind } from './draw';
import { RoundTool, SweepTool } from './edges';
import { DirectLive } from './live';
import { DirectTools } from './manager';
import { directPanel } from './panel';
import { choosePhoto, PhotoTool } from './photo';
import { BoxTool, EraseTool, FigureTool, MoveTool, PaintTool, PlaceTool, TapeTool } from './place';
import { OffsetTool } from './offset';
import { Picked } from './picked';
import { PushTool } from './push';
import { RotateTool } from './rotate';
import { WalkTool } from './walk';

let tools: DirectTools | null = null;
let live: DirectLive | null = null;

export const TOOLS: Array<[string, string, string, string]> = [
  ['push', 'Push or Pull', 'Push or pull faces', 'dxPush'],
  ['line', 'Draw Line', 'Line', 'line'],
  ['rect', 'Draw Rectangle', 'Rectangle', 'rectangle'],
  ['circle', 'Draw Circle', 'Circle', 'circle'],
  ['polygon', 'Draw Polygon', 'Polygon', 'polygon'],
  ['arc', 'Draw Arc', 'Arc', 'arc'],
  ['freehand', 'Draw Freehand', 'Freehand', 'dxFree'],
  ['move', 'Move or Copy', 'Move or copy', 'move'],
  ['rotate', 'Rotate or Copy', 'Rotate or copy', 'rotate'],
  ['offset', 'Offset Outline', 'Offset outline', 'offset'],
  ['round', 'Round Edge by Dragging', 'Round edge', 'fillet'],
  ['chamfer', 'Chamfer Edge by Dragging', 'Chamfer edge', 'chamfer'],
  ['sweepalong', 'Sweep by Dragging', 'Sweep along edges', 'ftSweep'],
  ['paint', 'Paint Faces', 'Paint', 'dxPaint'],
  ['erase', 'Eraser', 'Eraser', 'delete'],
  ['tape', 'Tape Measure', 'Tape measure', 'measure'],
  ['sectionbox', 'Section Box', 'Section box', 'dxBox'],
  ['walk', 'Walk Through', 'Walk', 'dxWalk'],
];

const has = (): boolean => !!docStore.current();

function attach(vp: Viewport3D): void {
  if (tools) return;
  const h = new DirectTools(vp);
  tools = h;
  h.register('push', () => new PushTool(h));
  for (const k of ['line', 'rect', 'circle', 'polygon', 'arc', 'freehand'] as ShapeKind[]) h.register(k, () => new DrawTool(h, k));
  h.register('move', () => new MoveTool(h));
  h.register('rotate', () => new RotateTool(h));
  h.register('offset', () => new OffsetTool(h));
  h.register('round', () => new RoundTool(h, 'fillet'));
  h.register('chamfer', () => new RoundTool(h, 'chamfer'));
  h.register('sweepalong', () => new SweepTool(h));
  h.register('paint', () => new PaintTool(h));
  h.register('erase', () => new EraseTool(h));
  h.register('tape', () => new TapeTool(h));
  h.register('sectionbox', () => new BoxTool(h));
  h.register('walk', () => new WalkTool(h));
  h.register('place', () => new PlaceTool(h));
  h.register('photo', () => new PhotoTool(h));
  h.register('figure', () => new FigureTool(h));
  vp.addLayer(new Picked(vp, h));
  live = new DirectLive(vp, h);
  live.onPlay = () => document.dispatchEvent(new CustomEvent('formcad:direct'));
  h.onChange(() => document.dispatchEvent(new CustomEvent('formcad:direct')));
  brush.run = (command, args) => h.run(command, args);
  buildBar(vp.host, h);
  if (import.meta.env.DEV) Object.assign(window, { formcadDirect: { tools: h, live, store: direct } });
}

function buildBar(host: HTMLElement, h: DirectTools): void {
  const bar = el<HTMLElement>('<div class="dx-bar" role="toolbar" aria-orientation="vertical"></div>');
  for (const [id, , label, ic] of TOOLS) {
    const b = el<HTMLButtonElement>(`<button class="v3-btn" type="button" data-cmd="dx-${id}" aria-pressed="false">${icon(ic, 16)}<span class="v3-name"></span></button>`);
    b.dataset.label = label;
    bar.appendChild(b);
  }
  host.appendChild(bar);
  const words = (): void => {
    bar.setAttribute('aria-label', t('Direct modelling tools'));
    for (const b of Array.from(bar.querySelectorAll<HTMLButtonElement>('button'))) { setTitle(b, t(b.dataset.label ?? '')); setText(b.querySelector('.v3-name'), t(b.dataset.label ?? '')); }
  };
  const state = (): void => {
    for (const b of Array.from(bar.querySelectorAll<HTMLButtonElement>('button'))) {
      const on = b.dataset.cmd === `dx-${h.current}`;
      setClass(b, 'is-on', on);
      if (b.getAttribute('aria-pressed') !== String(on)) b.setAttribute('aria-pressed', String(on));
      setDisabled(b, !has());
    }
    const c = h.vp.cubeRect();
    bar.style.setProperty('--dx-top', `${Math.round(c.y + c.size + 8)}px`);
    setClass(bar, 'is-off', bim.isBim() && bim.area !== 'concept' && !h.current);
  };
  bim.onChange(() => requestAnimationFrame(state));
  words();
  state();
  onLanguage(words);
  h.onChange(state);
  docStore.onChange(state);
}

document.addEventListener('formcad:view3d-created', (e) => attach((e as CustomEvent<{ vp: Viewport3D }>).detail.vp));
onView3d((c) => { if (c.vp) attach(c.vp); });

registerDockPanel(directPanel(() => tools, () => live));

async function choose(id: string, keep = false): Promise<void> {
  view3d()?.create();
  await tools?.choose(id, keep);
}

for (const [id, label, , ic] of TOOLS) commands.add({ id: `dx-${id}`, label, group: 'Model', icon: ic, run: () => { void choose(id); }, enabled: has, checked: () => tools?.current === id, step: () => tools?.strip.words ?? '' });
async function match(): Promise<void> {
  const c = view3d();
  c?.create();
  if (tools) { const h = tools; await c?.with3d(() => { void choosePhoto(h); }); }
}

export function placeFigure(kind: string): void { FigureTool.kind = kind; tools?.set(null); void choose('figure'); }

commands.add({ id: 'dx-photo', label: 'Match a Photo...', group: 'Model', icon: 'fileImage', run: () => { void match(); }, enabled: has });
registerInterceptor(['photomatch'], () => { if (!has()) return false; void match(); return true; });
commands.add({ id: 'dx-outliner', label: 'Outliner', group: 'Window', icon: 'viewList', run: () => document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: 'panel:reveal:direct' } })), enabled: has });

const pass = (names: string[], tool: string): void => registerInterceptor(names, () => { if (!has()) return false; void choose(tool, true); return true; });
pass(['pushpull', 'offsetface', 'moveedge'], 'push');
pass(['faceoffset'], 'offset');
pass(['roundedge'], 'round');
pass(['sweepalong'], 'sweepalong');
pass(['sectionbox'], 'sectionbox');
pass(['guideline3d'], 'tape');
pass(['paintface'], 'paint');
