import { CREATE, TYPE_ICON } from '../part/kinds';
import type { Commands } from './commands';

const OWN: Record<string, string> = {
  'x:layer': 'layers', 'x:laymcur': 'layer', 'x:layiso': 'layerIso', 'x:laymch': 'layerMatch', 'x:layerp': 'layerPrev', 'x:layfrz': 'snow', 'x:layoff': 'bulbOff', 'x:laylck': 'lock',
  'x:dist': 'measure', 'x:area': 'boundary', 'x:massprop': 'ftMass', 'x:insert': 'insertBlock', 'x:block': 'block',
  'x:export': 'exportFile', 'x:exportpdf': 'pfPlot', 'x:plot': 'print', 'x:zoom:extents': 'fitView', 'v3-toggle': 'cube', 'v3-extents': 'fitView', 'v3-home': 'home', 'v3-section': 'dwSection',
  'x:gcfix': 'lock', 'x:gccoincident': 'point', 'x:gchorizontal': 'minus', 'x:gcvertical': 'pfCursor', 'x:gcparallel': 'mline', 'x:gcperpendicular': 'ortho', 'x:gcequal': 'gcMaths', 'x:gctangent': 'arc', 'x:autoconstrain': 'pfGuides',
  'x:dclinear': 'dimLinear', 'x:dcaligned': 'dimAligned', 'x:dcradius': 'dimRadius', 'x:dcdiameter': 'dimDiameter', 'x:dcangular': 'dimAngular',
  'pt-sketch': 'sketch', 'pt-finish-sketch': 'check', 'pt-edit-sketch': 'sketch', 'pt-plane': 'ftPlane', 'pt-edit': 'sliders', 'pt-rebuild': 'refresh', 'pt-design-table': 'ftTable', 'pt-materials': 'ftMaterial', 'pt-mass': 'ftMass', 'pt-drawing': 'dwViews',
  'x:solidunion': 'csBool', 'x:solidsubtract': 'ftExtrudeCut', 'x:solidintersect': 'csBool', 'x:sectionanalysis': 'dwSection', 'x:moveface': 'move', 'x:offsetface': 'offset',
  'sm-flat': 'smFlat', 'sm-flat-export': 'smDxf', 'sm-rule': 'smRule', 'sm-cutlist': 'smCutList', 'sm-tables': 'smTable',
  'u8-asm-insert': 'insert', 'u8-asm-panel': 'assembly', 'u8-mates-panel': 'link', 'u8-asm-solve': 'refresh', 'u8-asm-drag': 'hand', 'u8-explode-panel': 'explode', 'u8-check-panel': 'inspect', 'u8-bom-panel': 'dwBom',
  'p11-joints-panel': 'joint', 'p11-motion-panel': 'motion', 'p11-run-study': 'playTri',
  'x:crv': 'csCurve', 'x:crvinterp': 'csInterp', 'x:srfextrude': 'extrude', 'x:srfrevolve': 'revolve', 'x:srffillet': 'fillet', 'x:srftrim': 'trim', 'x:srfjoin': 'join', 'x:srfoffset': 'offset', 'x:srfextend': 'extend',
  'u7-points-cv': 'csPoints', 'u9-zebra': 'mline', 'u8-analysis-open': 'inspect', 'x:surfreport': 'checklist',
  'fm-box': 'formBox', 'fm-cylinder': 'cube', 'fm-sphere': 'gcPoint', 'fm-quadball': 'gcPoint', 'fm-torus': 'donut', 'fm-plane': 'gcPlane', 'fm-edit': 'formCage', 'fm-move': 'formMove', 'fm-rotate': 'formRotate', 'fm-scale': 'formScale',
  'x:subdinsertedge': 'formEdge', 'x:subddivideface': 'formSplit', 'x:subdcrease': 'formCrease', 'x:subdbridge': 'formBridge', 'x:subdfillhole': 'formFill', 'x:subdsymmetry': 'formMirror', 'fm-convert': 'formConvert', 'x:subdextrude': 'extrude', 'x:subddelete': 'delete',
  'x:layout:new': 'sheet', 'dw-titleblock': 'dwTitle', 'x:pagesetup': 'sheetFull', 'dw-base-front': 'dwVFront', 'dw-base-top': 'dwVTop', 'dw-base-right': 'dwVRight', 'dw-base-iso': 'dwVIso', 'dw-section': 'dwSection', 'dw-detail': 'dwDetail', 'dw-aux': 'dwAux', 'dw-break': 'dwBreak', 'dw-crop': 'dwCrop', 'dw-update': 'dwUpdate',
  'dw-cutout': 'dwCutout', 'dw-weld': 'dwWeld', 'dw-annotate': 'dwDim', 'dw-callouts': 'ftHole', 'dw-ordinate': 'dimLinear', 'dw-baseline': 'dimBaseline',
  'u8-asm-matedrag': 'link', 'u8-asm-explodedrag': 'explode', 'u8-asm-mirror': 'mirror', 'u8-asm-links': 'refresh',
  'dw-dim': 'dwDim', 'dw-frame': 'dwFrame', 'dw-datum': 'dwDatum', 'dw-finish': 'dwFinish', 'dw-balloon': 'dwBalloon', 'dw-bom': 'dwBom', 'dw-centermarks': 'dwCenter', 'dw-hatch': 'hatch', 'x:holetable': 'table',
  'gr-open': 'graph', 'x:graphnew': 'newFile', 'x:graphnode': 'plus', 'x:graphconnect': 'link', 'x:graphrun': 'gcRun', 'x:graphbake': 'gcBake', 'x:graphparams': 'gcParams', 'x:graphgroup': 'array', 'x:graphimport': 'importFile', 'x:graphexport': 'exportFile',
  'p12-cam-panel': 'cam', 'p12-tool-panel': 'toolbox', 'p12-sim-panel': 'playTri', 'p12-nest-panel': 'viewGrid', 'p12-turn-panel': 'revolve', 'p12-print-panel': 'layers', 'p12-toolpaths': 'polyline', 'p12-sim-stock': 'cube', 'p12-layers': 'layers',
  'p13-study-panel': 'simulate', 'p13-mesh': 'meshTools', 'p13-solve': 'gcRun', 'p13-cancel': 'gcStop', 'p13-result-panel': 'history', 'p13-show-result': 'eye', 'p13-calc-panel': 'calculator',
  'rn-toggle': 'rnRender', 'rn-panel': 'sliders', 'rn-image': 'fileImage', 'rn-turntable': 'refresh', 'an1-panel': 'storyboard', 'an1-play': 'playTri', 'an1-close': 'close',
  'p14b-tab-sch': 'schematic', 'p14b-tab-pcb': 'pcb', 'p14b-tab-3d': 'cube', 'p14b-sch-panel': 'schematic', 'p14b-pcb-panel': 'pcb', 'p14b-out-panel': 'fab', 'p14b-drc': 'checklist', 'p14b-route': 'gcRun', 'p14b-route-cancel': 'gcStop',
  'p16-new-project': 'newFile', 'p16-add-model': 'bim', 'p16-models-panel': 'layers', 'p16-tree-panel': 'viewList', 'p16-props-panel': 'properties', 'p16-issues-panel': 'issue', 'p16-coord-panel': 'csBool','p16-clear-pick': 'close',
  'p16-draw-wall': 'bmWall', 'p16-draw-slab': 'bmSlab', 'p16-draw-roof': 'bmRoof', 'p16-draw-door': 'bmDoor', 'p16-draw-window': 'bmWindow', 'p16-draw-column': 'bmColumn',
};

const PART = new Map(CREATE.map((c) => [c.cmd, TYPE_ICON[c.type]]));
const rail = new Map<string, { icon: string; label: string }>();

export function noteRailTools(tools: ReadonlyArray<{ cmd: string; icon: string; label: string }>): void {
  for (const x of tools) rail.set(x.cmd, x);
}

export const toolIcon = (commands: Commands, id: string): string => commands.get(id)?.icon ?? OWN[id] ?? rail.get(id)?.icon ?? PART.get(id) ?? 'dots';

export function toolLabel(commands: Commands, id: string): string {
  const cmd = commands.get(id);
  return rail.get(id)?.label ?? (cmd ? commands.label(cmd) : id);
}
