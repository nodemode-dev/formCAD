import { SCENE_MEDIA, unpackScene } from '../canvas/packed';
import type { DisplayItem, DisplayPayload } from '../canvas/types';
import { entered } from './entering';

export interface Health { ok: boolean; version: string }

export interface KernelInfo { available: boolean; version: string | null; path: string | null; source: string | null; newer?: string }
export interface Capabilities {
  version: string;
  platform: string;
  dataDir: string;
  dataDirSource: string;
  kernel: KernelInfo;
  ifc: 'ready' | 'install' | 'none';
  desktop: boolean;
  projectsDir?: string;
  newDrawings?: { chosen: boolean; metric: boolean };
}

export interface CommandMeta { name: string; aliases: string[]; group: string; label: string; description: string; menu: string }
export interface SysVar { name: string; value: unknown; type: string; scope: string; readonly: boolean; description: string; default?: unknown; range?: string; profile?: boolean }

export interface DocSummary { id: string; name: string; path: string | null; notice?: string; modified: string; rev: number; kind: string; created?: number | string; dirty: boolean; untitled?: boolean; entities?: number; metric?: boolean; space?: string; tab?: string; viewport?: number; maximized?: number; in_context?: { host: string; cid: string; label: string; host_name: string } | null }
export interface DocCreate { name?: string; template?: string }

export interface PromptOption { key: string; label: string }
export interface CommandLineState {
  active: boolean;
  prompt: string;
  options: PromptOption[];
  defaultValue: string | null;
  history: string[];
  rev: number;
  command?: string;
  kind?: string;
  error?: string;
  historySize?: number;
  transparent?: boolean;
  expect?: 'point' | 'distance' | 'angle' | 'selection' | 'entity' | 'keyword' | 'text' | 'number' | 'none';
  base?: [number, number] | null;
  picked?: number[];
  preview?: boolean;
  accepts?: string[];
  snapOverride?: string | null;
  selection?: Array<string | number>;
  suspended?: string | null;
  ucs?: { origin: number[]; angle: number; world: boolean; name: string };
}

export interface SnapPayload { mode: string; handle: string | number | null; at: [number, number]; aperture?: number }
export type CanvasInput =
  | { point: [number, number]; snap?: SnapPayload }
  | { pick: { point: [number, number]; handle: string | number } }
  | { selection: { handles: Array<string | number>; mode: 'set' | 'add' | 'remove'; box?: [number, number, number, number] } };
export interface GripRequest {
  handle: string | number;
  grip: string | number;
  mode: 'stretch' | 'move' | 'rotate' | 'scale' | 'mirror';
  to: [number, number];
  base?: [number, number];
  copy?: boolean;
  preview?: boolean;
  option?: string;
  value?: number;
  more?: Array<[number, number]>;
}

export interface PatternSwatch { name: string; description: string; user: boolean; solid: boolean; segs: number[][] }
export interface HatchFields {
  handle: number;
  pattern: string;
  solid: boolean;
  scale: number;
  angle: number;
  associative: boolean;
  island: number;
  origin: [number, number];
  originMode: string;
  gap: number;
  gradient: { name: string; color1: string | number; color2: string | number; tint: number; one: boolean; angle: number; centered: boolean } | null;
  loops: Array<{ outer: boolean }>;
}
export interface UnderlayLines { w: number; h: number; lines: number[][]; arcs: number[][]; splines: number[][] }
export interface MTextProps{ position?: number[]; height?: number; width?: number; attachment?: number | string; justify?: string; rotation?: number; style?: string; line_spacing?: number; exact?: boolean; columns?: unknown; [key: string]: unknown }
export interface MTextPending { pending: true; props: MTextProps }
export interface MTextRecord { handle: number; contents: string; props: MTextProps; plain: string; layer: string }

export type EntityRecord ={ id: string; type: string; [key: string]: unknown };
export interface Snapshot { rev: number; entities: EntityRecord[]; removed: string[]; tables: Record<string, unknown> }

