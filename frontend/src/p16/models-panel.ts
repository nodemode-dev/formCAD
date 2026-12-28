import { el, q, setChecked, setClass, setDisabled, setHidden, setText } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { confirmAction } from '../ui/dialogs';
import { pickPath } from '../ui/file-dialogs';
import { megabytes } from '../ui/guide/kernel-news';
import { message, t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { req } from '../u8/net';
import { button, buttons, guard, IFC_SAVE, keyedList, note, numberCtl, pickIfc, readout, section, textField } from './kit';
import { linksPart } from './links-part';
import { modelReading } from './model-reading';
import { bimStage } from './stage';
import { bim, type Json } from './store';

export async function addModel(path?: string | null): Promise<void> {
  void req('GET', '/api/bim/worker?start=true').catch(() => undefined);
  const p = path ?? await pickIfc();
  if (!p) return;
  const r = await bim.call<Json>('POST', 'models', { path: p, steps: true });
  if (!r) return;
  const damage = String(r.result?.summary?.damage ?? '');
  if (damage) toast(damage, 'error', { ms: 15000 });
  await bim.refresh();
  bimStage.vp?.fitLayers();
  const far = Number(r.result?.far_m ?? 0);
  if (far) toast(`${t('This model lies far from the others')}: ${far >= 10000 ? `${Math.round(far / 1000)} km` : `${far} m`}. ${t('Under Where the selected model sits, place it by shared coordinates or by hand.')}`, 'info', { ms: 15000 });
}

export function modelsPanel(): DockPanel {
  return {
    id: 'bimmodels', label: 'BIM models', icon: 'bim', order: 60,
    build(body) {
      body.classList.add('bim-panel');
      const worker = section('BIM worker');
      const wline = note();
      const install = button('Install BIM worker', () => void bim.installWorker(), 'primary');
      const stop = button('Cancel', () => void bim.workerJob('install/cancel'));
      const away = button('Remove', () => { void confirmAction(t('Remove the BIM worker'), t('Remove the BIM worker from this computer? Your projects do not change. IFC files can be opened again after installing it anew.'), t('Remove'), true).then((yes) => { if (yes) void bim.workerJob('remove'); }); });
      worker.body.append(wline.el, buttons(install, stop, away, button('Check again', () => { void guard(async () => { bim.worker = await req<Json>('GET', '/api/bim/worker?start=true'); bim.emit(); return true; }); })));

      const fed = section('Federated models');
      const list = el('<div class="bim-list" role="list"></div>');
      const empty = note();
      fed.body.append(empty.el, list, buttons(button('Add IFC model...', () => void addModel(), 'primary')));

      const render = keyedList<Json>(list, (m) => {
        const row = el('<div class="bim-row" role="listitem"><input class="bim-vis" type="checkbox"><span class="bim-name"></span><span class="bim-meta"></span>' +
          '<span class="bim-acts"><button class="bim-mini" type="button" data-a="reading" hidden></button><button class="bim-mini" type="button" data-a="save"></button><button class="bim-mini" type="button" data-a="saveas"></button><button class="bim-mini" type="button" data-a="discard"></button><button class="bim-mini" type="button" data-a="remove"></button></span></div>');
        setText(q(row, '[data-a="save"]'), t('Save'));
        setText(q(row, '[data-a="saveas"]'), t('Save as'));
        setText(q(row, '[data-a="discard"]'), t('Discard'));
        setText(q(row, '[data-a="remove"]'), t('Remove'));
        q<HTMLInputElement>(row, '.bim-vis').addEventListener('change', (e) => void bim.call('PATCH', `models/${encodeURIComponent(row.dataset.id ?? '')}`, { visible: (e.target as HTMLInputElement).checked }));
        row.addEventListener('click', (e) => {
          const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a;
          const id = encodeURIComponent(row.dataset.id ?? '');
          const save = async (body: Json): Promise<void> => {
            const r = await bim.call<Json>('POST', `models/${id}/save`, body);
            const lost = String(r?.result?.warning ?? '');
            if (lost) toast(lost, 'error', { ms: 15000 });
          };
          if (a === 'reading') { const url = bim.url(`models/${id}`); if (modelReading.of(url)?.held) modelReading.goOn(url); else modelReading.hold(url); }
          else if (a === 'save') void save({});
          else if (a === 'saveas') void pickPath('save', 'Save IFC Model As', row.dataset.path ?? '', IFC_SAVE, 'Save').then((p) => { if (p) void save({ path: p }); });
          else if (a === 'discard') void bim.call('POST', `models/${id}/discard`, {});
          else if (a === 'remove') void bim.call('DELETE', `models/${id}`);
          else if (!(e.target as Element).closest('input')) { selected = row.dataset.id ?? ''; paintSel(); void loadGeo(); }
        });
        return row;
      }, (row, m) => {
        row.dataset.id = String(m.id);
        row.dataset.path = String(m.path);
        setChecked(q<HTMLInputElement>(row, '.bim-vis'), m.visible !== false);
        setText(q(row, '.bim-name'), String(m.name));
        const edits = Number(m.edits ?? 0);
        const reading = modelReading.of(bim.url(`models/${encodeURIComponent(String(m.id))}`));
        setText(q(row, '.bim-meta'), m.exists === false ? t('file missing') : reading ? `${reading.done} / ${reading.total} ${t('shapes')}` : edits ? `${edits} ${t('unsaved')}` : m.damage ? t('damaged file') : String(m.id));
        const go = q<HTMLButtonElement>(row, '[data-a="reading"]');
        setText(go, t(reading?.held ? 'Go on' : 'Stop'));
        setHidden(go, !reading);
        setClass(row, 'is-dirty', edits > 0);
        setClass(row, 'is-missing', m.exists === false);
        setDisabled(q<HTMLButtonElement>(row, '[data-a="save"]'), edits === 0);
        setDisabled(q<HTMLButtonElement>(row, '[data-a="discard"]'), edits === 0);
        setClass(row, 'is-damaged', !!m.damage);
        row.title = [String(m.path), message(String(m.damage ?? ''))].filter(Boolean).join('\n');
      }, (m) => String(m.id));

      const look = section('Selected model');
      const opacity = numberCtl('Opacity (0.1 to 1)', 1, () => { if (selected) void bim.call('PATCH', `models/${encodeURIComponent(selected)}`, { opacity: opacity.get() ?? 1 }); });
      const rename = textField('Name', '', (v) => { if (selected && v.trim()) void bim.call('PATCH', `models/${encodeURIComponent(selected)}`, { name: v.trim() }); });
      const adoptNote = note('');
      look.body.append(rename.el, opacity.el, buttons(button('Make editable in the building model', () => {
        if (!selected || selected === 'B') return;
        void bim.call<Json>('POST', `models/${encodeURIComponent(selected)}/to-building`).then((r) => {
          const x = (r?.result ?? {}) as Json;
          if (r) adoptNote.set(`${((x.added ?? []) as string[]).length} ${t('elements added')}${((x.failed ?? []) as Json[]).length ? `, ${((x.failed ?? []) as Json[]).length} ${t('could not be made editable')}` : ''}.${x.note ? ` ${message(String(x.note))}` : ''}`);
        });
      })), adoptNote.el);

      const geo = section('Georeferencing');
      const crs = textField('Coordinate system (EPSG code)', '');
      const east = numberCtl('Eastings', 0), north = numberCtl('Northings', 0), height = numberCtl('Orthogonal height', 0);
      const gstat = readout('Stored');
      const gnote = note();
      geo.body.append(gstat.el, crs.el, east.el, north.el, height.el, gnote.el, buttons(button('Write georeferencing', () => void writeGeo(), 'primary')));

      let selected = '';
      bim.onSwitch(() => { selected = ''; });
      const links = linksPart(() => selected);
      const paintSel = (): void => {
        links.paint();
        for (const row of Array.from(list.children) as HTMLElement[]) setClass(row, 'is-on', row.dataset.id === selected);
        const m = bim.model(selected);
        for (const c of [rename.input, opacity.input, crs.input, east.input, north.input, height.input]) (c as HTMLInputElement).disabled = !m;
        if (m) { rename.set(String(m.name)); opacity.set(Number(m.opacity ?? 1)); }
      };

      async function loadGeo(): Promise<void> {
        if (!selected) return;
        const r = await guard(async () => req<Json>('GET', bim.url(`models/${encodeURIComponent(selected)}/georef`)));
        if (!r) return;
        if (!r.supported) { gstat.set(String(r.message ?? '')); return; }
        const mc = r.map_conversion as Json | null, c = r.crs as Json | null;
        gstat.set(mc ? `${c?.Name ?? '?'} · E ${mc.Eastings} N ${mc.Northings} H ${mc.OrthogonalHeight}` : t('none'));
        if (c?.Name) crs.set(String(c.Name));
        if (mc) { east.set(Number(mc.Eastings ?? 0)); north.set(Number(mc.Northings ?? 0)); height.set(Number(mc.OrthogonalHeight ?? 0)); }
      }

      async function writeGeo(): Promise<void> {
        if (!selected) return;
        const ok = await bim.edit(selected, { op: 'georef', crs: { Name: crs.get() }, map_conversion: { Eastings: east.get() ?? 0, Northings: north.get() ?? 0, OrthogonalHeight: height.get() ?? 0 } });
        gnote.set(ok ? t('Georeferencing written; save the model to keep it.') : '', !ok);
        if (ok) void loadGeo();
      }

      const paint = (): void => {
        const w = bim.worker;
        const ready = !!w?.available;
        wline.set(w ? String(w.message ?? '') : t('Checking the BIM worker...'), !!w && !ready && !w.installing);
        const newer = ready ? String(w?.newer ?? '') : '';
        setText(install, `${newer ? `${t('Download the newer BIM worker')} (${newer})` : t('Install BIM worker')}${megabytes(Number(w?.downloadMb ?? 0))}`);
        setClass(install, 'is-off', (ready && !newer) || !!w?.installing);
        setHidden(stop, !w?.installing);
        setHidden(away, !w?.removable);
        setClass(worker.root, 'is-ready', ready && !newer && !w?.installing);
        const models = bim.models();
        empty.set(models.length ? '' : t('No models yet. Add an IFC file to federate it here.'));
        render(models);
        if (selected && !bim.model(selected)) selected = '';
        if (!selected && models.length) { selected = String(models[0].id); void loadGeo(); }
        paintSel();
      };
      body.append(worker.root, fed.root, look.root, ...links.roots, geo.root);
      bim.onChange(paint);
      modelReading.onChange(() => render(bim.models()));
      paint();
      void bim.workerStatus();
      return { show: () => { void bim.workerStatus(); paint(); } };
    },
  };
}
