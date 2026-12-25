import '../../styles/trade.css';
import { onShellMounted } from '../../app';
import type { Viewport3D } from '../../view3d/viewport';
import { onView3d } from '../../view3d/mount';
import { bim } from '../../p16/store';
import { commands } from '../commands';
import { docStore } from '../doc-store';
import { FirstStep } from './first-step';
import { GridLines } from './grid-lines';
import { TradeBar } from './trade-bar';
import { fileKinds, TRADES } from './trade-list';
import { awaitArea, startTrade } from './trades';

const LABEL = { review: 'Review a PDF...', takeoff: 'Takeoff from a PDF...', civil: 'New Civil Site', steel: 'New Steel Structure' } as const;
for (const x of TRADES) commands.add({ id: `trade-${x.id}`, label: LABEL[x.id], icon: x.icon, group: 'File', description: x.line, run: () => startTrade(x.id) });

let grid: GridLines | null = null;
function attach(vp: Viewport3D): void {
  if (grid) return;
  grid = new GridLines(vp);
  vp.addLayer(grid);
}

function note(): void {
  for (const d of docStore.docs) {
    if (!d.path) continue;
    if (d.kind !== 'bim') fileKinds.note(d.path, d.kind || 'drawing');
    else if (d.id === bim.docId && bim.loaded && bim.sum?.area === bim.area) fileKinds.note(d.path, TRADES.find((x) => x.area === bim.area)?.id ?? 'bim');
  }
}

fileKinds.area = awaitArea;
document.addEventListener('formcad:view3d-created', (e) => attach((e as CustomEvent<{ vp: Viewport3D }>).detail.vp));
onView3d((c) => { if (c.vp) attach(c.vp); });
onShellMounted((ctx) => {
  new TradeBar(ctx.hosts.toolbar, ctx.hosts.root);
  new FirstStep(ctx.hosts.stage);
  docStore.onChange(note);
  bim.onChange(note);
});
