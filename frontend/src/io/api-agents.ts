import type { ConsentChoice, ConsentRequest } from '../dock/adapter';
import { ApiError, call } from './api';

export type AgentsChoice = 'ask' | 'allowed' | 'blocked';
export type AgentsProfile = 'standard' | 'full' | 'restricted';
export type AgentsHeadless = 'allow' | 'refuse';

export interface AgentsState {
  choice: AgentsChoice;
  changedOutside: boolean;
  profile: AgentsProfile;
  headless: AgentsHeadless;
  requests: ConsentRequest[];
}

export type AgentsPatch = Partial<Pick<AgentsState, 'choice' | 'profile' | 'headless'>>;

const BASE = '/api/automation/agents';

export const agentsApi = {
  get: (): Promise<AgentsState> => call('GET', BASE),
  set: (patch: AgentsPatch): Promise<AgentsState> => call('PUT', BASE, patch),
  answer: async (id: string, answer: ConsentChoice): Promise<void> => {
    try {
      await call('POST', `${BASE}/consent/${encodeURIComponent(id)}`, { answer });
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) return;
      throw err;
    }
  },
};
