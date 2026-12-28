import { token, type DocSummary, type KernelStatus } from './api';
import { renewKey, socketUrl, windowKeyReady } from './window-key';
import type { AgentQuestion, AgentsChoice, AgentsGranted, AgentsHeadless, AgentsProfile } from './api-agents';

export interface DocEvent { type: 'doc'; id: string; rev: number; [key: string]: unknown }
export interface DocsEvent { type: 'docs'; docs?: DocSummary[]; [key: string]: unknown }
export interface SysvarEvent { type: 'sysvar'; name: string; value: unknown; doc?: string; [key: string]: unknown }
export interface KernelEvent extends Partial<KernelStatus> { type: 'kernel'; [key: string]: unknown }
export interface JobEvent { type: 'job'; id: string; label?: string; state?: string; progress?: number; message?: string; doc?: string; stop?: boolean; [key: string]: unknown }

export interface GraphEvent { type: 'graph'; id: string; graph: string; reason: string; [key: string]: unknown }

export interface MeshJobEvent { type: 'meshjob'; id: string; command: string; state: 'start' | 'progress' | 'end'; phase?: string; progress?: number; message?: string; [key: string]: unknown }

export interface MotionEvent { type: 'motion'; id: string; job: string; kind: string; state: string; phase: 'start' | 'progress' | 'end'; progress?: { fraction?: number; t?: number; frames?: number; steps?: number; elapsed?: number }; [key: string]: unknown }

export interface CamEvent { type: 'cam'; id: string; job?: string; state?: string; phase?: string; reason?: string; progress?: number | { fraction?: number; [key: string]: unknown }; [key: string]: unknown }

export interface AdditiveEvent { type: 'additivejob'; id: string; command?: string; state?: string; phase?: string; progress?: number; message?: string; [key: string]: unknown }

export interface SimJobEvent { type: 'simjob'; id: string; job?: string; study?: string; state?: string; phase?: string; progress?: number; message?: string; [key: string]: unknown }

export interface TopoJobEvent { type: 'topojob'; id: string; job?: string; study?: string; state?: string; phase?: string; progress?: number; message?: string; [key: string]: unknown }

export interface PcbJobEvent { type: 'pcbjob'; id: string; command?: string; state?: string; phase?: string; progress?: number; message?: string; [key: string]: unknown }

export interface BimWorkerEvent { type: 'bimworker'; available?: boolean; installing?: boolean; progress?: number; message?: string; version?: string | null; [key: string]: unknown }

export interface WindowEvent { type: 'window'; request: 'state' | 'capture' | 'guide'; rid: string; target?: 'auto' | '3d' | '2d'; size?: number; [key: string]: unknown }

export type ConsentEvent =
  | { type: 'consent'; event: 'asked'; request: AgentQuestion }
  | ({ type: 'consent'; event: 'grants' } & AgentsGranted)
  | { type: 'consent'; event: 'withdrawn'; id: string }
  | { type: 'consent'; event: 'answered'; id: string; answer: string; choice: string }
  | { type: 'consent'; event: 'choice'; choice: AgentsChoice; profile: AgentsProfile; headless: AgentsHeadless; changedOutside: boolean };

export interface AgentTrafficEvent { type: 'agenttraffic'; source: 'outside' | 'tab'; client: string; name: string; title: string; ok: boolean; ms: number; at: number; note?: string }

export interface LiveEvent { type: 'live'; id: string; kind: string; [key: string]: unknown }

export type EngineEvent =LiveEvent | DocEvent | DocsEvent | SysvarEvent | KernelEvent | JobEvent | GraphEvent | MeshJobEvent | MotionEvent | CamEvent | AdditiveEvent | SimJobEvent | TopoJobEvent | PcbJobEvent | BimWorkerEvent | WindowEvent | ConsentEvent | AgentTrafficEvent;
export type EventType = EngineEvent['type'];
export type EventOf<T extends EventType> = Extract<EngineEvent, { type: T }>;
export type LinkState = 'idle' | 'connecting' | 'open' | 'closed';

