import type { Vec3 } from '../view3d/types';
import { worldPerPixel } from '../u8/geo';
import { edgeInfo, type Area, type Args, type Drawing, type EdgeInfo } from './api';
import { Trial, type DirectTools, type Tool } from './manager';
import { unitName } from './push';
import { cornerOf, RoundStrip, type Corner } from './shapes';
import { length as parse, typed } from './units';
import { fmt, niceStep } from './vec';

interface Picked { body: number; edges: number[] }

abstract class EdgeTool implements Tool {
  abstract readonly id: string;
  protected picked: Picked | null = null;
  protected size = 0;
  protected live: { x0: number; y0: number; at: Vec3; perPx: number; moved: boolean; sticky: boolean; typed: boolean } | null = null;
  protected hot: Picked | null = null;
  protected readonly trial: Trial;
  protected note = '';
  protected readonly several: boolean = false;

  constructor(protected readonly host: DirectTools) {
    this.trial = new Trial(host, (bodies, changed) => {
      if (!this.live) return;
      this.note = '';
      host.layer.exact(bodies);
      host.vp.setProxyBody(changed.includes(this.picked?.body ?? -1) ? this.picked?.body ?? null : null);
      this.arrived();
    }, () => { this.note = 'Too large here'; this.tag(); });
  }

  protected abstract ask(): { what: string; args: Args };
  protected abstract commandFor(): { command: string; args: Args };
  protected abstract words(): void;
  protected arrived(): void { return; }
  protected begun(): void { return; }
  protected sized(): void { return; }

  start(): void { this.words(); }
  stop(): void { this.drop(); this.picked = null; }

  protected find(px: number, py: number): Picked | null {
    const e = this.host.vp.look(px, py, 11).edge;
    return e ? { body: e.body.data.id, edges: [e.edge] } : null;
  }

  protected glow(): void {
    const rows = [this.picked, this.hot].filter((p): p is Picked => !!p).flatMap((p) => p.edges.map((edge) => ({ body: p.body, edge })));
    this.host.vp.light([], rows);
    this.host.vp.canvas.style.cursor = this.hot ? 'grab' : '';
  }

  hover(px: number, py: number): boolean {
    if (this.live) { if (this.live.sticky && !this.live.typed) this.track(px, py); return true; }
    this.hot = this.find(px, py);
    this.glow();
    return true;
  }

  press(px: number, py: number, e: PointerEvent): boolean {
    if (this.live) { this.further(px, py); return true; }
    const got = this.find(px, py);
    if (!got) { if (this.picked && !e.shiftKey) { this.picked = null; this.glow(); } return false; }
    const held = this.picked && this.picked.body === got.body ? this.picked : null;
    if (e.shiftKey && held) {
      const id = got.edges[0];
      held.edges = held.edges.includes(id) ? held.edges.filter((x) => x !== id) : [...held.edges, id];
      this.glow();
      return false;
    }
    if (!held?.edges.includes(got.edges[0])) this.picked = got;
    if (e.shiftKey) { this.glow(); return false; }
    this.begin(px, py);
    return true;
  }

  /** After a click on one edge a click on another edge of that body adds it, and the size starts anew from there. */
  private further(px: number, py: number): void {
    const l = this.live, p = this.picked, got = this.several && l?.sticky && !l.typed && p ? this.find(px, py) : null;
    if (!p || !got || got.body !== p.body || p.edges.includes(got.edges[0])) return;
    this.drop();
    p.edges = [...p.edges, got.edges[0]];
    this.begin(px, py);
    this.glow();
  }

  protected begin(px: number, py: number): void {
    const at = this.host.vp.look(px, py, 11).edge?.point ?? [0, 0, 0];
    this.live = { x0: px, y0: py, at, perPx: worldPerPixel(this.host.vp, at), moved: false, sticky: false, typed: false };
    this.size = 0;
    this.host.vp.canvas.style.cursor = 'grabbing';
    this.begun();
    this.words();
  }

  drag(px: number, py: number): void {
    const l = this.live;
    if (!l || l.typed) return;
    if (!l.moved && Math.hypot(px - l.x0, py - l.y0) < 4) return;
    l.moved = true;
    this.track(px, py);
  }

  protected track(px: number, py: number): void {
    const l = this.live;
    if (!l) return;
    const step = niceStep(l.perPx * 3);
    this.show(Math.round((Math.hypot(px - l.x0, py - l.y0) * l.perPx) / step) * step);
  }

  protected show(size: number): void {
    this.size = Math.max(0, size);
    this.sized();
    this.tag();
    this.host.strip.value(this.label(), fmt(this.size), unitName());
    if (this.size > 0) { const a = this.ask(); this.trial.ask(a.what, a.args); }
    this.host.vp.invalidate();
  }

