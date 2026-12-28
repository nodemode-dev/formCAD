import { el, setClass } from '../ui/dom';
import type { DockPanel } from '../ui/dock';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { docUrl, req } from '../u8/net';
import { change, fromWalls } from './draw';
import { button, buttons, checkCtl, note, numberCtl, readout, section, selectCtl, tip } from './kit';
import { bim, type Json } from './store';
import { fill } from './structure-words';
import { tools } from './tools';
import { fillTypes } from './types-panel';

const FIELDS: Record<string, ReadonlyArray<readonly [string, string]>> = {
  wall: [['height', 'Height (mm)'], ['thickness', 'Thickness (mm)'], ['offset', 'Offset from the storey (mm)']], slab: [['thickness', 'Thickness (mm)'], ['offset', 'Offset from the storey (mm)']],
  roof: [['slope', 'Slope (degrees)'], ['thickness', 'Thickness (mm)'], ['offset', 'Offset from the storey (mm)']], ceiling: [['height', 'Height (mm)'], ['thickness', 'Thickness (mm)'], ['tile', 'Tile size (mm, 0 for none)']],
  door: [['width', 'Width (mm)'], ['height', 'Height (mm)'], ['at', 'Along the wall (mm)']], window: [['width', 'Width (mm)'], ['height', 'Height (mm)'], ['sill', 'Sill (mm)'], ['at', 'Along the wall (mm)']],
  opening: [['width', 'Width (mm)'], ['height', 'Height (mm)'], ['sill', 'Sill (mm)'], ['at', 'Along the wall (mm)']], column: [['height', 'Height (mm)'], ['rotation', 'Rotation (degrees)']], beam: [['z', 'Height at the start (mm)'], ['z2', 'Height at the end (mm)']],
  stair: [['width', 'Width (mm)'], ['going', 'Going (mm)'], ['risers', 'Risers'], ['rise', 'Rise (mm)'], ['direction', 'Direction (degrees)'], ['waist', 'Waist (mm, 0 for solid)'], ['winders', 'Winders per turn']],
  railing: [['height', 'Height (mm)'], ['spacing', 'Post spacing (mm)']], curtain: [['height', 'Height (mm)'], ['cols', 'Panels across'], ['rows', 'Panels up']], dormer: [['width', 'Width (mm)'], ['height', 'Front height (mm)'], ['slope', 'Slope (degrees)']],
  object: [['rotation', 'Rotation (degrees)']], space: [['height', 'Height (mm)']],
};
const FACTS: ReadonlyArray<readonly [string, string, string]> = [['storey', 'Storey', ''], ['rooms', 'Rooms', ''], ['layer_list', 'Layers', ''], ['length_m', 'Length', 'm'], ['area_m2', 'Area', 'm²'], ['gross_area_m2', 'Area with openings', 'm²'], ['volume_m3', 'Volume', 'm³'], ['weight_kg', 'Weight', 'kg']];
const NS = 'http://www.w3.org/2000/svg';
const svg = (tag: string, attrs: Record<string, string>): SVGElement => { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); return n; };
const enc = encodeURIComponent;

