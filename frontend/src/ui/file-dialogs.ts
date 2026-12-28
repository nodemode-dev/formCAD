import { PathDialog, type FileKind } from './output/path-dialog';
import { WEB, openLocal, saveLocal } from '../web/host';
import { call } from '../io/api';
import { confirmAction } from './dialogs';
import { t } from './i18n';
import { exportIfc, hasBuilding, IFC_OUT, isIfc, isProject } from './ifc-export';

export type { FileKind } from './output/path-dialog';

const FCAD: FileKind = { name: 'FormCAD project', extensions: ['fcad'] };
const DXF: FileKind = { name: 'DXF drawing', extensions: ['dxf'] };
const DWG: FileKind = { name: 'DWG drawing', extensions: ['dwg'] };

export function setDwgRoute(route: 'any' | 'r2000'): void {
  DWG.name = route === 'r2000' ? 'DWG drawing, 2000 format (the only DWG version LibreDWG writes)' : 'DWG drawing';
}
const DWT: FileKind = { name: 'Drawing template', extensions: ['dwt'] };
const SVG: FileKind = { name: 'SVG image', extensions: ['svg', 'svgz'] };
const PNG: FileKind = { name: 'PNG image', extensions: ['png'] };
const PDF: FileKind = { name: 'PDF document', extensions: ['pdf'] };

const DM3: FileKind = { name: '3DM model', extensions: ['3dm'] };
const STL: FileKind = { name: 'STL mesh', extensions: ['stl'] };
const OBJ: FileKind = { name: 'OBJ mesh', extensions: ['obj'] };

const STEP: FileKind = { name: 'STEP model', extensions: ['step', 'stp'] };
const IGES: FileKind = { name: 'IGES model', extensions: ['iges', 'igs'] };
const MF3: FileKind = { name: '3MF model', extensions: ['3mf'] };
const GLTF: FileKind = { name: 'glTF model', extensions: ['glb', 'gltf'] };
const PLY: FileKind = { name: 'PLY mesh', extensions: ['ply'] };

const XT: FileKind = { name: 'Parasolid text model', extensions: ['x_t'] };
const PARASOLID: FileKind = { name: 'Parasolid model', extensions: ['x_t', 'x_b', 'xmt_txt', 'xmt_bin'] };
const ACIS: FileKind = { name: 'ACIS model', extensions: ['sat', 'sab'] };
const SOLIDWORKS: FileKind = { name: 'SolidWorks part, assembly or drawing', extensions: ['sldprt', 'sldasm', 'slddrw'] };
const JT: FileKind = { name: 'JT model', extensions: ['jt'] };
const SKETCHUP: FileKind = { name: 'SketchUp model', extensions: ['skp'] };
const REVIT: FileKind = { name: 'Revit project or family', extensions: ['rvt', 'rfa', 'rte'] };
const GRASSHOPPER: FileKind = { name: 'Grasshopper definition', extensions: ['gh', 'ghx'] };
const OTHER_PROGRAMS: FileKind[] = [SOLIDWORKS, PARASOLID, ACIS, JT, SKETCHUP, REVIT, GRASSHOPPER];
const OTHER_EXT = OTHER_PROGRAMS.flatMap((k) => k.extensions);

export const MESH_KINDS: FileKind[] = [{ name: 'Mesh and model files', extensions: ['3dm', 'stl', 'obj', 'ply', '3mf'] }, DM3, STL, OBJ, PLY, MF3];
const IFC: FileKind = { name: 'IFC model (opens a BIM project)', extensions: ['ifc', 'ifczip', 'ifcxml'] };
export const OPEN_KINDS: FileKind[] = [{ name: 'All drawings', extensions: ['fcad', 'dxf', 'dwg', 'dwt', 'pdf', 'svg', 'svgz', '3dm', 'stl', 'obj', 'step', 'stp', 'iges', 'igs', '3mf', 'glb', 'gltf', 'ply', 'ifc', 'ifczip', 'ifcxml', ...OTHER_EXT] }, FCAD, DXF, DWG, DWT, PDF, SVG, DM3, STL, OBJ, STEP, IGES, MF3, GLTF, PLY, IFC, ...OTHER_PROGRAMS];
export const SAVE_KINDS: FileKind[] = [FCAD, DXF, DWG, DWT, DM3];
export const EXPORT_KINDS: FileKind[] = [DXF, DWG, DWT, SVG, PNG, PDF, DM3, STL, OBJ, STEP, IGES, XT, MF3, GLTF, PLY];
export const IMPORT_KINDS: FileKind[] = [{ name: 'All importable files', extensions: ['dxf', 'dwg', 'svg', 'svgz', '3dm', 'stl', 'obj', 'step', 'stp', 'iges', 'igs', '3mf', 'glb', 'gltf', 'ply', ...OTHER_EXT] }, DXF, DWG, SVG, DM3, STL, OBJ, STEP, IGES, MF3, GLTF, PLY, ...OTHER_PROGRAMS];
export const PLOT_KINDS: Record<string, FileKind> = { pdf: PDF, png: PNG, svg: { name: 'SVG image', extensions: ['svg'] } };

