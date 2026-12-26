import { addSet } from '../../p16/review-file';
import { siteView } from '../../p16/site-view';
import { bimStage } from '../../p16/stage';
import { bim, type Json } from '../../p16/store';
import { api } from '../../io/api';
import { commands } from '../commands';
import { docStore } from '../doc-store';
import { setDockArea } from '../dock';
import { pickPath, type FileKind } from '../file-dialogs';
import { t } from '../i18n';
import { toast } from '../toast';
import { tradeOf, type Trade, type TradeId } from './trade-list';

const PAPER = new Set(['review', 'takeoff']);
export const isPaper = (area: string): boolean => PAPER.has(area);

export const PAPERS: FileKind[] = [{ name: 'PDF document', extensions: ['pdf'] }, { name: 'Drawing set', extensions: ['pdf', 'dxf', 'dwg'] }];
const SURVEY: FileKind[] = [{ name: 'Survey points', extensions: ['csv', 'txt', 'asc', 'pnt', 'xyz', 'dxf', 'dwg'] }];
const LANDXML: FileKind[] = [{ name: 'LandXML 1.2', extensions: ['xml'] }];

export const reading = { on: false, watch: new Set<() => void>() };
const setReading = (on: boolean): void => { reading.on = on; for (const f of reading.watch) f(); };

/** The dock and the tools show the area of the next document from its first frame. */
export function awaitArea(area: string): void {
  if (!area || bim.area === area) return;
  bim.area = area;
  setDockArea(area);
}

export const inProject = (): boolean => bim.isBim() && bimStage.isOpen();

const stem = (path: string): string => (path.split(/[\\/]/).pop() ?? path).replace(/\.[^.]+$/, '');

async function make(trade: Trade, name?: string): Promise<boolean> {
  const before = bim.area;
  awaitArea(trade.area);
  const doc = await docStore.create(trade.id, name);
  if (!doc) { awaitArea(before); return false; }
  commands.run('workspace-bim');
  return true;
}

export async function addPapers(paths: readonly string[]): Promise<void> {
  const doc = bim.docId;
  setReading(true);
  let shown = false;
  try {
    for (const path of paths) {
      const s = (await addSet(path))?.result as Json | undefined;
      if (!s || shown || bim.docId !== doc) continue;
      shown = true;
      bim.setPage(String(s.id), 1);
    }
    if (shown) await bim.refresh();
  } finally { setReading(false); }
}

export const pickPapers = (): Promise<string | null> => pickPath('open', 'Open a PDF', '', PAPERS, 'Open');

/** Dropped or chosen drawings go into the review or takeoff that is on screen, else into a new one. */
export async function openPapers(paths: readonly string[], trade: TradeId = 'review', here = true): Promise<void> {
  if (!paths.length) return;
  if (here && inProject() && isPaper(bim.area) && !document.body.classList.contains('cv-home-open')) { await addPapers(paths); return; }
  const kind = tradeOf(trade);
  if (kind && await make(kind, stem(paths[0]))) await addPapers(paths);
}

export async function startTrade(id: TradeId): Promise<void> {
  const trade = tradeOf(id);
  if (!trade) return;
  if (!isPaper(trade.area)) { await make(trade); return; }
  const path = await pickPapers();
  if (path) await openPapers([path], id, false);
}

export const POINT_UNITS: ReadonlyArray<readonly [string, string]> = [['Metres', 'Metres'], ['Feet', 'Feet'], ['Survey', 'US survey feet']];

export async function bringSurvey(unit: string): Promise<boolean> {
  const id = bim.docId;
  const path = await pickPath('open', 'Import Survey Points', '', SURVEY, 'Import');
  if (!path || !id) return false;
  const v = siteView();
  if (v) v.fitNext = true;
  try {
    const st = await api.runCommand(id, 'surveyfile', { path, unit }) as unknown as { error?: string; result?: Json };
    if (st.error || !st.result) { toast(st.error || t('The file could not be read.'), 'error'); return false; }
    const f = st.result.surface as Json | undefined;
    toast(`${Number(st.result.made).toLocaleString()} ${t('points')}${f ? ` · ${Number(f.triangles).toLocaleString()} ${t('triangles')}` : ''}${Number(st.result.skipped) ? ` · ${st.result.skipped} ${t('lines left out')}` : ''}`);
    bim.schedule(0);
    return true;
  } catch (e) {
    toast(e instanceof Error ? e.message : String(e), 'error');
    return false;
  }
}

export async function bringSurface(): Promise<boolean> {
  const path = await pickPath('open', 'Import LandXML', '', LANDXML, 'Import');
  if (!path) return false;
  const v = siteView();
  if (v) v.fitNext = true;
  const r = await bim.siteCall<Json>('POST', 'landxml/import', { path });
  if (!r) return false;
  const made = ((r.result as Json).made ?? []) as string[];
  toast(made.length ? `${made.join(', ')} ${t('added')}` : t('The file holds no surface and no road.'), made.length ? 'info' : 'error');
  const left = ((r.result as Json).left_out ?? []) as Json[];
  if (left.length) toast(left.map((x) => `${t('Left out')}: ${x.name}. ${x.why}`).join(' '), 'error');
  return made.length > 0;
}
