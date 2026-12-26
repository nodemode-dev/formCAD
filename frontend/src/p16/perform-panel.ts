import { el, setClass, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { req, text } from '../u8/net';
import { button, buttons, keyedList, note, numberCtl, reportBox, section, selectCtl, textField } from './kit';
import { buildPart, plantPart } from './energy-parts';
import { sendReview } from './review-button';
import { bim, type Json } from './store';

const XML: FileKind[] = [{ name: 'gbXML 7.03', extensions: ['xml'] }];
const EPW: FileKind[] = [{ name: 'Weather file', extensions: ['epw'] }];
const CSV: FileKind[] = [{ name: 'Factor table', extensions: ['csv'] }];
const SHEET: FileKind[] = [{ name: 'Spreadsheet', extensions: ['xlsx', 'csv'] }];
const JSONK: FileKind[] = [{ name: 'openEPD', extensions: ['json'] }];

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
      const epRep = reportBox(2);
      let epTool: Json | null = null;
      let epTimer = 0;
      let epWasInstalling = false;
      const epPaint = (): void => {
        const s = epTool;
        const ep = (bim.perform?.energyplus ?? {}) as Json;
        const found = s ? !!s.found : !!ep.path;
        const version = String(s?.version ?? ep.version ?? '');
        const path = String(s?.path ?? ep.path ?? '');
        const old = found && ep.path && ep.supported === false;
        if (s?.installing) {
          const pct = Math.round(Math.max(0, Math.min(1, Number(s.progress ?? 0))) * 100);
          epRep.set([`${t('Installing EnergyPlus')} · ${pct} %`, String(s.message ?? '')]);
          setText(epBtn, `${t('Installing')} ${pct} %`);
        } else if (found) {
          epRep.set([`${s?.name ? String(s.name) : `EnergyPlus ${version}`}${old ? ` (${t('9.6 or newer needed')})` : ''}`, path], !!old);
          setText(epBtn, t('Check again'));
        } else {
          const hint = s?.installable ? `${t('Install downloads it from the FormCAD release page and checks it')} (${s.size_mb} MB ${t('on the disk')}, ${s.licence}).` : t('Install it from its publisher, or set FORMCAD_ENERGYPLUS to its path, to run energy simulations here.');
          epRep.set([t('EnergyPlus was not found; gbXML export works without it.'), s?.message ? t(String(s.message)) : hint], !!s?.message);
          setText(epBtn, s?.installable ? t('Install EnergyPlus') : t('Check again'));
        }
        epBtn.disabled = !!s?.installing;
        setClass(epDrop, 'is-off', !(found && s?.own && !s.installing));
        epDrop.disabled = !(found && s?.own) || !!s?.installing;
      };
      const epLoad = async (): Promise<void> => {
        window.clearTimeout(epTimer);
        try { epTool = await req<Json>('GET', '/api/interchange/energyplus'); } catch { epTool = null; }
        epAfter();
      };
      const epAfter = (): void => {
        const busy = !!epTool?.installing;
        if (epWasInstalling && !busy) bim.schedule(0);
        epWasInstalling = busy;
        epPaint();
        if (busy) epTimer = window.setTimeout(() => void epLoad(), 1000);
      };
      const epBtn = button('Check again', () => {
        if (epTool && !epTool.found && epTool.installable && !epTool.installing) {
          epBtn.disabled = true;
          void req<Json>('POST', '/api/interchange/energyplus/install').then((r) => { epTool = r && typeof r === 'object' && 'found' in r ? r : { ...epTool, installing: true, progress: 0 }; epAfter(); })
            .catch((e) => { epRep.set([text(e)], true); epBtn.disabled = false; });
        } else void epLoad();
      });
      const epDrop = button('Remove', () => {
        epDrop.disabled = true;
        void req<Json>('DELETE', '/api/interchange/energyplus').then((r) => { epTool = r && typeof r === 'object' && 'found' in r ? r : epTool; bim.schedule(0); return epLoad(); })
          .catch((e) => { epRep.set([text(e)], true); epDrop.disabled = false; });
      });
      setClass(epDrop, 'is-off', true);
      void epLoad();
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
      eb.body.append(epRep.el, buttons(epBtn, epDrop), weather.el, buttons(button('Other weather file...', () => void pickPath('open', 'Pick a Weather File', '', EPW, 'Use').then((p) => {
        if (!p) return;
        const sel = weather.input as HTMLSelectElement;
        if (![...sel.options].some((o) => o.value === p)) sel.append(new Option(p.split(/[\\/]/).pop() ?? p, p));
        sel.value = p;
      }))), heat.el, cool.el, buttons(runBtn), erep.el, wrap, sendReview('Energy', () => [eb.root]));

      const lb = section('Life cycle');
      bim.onSwitch(() => uses([]));
      const lrep = reportBox(5);
      const mwrap = el('<div class="bim-table-wrap"><table class="bim-table bim-map"><tbody></tbody></table></div>');
      const searchQ = textField('Search the factor library', '');
      const picks = new Map<string, Json[]>();
      const mats = keyedList<Json>(mwrap.querySelector('tbody') as HTMLElement, () => el('<tr><td></td><td><select class="cv-input"></select></td></tr>'), (tr, m) => {
        setText(tr.children[0] as HTMLElement, `${m.material} · ${m.volume_m3} m³`);
        const sel = tr.querySelector('select') as HTMLSelectElement;
        const cur = m.factor as Json | null;
        const opts = [...(cur ? [cur] : []), ...((m.suggestions ?? []) as Json[]), ...(picks.get(String(m.material)) ?? [])];
        const sig = JSON.stringify([cur?.id ?? '', opts.map((o) => o.id)]);
        if (sel.dataset.sig !== sig) {
          sel.dataset.sig = sig;
          sel.replaceChildren(new Option(t('No factor'), ''), ...[...new Map(opts.map((o) => [o.id, o])).values()].map((o) => new Option(`${o.name} · ${Number(o.gwp_a1a3).toPrecision(3)} kg/${o.unit}`, String(o.id))));
          sel.value = String(cur?.id ?? '');
        }
        sel.onchange = () => void bim.docCall('POST', 'perform/materials', { material: m.material, factor: sel.value || null }, false).then(() => loadMats());
      }, (m) => String(m.material));
      let matsFor = '';
      const loadMats = async (): Promise<void> => {
        if (!bim.docId || !bim.perform) return;
        matsFor = `${bim.docId}:${bim.building?.rev ?? ''}`;
        const r = await bim.docCall<Json>('GET', 'perform/materials', undefined, false);
        if (r) mats((r.materials ?? []) as Json[]);
      };
      searchQ.input.addEventListener('change', async () => {
        const q = searchQ.get().trim();
        if (!q) return;
        try {
          const r = await req<Json>('GET', `/api/lca/search?q=${encodeURIComponent(q)}&limit=12`);
          const found = (r.results ?? []) as Json[];
          const r2 = await bim.docCall<Json>('GET', 'perform/materials', undefined, false);
          for (const m of ((r2?.materials ?? []) as Json[])) picks.set(String(m.material), found);
          if (r2) mats((r2.materials ?? []) as Json[]);
          lrep.set([`${found.length} ${t('factors found; pick one in a material’s list')}`]);
        } catch (e) { lrep.set([text(e)], true); }
      });
      const importAs = (kind: string, title: string, kinds: FileKind[]): void => void pickPath('open', title, '', kinds, 'Import').then(async (p) => {
        if (!p) return;
        try {
          const r = await req<Json>('POST', '/api/lca/import', { path: p, kind });
          lrep.set([`${r.entries} ${t('factors imported from')} ${p.split(/[\\/]/).pop()}`, ...(r.columns ? [`${t('Columns used')}: ${Object.values(r.columns as Json).join(', ')}`] : [])]);
          void loadMats();
        } catch (e) { lrep.set([text(e)], true); }
      });
      lb.body.append(note(t('Factors come from the bundled ÖKOBAUDAT generic datasets, the CLF North American baselines you import, openEPD declarations you import (EC3 exports them), or your own table, which wins over the rest.')).el,
        mwrap, searchQ.el,
        buttons(button('Import CLF baselines...', () => importAs('clf', 'Import the CLF Material Baselines Spreadsheet', SHEET)), button('Import openEPD...', () => importAs('openepd', 'Import openEPD Declarations', JSONK))),
        buttons(button('Assess', () => void bim.docCall('POST', 'perform/lifecycle', {}), 'primary'), button('Assess with your own table...', () => void pickPath('open', 'Pick a Factor Table', '', CSV, 'Use').then(async (p) => {
          if (p) await bim.docCall('POST', 'perform/lifecycle', { path: p });
        }))), lrep.el);

      const parts = [buildPart(), plantPart()];
      body.append(tb.root, ...parts.map((x) => x.root), eb.root, lb.root);
      let wsig = '';
      const paint = (): void => {
        const p = bim.perform;
        if (!p) return;
        for (const x of parts) x.paint();
        if (matsFor !== `${bim.docId}:${bim.building?.rev ?? ''}`) void loadMats();
        const th = p.thermal as Json;
        trep.set(th.error ? [String(th.error)] : [`${th.zones} ${t('zones')}, ${th.floor_area_m2} m² ${t('floor')}`, `${t('Glazing')} ${th.openings_m2} m²`], !!th.error);
        const s = p.settings as Json;
        if (document.activeElement !== lat.input) lat.set(Number(s.lat));
        if (document.activeElement !== lon.input) lon.set(Number(s.lon));
        if (document.activeElement !== post.input) post.set(String(s.postcode ?? ''));
        const ep = p.energyplus as Json;
        epPaint();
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
        if (lc) lrep.set([`${Math.round(Number(lc.total_kgco2e)).toLocaleString()} kg CO2e (A1-A3)`, ...((lc.materials ?? []) as Json[]).slice(0, 2).map((m) => `${m.material}: ${m.amount} ${m.unit}, ${Math.round(Number(m.kgco2e)).toLocaleString()} kg`), ...((lc.missing as string[]).length ? [`${t('No factor for')}: ${(lc.missing as string[]).join(', ')}`] : []), ...Object.values((lc.sources ?? {}) as Record<string, string>).map((s) => `${t('Source')}: ${s}`)]);
      };
      bim.onChange(paint);
      paint();
      return { show: paint };
    },
  };
}
