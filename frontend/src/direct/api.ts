import { api, token } from '../io/api';
import { docStore } from '../ui/doc-store';
import { docUrl, req } from '../u8/net';
import { events } from '../io/events';
import { view3d } from '../view3d/mount';
import { parseScene } from '../view3d/scene-format';
import type { FaceLook } from '../render/looks';
import type { BodyData, Vec3 } from '../view3d/types';

export interface Node {
  kind: 'body' | 'component' | 'group';
  id: string;
  name: string;
  hidden: boolean;
  handle?: number;
  path?: string | null;
  solid?: boolean;
  definition?: string;
  uses?: number;
  matrix?: number[];
  kids?: Node[];
}

export interface Area { ring: Vec3[]; holes: Vec3[][]; area: number; at: Vec3; drawn: boolean }
export interface Drawing { id: string; label: string; normal: Vec3; origin: Vec3; x: Vec3; face: boolean; curves: Array<{ handle: number; kind: string; points: Vec3[] }>; regions: Area[] }
export interface SunState { lat: number; lon: number; date: string; time: string; utc_offset: number; north: number; shadows: boolean; altitude: number; azimuth: number; direction: Vec3 }
export interface SceneRow { id: string; name: string; camera: { position: Vec3; target: Vec3; projection: 'perspective' | 'parallel'; height: number }; sun?: SunState; box?: string }
export interface GuideRow { id: string; from: Vec3; to: Vec3; length: number }
export interface BoxRow { id: string; name: string; on: boolean; min: Vec3; max: Vec3 }
export interface PhotoRow { id: string; name: string; width: number; height: number; x_lines: number[][][]; y_lines: number[][][]; origin: number[]; end: number[]; axis: 'x' | 'y' | 'z'; length: number; camera: { position: Vec3; direction: Vec3; up: Vec3; fov: number } }
export interface DirectState {
  photos: PhotoRow[];
  rev: number;
  mm: number;
  inside: string;
  items: Node[];
  paint: Record<string, Record<string, number[]>>;
  looks?: Record<string, FaceLook[]>;
  library: Array<{ id: string; name: string; kind: string; uses: number; bodies: number; opening?: [number, number] | null }>;
  drawings: Drawing[];
  sun: SunState;
  scenes: SceneRow[];
  guides: GuideRow[];
  boxes: BoxRow[];
}

export interface FaceInfo { k: number; center: Vec3; normal?: Vec3; area: number; radius?: number; fillet?: string | null }
export interface EdgeInfo { edge: number; kind: string; start: Vec3; end: Vec3; mid: Vec3; faces: Array<{ pid: number; k: number; n?: Vec3 }> }

export type Args = Record<string, unknown>;
export interface Made { id?: string; label?: string; handle?: number; handles?: number[]; deleted?: boolean; instance?: string; definition?: string; name?: string; length?: number; [k: string]: unknown }

class DirectStore {
  state: DirectState | null = null;
  doc = '';
  private readonly listeners = new Set<() => void>();
  private timer = 0;
  private seq = 0;
  private busy = 0;

  constructor() {
    events.on('doc', (e) => { if (e.id === docStore.activeId && !this.busy) this.refresh(); });
    let last = docStore.activeId;
    docStore.onChange(() => {
      if (docStore.activeId === last) return;
      last = docStore.activeId;
      this.state = null;
      this.emit();
      this.refresh(0);
    });
    this.refresh(0);
  }

  onChange(fn: () => void): void { this.listeners.add(fn); }
  emit(): void { for (const fn of this.listeners) fn(); }

  refresh(delay = 120): void {
    if (this.timer) return;
    this.timer = window.setTimeout(() => { this.timer = 0; void this.load(); }, delay);
  }

  async load(): Promise<void> {
    const id = docStore.activeId;
    const n = ++this.seq;
    if (!id) return;
    const s = await req<DirectState>('GET', docUrl(id, 'direct')).catch(() => null);
    if (n !== this.seq || id !== docStore.activeId) return;
    this.doc = id;
    this.state = s;
    this.emit();
  }

  run(command: string, args: Args): Promise<Made> {
    return this.act(async (id) => {
      const r = await api.runCommand(id, command, args) as unknown as { error?: string; result?: Made };
      if (r.error) throw new Error(r.error);
      return r.result ?? {};
    });
  }

  shift(handles: number[], op: Args, copy: boolean): Promise<Made> {
    return this.act((id) => req<Made>('POST', docUrl(id, 'gumball/apply'), { op, handles, copy }));
  }

  private async act(fn: (id: string) => Promise<Made>): Promise<Made> {
    const id = docStore.activeId;
    if (!id) throw new Error('No document is open');
    this.busy++;
    try {
      const out = await fn(id);
      await Promise.all([view3d()?.refresh(), this.load()]);
      return out;
    } finally {
      this.busy--;
    }
  }
}

export const direct = new DirectStore();

export async function tryOut(what: string, args: Args, signal: AbortSignal): Promise<{ bodies: BodyData[]; changed: number[]; gone: number[] }> {
  const id = docStore.activeId ?? '';
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  const tok = token();
  if (tok) headers['X-FormCAD-Token'] = tok;
  const res = await fetch(docUrl(id, 'direct/preview'), { method: 'POST', headers, body: JSON.stringify({ what, args }), signal });
  if (!res.ok) {
    const data = await res.json().catch(() => null) as { detail?: unknown } | null;
    throw new Error(typeof data?.detail === 'string' ? data.detail : 'The change could not be built');
  }
  const info = JSON.parse(decodeURIComponent(res.headers.get('X-FormCAD-Preview') ?? '{}')) as { changed?: number[]; gone?: number[] };
  return { bodies: parseScene(await res.arrayBuffer()).bodies, changed: info.changed ?? [], gone: info.gone ?? [] };
}

export const faceInfo = (body: number, face: number): Promise<FaceInfo> => req<FaceInfo>('GET', docUrl(docStore.activeId ?? '', `direct/face/${body}/${face}`));
export const edgeInfo = async (body: number, edges: number[]): Promise<EdgeInfo[]> => (await req<{ edges: EdgeInfo[] }>('POST', docUrl(docStore.activeId ?? '', 'direct/edges'), { body, edges })).edges;

export function walk(rows: Node[], fn: (n: Node, up: Node[]) => void, up: Node[] = []): void {
  for (const r of rows) { fn(r, up); if (r.kids) walk(r.kids, fn, [...up, r]); }
}

export function bodiesOf(n: Node): number[] {
  const out: number[] = [];
  walk([n], (x) => { if (x.handle) out.push(x.handle); });
  return out;
}

export function ownerOf(handle: number): Node | null {
  const s = direct.state;
  if (!s) return null;
  let found: Node | null = null;
  walk(s.items, (n, up) => {
    if (n.handle !== handle) return;
    const chain = [...up, n];
    const depth = s.inside ? s.inside.split('/').length : 0;
    const open = depth === 0 || up[depth - 1]?.id === s.inside;
    found = open ? chain[depth] ?? n : null;
  });
  return found;
}