export function elementPanel(): DockPanel {
  return {
    id: 'bimpick', label: 'Picked element', icon: 'properties', order: 63,
    build(body) {
      body.classList.add('bim-panel');
      const id = (): string => (bim.pick?.model === 'B' ? bim.pick.guid : '');
      const row = (): Json | undefined => bim.element(id());
      const patch = (values: Json): void => { if (id()) void change('PATCH', `elements/${enc(id())}`, values).then(() => bim.loadProps()); };

      const top = section('Picked element');
      const what = note(t('Pick an element of the building in the view.'));
      const type = selectCtl('Type', [['', 'No type']], () => { if (id()) void bim.build('POST', 'types/assign', { elements: [id()], type: type.get() }).then(() => bim.loadProps()); });
      const own = readout('Own values');
      const slot = el('<div class="bim-slot bim-pick-fields"></div>');
      const back = buttons(button('Use the type\'s values', () => { if (id()) void bim.build('POST', 'types/reset', { elements: [id()] }).then(() => bim.loadProps()); }));
      const card = el('<div class="bim-card"></div>');
      const facts = FACTS.map(([key, label, unit]) => { const r = readout(label); setClass(r.el, 'is-gone', true); card.append(r.el); return { key, unit, r }; });
      top.body.append(what.el, type.el, slot, card, own.el, back);
      let factKey = '', factSeq = 0;
      const loadFacts = async (): Promise<void> => {
        const e = row(), key = e ? `${bim.docId}|${id()}|${bim.sum?.rev}` : '';
        if (key === factKey || !body.offsetParent) return;
        factKey = key;
        const seq = ++factSeq;
        const got = e ? await req<Json>('POST', docUrl(bim.docId, 'building/designer/preview'), { name: 'x', source: 'element', fields: facts.map((f) => ({ key: f.key })), filters: [{ key: 'id', op: '=', value: id() }] }).catch(() => null) : null;
        if (seq !== factSeq) return;
        const cells = (((got?.table ?? []) as Json[]).find((x) => x.type === 'row')?.cells ?? []) as unknown[];
        facts.forEach((f, i) => { const v = cells[i]; f.r.set(v === null || v === undefined || v === '' ? '' : typeof v === 'number' ? `${Math.round(v * 1000) / 1000} ${f.unit}` : String(v)); setClass(f.r.el, 'is-gone', v === null || v === undefined || v === ''); });
      };

      const mv = section('Move and copy');
      const joined = checkCtl('Keep walls joined', true, () => { tools.options.joined = joined.get(); });
      mv.body.append(tip(t('Then click two points in the view, or type the distance and press Enter.')), joined.el, buttons(
        button('Move', () => tools.set('move'), 'primary'), button('Copy', () => tools.set('copy')),
        button('Delete', () => { if (id()) void change('POST', 'elements/delete', { ids: bim.picked() }).then((r) => { if (r) bim.setPick(null); }); }, 'danger')));

      const we = section('Change the wall');
      const long = numberCtl('Length (mm)', 0, () => { const v = long.get(); if (id() && v) void change('POST', `walls/${enc(id())}/length`, { length: v, end: grows.get() }).then(() => paint()); });
      const grows = selectCtl('It grows at its', [['end', 'End'], ['start', 'Start']]);
      const walls = (): string[] => bim.picked().filter((g) => ((bim.building?.elements ?? []) as Json[]).some((x) => x.id === g && (x.kind === 'wall' || x.kind === 'curtain')));
      we.body.append(long.el, grows.el, tip(t('The wall that meets the moving end goes along.')), buttons(button('Split', () => tools.set('splitwall'), 'primary'), button('Trim to corner', () => tools.set('trimwalls')), button('Extend to wall', () => tools.set('extendwall')),
        button('Turn sides round', () => { if (id()) void change('POST', 'walls/turn', { elements: walls() }).then(() => bim.loadProps()); })));

      const cp = section('Panels');
      const panelNow = (): Json => {
        const hit = String(props('panels') ?? '').split('; ').map((s) => s.split(' ')).find((w) => w[0] === `${prow.get() ?? 1}-${pcol.get() ?? 1}`);
        return hit ? { kind: hit[1], thickness: hit[2] ? Number(hit[2]) : null } : { kind: 'glass', thickness: 24 };
      };
      const showPanel = (): void => { const v = panelNow(); pkind.set(String(v.kind)); if (document.activeElement !== pthick.input) pthick.set(Number(v.thickness ?? 60)); setClass(pthick.el, 'is-gone', v.kind === 'open'); };
      const prow = numberCtl('Row', 1, () => showPanel()), pcol = numberCtl('Column', 1, () => showPanel());
      const pkind = selectCtl('Filling', [['glass', 'Glass'], ['solid', 'Solid'], ['open', 'Open']], () => { pthick.set(pkind.get() === 'solid' ? 60 : 24); setClass(pthick.el, 'is-gone', pkind.get() === 'open'); });
      const pthick = numberCtl('Thickness (mm)', 24);
      cp.body.append(tip(t('Rows count from the bottom, columns from the start of the wall.')), prow.el, pcol.el, pkind.el, pthick.el, buttons(button('Apply', () => { if (id()) patch({ panels: { [`${prow.get() ?? 1}-${pcol.get() ?? 1}`]: { kind: pkind.get(), ...(pkind.get() === 'open' ? {} : { thickness: pthick.get() ?? 24 }) } } }); }, 'primary')));

      const fw = section('Floor, ceiling or roof from walls');
      const what2 = selectCtl('Make', [['slab', 'Floor'], ['ceiling', 'Ceiling'], ['roof', 'Roof']], () => { side.set(what2.get() === 'ceiling' ? 'inner' : 'outer'); over.set(what2.get() === 'roof' ? 500 : 0); });
      const SIDES: ReadonlyArray<readonly [string, string]> = [['outer', 'Outer face'], ['middle', 'Middle of the wall'], ['inner', 'Inner face']];
      const side = selectCtl('Edge at the', SIDES, () => { tools.options.wallSide = side.get(); });
      const over = numberCtl('Overhang (mm)', 0);
      const make = (where: Json): void => { void fromWalls(what2.get(), tools.activeStorey(), tools.options, { side: side.get(), overhang: over.get() ?? 0, ...where }); };
      fw.body.append(tip(t('It follows the walls when they move. Pick walls that close a ring, or use every wall of the storey.')), what2.el, side.el, over.el, buttons(button('From picked walls', () => { if (!walls().length) toast(t('Pick the walls in the view first. Shift and click picks more than one.')); else make({ walls: walls() }); }, 'primary'), button('From all walls', () => make({})),
        button('Click in a room', () => { if (what2.get() === 'roof') toast(t('A roof is made from picked walls or from all walls.')); else tools.set(what2.get() === 'slab' ? 'wallfloor' : 'wallceiling'); })));

      const ed = section('Edges and walls');
      const tied = note('');
      const eside = selectCtl('Edge at the', [['', 'Mixed'], ...SIDES], () => { if (id() && eside.get()) put(); });
      const eover = numberCtl('Overhang (mm)', 0, () => put());
      const put = (): void => { if (id()) void change('POST', 'edges', { elements: [id()], ...(eside.get() ? { side: eside.get() } : {}), overhang: eover.get() ?? 0 }); };
      ed.body.append(tied.el, eside.el, eover.el, buttons(button('Follow the walls', () => { if (id()) void change('POST', 'edges', { elements: [id()], reach: 1000 }); }, 'primary'), button('Let go of the walls', () => { if (id()) void change('POST', 'edges', { elements: [id()], free: true }); })));

      const wl = section('Wall: top, base and profile');
      const end = selectCtl('Attach its', [['top', 'Top'], ['base', 'Base']]);
      const scope = selectCtl('For', [['one', 'This wall'], ['storey', 'Every wall of its storey']]);
      const wallIds = (): string[] => (scope.get() === 'one' ? [id()] : ((bim.building?.elements ?? []) as Json[]).filter((x) => x.kind === 'wall' && x.storey === row()?.storey).map((x) => String(x.id)));
      const wnote = note('');
      const art = svg('svg', { class: 'bim-art', role: 'img' }) as SVGSVGElement;
      wl.body.append(end.el, scope.el, buttons(button('Attach to roof or slab', () => { if (id()) void bim.build<Json>('POST', 'attach', { elements: wallIds(), end: end.get() }).then((r) => { if (r) wnote.set(`${((r.result as Json).attached as string[]).length} ${t('attached')}`); }); }, 'primary'), button('Detach', () => { if (id()) void bim.build('POST', 'attach', { elements: wallIds(), detach: true }); })), wnote.el, art as unknown as HTMLElement,
        tip(t('Drag a corner. Double-click an edge for a new corner, a corner to remove it.')), buttons(button('Plain wall again', () => patch({ shape: null }))));

      let ring: number[][] = [];
      let view: Json | null = null;
      let drag = -1;
      const at = (e: PointerEvent | MouseEvent): number[] => { const m = art.getScreenCTM(); if (!m) return [0, 0]; const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse()); return [p.x, -p.y]; };
      const drawWall = (): void => {
        if (!view) { art.replaceChildren(); return; }
        const L = Number(view.length), H = Math.max(Number(view.top), ...ring.map((p) => p[1]));
        const pad = Math.max(L, H) * 0.06;
        art.setAttribute('viewBox', `${-pad} ${-H - pad} ${L + 2 * pad} ${H + 2 * pad}`);
        const pts = (r: number[][]): string => r.map((p) => `${p[0]},${-p[1]}`).join(' ');
        art.replaceChildren(svg('polygon', { class: 'bim-art-wall', points: pts(ring), 'data-e': 'ring' }), ...((view.openings ?? []) as Json[]).map((o) => svg('polygon', { class: 'bim-art-hole', points: pts(o.ring as number[][]) })),
          ...ring.map((p, i) => svg('circle', { class: 'bim-art-dot', cx: String(p[0]), cy: String(-p[1]), r: String(pad * 0.32), 'data-i': String(i) })));
      };
      art.addEventListener('pointerdown', (e) => { const i = (e.target as Element).getAttribute('data-i'); if (i === null) return; drag = Number(i); art.setPointerCapture(e.pointerId); });
      art.addEventListener('pointermove', (e) => {
        if (drag < 0 || !view) return;
        const p = at(e), L = Number(view.length);
        const s = p[0] < L * 0.02 ? 0 : p[0] > L * 0.98 ? L : Math.round(p[0] / 50) * 50;
        ring[drag] = [Math.max(0, Math.min(L, s)), Math.max(0, Math.round(p[1] / 50) * 50)];
        drawWall();
      });
      art.addEventListener('pointerup', () => { if (drag >= 0) { drag = -1; patch({ shape: ring }); } });
      art.addEventListener('dblclick', (e) => {
        const i = (e.target as Element).getAttribute('data-i');
        if (i !== null) { if (ring.length > 3) { ring.splice(Number(i), 1); patch({ shape: ring }); } return; }
        const p = at(e);
        let best = 0, bd = Infinity;
        ring.forEach((a, k) => { const b = ring[(k + 1) % ring.length]; const l2 = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 || 1; const u = Math.max(0, Math.min(1, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / l2)); const d = Math.hypot(p[0] - a[0] - u * (b[0] - a[0]), p[1] - a[1] - u * (b[1] - a[1])); if (d < bd) { bd = d; best = k; } });
        ring.splice(best + 1, 0, [Math.round(p[0]), Math.max(0, Math.round(p[1]))]);
        drawWall();
      });

      const rf = section('Roof edges');
      const plan = svg('svg', { class: 'bim-art', role: 'img' }) as SVGSVGElement;
      const shape = selectCtl('Roof shape', [['hip', 'Hipped'], ['gable', 'Gabled'], ['single', 'Single slope'], ['flat', 'Flat']], () => patch({ roof: shape.get(), edges: null, ...(shape.get() !== 'flat' && !Number(slopeNow) ? { slope: 30 } : {}) }));
      const eslope = numberCtl('Slope of the picked edge (degrees)', 30, () => setEdge({ slope: eslope.get() }));
      let edges: Json[] = [];
      let edge = 0;
      let slopeNow = 0;
      const setEdge = (v: Json): void => patch({ edges: edges.map((x, i) => (i === edge ? v : x.gable ? { gable: true } : x.slope !== slopeNow ? { slope: x.slope } : null)) });
      rf.body.append(shape.el, note(t('Click an edge to pick it.')).el, plan as unknown as HTMLElement, eslope.el, buttons(button('Make it a gable', () => setEdge({ gable: true }), 'primary'), button('Make it slope', () => setEdge({ slope: eslope.get() ?? 30 }))));
      const drawRoof = (): void => {
        if (!edges.length) { plan.replaceChildren(); return; }
        const xs = edges.map((e) => Number(e.start[0])), ys = edges.map((e) => Number(e.start[1]));
        const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys), pad = Math.max(x1 - x0, y1 - y0) * 0.08;
        plan.setAttribute('viewBox', `${x0 - pad} ${-y1 - pad} ${x1 - x0 + 2 * pad} ${y1 - y0 + 2 * pad}`);
        plan.replaceChildren(...edges.map((e, i) => svg('line', { class: `bim-art-edge${e.gable ? ' is-gable' : ''}${i === edge ? ' is-on' : ''}`, x1: String(e.start[0]), y1: String(-e.start[1]), x2: String(e.end[0]), y2: String(-e.end[1]), 'data-i': String(i) })));
      };
      plan.addEventListener('click', (e) => { const i = (e.target as Element).getAttribute('data-i'); if (i === null) return; edge = Number(i); eslope.set(Number(edges[edge]?.slope ?? 30)); drawRoof(); });

      const st = section('Stair');
      const sshape = selectCtl('Stair shape', [['straight', 'Straight'], ['l', 'Quarter turn'], ['u', 'Half turn'], ['winder', 'Quarter turn with winders'], ['uwinder', 'Half turn with winders'], ['spiral', 'Spiral']], () => patch({ shape: sshape.get() }));
      const head = numberCtl('Headroom (mm)', 2000);
      const swarn = note('');
      const srule = selectCtl('Check against', [['usual', 'Usual limits']], () => { void change('PATCH', 'project', { stair_rule: srule.get() }).then(() => stairs()); });
      let ruleSig = '';
      const stairs = async (): Promise<void> => {
        const sid = id();
        const v = await req<Json>('GET', docUrl(bim.docId, `building/stairs/${enc(sid)}/check`)).catch(() => null);
        if (!v || v.id !== id()) return;
        const rules = v.rules as string[][], sig = rules.map((x) => x[0]).join();
        if (sig !== ruleSig) { ruleSig = sig; (srule.input as HTMLSelectElement).replaceChildren(...rules.map(([k, n]) => new Option(t(n), k))); }
        srule.set(String(v.rule));
        const bad = v.warnings as string[];
        swarn.set(bad.length ? bad.map((x) => t(x)).join(' ') : fill('Riser {r} mm, going {g} mm: inside the limits.', { r: v.riser, g: v.going }), bad.length > 0);
      };
      st.body.append(swarn.el, srule.el, sshape.el, head.el, buttons(button('Cut the slab above', () => { if (id()) void bim.build('POST', 'stair-opening', { stair: id(), headroom: head.get() ?? 2000 }); }, 'primary'), button('Railings on both sides', () => { if (id()) void bim.build('POST', 'elements/batch', { elements: ['left', 'right'].map((side) => ({ kind: 'railing', host: id(), side })) }); })));

      const dr = section('Door');
      dr.body.append(buttons(button('Flip hinge side', () => patch({ swing: props('swing') === 'right' ? 'left' : 'right' })), button('Flip opening side', () => patch({ side: props('side') === 'right' ? 'left' : 'right' }))));
      const props = (k: string): unknown => ((bim.props?.psets as Json | undefined)?.FormCAD_Parameters as Json | undefined)?.[k];

      body.append(top.root, dr.root, st.root, rf.root, cp.root, we.root, ed.root, mv.root, wl.root, fw.root);
      let seen = '';
      const bring = (): void => {
        const g = body.closest<HTMLElement>('.cv-group'), col = body.closest<HTMLElement>('.cv-dock-column');
        if (!g || !col || !g.offsetParent || col.contains(document.activeElement)) return;
        const a = g.getBoundingClientRect(), b = col.getBoundingClientRect(), need = Math.min(a.height, top.root.offsetHeight + 40);
        if (a.top + need > b.bottom) col.scrollTop += a.top + need - b.bottom;
        else if (a.top < b.top && a.bottom - need < b.top) col.scrollTop -= b.top - a.top;
      };
      const ctl = new Map<string, ReturnType<typeof numberCtl>>();
      let kind = '';
      let art0 = '';
      const load = async (): Promise<void> => {
        const e = row(), key = `${bim.docId}|${id()}|${bim.sum?.rev}`;
        if (!e || key === art0) return;
        art0 = key;
        if (e.kind === 'stair') void stairs();
        if (e.kind === 'wall') { const v = await req<Json>('GET', docUrl(bim.docId, `building/walls/${enc(id())}/profile`)).catch(() => null); if (v && v.id === id()) { view = v; ring = (v.shape as number[][]).map((p) => [...p]); drawWall(); } }
        if (e.kind === 'roof') { const v = await req<Json>('GET', docUrl(bim.docId, `building/roofs/${enc(id())}/edges`)).catch(() => null); if (v) { edges = v.edges as Json[]; edge = Math.min(edge, edges.length - 1); drawRoof(); } }
      };
      const paint = (): void => {
        const e = row();
        const k = String(e?.kind ?? '');
        what.set(e ? `${e.name} · ${e.id}${bim.picked().length > 1 ? ` · ${bim.picked().length} ${t('picked')}` : ''}` : t(bim.pick ? 'This element belongs to a linked model. Its values are under IFC properties.' : 'Pick an element of the building in the view.'));
        for (const n of [type.el, card, own.el, back, mv.root]) setClass(n, 'is-gone', !e);
        if (k !== kind) {
          kind = k;
          ctl.clear();
          slot.replaceChildren(...(FIELDS[k] ?? []).map(([f, label]) => { const c = numberCtl(label, 0, () => { const v = c.get(); if (v !== null) patch({ [f]: v }); }); ctl.set(f, c); return c.el; }));
        }
        fillTypes(type.input as HTMLSelectElement, k || '-', 'No type');
        type.set(String(e?.type ?? ''));
        own.set(((e?.own ?? []) as string[]).join(', ') || t('none'));
        for (const [f, c] of ctl) { const v = props(f); setClass(c.el, 'is-gone', v === undefined && !['offset', 'waist'].includes(f)); if (document.activeElement !== c.input) c.set(v === undefined ? 0 : Math.round(Number(v) * 100) / 100); }
        slopeNow = Number(props('slope') ?? 0);
        shape.set(String(props('roof') ?? 'hip'));
        sshape.set(String(props('shape') ?? 'straight'));
        const straight = k === 'curtain' || (k === 'wall' && !Number(e?.bulge));
        setClass(we.root, 'is-gone', k !== 'wall' && k !== 'curtain');
        for (const c of [long, grows]) setClass(c.el, 'is-gone', !straight);
        if (document.activeElement !== long.input) long.set(Math.round(Number(e?.length_m ?? 0) * 1000));
        setClass(fw.root, 'is-gone', !!k && k !== 'wall' && k !== 'curtain');
        setClass(ed.root, 'is-gone', !['slab', 'roof', 'ceiling'].includes(k));
        const ties = e?.ties as Json | undefined;
        tied.set(ties ? fill('{n} of {m} edges follow walls.', { n: ties.tied, m: ties.edges }) : t('The edges were drawn by hand and stay where they are.'));
        eside.set(String(ties?.side ?? ''));
        if (document.activeElement !== eover.input) eover.set(Number(ties?.overhang ?? 0));
        for (const c of [eside, eover]) setClass(c.el, 'is-gone', !ties);
        if (k === 'curtain') showPanel();
        for (const [s, on] of [[cp, 'curtain'], [wl, 'wall'], [rf, 'roof'], [st, 'stair'], [dr, 'door']] as const) setClass(s.root, 'is-gone', k !== on);
        void load();
        void loadFacts();
        if (k && seen !== id()) bring();
        seen = k ? id() : '';
      };
      bim.onChange(paint);
      bim.onPick(paint);
      paint();
      return { show: paint };
    },
  };
}
