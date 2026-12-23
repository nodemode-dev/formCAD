import { docStore } from './doc-store';

const KIND_SPACE: Readonly<Record<string, string>> = { drawing: 'drafting', part: 'part', assembly: 'assembly', surface: 'surface', form: 'form', graph: 'graph', ecad: 'electronics', bim: 'bim' };
const KEPT_KEY = 'formCAD.workspaceKept';

export interface FollowDeps { current: () => string; locked: () => boolean; apply: (id: string) => void }

export const fittingWorkspace = (kind: string, tab: string): string => (tab.startsWith('layout:') && kind !== 'ecad' && kind !== 'bim' ? 'drawing' : KIND_SPACE[kind] ?? 'drafting');

function readKept(): Record<string, string> {
  try {
    const v: unknown = JSON.parse(sessionStorage.getItem(KEPT_KEY) ?? '{}');
    return v && typeof v === 'object' ? v as Record<string, string> : {};
  } catch {
    return {};
  }
}

export class WorkspaceFollow {
  private last = '';
  private readonly kept = readKept();

  constructor(private readonly d: FollowDeps) {
    docStore.onChange(() => this.sync());
    this.sync();
  }

  private place(): { key: string; fitting: string } | null {
    const doc = docStore.current();
    if (!doc) return null;
    const sheet = (doc.tab ?? '').startsWith('layout:');
    return { key: `${doc.id}${sheet ? '|sheet' : ''}`, fitting: fittingWorkspace(doc.kind ?? 'drawing', doc.tab ?? '') };
  }

  private go(at: { key: string; fitting: string }): void {
    const want = this.kept[at.key] ?? at.fitting;
    if (want !== this.d.current()) this.d.apply(want);
  }

  sync(): void {
    const at = this.place();
    const key = at ? `${at.key}|${at.fitting}` : '';
    if (key === this.last) return;
    this.last = key;
    if (at && !this.d.locked()) this.go(at);
  }

  chosen(id: string): void {
    const at = this.place();
    if (!at) return;
    if (id === at.fitting) delete this.kept[at.key]; else this.kept[at.key] = id;
    try { sessionStorage.setItem(KEPT_KEY, JSON.stringify(this.kept)); } catch { return; }
  }

  released(): void {
    const at = this.place();
    if (at) this.go(at);
  }
}
