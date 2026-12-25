import type { DockPanel } from '../ui/dock';
import { el, patchList, q, setClass, setHidden, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { docStore } from '../ui/doc-store';
import { button, buttons, checkCtl } from '../u8/ui';
import { view3d } from '../view3d/mount';
import { cam, frac, labelOf } from './cam-store';
import { fieldForm } from './fields';
import type { Wcs } from './toolpath-layer';
import { b64f32, b64u8, camUrl, docCam, docUrl, fillSelect, fixed, guard, progressBar, reportBox, req, secs, section, text, type Json } from './kit';
import type { SimLayer } from './sim-layer';

export const simView: { layer: SimLayer | null } = { layer: null };

interface Collision { op?: string; name?: string; move?: number; kind: string; at: number[]; abc?: number[] | null; distance_mm?: number }
interface SimResult {
  mode: 'dexel' | 'voxel'; stock_volume_mm3?: number; removed_mm3?: number; final_volume_mm3?: number; min_distance_mm?: number | null;
  gouge?: { cells: number; max_depth_mm: number; area_mm2: number; first?: number[][] };
  collisions?: Collision[]; closest?: { holder_mm?: number; tool_mm?: number }; time_s?: number; time_simple_s?: number;
  per_op?: Array<{ op: string; removed_mm3: number; time_s: number; min_distance_mm?: number }>; grid?: { nx: number; ny: number; cell: number; origin: number[] }; snapshots?: number; warnings?: string[];
}
interface Snap { nx?: number; ny?: number; cell?: number; origin?: number[]; top?: string; bottom?: string; gouge?: string; mode?: string; points?: string; count?: number }
interface Pose { tip: number[] | null; axis: number[]; profile?: number[][]; holder?: number[][]; abc?: number[] | null; move?: number; op: number }

const KIND_TEXT: Record<string, string> = { holder_stock: 'Holder hits stock', holder_fixture: 'Holder hits fixture', shank_stock: 'Shank hits stock', shank_fixture: 'Shank hits fixture', tool_fixture: 'Tool hits fixture', holder_table: 'Holder hits table', tool_table: 'Tool hits table', axis_limit: 'Past an axis limit', travel: 'Out of travel', rapid_in_stock: 'Rapid in stock', flute_length: 'Past the flute length' };

export const simState: { job: string; result: SimResult | null; frame: number; frames: number; playing: boolean; setup: string; machine: string } = { job: '', result: null, frame: 0, frames: 0, playing: false, setup: '', machine: '' };
let lastAc = { a: 0, c: 0 };
interface Kept { job: string; result: SimResult; frame: number; frames: number; setup: string; machine: string; place: Wcs | null; snaps: Map<number, Snap>; poses: Map<number, Pose> }
const KEEP = 6;
const kept = new Map<string, Kept>();

export function simPanel(): DockPanel {
  return {
    id: 'camsim', label: 'Simulation', icon: 'cam', order: 42,
    build(body) {
      body.classList.add('u8-panel', 'xw-panel');
      const note = el('<p class="u8-note"></p>');
      setText(note, t('Open a part or assembly and make toolpaths to simulate them.'));
      const live = el('<div class="u8-live cm-live"></div>');
      body.append(note, live);
      const paintShell = (): void => { const on = !!docStore.current(); setHidden(note, on); setHidden(live, !on); };

      const sRun = section('Simulation');
      const setupRow = el('<label class="cv-field"><span></span><select class="cv-input"></select></label>');
      setText(q(setupRow, 'span'), t('Setup'));
      const setupSel = q<HTMLSelectElement>(setupRow, 'select');
      setupSel.addEventListener('change', () => { cam.select(setupSel.value, ''); });
      const machineRow = el('<label class="cv-field"><span></span><select class="cv-input"></select></label>');
      setText(q(machineRow, 'span'), t('Machine model'));
      const machineSel = q<HTMLSelectElement>(machineRow, 'select');
      const opts = fieldForm([
        { name: 'cell', type: 'number', label: 'Grid cell (0 is automatic)', unit: 'mm', min: 0, max: 50 },
        { name: 'tolerance', type: 'number', label: 'Tolerance', unit: 'mm', min: 0.0001, max: 5 },
        { name: 'gouge_tolerance', type: 'number', label: 'Gouge tolerance', unit: 'mm', min: 0, max: 5 },
        { name: 'snapshots', type: 'int', label: 'Snapshots', min: 2, max: 200 },
      ], () => undefined);
      opts.set({ cell: 0, tolerance: 0.01, gouge_tolerance: 0.01, snapshots: 40 });
      const bar = progressBar();
      const report = reportBox(7);
      sRun.body.append(setupRow, machineRow, opts.el, buttons(button('Run simulation', () => { void run(); }, 'primary')), bar.el, report.el);

      const sIssues = section('Collisions and gouges');
      const issues = el('<div class="u8-list cm-list" role="listbox" aria-label="Collisions"></div>');
      const issuesEmpty = el('<p class="u8-note cm-empty"></p>');
      setText(issuesEmpty, t('Nothing to show until a simulation has run.'));
      sIssues.body.append(issues, issuesEmpty);

      const sPlay = section('Player');
      const slider = el<HTMLInputElement>('<input class="cm-slider" type="range" min="0" max="1" value="0" aria-label="Simulation position">');
      const out = el('<output class="cm-out"></output>');
      setText(out, '0 / 0');
      const row = el('<div class="cm-sliderrow"><span class="cm-sl-label"></span></div>');
      setText(q(row, '.cm-sl-label'), t('Step'));
      row.append(slider, out);
      const playBtn = button('Play', () => toggle());
      playBtn.classList.add('cm-playbtn');
      const showStock = checkCtl('Show the stock', true, () => { simView.layer?.setShown(showStock.get()); });
      const hideModel = checkCtl('Hide the model', false, () => { view3d()?.vp?.setBodiesHidden(hideModel.get()); });
      const showMachine = checkCtl('Show the machine table and head', true, () => { simView.layer?.setMachineShown(showMachine.get()); });
      const joints = el('<p class="u8-note cm-joints"></p>');
      setText(joints, '-');
      sPlay.body.append(row, buttons(button('Start', () => { void go(0); }), button('Back', () => { void go(simState.frame - 1); }), playBtn, button('Next', () => { void go(simState.frame + 1); }), button('End', () => { void go(simState.frames); })), showStock.el, hideModel.el, showMachine.el, joints);

      live.append(sRun.root, sIssues.root, sPlay.root);

      let snaps = new Map<number, Snap>();
      let poses = new Map<number, Pose>();
      let place: Wcs | null = null;
      let timer = 0;
      let seq = 0;
      let mine = docStore.activeId;

      const jobBase = (): string => docUrl(mine ?? '', `cam/simulate/${encodeURIComponent(simState.job)}`);

      function turn(): void {
        const next = docStore.activeId;
        if (next === mine) return;
        stop();
        seq++;
        if (mine && simState.result) {
          kept.delete(mine);
          kept.set(mine, { job: simState.job, result: simState.result, frame: simState.frame, frames: simState.frames, setup: simState.setup, machine: simState.machine, place, snaps, poses });
          while (kept.size > KEEP) kept.delete(kept.keys().next().value as string);
        }
        mine = next;
        const back = next ? kept.get(next) : undefined;
        Object.assign(simState, back ? { job: back.job, result: back.result, frame: back.frame, frames: back.frames, setup: back.setup, machine: back.machine } : { job: '', result: null, frame: 0, frames: 0, setup: '', machine: '' });
        snaps = back?.snaps ?? new Map();
        poses = back?.poses ?? new Map();
        place = back?.place ?? null;
        lastAc = { a: 0, c: 0 };
        simView.layer?.reset();
        bar.set(0, '', false);
        slider.max = String(Math.max(1, simState.frames));
        slider.value = String(simState.frame);
        setText(out, `${simState.frame} / ${simState.frames}`);
        setText(joints, '-');
        if (back) { paintReport(back.result); void go(back.frame).then(() => { if (mine === next && !showStock.get()) simView.layer?.setShown(false); }); } else report.set([], false);
        paintIssues(simState.result);
      }

      async function run(): Promise<void> {
        const s = cam.setup();
        if (!s) { toast(t('Add a setup and make toolpaths first.'), 'info'); return; }
        stop();
        snaps.clear(); poses.clear();
        const o = opts.read();
        const body: Json = { setup: s.id, ops: [], cell: o.cell ?? 0, tolerance: o.tolerance ?? 0.01, gouge_tolerance: o.gouge_tolerance ?? 0.01, snapshots: o.snapshots ?? 40 };
        if (machineSel.value && s.machine === 'mill5') body.machine = machineSel.value;
        turn();
        const home = docStore.activeId;
        const wcs = cam.wcsOf(s.id);
        const first = await guard(() => req<Json>('POST', docCam('/simulate'), body));
        if (!first || !home) return;
        const job = String(first.job ?? '');
        const machine = body.machine ? String(body.machine) : '';
        const base = docUrl(home, `cam/simulate/${encodeURIComponent(job)}`);
        const here = (): boolean => mine === home;
        if (here()) {
          Object.assign(simState, { job, result: null, frame: 0, frames: 0, setup: s.id, machine });
          place = wcs;
          lastAc = { a: 0, c: 0 };
          simView.layer?.reset();
        }
        bar.onCancel(() => { void req('POST', `${base}/cancel`).catch(() => undefined); });
        if (here()) bar.set(0, `${t('Simulating')} · 0 %`, true);
        let res: Json | null = null;
        for (let i = 0; i < 12000; i++) {
          res = await req<Json>('GET', base).catch(() => null);
          if (!res) break;
          const f = frac(res.progress as number);
          if (here()) bar.set(f, `${String(res.phase ?? t('Simulating'))} · ${Math.round(f * 100)} %`, true);
          if (!['running', 'queued'].includes(String(res.state))) break;
          await new Promise((r) => setTimeout(r, 250));
        }
        if (!here()) {
          const r = res?.state === 'done' ? res.result as SimResult : null;
          if (r) kept.set(home, { job, result: r, frame: 0, frames: Number(r.snapshots ?? 0), setup: s.id, machine, place: wcs, snaps: new Map(), poses: new Map() });
          return;
        }
        if (simState.job !== job) Object.assign(simState, { job, result: null, frame: 0, setup: s.id, machine });
        place = wcs;
        bar.set(1, '', false);
        if (!res) { toast(t('The simulation answer was lost.'), 'error'); return; }
        if (res.state !== 'done') { report.set([`${t('Simulation')} ${String(res.state)}`, String(res.error ?? res.message ?? '')], res.state === 'failed'); return; }
        const r = res.result as SimResult;
        simState.result = r;
        simState.frames = Number(r.snapshots ?? 0);
        slider.max = String(Math.max(1, simState.frames));
        paintReport(r);
        paintIssues(r);
        await go(0);
      }

      function paintReport(r: SimResult): void {
        const g = r.gouge;
        const c = r.collisions ?? [];
        report.set([
          `${t('Removed')} ${fixed(r.removed_mm3, 5)} mm3 ${t('of')} ${fixed(r.stock_volume_mm3, 5)} mm3`,
          `${t('Closest to the model')} ${fixed(r.min_distance_mm, 4)} mm`,
          g ? `${t('Gouges')}: ${g.cells} ${t('cells')}, ${t('deepest')} ${fixed(g.max_depth_mm, 3)} mm, ${fixed(g.area_mm2, 4)} mm2` : `${t('Gouges')}: -`,
          `${t('Collisions')}: ${c.length}`,
          r.closest ? `${t('Holder clearance')} ${fixed(r.closest.holder_mm, 3)} mm, ${t('tool')} ${fixed(r.closest.tool_mm, 3)} mm` : '',
          `${t('Machining time')} ${secs(r.time_s)}`,
          ...(r.warnings ?? []).slice(0, 1),
        ].slice(0, 7), (g?.cells ?? 0) > 0 || c.length > 0);
      }

      function paintIssues(r: SimResult | null): void {
        const rows: Array<{ key: string; label: string; sub: string; at: number[]; abc?: number[] | null }> = [];
        const g = r?.gouge;
        if (g && g.cells > 0) (g.first ?? []).slice(0, 20).forEach((p, i) => rows.push({ key: `g${i} ${p.join(' ')}`, label: t('Gouge'), sub: `${fixed(p[0], 3)} ${fixed(p[1], 3)} ${fixed(p[2], 3)}`, at: p }));
        (r?.collisions ?? []).slice(0, 60).forEach((c, i) => rows.push({ key: `c${i} ${c.at.join(' ')}`, label: t(KIND_TEXT[c.kind] ?? c.kind), sub: [c.name ?? c.op, c.move ? `${t('move')} ${c.move}` : ''].filter(Boolean).join(' · '), at: c.at, abc: c.abc }));
        setHidden(issuesEmpty, rows.length > 0 || !!r);
        if (r && !rows.length) setText(issuesEmpty, t('No gouges and no collisions.'));
        setHidden(issuesEmpty, rows.length > 0);
        patchList(issues, rows, {
          key: (x) => x.key,
          create: (x) => {
            const rr = el('<div class="u8-row cm-row-i" role="option"><span class="u8-row-sub"></span><span class="u8-row-name"></span></div>');
            rr.addEventListener('click', () => { simView.layer?.poseTool(x.at, null); });
            return rr;
          },
          update: (rr, x) => { setText(q(rr, '.u8-row-sub'), x.key.startsWith('g') ? 'G' : 'C'); setText(q(rr, '.u8-row-name'), `${x.label} · ${x.sub}`); },
        });
      }

      async function snap(n: number): Promise<Snap | null> {
        const from = snaps;
        const have = from.get(n);
        if (have) return have;
        const s = await req<Snap>('GET', `${jobBase()}/snapshot/${n}`).catch(() => null);
        if (s) from.set(n, s);
        return s;
      }

      async function pose(n: number): Promise<Pose | null> {
        const from = poses;
        const have = from.get(n);
        if (have) return have;
        const p = await req<Pose>('GET', `${jobBase()}/tool/${n}`).catch(() => null);
        if (p) from.set(n, p);
        return p;
      }

      const shapes = new Map<string, { radius: number; thickness: number; headR: number; headL: number }>();

      async function loadMachine(layer: SimLayer, id: string, s: Snap): Promise<void> {
        let shape = shapes.get(id);
        if (!shape) {
          const rec = await req<{ table?: { radius?: number; thickness?: number }; head?: { radius?: number; length?: number } }>('GET', camUrl(`/machines/${encodeURIComponent(id)}`)).catch(() => null);
          shape = { radius: rec?.table?.radius ?? 150, thickness: rec?.table?.thickness ?? 40, headR: rec?.head?.radius ?? 60, headL: rec?.head?.length ?? 120 };
          shapes.set(id, shape);
        }
        let low = Infinity;
        if (s.points) { const xyz = b64f32(s.points); for (let i = 2; i < xyz.length; i += 3) if (xyz[i] < low) low = xyz[i]; }
        else if (s.bottom) { for (const v of b64f32(s.bottom)) if (Number.isFinite(v) && v < low) low = v; }
        layer.setMachine(id, shape, Number.isFinite(low) ? low : 0);
        layer.setMachineShown(showMachine.get());
      }

      async function jointText(p: Pose, my: number): Promise<void> {
        const r = await req<{ solutions: Array<{ x: number; y: number; z: number; a: number; c: number; ok?: boolean; reason?: string }> }>('POST', camUrl(`/machines/${encodeURIComponent(simState.machine)}/solve`), { points: [{ p: p.tip, k: p.axis }], previous: lastAc }).catch(() => null);
        const sol = r?.solutions?.[0];
        if (!sol || my !== seq) return;
        if (sol.ok === false) { setText(joints, sol.reason ?? '-'); return; }
        lastAc = { a: sol.a, c: sol.c };
        setText(joints, `A ${fixed(sol.a, 2)}  C ${fixed(sol.c, 2)}  X ${fixed(sol.x, 2)}  Y ${fixed(sol.y, 2)}  Z ${fixed(sol.z, 2)}`);
      }

      async function go(n: number): Promise<void> {
        const layer = simView.layer;
        if (!layer || !simState.job) return;
        const k = Math.max(0, Math.min(simState.frames, n));
        const my = ++seq;
        const [s, p] = await Promise.all([snap(k), pose(k)]);
        if (my !== seq || !s) return;
        const s0 = k === 0 ? s : snaps.get(0) ?? s;
        const wcs = place;
        if (s.mode === 'voxel' || s.points) {
          layer.showVoxels(b64f32(s.points ?? ''), wcs);
        } else if (s.nx && s.ny && s.cell && s.origin) {
          const top = b64f32(s.top ?? '');
          const g = { nx: s.nx, ny: s.ny, cell: s.cell, origin: s.origin };
          if (!layer.ready || layer.info?.nx !== g.nx || layer.info?.ny !== g.ny) {
            const t0 = b64f32(s0.top ?? s.top ?? '');
            const b0 = b64f32(s0.bottom ?? '');
            let hi = -Infinity, lo = Infinity;
            for (const v of t0) if (Number.isFinite(v)) { hi = Math.max(hi, v); lo = Math.min(lo, v); }
            for (const v of b0) if (Number.isFinite(v)) lo = Math.min(lo, v);
            for (const v of top) if (Number.isFinite(v)) lo = Math.min(lo, v);
            layer.build(g, wcs, [Number.isFinite(lo) ? lo : 0, Number.isFinite(hi) ? hi : 1]);
          }
          const mask = s.gouge ? b64u8(s.gouge) : null;
          layer.show(top, mask && mask.length ? mask : null);
        }
        if (p && Array.isArray(p.tip) && p.tip.length === 3) {
          if (p.profile && (!layer.hasTool || layer.toolOp !== p.op)) { layer.setTool(p.profile, p.holder ?? null); layer.toolOp = p.op; }
          layer.poseTool(p.tip, p.axis);
          if (simState.machine) {
            if (layer.machineId !== simState.machine) await loadMachine(layer, simState.machine, s);
            layer.poseMachine(p.tip, p.axis, p.holder?.[0]?.[1] ?? p.profile?.[p.profile.length - 1]?.[1] ?? 0);
            void jointText(p, my);
          }
        }
        simState.frame = k;
        slider.value = String(k);
        setText(out, `${k} / ${simState.frames}`);
      }

      function stop(): void { if (timer) { clearInterval(timer); timer = 0; } simState.playing = false; setText(playBtn, t('Play')); }

      function toggle(): void {
        if (timer) { stop(); return; }
        if (!simState.job) return;
        simState.playing = true;
        setText(playBtn, t('Pause'));
        if (simState.frame >= simState.frames) void go(0);
        timer = window.setInterval(() => {
          if (simState.frame >= simState.frames) { stop(); return; }
          void go(simState.frame + 1);
        }, 160);
      }

      slider.addEventListener('input', () => { stop(); void go(Number(slider.value)); });

      const paint = (): void => {
        paintShell();
        fillSelect(setupSel, cam.setups.map((s) => [s.id, labelOf(s)] as [string, string]));
        if (cam.setupId && setupSel.value !== cam.setupId && document.activeElement !== setupSel) setupSel.value = cam.setupId;
        fillSelect(machineSel, cam.machines.map((m) => [m.id, m.name] as [string, string]));
        const five = cam.setup()?.machine === 'mill5';
        setClass(machineRow, 'is-off', !five);
      };
      cam.onChange(paint);
      docStore.onChange(() => { paintShell(); turn(); });
      paintShell();
      paint();
      paintIssues(null);
      void text;
    },
  };
}
