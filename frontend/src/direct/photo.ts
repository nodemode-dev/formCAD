import { buffer, docUrl } from '../u8/net';
import { hex } from '../u8/geo';
import { docStore } from '../ui/doc-store';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import type { Viewport3D } from '../view3d/viewport';
import { direct, type PhotoRow } from './api';
import type { DirectTools, Tool } from './manager';
import { unitName } from './push';
import { fmt, parse } from './vec';

type P2 = [number, number];
type Spot = { set: 'x_lines' | 'y_lines'; line: number; end: number } | { set: 'origin' | 'end' };

const PHOTO: FileKind[] = [{ name: 'Photo', extensions: ['png', 'jpg', 'jpeg'] }];
const images = new Map<string, ImageBitmap>();

async function picture(id: string): Promise<ImageBitmap | null> {
  const key = `${docStore.activeId}:${id}`;
  const had = images.get(key);
  if (had) return had;
  try {
    const data = await buffer(docUrl(docStore.activeId ?? '', `direct/photo/${encodeURIComponent(id)}`));
    if (!data) { toast(t('The photo is not on this computer. Choose the file again.'), 'error'); return null; }
    const img = await createImageBitmap(new Blob([data]));
    images.set(key, img);
    return img;
  } catch (e) {
    toast(e instanceof Error ? t(e.message) : t('The photo could not be read.'), 'error');
    return null;
  }
}

export async function showPhoto(vp: Viewport3D, id: string): Promise<boolean> {
  const row = direct.state?.photos.find((p) => p.id === id);
  const doc = docStore.activeId;
  const image = row ? await picture(id) : null;
  if (!row || !image || docStore.activeId !== doc) return false;
  vp.setPhoto({ image, width: row.width, height: row.height, camera: row.camera });
  return true;
}

export async function choosePhoto(tools: DirectTools): Promise<void> {
  const path = await pickPath('open', 'Match a Photo', '', PHOTO, 'Use');
  if (!path) return;
  const made = await tools.run('photomatch', { path });
  if (!made?.id) return;
  PhotoTool.id = made.id;
  tools.set(null);
  await tools.choose('photo');
}

export class PhotoTool implements Tool {
  readonly id = 'photo';
  static id = '';
  private row: PhotoRow | null = null;
  private hot: Spot | null = null;
  private held: Spot | null = null;

  constructor(private readonly host: DirectTools) {}

  start(): void {
    this.words();
    this.load();
    this.host.layer.painter = (g, _project, _ink, pal) => {
      const r = this.row, b = this.host.vp.photoBox();
      if (!r || !b) return;
      const at = (p: number[]): P2 => [b.x + p[0] * b.scale, b.y + p[1] * b.scale];
      const line = (a: P2, c: P2, colour: string, dash: number[] = []): void => { g.strokeStyle = colour; g.lineWidth = 2; g.setLineDash(dash); g.beginPath(); g.moveTo(...a); g.lineTo(...c); g.stroke(); g.setLineDash([]); };
      const knob = (p: P2, colour: string, spot: Spot): void => { const on = this.same(spot, this.held ?? this.hot); g.beginPath(); g.arc(p[0], p[1], on ? 7 : 5, 0, Math.PI * 2); g.fillStyle = on ? colour : hex(pal.bg); g.fill(); g.strokeStyle = colour; g.lineWidth = 2; g.stroke(); };
      for (const [set, colour] of [['x_lines', hex(pal.axisX)], ['y_lines', hex(pal.axisY)]] as const) r[set].forEach((s, i) => { line(at(s[0]), at(s[1]), colour); s.forEach((p, k) => knob(at(p), colour, { set, line: i, end: k })); });
      line(at(r.origin), at(r.end), hex(pal.snap), [6, 4]);
      knob(at(r.origin), hex(pal.snap), { set: 'origin' });
      knob(at(r.end), hex(pal.snap), { set: 'end' });
    };
  }

  private load(): void {
    const id = PhotoTool.id;
    const row = direct.state?.photos.find((p) => p.id === id);
    if (!row) return;
    this.row = structuredClone(row);
    void showPhoto(this.host.vp, id);
  }

  private words(): void {
    this.host.strip.say('Put the red lines along one side of the building, the green ones along the other, and the yellow line on a length you know.');
    this.host.strip.value('Length', this.row ? fmt(this.row.length) : '', unitName());
    this.host.strip.set((['x', 'y', 'z'] as const).map((a) => ({ id: a, label: a === 'z' ? 'Up' : `Along ${a}`, title: 'Direction of the known length', on: this.row?.axis === a })));
  }

  private same(a: Spot, b: Spot | null): boolean { return !!b && a.set === b.set && (!('line' in a) || !('line' in b) || (a.line === b.line && a.end === b.end)); }

  private spots(): Array<{ s: Spot; p: number[] }> {
    const r = this.row;
    if (!r) return [];
    return [{ s: { set: 'origin' }, p: r.origin }, { s: { set: 'end' }, p: r.end }, ...(['x_lines', 'y_lines'] as const).flatMap((set) => r[set].flatMap((l, line) => l.map((p, end) => ({ s: { set, line, end } as Spot, p }))))];
  }

  private near(px: number, py: number): Spot | null {
    const b = this.host.vp.photoBox();
    if (!b) return null;
    let best: Spot | null = null, d = 13;
    for (const { s, p } of this.spots()) { const g = Math.hypot(b.x + p[0] * b.scale - px, b.y + p[1] * b.scale - py); if (g < d) { d = g; best = s; } }
    return best;
  }

  hover(px: number, py: number): boolean {
    const s = this.near(px, py);
    if (!(s ? this.same(s, this.hot) : !this.hot)) { this.hot = s; this.host.vp.canvas.style.cursor = s ? 'move' : ''; this.host.vp.invalidate(); }
    return true;
  }

  press(px: number, py: number): boolean { this.held = this.near(px, py); return true; }

  drag(px: number, py: number): void {
    const h = this.held, r = this.row, b = this.host.vp.photoBox();
    if (!h || !r || !b) return;
    const p: P2 = [Math.max(0, Math.min(r.width, (px - b.x) / b.scale)), Math.max(0, Math.min(r.height, (py - b.y) / b.scale))];
    if ('line' in h) r[h.set][h.line][h.end] = p; else r[h.set] = p;
    this.host.vp.invalidate();
  }

  release(): void { if (this.held) { this.held = null; void this.send(); } }

  private async send(): Promise<void> {
    const r = this.row;
    if (!r) return;
    let wrong = '';
    const made = await this.host.guard(() => direct.run('photomatch', { id: r.id, x_lines: r.x_lines, y_lines: r.y_lines, origin: r.origin, end: r.end, length: r.length, axis: r.axis }), (text) => { wrong = text; });
    if (this.host.tool !== this) return;
    if (made) void showPhoto(this.host.vp, r.id);
    this.words();
    if (wrong) this.host.strip.say(wrong);
  }

  click(): boolean { return true; }
  value(text: string): void { const v = parse(text); if (v && v > 0 && this.row) { this.row.length = v; void this.send(); } }
  chip(id: string): void { if (this.row) { this.row.axis = id as 'x' | 'y' | 'z'; void this.send(); } }
}