const native = (): boolean => '__TAURI_INTERNALS__' in window;
let pathDialog: PathDialog | null = null;

export async function pickPath(mode: 'open' | 'save', title: string, suggested: string, kinds: FileKind[], okLabel: string): Promise<string | null> {
  if (WEB) {
    const exts = [...new Set(kinds.flatMap((k) => k.extensions))];
    return mode === 'open' ? openLocal(exts) : saveLocal(suggested, exts);
  }
  const { inFolder, workFolder } = await import('./file-place');
  const folder = await workFolder();
  suggested = suggested && inFolder(suggested, folder);
  if (native()) {
    try {
      const dlg = await import('@tauri-apps/plugin-dialog');
      if (mode === 'open') {
        const picked = await dlg.open({ multiple: false, directory: false, title, filters: kinds });
        return typeof picked === 'string' ? picked : null;
      }
      return (await dlg.save({ title, defaultPath: suggested, filters: kinds })) ?? null;
    } catch {
      return null;
    }
  }
  pathDialog ??= new PathDialog();
  for (;;) {
    const said = await pathDialog.ask(title, suggested, kinds, mode === 'save', okLabel);
    if (!said) return null;
    const path = inFolder(said, folder);
    if (mode === 'open') return path;
    const there = await call<{ there: boolean }>('GET', `/api/files/there?path=${encodeURIComponent(path)}`).catch(() => ({ there: false }));
    if (!there.there || await confirmAction(t('Replace the file?'), `${path}: ${t('A file of this name is there already. Replacing it cannot be undone.')}`, t('Replace'), true)) return path;
    suggested = path;
  }
}

export const pickOpenPath = (): Promise<string | null> => pickPath('open', 'Open', '', OPEN_KINDS, 'Open');
export const pickSavePath = (suggested: string): Promise<string | null> => pickPath('save', 'Save As', suggested, SAVE_KINDS, 'Save');
export const pickImportPath = (): Promise<string | null> => pickPath('open', 'Import', '', IMPORT_KINDS, 'Import');
export const pickLayoutTemplatePath = (): Promise<string | null> => pickPath('open', 'Layout From Template', '', [{ name: 'Layout templates', extensions: ['fcad', 'dxf', 'dwt'] }, FCAD, DXF, DWT], 'Import');

/** Null also when the file is a building model, which goes its own way from here. */
export async function pickExportPath(suggested: string): Promise<string | null> {
  if (!isProject()) return pickPath('save', 'Export', suggested, EXPORT_KINDS, 'Export');
  const first = await hasBuilding();
  const path = await pickPath('save', 'Export', first ? suggested.replace(/(\.[^.\\/]+)?$/, '.ifc') : suggested, first ? [...IFC_OUT, ...EXPORT_KINDS] : [...EXPORT_KINDS, ...IFC_OUT], 'Export');
  if (!path || !isIfc(path)) return path;
  await exportIfc(path);
  return null;
}
export const pickPlotPath = (suggested: string, output: string): Promise<string | null> => pickPath('save', 'Plot to File', suggested, [PLOT_KINDS[output] ?? PDF], 'Plot');

export async function onOpenPaths(handler: (paths: string[]) => void): Promise<void> {
  if ('FormcadAndroid' in window) {
    (window as unknown as { __formcadOpen?: (paths: unknown) => void }).__formcadOpen = (paths) => {
      if (Array.isArray(paths)) handler(paths.filter((p): p is string => typeof p === 'string'));
    };
    return;
  }
  if (!native()) return;
  try {
    const { listen } = await import('@tauri-apps/api/event');
    const { invoke } = await import('@tauri-apps/api/core');
    await listen<string[]>('formcad://open-paths', (e) => { if (Array.isArray(e.payload)) handler(e.payload); });
    const pending = await invoke<string[]>('take_pending_opens');
    if (pending.length) handler(pending);
  } catch {
    return;
  }
}
