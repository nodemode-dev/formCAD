import { onShellMounted } from '../app';
import { events } from '../io/events';
import { commands } from '../ui/commands';
import { docStore } from '../ui/doc-store';
import { registerDockPanel } from '../ui/dock';
import { onView3d } from '../view3d/mount';
import type { Viewport3D } from '../view3d/viewport';
import { LiveOverlay } from './overlay';
import { teamPanel } from './panel';
import { startSending } from './send';
import { live } from './store';

const reveal = (): void => { document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: 'panel:reveal:team' } })); };

registerDockPanel(teamPanel());
commands.add(
  { id: 'live-panel', label: 'Team', group: 'Window', run: reveal },
  { id: 'live-stop-follow', label: 'Stop Following', group: 'View', run: () => live.follow(''), enabled: () => !!live.following },
);

onShellMounted((ctx) => {
  const overlay = new LiveOverlay(ctx.hosts.stage);
  startSending(ctx.hosts.stage);
  const attach = (vp: Viewport3D): void => overlay.watch(vp);
  document.addEventListener('formcad:view3d-created', (e) => attach((e as CustomEvent<{ vp: Viewport3D }>).detail.vp));
  onView3d((c) => { if (c.vp) attach(c.vp); });
  if (import.meta.env.DEV) Object.assign(window, { formcadLive: live });
});

events.on('doc', (e) => { if (e.id === docStore.activeId && live.linked) document.dispatchEvent(new CustomEvent('formcad:team-doc')); });
