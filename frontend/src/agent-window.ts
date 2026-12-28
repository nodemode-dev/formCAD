import { drawingCanvas } from './canvas/mount';
import { call } from './io/api';
import { events, type WindowEvent } from './io/events';
import { docStore } from './ui/doc-store';
import { askGuided, type GuideAsk } from './ui/guide/guided';
import { view3d } from './view3d/mount';

interface Running { active?: boolean; command?: string; prompt?: string }
let running: Running | null = null;
for (const name of ['formcad:command-state', 'formcad:cmdline-applied']) {
  document.addEventListener(name, (e) => {
    const d = (e as CustomEvent<{ doc?: string; state?: Running }>).detail;
    if (d?.state && (!d.doc || d.doc === docStore.activeId)) running = d.state;
  });
}
docStore.onChange(() => { if (!docStore.current()) running = null; });

const dialog = (): string => {
  const open = Array.from(document.querySelectorAll<HTMLElement>('[aria-modal="true"]')).filter((n) => n.offsetWidth > 0).pop();
  return open ? (open.getAttribute('aria-label') ?? open.querySelector('.cv-dialog-title, h1, h2')?.textContent ?? '').trim() || 'dialog' : '';
};

function windowState(): Record<string, unknown> {
  const doc = docStore.current();
  const c3 = view3d();
  const on3d = !!(c3?.on && c3.vp);
  const cv = drawingCanvas();
  const v = cv?.view;
  return {
    document: doc?.id ?? null,
    name: doc?.name ?? null,
    kind: doc?.kind ?? null,
    space: doc?.space ?? null,
    view: on3d ? '3d' : '2d',
    view3d: on3d && c3?.vp ? { camera: c3.vp.getCamera(), mode: c3.prefs.mode, level: c3.prefs.level, grid: c3.prefs.grid } : null,
    view2d: v ? { center: [v.cx, v.cy], height: v.height, width: v.width, renderer: cv?.renderer } : null,
    workspace: document.querySelector<HTMLElement>('.cv-app')?.dataset.workspace ?? null,
    window: { width: window.innerWidth, height: window.innerHeight, dpr: window.devicePixelRatio, focused: document.hasFocus(), hidden: document.hidden },
    commandActive: !!running?.active,
    command: running?.active ? running.command ?? '' : '',
    prompt: running?.active ? running.prompt ?? '' : '',
    dialog: dialog(),
  };
}

function compose(layers: HTMLCanvasElement[], size: number): string {
  const base = layers[0];
  const w = base.width;
  const h = base.height;
  if (!w || !h) throw new Error('The view has no size; the window may be minimised.');
  const k = Math.min(1, size / Math.max(w, h));
  const out = document.createElement('canvas');
  out.width = Math.max(1, Math.round(w * k));
  out.height = Math.max(1, Math.round(h * k));
  const ctx = out.getContext('2d');
  if (!ctx) throw new Error('The picture could not be drawn.');
  for (const layer of layers) ctx.drawImage(layer, 0, 0, out.width, out.height);
  return out.toDataURL('image/png');
}

function capture(e: WindowEvent): Record<string, unknown> {
  const c3 = view3d();
  const want = e.target ?? 'auto';
  const use3d = want === '3d' || (want === 'auto' && !!c3?.on);
  const size = Math.max(200, Math.min(4000, Number(e.size) || 1600));
  if (use3d) {
    if (!c3?.on || !c3.vp) throw new Error('The 3D view is off in the window. Turn it on (3D View) or ask for target 2d.');
    return { png: compose([c3.vp.snapshot()], size), view: '3d', mode: c3.prefs.mode, camera: c3.vp.getCamera(), document: docStore.activeId };
  }
  const cv = drawingCanvas();
  if (!cv) throw new Error('The drawing canvas is not ready.');
  if (c3?.on) throw new Error('The window shows the 3D view; the 2D canvas is hidden behind it. Ask for target 3d.');
  return { png: compose(cv.snapshot(), size), view: '2d', space: docStore.current()?.space ?? null, document: docStore.activeId };
}

async function answer(e: WindowEvent): Promise<void> {
  let reply: Record<string, unknown>;
  try {
    reply = e.request === 'capture' ? capture(e) : e.request === 'guide' ? { guide: await askGuided(e as GuideAsk) } : { state: windowState() };
  } catch (err) {
    reply = { error: err instanceof Error ? err.message : 'The window could not answer.' };
  }
  await call('POST', `/api/window/replies/${encodeURIComponent(e.rid)}`, reply).catch(() => undefined);
}

events.on('window', (raw) => { void answer(raw as WindowEvent); });
