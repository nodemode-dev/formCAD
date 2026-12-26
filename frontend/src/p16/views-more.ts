import { el, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, note, numberCtl, section, selectCtl, starts, textField } from './kit';
import { desk } from './sheet-desk';
import { bim, type Json } from './store';

export const FILLS: ReadonlyArray<readonly [string, string]> = [['', 'No colours'], ['room', 'By room'], ['department', 'By department'], ['occupancy', 'By occupancy'], ['floor', 'By floor finish'], ['zone', 'By zone']];
export const LEGENDS: ReadonlyArray<readonly [string, string]> = [['wall', 'Wall types'], ['slab', 'Slab types'], ['roof', 'Roof types'], ['ceiling', 'Ceiling types'], ['door', 'Door types'], ['window', 'Window types'], ['keynote', 'Keynotes'], ['room', 'Rooms'], ['department', 'Departments'], ['occupancy', 'Occupancies'], ['floor', 'Floor finishes'], ['zone', 'Zones']];
const SCALES: ReadonlyArray<readonly [string, string]> = [['5', '1:5'], ['10', '1:10'], ['20', '1:20'], ['25', '1:25'], ['50', '1:50'], ['100', '1:100'], ['200', '1:200'], ['500', '1:500'], ['1000', '1:1000']];
const HIDE: ReadonlyArray<readonly [string, string]> = [['object', 'Objects'], ['beam', 'Beams'], ['railing', 'Railings'], ['roof', 'Roofs'], ['slab', 'Slabs'], ['column', 'Columns'], ['rebar', 'Reinforcement'], ['connection', 'Connections'], ['freeform', 'Freeform'], ['ceiling', 'Ceilings']];
const enc = encodeURIComponent;
const DRAWN = new Set(['plan', 'section', 'elevation', 'axon']);

