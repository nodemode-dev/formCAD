import { drawingCanvas } from '../canvas/mount';
import { editingFeature } from '../part/register';
import { docStore } from '../ui/doc-store';
import { selection } from '../ui/panels/selection-bus';
import { docUrl, req } from '../u8/net';
import { view3d } from '../view3d/mount';
import { live, type Look } from './store';

const EVERY = 66;
const round = (v: number): number => (Number.isFinite(v) ? Number(v.toPrecision(9)) : 0);

let at: number[] | null = null;
let timer = 0;
let last = '';
let busy = false;

function edits(): string[] {
  const f = editingFeature();
  const out = f ? [`t/features/${f.toLowerCase()}`] : [];
  if (document.activeElement?.closest('[data-panel="properties"]')) for (const h of selection.handles) out.push(`e/${h}`);
  return out.slice(0, 50);
}

function look(): Look {
  const c = view3d();
  const out: Look = { space: docStore.current()?.space ?? 'model', edit: edits() };
  if (at) out.at = at;
  if (c?.on && c.vp) {
    const k = c.vp.getCamera();
    out.mode = '3d';
    out.cam = [...k.position, ...k.target, ...k.up, k.height].map(round);
  } else {
    const v = drawingCanvas()?.view;
    out.mode = '2d';
    if (v) out.view = [round(v.cx), round(v.cy), round(v.height)];
  }
  return out;
}

async function send(): Promise<void> {
  timer = 0;
  const id = docStore.activeId;
  if (!id || !live.company || live.status.state !== 'live') return;
  const body = look();
  const text = JSON.stringify(body);
  if (text === last) return;
  if (busy) { ask(); return; }
  last = text;
  busy = true;
  try { await req('POST', docUrl(id, 'team/look'), body); } catch { last = ''; } finally { busy = false; }
}

export function ask(): void {
  if (timer || !live.company || document.hidden) return;
  timer = window.setTimeout(() => void send(), EVERY);
}

export function startSending(stage: HTMLElement): void {
  stage.addEventListener('pointerleave', () => { at = null; ask(); });
  document.addEventListener('formcad:cursor', (e) => {
    const d = (e as CustomEvent<{ x: number; y: number; z?: number } | null>).detail;
    if (!d && view3d()?.on) return;
    at = d ? [round(d.x), round(d.y), ...(d.z !== undefined && view3d()?.on ? [round(d.z)] : [])] : null;
    ask();
  });
  drawingCanvas()?.on('view', ask);
  selection.onChange(ask);
  document.addEventListener('focusin', ask);
  document.addEventListener('focusout', ask);
  live.on((what) => { if (what === 'people') { last = ''; ask(); } });
}