const EVENT_TYPES: ReadonlySet<string> = new Set(['live', 'doc', 'docs', 'sysvar', 'kernel', 'job', 'graph', 'meshjob', 'motion', 'cam', 'additivejob', 'simjob', 'topojob', 'pcbjob', 'bimworker', 'window', 'consent', 'agenttraffic']);
const BACKOFF_MIN = 500;
const BACKOFF_MAX = 3000;

export class EventsClient {
  private socket: WebSocket | null = null;
  private timer: number | undefined;
  private delay = BACKOFF_MIN;
  private wanted = false;
  private renewed = false;
  private link: LinkState = 'idle';
  private readonly listeners = new Map<string, Set<(e: EngineEvent) => void>>();
  private readonly watchers = new Set<(s: LinkState) => void>();

  get state(): LinkState { return this.link; }

  connect(): void {
    this.wanted = true;
    if (this.socket || this.timer !== undefined) return;
    this.timer = -1;
    void windowKeyReady().then(() => {
      this.timer = undefined;
      if (this.wanted && !this.socket) this.open();
    });
  }

  close(): void {
    this.wanted = false;
    window.clearTimeout(this.timer);
    this.timer = undefined;
    const s = this.socket;
    this.socket = null;
    s?.close();
    this.setState('idle');
  }

  on<T extends EventType>(type: T, fn: (e: EventOf<T>) => void): () => void {
    let set = this.listeners.get(type);
    if (!set) { set = new Set(); this.listeners.set(type, set); }
    const wrapped = fn as (e: EngineEvent) => void;
    set.add(wrapped);
    return () => { set.delete(wrapped); };
  }

  onState(fn: (s: LinkState) => void): () => void {
    this.watchers.add(fn);
    return () => { this.watchers.delete(fn); };
  }

  inject(e: EngineEvent): void {
    for (const fn of this.listeners.get(e.type) ?? []) fn(e);
  }

  private setState(s: LinkState): void {
    if (this.link === s) return;
    this.link = s;
    for (const w of this.watchers) w(s);
  }

  private url(): string {
    const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
    const tok = token();
    return socketUrl(`${scheme}://${location.host}/api/events${tok ? `?token=${encodeURIComponent(tok)}` : ''}`);
  }

  private open(): void {
    this.timer = undefined;
    this.setState('connecting');
    let ws: WebSocket;
    try {
      ws = new WebSocket(this.url());
    } catch {
      this.retry();
      return;
    }
    this.socket = ws;
    ws.addEventListener('open', () => { this.delay = BACKOFF_MIN; this.setState('open'); });
    ws.addEventListener('message', (m) => this.receive(m.data));
    ws.addEventListener('close', () => {
      if (this.socket === ws) this.socket = null;
      this.setState('closed');
      this.retry();
    });
    ws.addEventListener('error', () => ws.close());
  }

  private retry(): void {
    if (!this.wanted || this.timer !== undefined) return;
    const wait = this.delay + Math.round(Math.random() * this.delay * 0.25);
    this.delay = Math.min(BACKOFF_MAX, this.delay * 2);
    this.timer = window.setTimeout(() => { void this.again(); }, wait);
  }

  private async again(): Promise<void> {
    const got = this.wanted ? await renewKey() : 'none';
    this.timer = undefined;
    if (!this.wanted) return;
    if (got === 'none') { this.retry(); return; }
    if (got === 'new') this.renewed = true;
    this.open();
  }

  /** Once after the page met another engine than before: that one knows none of the open drawings. */
  takeRenewed(): boolean {
    const was = this.renewed;
    this.renewed = false;
    return was;
  }

  private receive(data: unknown): void {
    if (typeof data !== 'string') return;
    let msg: unknown;
    try { msg = JSON.parse(data); } catch { return; }
    if (!msg || typeof msg !== 'object') return;
    const type = (msg as { type?: unknown }).type;
    if (typeof type !== 'string' || !EVENT_TYPES.has(type)) return;
    for (const fn of this.listeners.get(type) ?? []) fn(msg as EngineEvent);
  }
}

export const events = new EventsClient();
