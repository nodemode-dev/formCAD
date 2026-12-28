import { api } from '../../io/api';
import type { DisplayItem, Handle, Pt } from '../types';

export interface DynProperty {
  name: string;
  type: 'linear' | 'rotation' | 'flip' | 'visibility' | 'point' | 'lookup';
  value: number | string | number[];
  min?: number | null;
  max?: number | null;
  increment?: number;
  list?: number[];
  states?: string[];
  rows?: string[];
}
export interface DynInfo { block: string; properties: DynProperty[] }
export interface DynGrip { id: string; p: Pt; kind: string; param: string; from?: Pt | null }
interface SetRow { h: Handle; grips: DynGrip[]; dynamic?: DynInfo }

export interface DynRefs { doc: string | null; refs: Array<{ h: Handle; info: DynInfo }> }

/** What the engine knows about the selected references of dynamic blocks; asked again when one of them is drawn anew. */
export class DynBlocks {
  private items: DisplayItem[] = [];
  private rows = new Map<Handle, SetRow>();
  private seq = 0;
  private told = 0;

  constructor(private readonly changed: () => void) {}

  look(doc: string | null, items: DisplayItem[]): void {
    const refs = items.filter((it) => it.kind === 'insert' && it.h !== null);
    if (refs.length === this.items.length && refs.every((it, i) => it === this.items[i])) return;
    this.items = refs;
    const mine = ++this.seq;
    const have = new Set(refs.map((it) => it.h as Handle));
    for (const h of [...this.rows.keys()]) if (!have.has(h)) this.rows.delete(h);
    if (!doc || !refs.length) {
      this.tell(doc);
      return;
    }
    void api.gripSets(doc, [...have]).then((r) => {
      if (mine !== this.seq) return;
      this.rows = new Map((r.sets as unknown as SetRow[]).filter((s) => s.dynamic).map((s) => [s.h, s]));
      this.tell(doc);
      this.changed();
    }).catch(() => undefined);
  }

  private tell(doc: string | null): void {
    if (!this.rows.size && !this.told) return;
    this.told = this.rows.size;
    const refs = [...this.rows].map(([h, s]) => ({ h, info: s.dynamic as DynInfo }));
    document.dispatchEvent(new CustomEvent<DynRefs>('formcad:dynamic-blocks', { detail: { doc, refs } }));
  }

  grips(h: Handle): DynGrip[] {
    return (this.rows.get(h)?.grips ?? []).filter((g) => String(g.id).startsWith('dyn:'));
  }

  property(h: Handle, param: string): DynProperty | undefined {
    return this.rows.get(h)?.dynamic?.properties.find((p) => p.name === param);
  }
}

export function setDynamic(doc: string, handles: Handle[], name: string, value: unknown): Promise<unknown> {
  return api.runCommand(doc, 'dynblock.set', { handles, name, value }).then((state) => {
    const error = (state as unknown as { error?: string }).error;
    if (error) throw new Error(error);
    return state;
  });
}
