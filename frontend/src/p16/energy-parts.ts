import { setClass, setText } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { button, buttons, keyedList, numberCtl, readout, reportBox, section, selectCtl, textField, tip } from './kit';
import { lines } from './site-panel';
import { bim, type Json } from './store';
import { cells, choices, table, type Part } from './systems-parts';

const SURFACES: ReadonlyArray<readonly [string, string]> = [['ExteriorWall', 'Outside walls'], ['Roof', 'Roofs'], ['SlabOnGrade', 'Floor on the ground'], ['InteriorWall', 'Walls between rooms'], ['InteriorFloor', 'Floors between storeys'], ['Ceiling', 'Ceilings between storeys'], ['UndergroundWall', 'Walls below ground'], ['RaisedFloor', 'Floors over open air']];
const IDF: FileKind[] = [{ name: 'EnergyPlus input', extensions: ['idf'] }];
const enc = encodeURIComponent;

export function buildPart(): Part {
  const s = section('What walls, floors and roofs are made of');
  const tab = table(['Construction', 'Used for', 'W/m²K', 'From']);
  const words = new Map(SURFACES);
  const rows = keyedList<Json>(tab.body, () => cells(4), (tr, c) => {
    tr.title = ((c.layers ?? []) as Json[]).map((l) => `${l.material} ${l.thickness} mm`).join(', ');
    const from = c.from === 'default' ? t('Assumed') : c.from === 'project' ? t('This project') : t('Element type');
    [String(c.name), t(words.get(String(c.surface)) ?? ''), String(c.u), from].forEach((v, i) => setText(tr.children[i] as HTMLElement, v));
  }, (c) => String(c.id));
  const surface = selectCtl('Use one construction for', SURFACES, () => paint());
  const name = textField('Its name', '');
  const layers = lines('Layers from the outside in: material | mm | W/mK | kg/m³ | J/kgK (the last three may be left out)', '', 4);
  let shown = '';
  s.body.append(tip(t('Layers of the element types are used first. Give a construction here to use it everywhere for one kind of surface.')),tab.el, surface.el, name.el, layers.el, buttons(button('Use it', () => {
    const list = layers.get().split('\n').map((l) => l.split('|').map((x) => x.trim())).filter((p) => p[0]).map(([material, mm, k, rho, cp]) => ({ material, thickness: Number(mm), ...(k ? { k: Number(k) } : {}), ...(rho ? { rho: Number(rho) } : {}), ...(cp ? { cp: Number(cp) } : {}) }));
    void bim.docCall('POST', `perform/constructions/${enc(surface.get())}`, { name: name.get() || t(words.get(surface.get()) ?? ''), layers: list });
  }, 'primary'), button('Back to the element types', () => void bim.docCall('POST', `perform/constructions/${enc(surface.get())}`, { layers: [] }).then(() => { shown = ''; }), 'danger')));
  const paint = (): void => {
    rows((bim.perform?.built ?? []) as Json[]);
    const own = ((bim.perform?.own ?? {}) as Json)[surface.get()] as Json | undefined;
    const sig = `${bim.docId}|${surface.get()}|${JSON.stringify(own ?? null)}`;
    if (sig === shown) return;
    shown = sig;
    name.set(String(own?.name ?? ''));
    layers.set(((own?.layers ?? []) as Json[]).map((l) => [l.material, l.thickness, l.k, l.rho, l.cp].map((v) => v ?? '').join(' | ')).join('\n'));
  };
  return { root: s.root, paint };
}

