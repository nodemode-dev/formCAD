import { el, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { button, buttons, keyedList, note, numberCtl, reportBox, section, selectCtl, textField } from './kit';
import { bim, type Json } from './store';

const XML: FileKind[] = [{ name: 'gbXML 7.03', extensions: ['xml'] }];
const EPW: FileKind[] = [{ name: 'Weather file', extensions: ['epw'] }];
const CSV: FileKind[] = [{ name: 'Factor table', extensions: ['csv'] }];

export function performPanel(): DockPanel {
  return {
    id: 'bimperform', label: 'Perform', icon: 'bim', order: 110,
    build(body) {
      body.classList.add('bim-panel');
      const tb = section('Thermal model');
      const trep = reportBox(3);
      const lat = numberCtl('Latitude (deg)', 0);
      const lon = numberCtl('Longitude (deg, east positive)', 0);
      const post = textField('Postcode', '');
      const save = (): void => void bim.docCall('POST', 'perform/settings', { lat: lat.get() ?? 0, lon: lon.get() ?? 0, postcode: post.get() });
      for (const c of [lat, lon]) c.input.addEventListener('change', save);
      post.input.addEventListener('change', save);
      const grep = reportBox(1);
      tb.body.append(trep.el, lat.el, lon.el, post.el, buttons(button('Export gbXML...', () => void pickPath('save', 'Export gbXML 7.03', 'building.xml', XML, 'Export').then(async (p) => {
        if (!p) return;
        const r = await bim.docCall<Json>('POST', 'perform/gbxml', { path: p }, false);
        if (r) grep.set([`${r.path} · gbXML ${r.version}, ${r.zones} ${t('zones')}`]);
      }), 'primary')), grep.el);

      const eb = section('Energy');
      const epNote = note('');
      const weather = selectCtl('Weather', []);
      const heat = numberCtl('Heating setpoint (°C)', 20);
      const cool = numberCtl('Cooling setpoint (°C)', 24);
      const erep = reportBox(3);
      const wrap = el('<div class="bim-table-wrap"><table class="bim-table"><tbody></tbody></table></div>');
      const uses = keyedList<[string, number]>(wrap.querySelector('tbody') as HTMLElement, () => el('<tr><td></td><td></td></tr>'), (tr, [k, v]) => {
        setText(tr.children[0] as HTMLElement, t(k));
        setText(tr.children[1] as HTMLElement, `${Math.round(v).toLocaleString()} kWh`);
      }, (r) => r[0]);
      let running = false;
      const runBtn = button('Run a year', () => {
        if (running) return;
        running = true;
        runBtn.disabled = true;
        erep.set([t('EnergyPlus is running; a small building takes seconds, a large one minutes.')]);
        void bim.docCall<Json>('POST', 'perform/energy', { weather: weather.get(), heating: heat.get() ?? 20, cooling: cool.get() ?? 24 }).finally(() => { running = false; runBtn.disabled = false; });
      }, 'primary');
      eb.body.append(epNote.el, weather.el, buttons(button('Other weather file...', () => void pickPath('open', 'Pick a Weather File', '', EPW, 'Use').then((p) => {
        if (!p) return;
        const sel = weather.input as HTMLSelectElement;
        if (![...sel.options].some((o) => o.value === p)) sel.append(new Option(p.split(/[\\/]/).pop() ?? p, p));
        sel.value = p;
      }))), heat.el, cool.el, buttons(runBtn), erep.el, wrap);

      const lb = section('Life cycle');
      const lrep = reportBox(4);
      lb.body.append(note(t('Uses your own factor table: material, unit (m3, m2 or kg), factor in kg CO2e per unit, and density for kg rows.')).el, buttons(button('Assess with a factor table...', () => void pickPath('open', 'Pick a Factor Table', '', CSV, 'Use').then(async (p) => {
        if (p) await bim.docCall('POST', 'perform/lifecycle', { path: p });
      }))), lrep.el);

      body.append(tb.root, eb.root, lb.root);
      let wsig = '';
      const paint = (): void => {
        const p = bim.perform;
        if (!p) return;
        const th = p.thermal as Json;
        trep.set(th.error ? [String(th.error)] : [`${th.zones} ${t('zones')}, ${th.floor_area_m2} m² ${t('floor')}`, `${t('Glazing')} ${th.openings_m2} m²`], !!th.error);
        const s = p.settings as Json;
        if (document.activeElement !== lat.input) lat.set(Number(s.lat));
        if (document.activeElement !== lon.input) lon.set(Number(s.lon));
        if (document.activeElement !== post.input) post.set(String(s.postcode ?? ''));
        const ep = p.energyplus as Json;
        epNote.set(ep.path ? `EnergyPlus ${ep.version}${ep.supported ? '' : ` (${t('9.6 or newer needed')})`}` : t('EnergyPlus was not found. Install it from its publisher, or set FORMCAD_ENERGYPLUS to its path, to run energy simulations here; gbXML export works without it.'));
        runBtn.disabled = running || !ep.path || !ep.supported;
        const files = [...((ep.weather ?? []) as string[]), ...(s.weather ? [String(s.weather)] : [])];
        const next = JSON.stringify(files);
        if (next !== wsig) {
          wsig = next;
          const sel = weather.input as HTMLSelectElement;
          sel.replaceChildren(...[...new Set(files)].map((f) => new Option(f.split(/[\\/]/).pop() ?? f, f)));
          if (s.weather) sel.value = String(s.weather);
        }
        const en = p.energy as Json | null;
        if (en) {
          erep.set([`${Number(en.intensity_kwh_m2).toFixed(1)} kWh/m² ${t('a year')}, ${Math.round(Number(en.site_energy_kwh)).toLocaleString()} kWh ${t('site energy')}`, `${t('Heating')} ${Math.round(Number(en.heating_kwh)).toLocaleString()} kWh, ${t('cooling')} ${Math.round(Number(en.cooling_kwh)).toLocaleString()} kWh`, `${en.weather} · EnergyPlus ${en.energyplus} · ${en.seconds} s`]);
          uses(Object.entries((en.end_uses_kwh ?? {}) as Record<string, number>));
        }
        const lc = p.lifecycle as Json | null;
        if (lc) lrep.set([`${Math.round(Number(lc.total_kgco2e)).toLocaleString()} kg CO2e`, ...((lc.materials ?? []) as Json[]).slice(0, 2).map((m) => `${m.material}: ${m.amount} ${m.unit}, ${Math.round(Number(m.kgco2e)).toLocaleString()} kg`), ...((lc.missing as string[]).length ? [`${t('No factor for')}: ${(lc.missing as string[]).join(', ')}`] : [])]);
      };
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