  protected label(): string { return 'Radius'; }

  protected tag(): void {
    this.host.layer.tag = `${fmt(this.size)} ${unitName()}${this.note ? ` · ${this.note}` : ''}`;
    this.host.layer.tagAt = this.live?.at ?? null;
    this.host.vp.invalidate();
  }

  release(px: number, py: number): void {
    const l = this.live;
    if (!l) return;
    if (l.sticky) { if (!l.typed) this.track(px, py); void this.commit(); return; }
    if (l.moved) { void this.commit(); return; }
    l.sticky = true;
    this.words();
  }

  click(): boolean { return true; }

  protected async commit(): Promise<void> {
    if (!this.live || !this.picked || !(this.size > 0)) { this.drop(); this.words(); return; }
    this.trial.stop();
    const c = this.commandFor();
    await this.host.run(c.command, c.args);
    this.drop();
    this.picked = null;
    this.glow();
    this.words();
  }

  protected drop(): void {
    this.trial.stop();
    this.live = null;
    this.hot = null;
    this.note = '';
    this.host.layer.exact(null);
    this.host.vp.setProxyBody(null);
    this.host.layer.tag = '';
    this.host.layer.tagAt = null;
    this.host.vp.light([]);
  }

  typing(text: string): void {
    const v = parse(text);
    if (!this.live) {
      if (!this.picked) this.picked = this.hot;
      if (!this.picked) return;
      this.live = { x0: 0, y0: 0, at: this.midOf(this.picked), perPx: 1, moved: true, sticky: true, typed: true };
      this.begun();
    }
    this.live.typed = true;
    if (v !== null && v > 0) this.show(v);
  }

  private midOf(p: Picked): Vec3 {
    const e = this.host.vp.bodyViews.get(p.body)?.edgePositions([p.edges[0]]);
    return e && e.length ? [e[0], e[1], e[2]] : [0, 0, 0];
  }

  value(text: string): void {
    const v = typed(text);
    if (v === null || v <= 0) return;
    this.typing(text);
    if (this.live) void this.commit();
  }

  key(e: KeyboardEvent): boolean {
    if (e.key === 'Enter' && this.live) { void this.commit(); return true; }
    return false;
  }

  cancel(): boolean {
    if (this.live) { this.drop(); this.glow(); this.words(); return true; }
    if (this.picked) { this.picked = null; this.glow(); return true; }
    return false;
  }
}

export class RoundTool extends EdgeTool {
  readonly id: string;
  protected readonly several = true;
  private strip: RoundStrip | null = null;
  private readonly known = new Map<string, EdgeInfo>();

  constructor(host: DirectTools, private kind: 'fillet' | 'chamfer') { super(host); this.id = kind === 'fillet' ? 'round' : 'chamfer'; }

  protected words(): void {
    this.host.strip.say(this.live?.sticky ? 'Click more edges to add them, or type a size and press Enter.' : this.live ? 'Let go to finish, or type a size.' : 'Drag an edge to round it, or click the edges and type a size.');
    this.host.strip.value(this.label(), this.live ? fmt(this.size) : '', unitName());
    this.host.strip.set([{ id: 'fillet', label: 'Round', on: this.kind === 'fillet' }, { id: 'chamfer', label: 'Chamfer', on: this.kind === 'chamfer' }]);
  }

  protected label(): string { return this.kind === 'fillet' ? 'Radius' : 'Distance'; }

  hover(px: number, py: number): boolean {
    super.hover(px, py);
    if (!this.live && this.hot) void this.learn(this.hot);
    return true;
  }

  private async learn(p: Picked): Promise<void> {
    const v = this.host.vp.bodyViews.get(p.body);
    const want = p.edges.filter((e) => !this.known.has(`${p.body}:${e}:${v?.vertexCount}`));
    if (!want.length) return;
    try { for (const r of await edgeInfo(p.body, want)) this.known.set(`${p.body}:${r.edge}:${v?.vertexCount}`, r); } catch { return; }
    if (this.live && !this.strip) { this.begun(); this.sized(); }
  }

  protected begun(): void {
    const p = this.picked;
    if (!p) return;
    const v = this.host.vp.bodyViews.get(p.body);
    void this.learn(p);
    const rows: Corner[] = [];
    for (const e of p.edges) {
      const k = this.known.get(`${p.body}:${e}:${v?.vertexCount}`);
      if (!k || !v || k.kind !== 'line' || k.faces.length !== 2) continue;
      const [f, g] = k.faces;
      if (!f.n || !g.n || f.k !== 0 || g.k !== 0) continue;
      const c = cornerOf(k.start, k.end, f.n, g.n, v.faceCentroid(f.pid), v.faceCentroid(g.pid));
      if (c) rows.push(c);
    }
    if (!rows.length) return;
    this.strip = new RoundStrip(rows, this.host.vp.kit.palette);
    this.strip.group.visible = false;
    this.host.layer.work.add(this.strip.group);
  }