export function plantPart(): Part {
  const s = section('Heating and cooling systems');
  let current = '';
  const tab = table(['Room', 'System', 'Temperature', 'Needs W', 'To neighbours W']);
  let heat = new Map<string, Json>();
  let marked = new Set<string>();
  let sig = '';
  const rows = keyedList<Json>(tab.body, () => {
    const r = cells(5);
    r.dataset.sub = '0';
    r.addEventListener('click', () => { const id = r.dataset.id ?? ''; if (marked.has(id)) marked.delete(id); else marked.add(id); paint(); });
    return r;
  }, (tr, z) => {
    tr.dataset.id = String(z.id);
    setClass(tr, 'is-on', marked.has(String(z.id)));
    const h = heat.get(String(z.id));
    const sys = ((bim.perform?.systems ?? []) as Json[]).find((x) => x.id === z.system);
    [String(z.name), String(sys?.name ?? t('Ideal air')), h ? String(h.temperature) : '', h ? String(h.heat_w) : '', h ? String(h.to_neighbours_w) : ''].forEach((v, i) => setText(tr.children[i] as HTMLElement, v));
  }, (z) => String(z.id));
  const sel = selectCtl('System', [['', 'Ideal air']], () => { current = sel.get(); paint(); });
  const kind = selectCtl('Kind', [['ideal', 'Ideal air'], ['heat pump', 'Heat pump in each room'], ['fan coil', 'Fan coils with a boiler and a chiller'], ['radiators', 'Radiators with a boiler'], ['electric', 'Electric heaters'], ['none', 'Not heated or cooled']], () => patch({ type: kind.get() }));
  const name = textField('Name', '', (v) => patch({ name: v }));
  const hs = numberCtl('Heat to (°C)', 20, () => patch({ heating: hs.get() })), cs = numberCtl('Cool to (°C)', 24, () => patch({ cooling: cs.get() })), cop = numberCtl('Cooling efficiency (COP)', 3, () => patch({ cop: cop.get() })), eff = numberCtl('Boiler efficiency (0 to 1)', 0.9, () => patch({ efficiency: eff.get() }));
  const patch = (v: Json): void => { if (current) void bim.docCall('POST', 'perform/systems', { id: current, ...v }); };
  const out = numberCtl('Outside (°C)', -5), ground = numberCtl('Ground (°C)', 10), air = numberCtl('Air changes an hour', 0.3);
  const total = readout('Heat needed');
  const rep = reportBox(1);
  s.body.append(tab.el, buttons(button('Mark all', () => { marked = new Set(((bim.perform?.zones ?? []) as Json[]).map((z) => String(z.id))); paint(); }), button('Give marked rooms the system', () => void bim.docCall('POST', 'perform/zones', { system: current, zones: [...marked] }).then((r) => { if (r) { marked.clear(); paint(); } }), 'primary')),
    sel.el, buttons(button('New system', () => void bim.docCall<Json>('POST', 'perform/systems', { type: 'heat pump' }).then((r) => { if (r) current = String((r.result as Json).id); })), button('Remove', () => { if (current) void bim.docCall('POST', 'perform/systems', { id: current, remove: true }).then(() => { current = ''; }); }, 'danger')),
    kind.el, name.el, hs.el, cs.el, cop.el, eff.el, out.el, ground.el, air.el, buttons(button('Work out the heat loss', () => void bim.docCall<Json>('POST', 'perform/heat', { outside: out.get() ?? -5, ground: ground.get() ?? 10, changes: air.get() ?? 0.3 }, false).then((r) => {
      if (!r) return;
      heat = new Map(((r.zones ?? []) as Json[]).map((z) => [String(z.id), z]));
      total.set(`${r.heat_w} W`);
      paint();
    }), 'primary'), button('Save EnergyPlus input...', () => void pickPath('save', 'Save EnergyPlus Input', 'building.idf', IDF, 'Save').then(async (p) => {
      if (!p) return;
      const r = await bim.docCall<Json>('POST', 'perform/idf', { path: p }, false);
      if (r) rep.set([String(r.path)]);
    }))), total.el, rep.el, tip(t('Heat flows between rooms through the walls and floors they share, also into rooms without heating.')));
  const paint = (): void => {
    const list = (bim.perform?.systems ?? []) as Json[];
    const next = `${bim.docId}|${bim.building?.rev ?? ''}`;
    if (next !== sig) { sig = next; heat.clear(); total.set(''); }
    rows((bim.perform?.zones ?? []) as Json[]);
    choices(sel.input as HTMLSelectElement, [['', t('Ideal air')], ...list.map((x) => [String(x.id), String(x.name)] as const)]);
    if (current && !list.some((x) => x.id === current)) current = '';
    sel.set(current);
    const x = list.find((y) => y.id === current);
    for (const c of [kind.el, name.el]) setClass(c, 'is-gone', !x);
    setClass(hs.el, 'is-gone', !x || x.type === 'none'); setClass(cs.el, 'is-gone', !x || !['ideal', 'heat pump', 'fan coil'].includes(String(x.type))); setClass(cop.el, 'is-gone', x?.type !== 'fan coil'); setClass(eff.el, 'is-gone', x?.type !== 'fan coil' && x?.type !== 'radiators');
    if (!x) return;
    kind.set(String(x.type));
    name.set(String(x.name));
    for (const [c, k, d] of [[hs, 'heating', 20], [cs, 'cooling', 24], [cop, 'cop', 3], [eff, 'efficiency', 0.9]] as const) if (document.activeElement !== c.input) c.set(Number(x[k] ?? d));
  };
  return { root: s.root, paint };
}
