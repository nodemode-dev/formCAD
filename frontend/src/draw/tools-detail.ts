import type { Pt } from '../canvas/types';
import { el, setHidden } from '../ui/dom';
import { t } from '../ui/i18n';
import { selection } from '../ui/panels/selection-bus';
import { toast } from '../ui/toast';
import type { ViewInfo } from './api';
import { drawStore } from './store';
import { lengthOf, toLocal, type Tool, type ToolHost } from './tool-host';
import { placeTool, runAnnot } from './tools-annot';
import { checkCtl, numberCtl, selectCtl, textCtl } from './ui';

const WELDS: ReadonlyArray<readonly [string, string]> = [['', 'None'], ['fillet', 'Fillet'], ['square', 'Square butt'], ['v', 'V butt'], ['bevel', 'Bevel butt'], ['u', 'U butt'], ['j', 'J butt'], ['plug', 'Plug or slot'], ['spot', 'Spot'], ['seam', 'Seam']];

const viewAt = (p: Pt): ViewInfo | null => drawStore.views.find((v) => p[0] >= v.bounds[0] && p[0] <= v.bounds[2] && p[1] >= v.bounds[1] && p[1] <= v.bounds[3]) ?? null;

export function cutoutTool(h: ToolHost): Tool {
  let view: ViewInfo | null = null;
  let pts: Pt[] = [];
  const depth = numberCtl('Depth');
  depth.set(10);
  const opts = el('<span class="dw-inline"></span>');
  opts.append(depth.el);
  const paint = (cur?: Pt): void => h.env.overlay.setGhost({ line: cur ? [...pts, cur] : pts, closed: pts.length > 2 });
  const create = async (): Promise<void> => {
    const deep = depth.get();
    if (!view || pts.length < 3) { toast(t('The outline needs three points.')); return; }
    if (deep === null || deep <= 0) { toast(t('Type how deep the cut goes, measured from the front of the model.')); return; }
    const v = view;
    const res = await runAnnot('viewcutout', { view: v.handle, polygon: pts.map((q) => toLocal(v, q)), depth: deep });
    if (!res) return;
    selection.select([v.handle]);
    h.disarm();
  };
  return {
    id: 'cutout',
    title: 'Broken-out section',
    opts,
    finishLabel: 'Cut',
    hint: () => (!view ? 'Click inside the view, then click the corners of the outline to cut open.' : `Click the next corner (${pts.length} so far), then press Enter or Cut.`),
    enter: () => { view = null; pts = []; },
    leave: () => { view = null; pts = []; },
    move: (p) => { if (pts.length) paint(p); },
    click: (p) => {
      if (!view) {
        view = viewAt(p);
        if (!view) { toast(t('Click inside a view first.')); return; }
      }
      if (pts.length && lengthOf(pts[pts.length - 1], p) < 0.01) return;
      pts.push(p);
      paint();
      h.paintHint();
    },
    dblclick: () => { void create(); },
    finish: create,
    back: () => { pts.pop(); if (!pts.length) view = null; paint(); h.paintHint(); },
  };
}

export function weldTool(h: ToolHost): Tool {
  const kind = selectCtl('Arrow side', WELDS, () => paint());
  const size = textCtl('Size');
  const len = textCtl('Length');
  const other = selectCtl('Other side', WELDS, () => paint());
  const size2 = textCtl('Size');
  const around = checkCtl('All around');
  const field = checkCtl('On site');
  const tail = textCtl('Tail');
  kind.set('fillet');
  size.set('5');
  const paint = (): void => { setHidden(size.el, !kind.get()); setHidden(len.el, !kind.get()); setHidden(size2.el, !other.get()); };
  const opts = el('<span class="dw-inline dw-weld"></span>');
  opts.append(kind.el, size.el, len.el, other.el, size2.el, around.el, field.el, tail.el);
  paint();
  const side = (type: string, s: string, l = ''): Record<string, string> | null => (type ? { type, size: s, length: l } : null);
  return placeTool(h, {
    id: 'weld',
    title: 'Weld symbol',
    hint: 'Click where the reference line starts.',
    tipHint: 'Click the joint the arrow points at, or choose No leader.',
    opts,
    done: async (at, tip) => {
      const res = await runAnnot('weldsymbol', { point: at, ...tip, arrow_side: side(kind.get(), size.get(), len.get()), other_side: side(other.get(), size2.get()), all_around: around.get(), field_weld: field.get(), tail: tail.get() });
      if (res?.created) selection.select([Number(res.created)]);
    },
  });
}
