import { ApiError, token } from './api';

export type AgentsChoice = 'ask' | 'allowed' | 'blocked';
export type AgentsProfile = 'standard' | 'full' | 'restricted' | 'readonly';
export type AgentsHeadless = 'allow' | 'refuse';
export type AgentAnswer = 'deny' | 'once' | 'session' | 'always';
export type AgentProof = 'key' | 'connection' | 'name' | 'none';
export type AgentLevel = 'draw' | 'files';

export interface AgentQuestion {
  id: string;
  agent: string;
  proof: AgentProof;
  level: AgentLevel;
  folder: string;
  what: string;
  offers: AgentAnswer[];
  expires?: number;
  notes?: string[];
}

export interface AgentGrant { id: string; agent: string; level: AgentLevel; folder: string; since: number; lasts: 'session' | 'always'; proof: AgentProof }

export interface AgentsGranted { filesAll: boolean; grants: AgentGrant[]; folders: string[]; grantsChangedOutside: boolean }

export interface AgentsState extends Partial<AgentsGranted> {
  choice: AgentsChoice;
  changedOutside: boolean;
  profile: AgentsProfile;
  headless: AgentsHeadless;
  requests?: AgentQuestion[];
}

export type AgentsPatch = Partial<Pick<AgentsState, 'choice' | 'profile' | 'headless' | 'filesAll'>>;

const BASE = '/api/automation/agents';
const TIMEOUT_MS = 30000;

async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  const tok = token();
  if (tok) headers['X-FormCAD-Token'] = tok;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const ctl = new AbortController();
  const timer = window.setTimeout(() => ctl.abort(), TIMEOUT_MS);
  let res: Response;
  try {
    res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), signal: ctl.signal });
  } catch (e) {
    throw new ApiError(0, e instanceof DOMException && e.name === 'AbortError' ? 'The engine did not answer in time' : 'The engine is not reachable');
  } finally {
    window.clearTimeout(timer);
  }
  if (!res.ok) {
    let message = res.statusText || `Request failed (${res.status})`;
    try {
      const data = await res.json() as { detail?: unknown };
      if (typeof data.detail === 'string') message = data.detail;
    } catch {
      message = res.statusText || message;
    }
    throw new ApiError(res.status, message);
  }
  return await res.json() as T;
}

export const agentsApi = {
  get: (): Promise<AgentsState> => send<AgentsState>('GET', BASE),
  set: (patch: AgentsPatch): Promise<AgentsState> => send<AgentsState>('PUT', BASE, patch),
  revoke: (id: string | null): Promise<AgentsState> => send<AgentsState>('DELETE', `${BASE}/grants${id ? `/${encodeURIComponent(id)}` : ''}`),
  folder: (path: string, granted: boolean): Promise<AgentsState> => send<AgentsState>('PUT', `${BASE}/folders`, { path, granted }),
  answer: async (id: string, answer: AgentAnswer): Promise<void> => {
    try {
      await send('POST', `${BASE}/consent/${encodeURIComponent(id)}`, { answer });
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) return;
      throw err;
    }
  },
};