export interface PropertyField { value: unknown; varies: boolean; type: string; readonly: boolean; options?: unknown[] }
export interface PropertiesKind { count: number; handles: number[]; props: Record<string, PropertyField> }
export interface PropertiesPayload { handles: number[]; count: number; general: Record<string, PropertyField>; kinds: Record<string, PropertiesKind>; rev?: number }
export interface PropertiesResult { changed: number; locked: number; rev: number; properties: PropertiesPayload }
export interface FindMatch { handle: number; kind: string; hits: number }
export interface FindResult { matches: FindMatch[]; total: number; selected?: number[]; rev: number; replaced?: number; locked?: number; hits?: number }
export interface FindRequest { text: string; replace?: string; matchCase?: boolean; wholeWord?: boolean; select?: boolean }
export interface QSelectInfo { kinds: Array<{ kind: string; count: number }>; props: Array<{ id: string; label: string; choices: string[] | null }> }
export interface QSelectRequest { scope: 'all' | 'sel'; kind: string; property: string; operator: string; value: string; how: 'include' | 'exclude'; append: boolean }
export interface QSelectResult { handles: number[]; count: number; rev: number }
export interface CalcRequest { expression?: string; variables?: Record<string, unknown>; picks?: unknown[]; docId?: string; convert?: { value: number; from: string; to: string; type?: string }; units?: string; pick?: { mode: string; points: unknown[] } }
export interface CalcResult { ok: boolean; kind?: string; value?: unknown; text?: string; error?: string; needsPick?: string; units?: Record<string, Record<string, number>> }

export interface FileItem { name: string; path: string; size: number; modified: number | string; kind: string }
export interface KernelStatus { available: boolean; version: string | null; installing: boolean; progress: number; message: string; newer?: string; running?: boolean; removable?: boolean; downloadMb?: number; diskMb?: number }
export interface UndoResult { rev: number; label: string }

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

let cachedToken = '';

const TOKEN_STORE = 'formcad-token';

function keptToken(): string {
  try { return sessionStorage.getItem(TOKEN_STORE) ?? ''; } catch { return ''; }
}

function keepToken(value: string): void {
  try { sessionStorage.setItem(TOKEN_STORE, value); } catch { return; }
}

export function adoptToken(value: string): void {
  cachedToken = value;
  keepToken(value);
}

export function token(): string {
  if (cachedToken) return cachedToken;
  const holder = window as unknown as { __FORMCAD_TOKEN?: unknown };
  const given = holder.__FORMCAD_TOKEN;
  delete holder.__FORMCAD_TOKEN;
  if (typeof given === 'string' && given) {
    cachedToken = given;
    return cachedToken;
  }
  const meta = document.querySelector<HTMLMetaElement>('meta[name="formcad-token"]');
  const served = meta?.content ?? '';
  if (served) keepToken(served);
  cachedToken = served || keptToken();
  return cachedToken;
}

const TIMEOUT_MS = 30000;
const ASK_MS = 5000;

export interface BusyDoc { id: string; name: string; what: string; seconds: number; stopping: boolean }

/** A long command is no failure: the engine says whether it still works on this document. */
async function stillWorking(path: string): Promise<boolean> {
  const id = /^\/api\/docs\/([^/?#]+)\//.exec(path)?.[1];
  if (!id) return false;
  const ctl = new AbortController();
  const timer = window.setTimeout(() => ctl.abort(), ASK_MS);
  try {
    const res = await fetch('/api/busy', { headers: { 'X-FormCAD-Token': token() }, signal: ctl.signal });
    return res.ok && (await res.json() as { items: BusyDoc[] }).items.some((d) => d.id === decodeURIComponent(id));
  } catch {
    return false;
  } finally {
    window.clearTimeout(timer);
  }
}

export const stopWork = (id: string): Promise<{ stopping: boolean }> => call('POST', `/api/busy/${encodeURIComponent(id)}/stop`);

export async function call<T>(method: string, path: string, body?: unknown, accept?: string): Promise<T> {
  const headers: Record<string, string> = accept ? { Accept: accept } : {};
  const tok = token();
  if (tok) headers['X-FormCAD-Token'] = tok;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const ctl = new AbortController();
  let over = false;
  const late = (): void => { void stillWorking(path).then((yes) => { if (over) return; if (yes) timer = window.setTimeout(late, TIMEOUT_MS); else ctl.abort(); }); };
  let timer = window.setTimeout(late, TIMEOUT_MS);
  let res: Response;
  try {
    res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), signal: ctl.signal });
  } catch (e) {
    throw new ApiError(0, e instanceof DOMException && e.name === 'AbortError' ? 'The engine did not answer in time' : 'The engine is not reachable');
  } finally {
    over = true;
    window.clearTimeout(timer);
  }
  if (!res.ok) {
    let message = res.statusText || `Request failed (${res.status})`;
    try {
      const data = await res.json() as { detail?: unknown; message?: unknown };
      if (typeof data.detail === 'string') message = data.detail;
      else if (typeof data.message === 'string') message = data.message;
    } catch {
      message = res.statusText || message;
    }
    throw new ApiError(res.status, message);
  }
  if (res.status === 204) return undefined as T;
  if (accept && res.headers.get('Content-Type') === SCENE_MEDIA) return unpackScene(await res.arrayBuffer()) as T;
  return await res.json() as T;
}

