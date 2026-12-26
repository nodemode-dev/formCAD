import type { MenuItem } from './menu';
import type { ToolMenu } from './menu-spec';

export interface ToolGroup { id: string; name: string; menu: ToolMenu; first: string[]; whole?: boolean }

const VIEW: ToolGroup = { id: 'view', name: 'View', menu: 'view', first: ['zoom-fit', 'v3-toggle'], whole: true };
const OUTPUT: ToolGroup = { id: 'output', name: 'Output', menu: 'file', first: ['x:export', 'x:plot'] };
const MEASURE: ToolGroup = { id: 'measure', name: 'Measure', menu: 'inquiry', first: ['x:dist', 'x:area'] };

export const TOOL_SETS: Readonly<Record<string, readonly ToolGroup[]>> = {
  drafting: [
    { id: 'draw', name: 'Draw', menu: 'draw', whole: true, first: ['x:line', 'x:pline', 'x:rectang', 'x:circle', 'x:arc', 'x:hatch', 'x:polygon', 'x:ellipse', 'x:spline'] },
    { id: 'modify', name: 'Modify', menu: 'modify', whole: true, first: ['x:move', 'x:copy', 'x:rotate', 'x:trim', 'x:offset', 'x:erase', 'x:mirror', 'x:fillet', 'x:extend', 'x:scale'] },
    { id: 'annotate', name: 'Annotate', menu: 'annotate', whole: true, first: ['x:mtext', 'x:dimlinear', 'x:mleader', 'x:dimaligned', 'x:dimradius', 'x:table'] },
    { id: 'layers', name: 'Layers', menu: 'layers', whole: true, first: ['x:layer', 'x:laymcur'] },
    MEASURE, VIEW, OUTPUT,
  ],
  sketch: [
    { id: 'draw', name: 'Draw', menu: 'draw', whole: true, first: ['x:line', 'x:rectang', 'x:circle', 'x:point', 'x:arc', 'x:pline', 'x:slot', 'x:polygon'] },
    { id: 'modify', name: 'Modify', menu: 'modify', whole: true, first: ['x:trim', 'x:fillet', 'x:offset', 'x:mirror', 'x:move', 'x:erase'] },
    { id: 'constrain', name: 'Constrain', menu: 'constraints', whole: true, first: ['x:gchorizontal', 'x:gcvertical', 'x:gccoincident', 'x:gcequal', 'x:gctangent', 'x:gcparallel'] },
    { id: 'size', name: 'Dimension', menu: 'sizes', whole: true, first: ['x:sketchdim', 'x:dclinear', 'x:dcradius', 'x:dcdiameter', 'x:dcangular'] },
    { id: 'finish', name: 'Sketch', menu: 'sketching', whole: true, first: ['pt-finish-sketch'] },
  ],
  part: [
    { id: 'direct', name: 'Direct', menu: 'direct', whole: true, first: ['dx-push', 'dx-rect', 'dx-round'] },
    { id: 'sketch', name: 'Sketch', menu: 'part', first: ['pt-sketch'] },
    { id: 'shape', name: 'Shape', menu: 'part', first: ['pt-extrude', 'pt-extrude-cut', 'pt-hole', 'pt-revolve', 'pt-sweep', 'pt-loft', 'pt-rib'] },
    { id: 'finish', name: 'Finish', menu: 'part', first: ['pt-fillet', 'pt-chamfer', 'pt-shell', 'pt-draft'] },
    { id: 'repeat', name: 'Repeat', menu: 'part', first: ['pt-pattern', 'pt-mirror'] },
    { id: 'sheet', name: 'Sheet Metal', menu: 'sheetmetal', whole: true, first: ['sm-base', 'sm-edge', 'sm-flat'] },
    { id: 'inspect', name: 'Inspect', menu: 'part', first: ['pt-mass', 'pt-materials', 'pt-drawing'] },
    VIEW, OUTPUT,
  ],
  assembly: [
    { id: 'components', name: 'Components', menu: 'assembly', first: ['u8-asm-insert', 'u8-asm-panel'] },
    { id: 'position', name: 'Position', menu: 'assembly', first: ['u8-asm-matedrag', 'u8-mates-panel', 'u8-asm-drag', 'u8-asm-solve'] },
    { id: 'motion', name: 'Motion', menu: 'assembly', first: ['p11-joints-panel', 'p11-motion-panel', 'p11-run-study'] },
    { id: 'check', name: 'Check', menu: 'assembly', first: ['u8-check-panel', 'u8-bom-panel', 'u8-explode-panel'] },
    VIEW, OUTPUT,
  ],
  surface: [
    { id: 'curves', name: 'Curves', menu: 'curve', whole: true, first: ['x:crv', 'x:crvinterp', 'x:crvblend', 'x:crvoffset'] },
    { id: 'surfaces', name: 'Surfaces', menu: 'surface', first: ['x:srfloft', 'x:srfsweep', 'x:srfpatch', 'x:srfplanar', 'x:srfextrude', 'x:srfrevolve', 'x:srfnetwork'] },
    { id: 'edit', name: 'Edit', menu: 'surface', first: ['x:srfblend', 'x:srffillet', 'x:srftrim', 'x:srfjoin', 'x:srfoffset'] },
    { id: 'check', name: 'Check', menu: 'surface', first: ['u9-zebra', 'x:seamcheck', 'x:nakededges', 'u8-analysis-open'] },
    VIEW, OUTPUT,
  ],
  form: [
    { id: 'new', name: 'New Form', menu: 'form', first: ['fm-box', 'fm-cylinder', 'fm-sphere', 'fm-torus', 'fm-plane'] },
    { id: 'cage', name: 'Edit Cage', menu: 'form', first: ['fm-edit', 'fm-move', 'fm-rotate', 'fm-scale'] },
    { id: 'detail', name: 'Detail', menu: 'form', first: ['x:subdinsertedge', 'x:subddivideface', 'x:subdcrease', 'x:subdbridge', 'x:subdfillhole'] },
    { id: 'result', name: 'Result', menu: 'form', first: ['fm-convert', 'x:subdsymmetry'] },
    VIEW, OUTPUT,
  ],
  drawing: [
    { id: 'sheet', name: 'Sheet', menu: 'drawing', first: ['x:layout:new', 'dw-titleblock', 'x:pagesetup'] },
    { id: 'views', name: 'Views', menu: 'drawing', first: ['dw-base-front', 'dw-base-top', 'dw-base-iso', 'dw-section', 'dw-detail', 'dw-update'] },
    { id: 'annotate', name: 'Annotate', menu: 'drawing', first: ['dw-annotate', 'dw-dim', 'dw-callouts', 'dw-centermarks', 'dw-frame', 'dw-datum', 'dw-finish', 'dw-weld'] },
    { id: 'tables', name: 'Tables', menu: 'drawing', first: ['dw-bom', 'dw-balloon', 'x:holetable'] },
    { ...OUTPUT, first: ['x:plot', 'x:exportpdf', 'x:export'] },
  ],
  graph: [
    { id: 'graph', name: 'Graph', menu: 'graph', first: ['gr-open', 'x:graphnew'] },
    { id: 'nodes', name: 'Nodes', menu: 'graph', first: ['x:graphnode', 'x:graphconnect'] },
    { id: 'run', name: 'Run', menu: 'graph', first: ['x:graphrun', 'x:graphbake', 'x:graphparams'] },
    { id: 'exchange', name: 'Exchange', menu: 'graph', first: ['x:graphimport', 'x:graphexport'] },
    VIEW,
  ],
  manufacture: [
    { id: 'machine', name: 'Machine', menu: 'manufacture', first: ['p12-cam-panel', 'p12-tool-panel', 'p12-turn-panel', 'p12-sim-panel'] },
    { id: 'make', name: 'Cut and Print', menu: 'manufacture', first: ['p12-nest-panel', 'p12-print-panel'] },
    { id: 'show', name: 'Show', menu: 'manufacture', first: ['p12-toolpaths', 'p12-sim-stock', 'p12-layers'] },
    VIEW, OUTPUT,
  ],
  simulate: [
    { id: 'study', name: 'Study', menu: 'simulate', first: ['p13-study-panel', 'p13-mesh', 'p13-solve', 'p13-cancel'] },
    { id: 'results', name: 'Results', menu: 'simulate', first: ['p13-result-panel', 'p13-show-result'] },
    { id: 'calc', name: 'Calculate', menu: 'simulate', first: ['p13-calc-panel'] },
    VIEW,
  ],
  render: [
    { id: 'render', name: 'Render', menu: 'render', whole: true, first: ['rn-toggle', 'rn-panel'] },
    { id: 'pictures', name: 'Pictures', menu: 'render', first: ['rn-image', 'rn-turntable'] },
    { id: 'story', name: 'Storyboard', menu: 'storyboard', whole: true, first: ['an1-panel', 'an1-play'] },
    VIEW,
  ],
  electronics: [
    { id: 'editors', name: 'Editors', menu: 'electronics', first: ['p14b-tab-sch', 'p14b-tab-pcb', 'p14b-tab-3d'] },
    { id: 'board', name: 'Board', menu: 'electronics', first: ['p14b-route', 'p14b-drc', 'p14b-route-cancel'] },
    { id: 'panels', name: 'Panels', menu: 'electronics', first: ['p14b-sch-panel', 'p14b-pcb-panel', 'p14b-out-panel'] },
  ],
  bim: [
    { id: 'project', name: 'Project', menu: 'bim', first: ['p16-new-project', 'p16-add-model'] },
    { id: 'build', name: 'Build', menu: 'bim', first: ['p16-draw-wall', 'p16-draw-slab', 'p16-draw-roof', 'p16-draw-door', 'p16-draw-window', 'p16-draw-column'] },
    { id: 'panels', name: 'Panels', menu: 'bim', first: ['p16-models-panel', 'p16-issues-panel'] },
    { ...VIEW, first: ['zoom-fit', 'v3-home', 'v3-section'] },
    OUTPUT,
  ],
};

