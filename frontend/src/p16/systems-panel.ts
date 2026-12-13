import { el, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { button, buttons, keyedList, note, numberCtl, reportBox, section, selectCtl, textField } from './kit';
import { bim, type Json } from './store';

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
      const wrap = el('<div class="bim-table-wrap"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
      (wrap.querySelector('thead tr') as HTMLElement).replaceChildren(...['System', 'Runs', 'Length m', 'Friction Pa', 'Sizes'].map((h) => { const th = el('<th></th>'); setText(th, t(h)); return th; }));
      const render = keyedList<Json>(wrap.querySelector('tbody') as HTMLElement, () => el('<tr><td></td><td></td><td></td><td></td><td></td></tr>'), (tr, s) => {
        const runs = (s.runs ?? []) as Json[];
        [String(s.name), String(runs.length + ((s.equipment as unknown[]) ?? []).length), String(s.length_m), String(s.friction_pa), runs.map((r) => r.size).join(', ')].forEach((v, i) => setText(tr.children[i] as HTMLElement, v));
      }, (s) => String(s.id));
      sb.body.append(sName.el, sType.el, buttons(button('Add system', () => void bim.docCall('POST', 'systems/systems', { name: sName.get(), type: sType.get() }), 'primary')), wrap);

      const rb = section('Ducts and pipes');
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

      const eb = section('Equipment');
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

      body.append(sb.root, rb.root, eb.root, xb.root);
      let sig = '';
      const paint = (): void => {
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
        sel.value = list.some((s) => s.id === keep) ? keep : String(list[list.length - 1]?.id ?? '');
      };
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
