import { setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { button, buttons, cardTable, keyedList, note, numberCtl, reportBox, section, selectCtl, textField } from './kit';
import { bim, type Json } from './store';
import { systemId } from './systems-draw';
import { clashPart, drawPart, flowPart, gearPart, pickedPart } from './systems-parts';
import { tools } from './tools';

const IFC: FileKind[] = [{ name: 'IFC 4.3 services', extensions: ['ifc'] }];

function pts(s: string): number[][] {
  return s.split(';').map((p) => p.split(',').map((x) => Number(x.trim()))).filter((p) => p.length >= 3 && p.every((n) => Number.isFinite(n)));
}

export function systemsPanel(): DockPanel {
  return {
    id: 'bimsystems', label: 'Systems', icon: 'bim', order: 100,
    build(body) {
      body.classList.add('bim-panel');
      const sb = section('Systems');
      const sName = textField('Name', 'Supply air 1');
      const sType = selectCtl('Type', [['supply', 'Supply air'], ['return', 'Return air'], ['exhaust', 'Exhaust air'], ['heating', 'Heating water'], ['chilled', 'Chilled water'], ['domestic', 'Domestic water'], ['drainage', 'Drainage'], ['sprinkler', 'Sprinkler']]);
      const tab = cardTable(['System', 'Flow', 'Needs Pa', 'Length m', 'Problems']);
      const choose = (id: string): void => { tools.options.sysId = id; tools.refresh(); paint(); };
      const render = keyedList<Json>(tab.body, () => { const r = tab.row(); r.dataset.sub = '0'; r.addEventListener('click', () => choose(r.dataset.id ?? '')); return r; }, (tr, s) => {
        const runs = (s.runs ?? []) as Json[];
        tr.dataset.id = String(s.id);
        tr.title = runs.map((r) => r.size).join(', ');
        setClass(tr, 'is-on', s.id === systemId());
        [String(s.name), `${s.total_flow} ${runs.some((r) => r.kind === 'pipe') ? 'l/s' : 'm³/s'}`, String(s.needed_pa), String(s.length_m), String(((s.problems ?? []) as unknown[]).length || '')].forEach((v, i) => setText(tr.children[i] as HTMLElement, v));
      }, (s) => String(s.id));
      sb.body.append(tab.el, sName.el, sType.el, buttons(button('Add system', () => void bim.docCall<Json>('POST', 'systems/systems', { name: sName.get(), type: sType.get() }).then((r) => { if (r) tools.options.sysId = (r.result as Json).id; }), 'primary'),
        button('Remove', () => { if (systemId()) void bim.docCall('DELETE', `systems/systems/${encodeURIComponent(systemId())}`); }, 'danger')));
      const parts = [drawPart(), gearPart(), pickedPart(), flowPart(), clashPart()];

      const rb = section('Type a run by its points');
      const rSys = selectCtl('System', []);
      const rKind = selectCtl('Run', [['duct', 'Duct'], ['pipe', 'Pipe']]);
      const rShape = selectCtl('Duct shape', [['round', 'Round'], ['rect', 'Rectangular']]);
      const rPath = textField('Path (x, y, z; x, y, z; ...)', '2000, 2000, 2900; 18000, 2000, 2900');
      const rFlow = numberCtl('Flow (m³/s for ducts, l/s for pipes)', 1);
      const rate = numberCtl('Friction rate (Pa/m)', 1);
      const aspect = numberCtl('Rectangular aspect ratio', 2);
      const vmax = numberCtl('Highest pipe velocity (m/s)', 1.5);
      const rrep = reportBox(3);
      const size = (id: string): void => void bim.docCall<Json>('POST', `systems/runs/${encodeURIComponent(id)}/size`, { rate: rate.get() ?? 1, aspect: aspect.get() ?? 2, vmax: vmax.get() ?? 1.5 }).then((r) => {
        if (!r) return;
        const s = r.result as Json;
        rrep.set([s.diameter_mm ? `${id}: ${s.diameter_mm} mm (${t('exact')} ${s.exact_mm} mm)` : s.width_mm ? `${id}: ${s.width_mm} x ${s.height_mm} mm` : `${id}: DN${s.dn}`, `${t('Velocity')} ${s.velocity_ms} m/s, ${s.pa_per_m} Pa/m`]);
      });
      rb.body.append(rSys.el, rKind.el, rShape.el, rPath.el, rFlow.el, rate.el, aspect.el, vmax.el, buttons(button('Add and size run', () => {
        void bim.docCall<Json>('POST', 'systems/runs', { kind: rKind.get(), system: rSys.get(), shape: rShape.get(), path: pts(rPath.get()), flow: rFlow.get() ?? 0 }, false).then((r) => { if (r) size(String((r.result as Json).id)); });
      }, 'primary')), rrep.el);

      const eb = section('Type a place for equipment');
      const eKind = selectCtl('Kind', [['air handler', 'Air handler'], ['fan', 'Fan'], ['pump', 'Pump'], ['boiler', 'Boiler'], ['chiller', 'Chiller'], ['terminal', 'Terminal'], ['tank', 'Tank']]);
      const eAt = textField('At (x, y, z)', '1000, 6000, 3500');
      const eName = textField('Name', '');
      eb.body.append(eKind.el, eAt.el, eName.el, buttons(button('Place equipment', () => {
        const at = eAt.get().split(',').map((x) => Number(x.trim()));
        void bim.docCall('POST', 'systems/equipment', { kind: eKind.get(), system: rSys.get(), at, name: eName.get() });
      })));

      const xb = section('Services exchange');
      const xrep = reportBox(2);
      xb.body.append(note(t('Exported services are linked into Coordinate, where clash checks run against the building.')).el, buttons(button('Export IFC 4.3...', () => void pickPath('save', 'Export Services as IFC 4.3', 'services.ifc', IFC, 'Export').then(async (p) => {
        if (!p) return;
        const r = await bim.docCall<Json>('POST', 'systems/ifc', { path: p, link: true });
        if (r) xrep.set([`${r.path} · ${Object.entries(r.counts as Json).map(([k, v]) => `${v} ${k}`).join(', ')}`]);
      }), 'primary')), xrep.el);

      body.append(sb.root, ...parts.map((p) => p.root), rb.root, eb.root, xb.root);
      let sig = '';
      const paint = (): void => {
        for (const p of parts) p.paint();
        const y = bim.systems;
        if (!y) return;
        const list = (y.systems ?? []) as Json[];
        render(list);
        const next = JSON.stringify(list.map((s) => [s.id, s.name]));
        if (next === sig) return;
        sig = next;
        const sel = rSys.input as HTMLSelectElement;
        const keep = sel.value;
        sel.replaceChildren(...list.map((s) => new Option(String(s.name), String(s.id))));
        sel.value = list.some((s) => s.id === keep) ? keep : systemId();
      };
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