const isSub = (i: MenuItem): i is { label: string; items: MenuItem[] } => typeof i === 'object';

export const idsOf = (items: readonly MenuItem[]): string[] => items.flatMap((i) => (isSub(i) ? idsOf(i.items) : i === '-' ? [] : [i]));

export function groupItems(group: ToolGroup, menus: Readonly<Record<ToolMenu, () => MenuItem[]>>): MenuItem[] {
  const all = menus[group.menu]();
  if (group.whole) return all;
  const runs: MenuItem[][] = [[]];
  for (const i of all) if (i === '-') runs.push([]); else runs[runs.length - 1].push(i);
  return runs.filter((run) => idsOf(run).some((id) => group.first.includes(id))).flatMap((run, n) => (n ? ['-', ...run] : run));
}

export function shownTools(group: ToolGroup, menus: Readonly<Record<ToolMenu, () => MenuItem[]>>): string[] {
  const listed = new Set(idsOf(menus[group.menu]()));
  return group.first.filter((id) => listed.has(id));
}

/** How many tools of each group fit. The longest group gives up its last tool first; every group keeps two as long as it can, then one. */
export function fitTools(widths: readonly (readonly number[])[], heads: readonly number[], room: number, gap: number): number[] {
  let kept = 2;
  const counts = widths.map((w) => w.length);
  const groupWidth = (g: number): number => Math.max(heads[g], widths[g].slice(0, counts[g]).reduce((a, b) => a + b, 0)) + gap;
  let total = widths.reduce((sum, _w, g) => sum + groupWidth(g), 0);
  while (total > room) {
    let pick = -1;
    for (let g = 0; g < counts.length; g++) if (counts[g] > kept && (pick < 0 || counts[g] >= counts[pick])) pick = g;
    if (pick < 0) { if (kept === 1) break; kept = 1; continue; }
    const before = groupWidth(pick);
    counts[pick]--;
    total -= before - groupWidth(pick);
  }
  return counts;
}