  protected sized(): void {
    if (!this.strip) return;
    this.strip.group.visible = this.size > 0 && this.host.vp.proxyBody === null;
    if (this.size > 0) this.strip.set(this.size, this.kind === 'fillet');
  }

  protected arrived(): void { if (this.strip) this.strip.group.visible = false; }

  protected drop(): void {
    super.drop();
    if (this.strip) { this.host.layer.work.remove(this.strip.group); this.strip.dispose(); this.strip = null; }
  }

  protected ask(): { what: string; args: Args } { return { what: 'round', args: { ...this.picked, size: this.size, kind: this.kind } }; }
  protected commandFor(): { command: string; args: Args } { return { command: 'roundedge', args: { ...this.picked, size: this.size, kind: this.kind } }; }

  chip(id: string): void {
    this.kind = id === 'chamfer' ? 'chamfer' : 'fillet';
    if (this.live && this.size > 0) this.show(this.size);
    this.words();
  }
}

export class SweepTool extends EdgeTool {
  readonly id = 'sweepalong';
  private shape: 'round' | 'square' = 'round';
  private op: 'add' | 'cut' | 'new' = 'add';
  private profile: { drawing: Drawing; area: Area } | null = null;
  private over: { drawing: Drawing; area: Area } | null = null;
  private carrying = false;

  protected words(): void {
    this.host.strip.say(this.carrying ? 'Run the pointer over the edges to follow, then let go.' : this.live ? 'Let go to finish, or type a size.' : 'Drag an edge to sweep a shape along it, or drag a drawn area along the edges.');
    this.host.strip.value('Size', this.live ? fmt(this.size) : '', unitName());
    this.host.strip.set([
      { id: 'round', label: 'Round', on: this.shape === 'round' }, { id: 'square', label: 'Square', on: this.shape === 'square' },
      { id: 'add', label: 'Add', on: this.op === 'add' }, { id: 'cut', label: 'Cut', on: this.op === 'cut' }, { id: 'new', label: 'New body', on: this.op === 'new' },
    ]);
  }

  protected label(): string { return 'Size'; }

  hover(px: number, py: number): boolean {
    super.hover(px, py);
    if (!this.live) {
      this.over = this.hot ? null : this.host.layer.areaAt(px, py);
      this.host.layer.heat(this.over?.area ?? null);
    }
    return true;
  }

  press(px: number, py: number, e: PointerEvent): boolean {
    const area = this.live || this.find(px, py) ? null : this.host.layer.areaAt(px, py);
    if (!area) return super.press(px, py, e);
    this.profile = area;
    this.carrying = true;
    this.picked = null;
    this.words();
    return true;
  }

  drag(px: number, py: number): void {
    if (!this.carrying) { super.drag(px, py); return; }
    const got = this.find(px, py);
    if (!got || !this.profile) return;
    if (!this.picked || this.picked.body !== got.body) this.picked = got;
    else if (!this.picked.edges.includes(got.edges[0])) this.picked = { body: got.body, edges: [...this.picked.edges, got.edges[0]] };
    else return;
    this.live = this.live ?? { x0: px, y0: py, at: this.profile.area.at, perPx: 1, moved: true, sticky: false, typed: true };
    this.glow();
    this.trial.ask('sweep', this.args());
  }

  release(px: number, py: number): void {
    if (!this.carrying) { super.release(px, py); return; }
    this.carrying = false;
    if (this.picked) { this.size = 1; void this.commit().then(() => { this.profile = null; }); } else { this.profile = null; this.drop(); }
    this.words();
  }

  private args(): Args {
    const from = this.profile ? { sketch: this.profile.drawing.id, at: this.profile.area.at } : { shape: this.shape, size: this.size };
    return { ...this.picked, ...from, op: this.op };
  }

  protected ask(): { what: string; args: Args } { return { what: 'sweep', args: this.args() }; }
  protected commandFor(): { command: string; args: Args } { return { command: 'sweepalong', args: this.args() }; }

  cancel(): boolean { this.carrying = false; this.profile = null; return super.cancel(); }

  chip(id: string): void {
    if (id === 'round' || id === 'square') this.shape = id; else this.op = id as 'add' | 'cut' | 'new';
    if (this.live && this.size > 0) this.show(this.size);
    this.words();
  }
}
