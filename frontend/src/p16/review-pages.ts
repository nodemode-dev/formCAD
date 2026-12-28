import { buffer, docUrl } from '../u8/net';
import { bim, type Json } from './store';

export interface Shot { url: string; dpi: number }

const MOST = 48;
const enc = encodeURIComponent;

/** Tells one picture of a sheet from another: the file, its layers and its form. */
export const looks = (s: Json | undefined): string => (s ? `${s.path ?? ''}|${s.stamp ?? ''}|${JSON.stringify([s.layers ?? null, s.form ?? null])}` : '');
const stamp = (set: string): string => { const s = ((bim.review?.sets ?? []) as Json[]).find((x) => x.id === set); return s ? `${s.added ?? ''}|${looks(s)}` : ''; };

async function decoded(tail: string, doc: string): Promise<string | null> {
  const data = await buffer(docUrl(doc, tail));
  if (!data) return null;
  const url = URL.createObjectURL(new Blob([data], { type: 'image/png' }));
  const probe = new Image();
  probe.src = url;
  try { await probe.decode(); } catch (e) { URL.revokeObjectURL(url); throw e; }
  return url;
}

/** Pictures of sheets, kept while they are likely to be looked at again. */
class PageShots {
  private readonly have = new Map<string, Shot>();
  private readonly asked = new Map<string, Promise<Shot | null>>();
  readonly shown: Array<() => string> = [];

  private place(set: string, page: number): string { return `${bim.docId}|${set}|${page}|${stamp(set)}|`; }

  best(set: string, page: number): Shot | null {
    const at = this.place(set, page);
    let out: Shot | null = null;
    for (const [k, s] of this.have) if (k.startsWith(at) && (!out || s.dpi > out.dpi)) out = s;
    return out;
  }

  get(set: string, page: number, dpi: number): Promise<Shot | null> {
    const key = `${this.place(set, page)}${dpi}`, hit = this.have.get(key);
    if (hit) { this.have.delete(key); this.have.set(key, hit); return Promise.resolve(hit); }
    const run = this.asked.get(key) ?? decoded(`review/sets/${enc(set)}/pages/${page}.png?dpi=${dpi}`, bim.docId).then((url) => {
      if (!url) return null;
      const s = { url, dpi };
      this.have.set(key, s);
      this.trim();
      return s;
    }).finally(() => this.asked.delete(key));
    this.asked.set(key, run);
    return run;
  }

  private trim(): void {
    let thumbs = 0, full = 0;
    for (const s of this.have.values()) if (s.dpi <= 30) thumbs++; else full++;
    for (const [k, s] of [...this.have]) {
      const small = s.dpi <= 30;
      if (this.shown.some((f) => f() === s.url) || (small ? thumbs <= 600 : full <= MOST)) continue;
      this.have.delete(k);
      URL.revokeObjectURL(s.url);
      if (small) thumbs--; else full--;
    }
  }
}

export const shots = new PageShots();