export function viewSections(): { roots: HTMLElement[]; pick(id: string): void; paint(): void; picked(): string } {
  let id = '';
  const views = (): Json[] => (bim.sheets?.views ?? []) as Json[];
  const cur = (): Json | undefined => views().find((v) => v.id === id);
  const send = (b: Json): void => { if (id) void bim.sheetCall('PATCH', `views/${enc(id)}`, b); };

  const vs = section('Selected view');
  const who = note(t('Click a view in the list to change it.'));
  const name = textField('Name', '', (v) => send({ name: v }));
  const temp = selectCtl('View template', [['', 'None']], () => send({ template: temp.get() }));
  const scale = selectCtl('Scale', SCALES, () => send({ scale: Number(scale.get()) }));
  const detail = selectCtl('Detail', [['auto', 'By scale'], ['coarse', 'Coarse'], ['medium', 'Medium'], ['fine', 'Fine']], () => send({ detail: detail.get() }));
  const cut = numberCtl('Cut height (mm)', 1200, () => send({ cut: cut.get() ?? 1200 }));
  const fill = selectCtl('Rooms coloured', FILLS, () => send({ fill: fill.get() }));
  const dims = checkCtl('Overall dimensions', true, () => send({ dims: dims.get() }));
  const grids = checkCtl('Grid lines', true, () => send({ grids: grids.get() }));
  const tags = checkCtl('Door and window tags', true, () => send({ tags: tags.get() }));
  const marks = checkCtl('Section and elevation marks', true, () => send({ marks: marks.get() }));
  const hideBox = el('<div class="bim-kinds"></div>');
  const hides = new Map(HIDE.map(([k, l]) => { const c = checkCtl(l, false, () => send({ hide: [...hides].filter(([, x]) => x.get()).map(([q]) => q) })); hideBox.append(c.el); return [k, c] as const; }));
  const hideNote = note(t('Tick what this view leaves out:'));
  vs.body.append(who.el, name.el, temp.el, scale.el, detail.el, cut.el, fill.el, dims.el, grids.el, tags.el, marks.el, hideNote.el, hideBox, buttons(button('Show it whole', () => send({ crop: [] }))));

  const tp = section('View templates');
  const tname = textField('New template name', '');
  tp.body.append(note(t('A template keeps the settings above; every view that uses it follows it.')).el, tname.el, buttons(
    button('Save this view\'s settings', () => {
      const v = cur();
      if (!v || !tname.get()) return;
      const fields: Json = {};
      for (const k of ['scale', 'detail', 'renovation', 'phase', 'phase_filter', 'cut', 'dims', 'grids', 'hide', 'tags', 'marks', 'fill', 'look']) if (v[k] !== undefined) fields[k] = v[k];
      void bim.sheetCall('POST', 'templates', { name: tname.get(), fields }).then((r) => { if (r) tname.set(''); });
    }, 'primary'),
    button('Update the one in use', () => {
      const v = cur();
      if (!v?.template) return;
      const fields: Json = {};
      for (const k of ['scale', 'detail', 'renovation', 'phase', 'phase_filter', 'cut', 'dims', 'grids', 'hide', 'tags', 'marks', 'fill', 'look']) if (v[k] !== undefined) fields[k] = v[k];
      void bim.sheetCall('PATCH', `templates/${enc(String(v.template))}`, { fields });
    }),
    button('Remove the one in use', () => { const v = cur(); if (v?.template) void bim.sheetCall('DELETE', `templates/${enc(String(v.template))}`); }, 'danger')));

  const tg = section('Notes and tags');
  const what = selectCtl('Tags show', [['mark', 'Mark or number'], ['type', 'Type'], ['name', 'Name'], ['keynote', 'Keynote'], ['fire', 'Fire rating'], ['size', 'Size'], ['area', 'Area'], ['material', 'Material']], () => { desk.what = what.get(); });
  const kind = selectCtl('Tag every', [['wall', 'Wall'], ['door', 'Door'], ['window', 'Window'], ['space', 'Room'], ['column', 'Column'], ['beam', 'Beam'], ['slab', 'Slab'], ['roof', 'Roof'], ['object', 'Object']]);
  const cscale = selectCtl('Callouts at', SCALES, () => { desk.scale = Number(cscale.get()); });
  starts(cscale, '20');
  tg.body.append(note(t('The tools are above the sheet. Drag a note, a mark, a callout or a view title to move it; Delete removes it.')).el, what.el, cscale.el, kind.el, buttons(
    button('Tag them all', () => { if (id) void bim.sheetCall('POST', `views/${enc(id)}/tags`, { kind: kind.get(), what: what.get() }); }, 'primary'),
    button('Remove the picked note', () => void desk.remove(), 'danger')));

  const kn = section('Keynotes');
  const lines = el<HTMLTextAreaElement>('<textarea class="cv-input bim-lines" spellcheck="false" rows="4"></textarea>');
  lines.setAttribute('aria-label', t('Keynotes'));
  lines.addEventListener('keydown', (e) => e.stopPropagation());
  kn.body.append(note(t('One per line: code = text. Give a type or an element its code, then tag it.')).el, lines, buttons(button('Save keynotes', () => {
    const rows: Record<string, string> = {};
    for (const x of lines.value.split('\n')) { const i = x.indexOf('=') >= 0 ? x.indexOf('=') : x.indexOf('\t'); if (i > 0) rows[x.slice(0, i).trim()] = x.slice(i + 1).trim(); }
    void bim.sheetCall('PUT', 'keynotes', { rows, replace: true });
  }, 'primary')));

  let sig = '', ksig = '';
  const paint = (): void => {
    const temps = (bim.sheets?.templates ?? []) as Json[];
    const next = temps.map((x) => `${x.id}:${x.name}`).join('|');
    if (next !== sig) { sig = next; (temp.input as HTMLSelectElement).replaceChildren(new Option(t('None'), ''), ...temps.map((x) => new Option(String(x.name), String(x.id)))); }
    const keys = Object.entries((bim.sheets?.keynotes ?? {}) as Record<string, string>).map(([k, v]) => `${k} = ${v}`).join('\n');
    if (keys !== ksig && document.activeElement !== lines) { ksig = keys; lines.value = keys; }
    const v = cur();
    const eff = { ...(v ?? {}), ...((temps.find((x) => x.id === v?.template)?.fields as Json | undefined) ?? {}) } as Json;
    const drawn = !!v && DRAWN.has(String(v.type)), plan = v?.type === 'plan';
    who.set(v ? `${v.name}` : t('Click a view in the list to change it.'));
    for (const [c, on] of [[name, !!v], [temp, drawn], [scale, drawn], [detail, drawn], [cut, plan], [fill, plan], [dims, plan], [grids, plan], [tags, plan], [marks, plan]] as const) { setClass(c.el, 'is-gone', !on); }
    setClass(hideBox, 'is-gone', !drawn);
    setClass(hideNote.el, 'is-gone', !drawn);
    name.set(String(v?.name ?? ''));
    temp.set(String(v?.template ?? ''));
    scale.set(String(eff.scale ?? 100));
    detail.set(String(eff.detail ?? 'auto'));
    if (document.activeElement !== cut.input) cut.set(Number(eff.cut ?? 1200));
    fill.set(String(eff.fill ?? ''));
    dims.set(eff.dims !== false); grids.set(eff.grids !== false); tags.set(eff.tags !== false); marks.set(eff.marks !== false);
    const gone = new Set((eff.hide ?? []) as string[]);
    for (const [k, c] of hides) c.set(gone.has(k));
    setText(vs.head, t('Selected view'));
  };
  return { roots: [vs.root, tp.root, tg.root, kn.root], pick(v) { id = v; paint(); }, paint, picked: () => id };
}
