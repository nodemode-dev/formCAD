import type { DockPanel } from '../ui/dock';
import { el, q, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { change } from './draw';
import { button, buttons, keyedList, note, numberCtl, section, selectCtl, textField, tip } from './kit';
import './planning-draw';
import { bim, type Json } from './store';
import { fill } from './structure-words';
import { choices } from './systems-parts';
import { tools } from './tools';

const enc = encodeURIComponent;
const rowsOf = (k: string): Json[] => ((bim.building?.[k] as Json | undefined)?.list ?? []) as Json[];
const names = (rows: Json[]): ReadonlyArray<readonly [string, string]> => rows.map((x) => [String(x.id), String(x.name)] as const);
const FILTERS: ReadonlyArray<readonly [string, string]> = [['all', 'Everything'], ['complete', 'The finished state'], ['before', 'The state before'], ['changes', 'Only what changes']];

function actRows(host: HTMLElement, acts: ReadonlyArray<readonly [string, (x: Json) => string, (x: Json) => void]>, line: (x: Json) => string, on: (x: Json) => boolean): (rows: Json[]) => void {
  let now: Json[] = [];
  return ((put) => (rows: Json[]): void => { now = rows; put(rows); })(keyedList<Json>(host, () => {
    const row = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="bim-acts"></span></div>');
    for (const [id] of acts) { const b = el<HTMLButtonElement>('<button class="bim-mini" type="button"></button>'); b.dataset.a = id; q(row, '.bim-acts').append(b); }
    row.addEventListener('click', (e) => {
      const a = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a, x = now.find((r) => r.id === row.dataset.id);
      if (a && x) acts.find(([id]) => id === a)?.[2](x);
    });
    return row;
  }, (row, x) => {
    row.dataset.id = String(x.id);
    setClass(row, 'is-on', on(x));
    setText(q(row, '.bim-name'), String(x.name));
    setText(q(row, '.bim-meta'), line(x));
    for (const [id, label] of acts) setText(q(row, `[data-a="${id}"]`), t(label(x)));
  }, (x) => String(x.id)));
}

export function planningPanel(): DockPanel {
  return {
    id: 'bimplanning', label: 'Phases and rooms', icon: 'layers', order: 65,
    build(body) {
      body.classList.add('bim-panel');
      const picked = (): string[] => bim.picked();
      const say = note('');
      const need = (): boolean => { const ok = picked().length > 0; say.set(ok ? '' : t('Pick elements of the building in the view first.'), !ok); return ok; };

      const ph = section('Project phases');
      const now = selectCtl('Work in the phase', [['', '-']], () => void change('POST', 'phases/show', { phase: now.get() }));
      const keep = selectCtl('Show', FILTERS, () => void change('POST', 'phases/show', { filter: keep.get() }));
      const plist = el('<div class="bim-list" role="list"></div>');
      const pname = textField('New phase', '');
      const built = selectCtl('Picked elements are built in', [['', '-']]);
      const down = selectCtl('Picked elements are demolished in', [['', '-']]);
      const showPhases = actRows(plist, [['del', () => 'Remove', (x) => void change('DELETE', `phases/${enc(String(x.id))}`)]], (x) => fill('{n} built, {k} demolished', { n: x.built, k: x.demolished }), (x) => x.id === (bim.building?.phases as Json | undefined)?.now);
      ph.body.append(tip(t('What is drawn, counted and written to files is what you show here.')), now.el, keep.el, plist, pname.el,
        buttons(button('Add phase', () => { if (pname.get()) void change('POST', 'phases', { name: pname.get(), after: now.get() }).then((r) => { if (r) pname.set(''); }); }, 'primary')),
        built.el, down.el, buttons(button('Set for picked', () => { if (need()) void change('POST', 'phases/give', { elements: picked(), phase: built.get() || null, demolished: down.get() }); }, 'primary')), say.el);

      const ws = section('Worksets');
      const wlist = el('<div class="bim-list" role="list"></div>');
      const wname = textField('New workset', '');
      const into = selectCtl('Workset', [['', '-']]);
      const patch = (x: Json, v: Json): void => void change('PATCH', `worksets/${enc(String(x.id))}`, v);
      const showSets = actRows(wlist, [['use', () => 'Use', (x) => patch(x, { active: true })], ['eye', (x) => (x.visible ? 'Hide' : 'Show'), (x) => patch(x, { visible: !x.visible })], ['lock', (x) => (x.locked ? 'Open' : 'Close'), (x) => patch(x, { locked: !x.locked })], ['del', () => 'Remove', (x) => void change('DELETE', `worksets/${enc(String(x.id))}`)]],
        (x) => fill('{n} elements', { n: x.elements }), (x) => x.id === (bim.building?.worksets as Json | undefined)?.active);
      ws.body.append(tip(t('New elements go into the workset in use. A closed workset cannot be changed. Hiding one only affects the 3D view.')), wlist, wname.el,
        buttons(button('Add workset', () => { if (wname.get()) void change('POST', 'worksets', { name: wname.get() }).then((r) => { if (r) wname.set(''); }); }, 'primary')),
        into.el, buttons(button('Put picked in it', () => { if (need()) void change('POST', 'worksets/give', { elements: picked(), workset: into.get() }); })));

      const rt = section('Room types');
      const rlist = el('<div class="bim-list" role="list"></div>');
      const rname = textField('Name', ''), rmat = textField('Floor material', 'Timber'), rwall = textField('Wall finish', '');
      const rfloor = numberCtl('Floor (mm, 0 for none)', 20), rceil = numberCtl('Ceiling at (mm, 0 for none)', 2500);
      const which = selectCtl('Rooms', [['', 'Picked rooms']]);
      const spaces = (): Json[] => ((bim.building?.elements ?? []) as Json[]).filter((x) => x.kind === 'space');
      const chosen = (): string[] => {
        const v = which.get(), all = spaces();
        const got = v === 'free' ? all.filter((x) => !x.room_type && x.storey === tools.activeStorey()) : v ? all.filter((x) => x.id === v) : all.filter((x) => picked().includes(String(x.id)));
        rsay.set(got.length ? '' : t('No room is chosen. Pick one in the view or choose it in the list.'), !got.length);
        return got.map((x) => String(x.id));
      };
      const giveType = (tid: string): void => { const ids = chosen(); if (ids.length) void change('POST', 'room-types/give', { rooms: ids, room_type: tid }); };
      const rsay = note('');
      let mine = '';
      const bodyOf = (): Json => {
        const was = (((bim.building?.room_types ?? []) as Json[]).find((x) => x.id === mine) ?? {}) as Record<string, Json | undefined>;
        const given = (k: 'floor' | 'ceiling'): Json => (was[k]?.type ? { type: was[k]?.type } : {});
        const f = rfloor.get() || was.floor?.type, c = rceil.get();
        return { name: rname.get(), floor: f ? (was.floor?.type ? given('floor') : { thickness: rfloor.get(), material: rmat.get() }) : null, ceiling: c ? { ...was.ceiling, height: c } : null,
          finishes: { ...was.finishes, wall: rwall.get() } };
      };
      const showTypes = actRows(rlist, [['give', () => 'Give to rooms', (x) => giveType(String(x.id))], ['edit', () => 'Edit', (x) => {
        mine = String(x.id); rname.set(String(x.name)); rfloor.set(Number((x.floor as Json | undefined)?.thickness ?? 0)); rmat.set(String((x.floor as Json | undefined)?.material ?? '')); rceil.set(Number((x.ceiling as Json | undefined)?.height ?? 0)); rwall.set(String((x.finishes as Json | undefined)?.wall ?? '')); paint();
      }], ['del', () => 'Remove', (x) => void change('DELETE', `room-types/${enc(String(x.id))}`)]], (x) => fill('{n} rooms, {a} m²', { n: x.rooms, a: x.area_m2 }), (x) => x.id === mine);
      rt.body.append(tip(t('Rooms get their floor and ceiling from their type and keep them when walls move or the type changes.')), which.el, rlist, rname.el, rfloor.el, rmat.el, rceil.el, rwall.el,
        buttons(button('Add room type', () => { if (rname.get()) void change('POST', 'room-types', bodyOf()).then((r) => { if (r) rname.set(''); }); }, 'primary'), button('Save changes', () => { if (mine) void change('PATCH', `room-types/${enc(mine)}`, bodyOf()); }), button('Take from rooms', () => giveType(''))), rsay.el);

      const rp = section('Ramps and leaning walls');
      const w = numberCtl('Ramp width (mm)', 1200, () => { tools.options.rampWidth = w.get() ?? 1200; tools.refresh(); });
      const slope = numberCtl('Slope 1 to', 12, () => { tools.options.rampSlope = slope.get() ?? 12; tools.refresh(); });
      const shape = selectCtl('Ramp shape', [['straight', 'Straight'], ['l', 'Quarter turn'], ['u', 'Half turn'], ['zigzag', 'Half turn at every landing']], () => { tools.options.rampShape = shape.get(); tools.refresh(); });
      const turn = selectCtl('Turn', [['left', 'Left'], ['right', 'Right']], () => { tools.options.rampTurn = turn.get(); });
      const climb = numberCtl('Climbs (mm, 0 for the storey)', 0, () => { tools.options.rampRise = climb.get() ?? 0; tools.refresh(); });
      const lean = numberCtl('Wall leans by (degrees)', 0);
      const walls = (): string[] => picked().filter((i) => ((bim.building?.elements ?? []) as Json[]).some((x) => x.id === i && x.kind === 'wall'));
      rp.body.append(w.el, slope.el, shape.el, turn.el, climb.el, buttons(button('Draw a ramp', () => tools.set('ramp'), 'primary'), button('Draw a room separator', () => tools.set('separator'))),
        lean.el, buttons(button('Lean picked walls', () => { if (need()) void (async () => { for (const i of walls()) if (!await change('PATCH', `elements/${enc(i)}`, { slant: lean.get() ?? 0 })) return; })(); })));

      body.append(ph.root, rt.root, ws.root, rp.root);
      const paint = (): void => {
        const p = rowsOf('phases');
        choices(now.input as HTMLSelectElement, names(p));
        choices(built.input as HTMLSelectElement, [['', t('No change')], ...names(p)]);
        choices(down.input as HTMLSelectElement, [['', t('Stays')], ...names(p)]);
        choices(into.input as HTMLSelectElement, names(rowsOf('worksets')));
        choices(which.input as HTMLSelectElement, [['', t('Picked rooms')], ['free', t('All without a type on this storey')], ...spaces().map((x) => [String(x.id), `${x.number ? `${x.number} ` : ''}${x.name}`] as const)]);
        const at = bim.building?.phases as Json | undefined;
        if (at && now.get() !== at.now) now.set(String(at.now));
        if (at && keep.get() !== at.filter) keep.set(String(at.filter));
        showPhases(p);
        showSets(rowsOf('worksets'));
        const types = (bim.building?.room_types ?? []) as Json[];
        if (mine && !types.some((x) => x.id === mine)) mine = '';
        showTypes(types);
      };
      bim.onChange(paint);
      paint();
    },
  };
}