const enc = encodeURIComponent;
const list = (path: string): Promise<{ items: FileItem[] }> => call('GET', path);

export const api = {
  health: (): Promise<Health> => call('GET', '/api/health'),
  capabilities: (): Promise<Capabilities> => call('GET', '/api/capabilities'),
  commands: (): Promise<{ commands: CommandMeta[] }> => call('GET', '/api/commands'),
  sysvars: (doc?: string): Promise<{ vars: SysVar[] }> => call('GET', `/api/sysvars${doc ? `?doc=${enc(doc)}` : ''}`),
  setSysvar: (name: string, value: unknown, doc?: string): Promise<{ name: string; value: unknown }> => call('PUT', `/api/sysvars/${enc(name)}`, doc === undefined ? { value } : { doc, value }),

  docs: (): Promise<{ docs: DocSummary[]; active?: string | null }> => call('GET', '/api/docs'),
  createDoc: (req: DocCreate = {}): Promise<DocSummary> => call('POST', '/api/docs', req),
  openDoc: (path: string): Promise<DocSummary> => call('POST', '/api/docs/open', { path }),
  saveDoc: (id: string, path?: string): Promise<DocSummary> => call('POST', `/api/docs/${enc(id)}/save`, path === undefined ? {} : { path }),
  closeDoc: (id: string, force = false): Promise<{ closed: boolean }> => call('POST', `/api/docs/${enc(id)}/close`, { force }),
  undo: (id: string, steps?: number): Promise<UndoResult> => call('POST', `/api/docs/${enc(id)}/undo`, steps === undefined ? {} : { steps }),
  redo: (id: string, steps?: number): Promise<UndoResult> => call('POST', `/api/docs/${enc(id)}/redo`, steps === undefined ? {} : { steps }),
  snapshot: (id: string, since?: number): Promise<Snapshot> => call('GET', `/api/docs/${enc(id)}/snapshot${since === undefined ? '' : `?since=${since}`}`),
  tables: (id: string): Promise<Snapshot> => call('GET', `/api/docs/${enc(id)}/snapshot?since=2147483647&header=false`),

  display: (id: string, since?: number, space?: string): Promise<DisplayPayload> => {
    const q = [since === undefined ? '' : `since=${since}`, space ? `space=${encodeURIComponent(space)}` : ''].filter(Boolean).join('&');
    return call('GET', `/api/docs/${enc(id)}/display${q ? `?${q}` : ''}`, undefined, `${SCENE_MEDIA}, application/json`);
  },

  underlay: async (id: string, handle: string | number): Promise<Blob> => {
    const headers: Record<string, string> = {};
    const tok = token();
    if (tok) headers['X-FormCAD-Token'] = tok;
    const res = await fetch(`/api/docs/${enc(id)}/underlays/${enc(String(handle))}`, { headers });
    if (!res.ok) throw new ApiError(res.status, res.statusText || `Request failed (${res.status})`);
    return await res.blob();
  },

  underlayLines: (id: string, handle: string | number): Promise<UnderlayLines> => call('GET', `/api/docs/${enc(id)}/underlays/${enc(String(handle))}/lines`),

  notices: async (): Promise<string> => {
    const headers: Record<string, string> = {};
    const tok = token();
    if (tok) headers['X-FormCAD-Token'] = tok;
    const res = await fetch('/api/notices', { headers });
    if (!res.ok) throw new ApiError(res.status, res.statusText || `Request failed (${res.status})`);
    return await res.text();
  },

  sendInput: async (id: string, text: string): Promise<CommandLineState> => (await entered(), call('POST', `/api/docs/${enc(id)}/input`, { text })),
  runCommand: async (id: string, command: string, args?: Record<string, unknown>): Promise<CommandLineState> => (await entered(), call('POST', `/api/docs/${enc(id)}/command`, args === undefined ? { command } : { command, args })),
  cancelCommand: (id: string): Promise<CommandLineState> => call('POST', `/api/docs/${enc(id)}/cancel`),
  sendCanvasInput: (id: string, body: CanvasInput): Promise<CommandLineState> => call('POST', `/api/docs/${enc(id)}/input`, body),
  preview: (id: string, point: [number, number], snap?: SnapPayload): Promise<{ items: DisplayItem[] }> => call('POST', `/api/docs/${enc(id)}/preview`, snap ? { point, snap } : { point }),
  gripSets: (id: string, handles: Array<string | number>): Promise<{ sets: Array<{ h: string | number; grips: Array<{ id: string | number; p: [number, number]; kind?: string }> }> }> => call('POST', `/api/docs/${enc(id)}/grips/read`, { handles }),
  getSelection: (id: string): Promise<{ handles: Array<string | number>; pickfirst: boolean; rev: number }> => call('GET', `/api/docs/${enc(id)}/selection`),
  putSelection: (id: string, handles: Array<string | number>, mode: 'set' | 'add' | 'remove' = 'set'): Promise<{ handles: Array<string | number>; pickfirst: boolean; rev: number }> => call('PUT', `/api/docs/${enc(id)}/selection`, { handles, mode }),
  grip: (id: string, body: GripRequest): Promise<{ items?: DisplayItem[]; rev?: number; label?: string; handles?: Array<string | number> }> => call('POST', `/api/docs/${enc(id)}/grip`, body),

  properties: (id: string, handles?: Array<string | number>): Promise<PropertiesPayload> => call('POST', `/api/docs/${enc(id)}/properties/read`, handles ? { handles } : {}),
  setProperties: (id: string, handles: Array<string | number>, changes: Record<string, unknown>, kind?: string): Promise<PropertiesResult> => call('PUT', `/api/docs/${enc(id)}/properties`, kind ? { handles, changes, kind } : { handles, changes }),
  find: (id: string, req: FindRequest): Promise<FindResult> => call('POST', `/api/docs/${enc(id)}/find`, req),
  qselectInfo: (id: string, scope: string, kind: string): Promise<QSelectInfo> => call('GET', `/api/docs/${enc(id)}/qselect?scope=${enc(scope)}&kind=${enc(kind)}`),
  qselect: (id: string, req: QSelectRequest): Promise<QSelectResult> => call('POST', `/api/docs/${enc(id)}/qselect`, req),
  calc: (req: CalcRequest): Promise<CalcResult> => call('POST', '/api/calc', req),

  recent: (): Promise<{ items: FileItem[] }> => list('/api/recent'),
  library: (): Promise<{ items: FileItem[] }> => list('/api/library'),
  outputs: (): Promise<{ items: FileItem[] }> => list('/api/outputs'),

  patternSwatches: (): Promise<{ patterns: PatternSwatch[]; side: number }> => call('GET', '/api/ui/patterns'),
  hatchFields: (id: string, handle: string | number): Promise<HatchFields> => call('GET', `/api/docs/${enc(id)}/ui/hatch/${enc(String(handle))}`),
  dimPreview: (id: string, vars: Record<string, unknown>, kind: string, style?: string): Promise<{ items: DisplayItem[] }> => call('POST', `/api/docs/${enc(id)}/ui/dimstyle-preview`, { vars, kind, ...(style ? { style } : {}) }),
  mtextPending: (id: string): Promise<MTextPending> => call('GET', `/api/docs/${enc(id)}/mtext`),
  mtextRead: (id: string, handle: string | number): Promise<MTextRecord> => call('GET', `/api/docs/${enc(id)}/mtext?handle=${enc(String(handle))}`),
  mtextWrite: (id: string, body: { handle?: string | number; contents: string; props?: Record<string, unknown> }): Promise<{ handle: number | null; created?: boolean; state?: CommandLineState }> => call('POST', `/api/docs/${enc(id)}/mtext`, body),

  kernelStatus: (): Promise<KernelStatus> => call('GET', '/api/kernel/status'),
  kernelInstall: (): Promise<KernelStatus> => call('POST', '/api/kernel/install'),
};
