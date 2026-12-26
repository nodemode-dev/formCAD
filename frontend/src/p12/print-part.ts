import '../styles/print.css';
import { api } from '../io/api';
import { events } from '../io/events';
import { docStore } from '../ui/doc-store';
import { el, patchList, q, setChecked, setClass, setHidden, setText, setValue } from '../ui/dom';
import { pickPath } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { buffer } from '../u8/net';
import { button, buttons, checkCtl, numberCtl, section, selectCtl } from '../u8/ui';
import { view3d } from '../view3d/mount';
import { docAdd, guard, mini, req, text } from './kit';
import { parseLook, type PrintLayer, type PrintReport } from './print-layer';

export const printView: { layer: PrintLayer | null } = { layer: null };

interface PlateLike { id: string; name: string; profile: string; bed: number[]; items: Array<{ body: number; name?: string; state?: string }> }
interface Host { plate(): PlateLike | undefined; height(): number; refresh(): Promise<void>; onChange(fn: () => void): void }
interface Setup { play: { parts: number; thread: number }; slicer: { program: string; found: string[]; name: string; ready: boolean } }

const BEDS: ReadonlyArray<readonly [string, string]> = [['', 'Own size'], ['120 120 120', '120 x 120 x 120 mm'], ['180 180 180', '180 x 180 x 180 mm'], ['220 220 250', '220 x 220 x 250 mm'], ['235 235 250', '235 x 235 x 250 mm'], ['250 210 220', '250 x 210 x 220 mm'], ['256 256 256', '256 x 256 x 256 mm'], ['300 300 400', '300 x 300 x 400 mm'], ['350 350 350', '350 x 350 x 350 mm']];
const KINDS: ReadonlyArray<readonly [number, string]> = [[2, 'Needs support'], [3, 'Thin wall'], [1, 'On the bed'], [0, 'Prints well']];
const MAKE: ReadonlyArray<readonly [string, string]> = [['pair', 'Screw and nut'], ['hex_screw', 'Hex screw'], ['socket_screw', 'Socket head screw'], ['nut', 'Nut'], ['rod', 'Threaded rod'], ['hole', 'Threaded hole in a part']];

export async function runPrint(command: string, args?: Record<string, unknown>): Promise<boolean> {
  const id = docStore.activeId;
  if (!id) return false;
  const r = await guard(() => api.runCommand(id, command, args));
  if (r?.error) { toast(r.error, 'error'); return false; }
  return !!r;
}

export function printSections(host: Host): HTMLElement[] {
  const main = section('Ready to print');
  const bed = selectCtl('Printer bed', BEDS, () => { void setBed(); });
  const parts = el('<div class="u8-list pv-parts" role="list"></div>');
  const empty = el('<p class="u8-note cm-empty"></p>');
  setText(empty, t('Prepare the plate takes in every visible part, turns it to its best side and arranges the bed.'));
  const hold = el('<div class="pv-hold"></div>');
  hold.append(parts, empty);
  const show = checkCtl('Show the print view', false, () => { void toggle(show.get()); });
  const wall = numberCtl('Thinnest wall (mm)', 0.9, () => { void look(); });
  const legend = el('<div class="pv-legend"></div>');
  const swatches = KINDS.map(([kind, label]) => {
    const chip = el('<span class="cm-chip"><i class="cm-sw"></i><span></span></span>');
    setText(q(chip, 'span'), t(label));
    legend.appendChild(chip);
    return { kind, sw: q(chip, '.cm-sw') };
  });
  const numbers = el('<div class="pv-numbers"></div>');
  const outs = ['Hangs over', 'Support', 'Thinnest wall measured'].map((label) => {
    const a = el('<span></span>');
    const b = el('<output>-</output>');
    setText(a, t(label));
    numbers.append(a, b);
    return b;
  });
  const advice = el('<div class="pv-advice" role="status" aria-live="polite" tabindex="0"></div>');
  const slicerLine = el('<p class="u8-note pv-slicer"></p>');
  main.body.append(
    bed.el, hold,
    buttons(button('Prepare the plate', () => { void prepare(); }, 'primary'), button('Best position', () => { void step('printplace'); }), button('Take in visible parts', () => { void step('printfill'); })),
    show.el, legend, wall.el, numbers, advice,
    buttons(button('Send to slicer', () => { void send(); }, 'primary'), button('Save 3MF...', () => { void save(); }), button('Choose slicer...', () => { void choose(); })), slicerLine,
  );

  const gaps = section('Threads and gaps');
  const make = selectCtl('Make', MAKE);
  const size = el<HTMLInputElement>('<input class="cv-input" type="text" spellcheck="false" autocomplete="off" value="M8">');
  const sizeRow = el('<label class="cv-field"><span></span></label>');
  setText(q(sizeRow, 'span'), t('Size (M8, M10x1)'));
  sizeRow.appendChild(size);
  size.addEventListener('keydown', (e) => e.stopPropagation());
  const length = numberCtl('Length (mm)', 20);
  const mate = selectCtl('Goes with', [['printed', 'A printed part'], ['metal', 'A metal part']]);
  const gThread = numberCtl('Gap on each side, screw and nut (mm)', 0.2, () => { void play(); });
  const gParts = numberCtl('Gap on each side, parts (mm)', 0.2, () => { void play(); });
  gaps.body.append(make.el, sizeRow, length.el, mate.el, gThread.el, buttons(button('Make it', () => { void thread(); }, 'primary')), gParts.el,
    buttons(button('Fit with a gap', () => { void runPrint('printfit'); }), button('Measure a gap', () => { void runPrint('printgap'); })));

  let on = false;
  let report: PrintReport | null = null;
  let looking = false;
  let stale = false;
  let timer = 0;
  let seen = docStore.activeId ?? '';
  const layer = (): PrintLayer | null => printView.layer;
  const url = (tail: string): string => docAdd(`/plates/${encodeURIComponent(host.plate()?.id ?? '')}${tail}`);

  function paintReport(): void {
    setText(outs[0], report ? `${report.overhang_area_mm2.toFixed(0)} mm²` : '-');
    setText(outs[1], report ? `${(report.support_volume_mm3 / 1000).toFixed(1)} cm³` : '-');
    const thin = report?.items.map((r) => r.thinnest_mm).filter((v): v is number => v !== null) ?? [];
    setText(outs[2], !report ? '-' : thin.length ? `${Math.min(...thin).toFixed(2)} mm` : report.items.every((r) => r.closed) ? t('thick everywhere') : '-');
    const lines = report ? (report.advice.length ? report.advice : [t('Nothing stands in the way of printing this plate.')]) : [t('Show the print view to check the parts.')];
    patchList(advice, lines.map((line, i) => ({ line, i })), { key: (r) => String(r.i), create: () => el('<div></div>'), update: (n, r) => setText(n, r.line) });
    for (const s of swatches) { const c = layer()?.colorOf(s.kind) ?? ''; if (c && s.sw.style.background !== c) s.sw.style.background = c; }
    paintParts();
  }

  function paintParts(): void {
    const p = host.plate();
    const count = new Map<number, number>();
    for (const it of p?.items ?? []) count.set(it.body, (count.get(it.body) ?? 0) + 1);
    const rows = [...count].map(([body, n]) => ({ body, n, name: p?.items.find((it) => it.body === body)?.name || `#${body}`, big: report?.plate === p?.id && report?.items.some((r) => r.body === body && !r.fits) === true }));
    setHidden(empty, rows.length > 0);
    patchList(parts, rows, {
      key: (r) => String(r.body),
      create: (r) => {
        const row = el('<div class="u8-row pv-row" role="listitem"><span class="u8-row-name"></span></div>');
        const n = el<HTMLInputElement>('<input class="cv-input u8-num pv-count" type="text" inputmode="numeric" autocomplete="off">');
        n.setAttribute('aria-label', t('Copies'));
        n.title = t('Copies');
        n.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') n.blur(); });
        n.addEventListener('change', () => { void copies(r.body, n); });
        row.append(n, mini(t('Split'), 'Cut the part into pieces that fit the bed', () => { void step('printsplit', { body: r.body }); }));
        return row;
      },
      update: (row, r) => {
        const name = q(row, '.u8-row-name');
        setText(name, r.name);
        name.title = r.name;
        setValue(q<HTMLInputElement>(row, '.pv-count'), String(r.n));
        setClass(q(row, '.u8-mini'), 'is-away', !r.big);
      },
    });
  }

  async function copies(body: number, input: HTMLInputElement): Promise<void> {
    const n = Number(input.value);
    if (!Number.isInteger(n) || n < 1) { paintParts(); return; }
    await step('printcopies', { body, count: n });
    paintParts();
  }

  async function step(command: string, args: Record<string, unknown> = {}): Promise<void> {
    const p = host.plate();
    if (await runPrint(command, p ? { ...args, plate: p.id } : args)) { await host.refresh(); if (on) await look(); }
  }

  async function prepare(): Promise<void> {
    const p = host.plate();
    if (!(await runPrint('printfill', p ? { plate: p.id } : {}))) return;
    await host.refresh();
    const now = host.plate();
    if (now?.items.length && !(await runPrint('printplace', { plate: now.id }))) return;
    await host.refresh();
    if (on) await look(); else await toggle(true);
  }

  async function look(): Promise<void> {
    if (!on) return;
    if (looking) { stale = true; return; }
    looking = true;
    try {
      do {
        stale = false;
        const id = docStore.activeId;
        const l = layer();
        if (!host.plate()?.items.length || !l) { l?.clear(); report = null; paintReport(); view3d()?.vp?.setBodiesHidden(false); return; }
        const before = l.bounds();
        const buf = await buffer(url(`/look?wall=${encodeURIComponent(String(wall.get() ?? 0))}`));
        if (!on || id !== docStore.activeId) return;
        if (!buf) return;
        const got = parseLook(buf);
        report = got.report;
        l.load(got);
        view3d()?.vp?.setBodiesHidden(true);
        if (l.beyond(before)) view3d()?.vp?.zoomExtents(true);
        paintReport();
      } while (stale);
    } catch (e) {
      toast(text(e), 'error');
    } finally { looking = false; }
  }

  async function toggle(next: boolean): Promise<void> {
    on = next;
    setChecked(show.input as HTMLInputElement, next);
    if (!next) { layer()?.setShown(false); view3d()?.vp?.setBodiesHidden(false); view3d()?.vp?.zoomExtents(false); return; }
    await view3d()?.with3d(() => undefined);
    await look();
  }

  async function setBed(): Promise<void> {
    const p = host.plate();
    const v = bed.get().split(' ').map(Number);
    if (v.length !== 3) return;
    if (!p) { toast(t('Prepare the plate first.'), 'info'); return; }
    await guard(() => req('PATCH', url(''), { bed: [v[0], v[1]] }));
    await guard(() => req('PATCH', docAdd(`/profiles/${encodeURIComponent(p.profile)}`), { settings: { bed: [v[0], v[1]], max_height: v[2] } }));
    await guard(() => req('POST', url('/arrange'), {}));
    await host.refresh();
    await look();
  }

  function paintSetup(s: Setup | null): void {
    if (!s) return;
    if (document.activeElement !== gThread.input) gThread.set(s.play.thread);
    if (document.activeElement !== gParts.input) gParts.set(s.play.parts);
    setText(slicerLine, s.slicer.name ? `${t('Opens in')} ${s.slicer.name}` : s.slicer.ready ? t('Opens in the program this computer uses for 3MF files.') : t('No program here opens 3MF files. Choose your slicer.'));
  }

  const setup = async (): Promise<void> => { if (docStore.activeId) paintSetup(await req<Setup>('GET', docAdd('/setup')).catch(() => null)); };

  async function play(): Promise<void> {
    const a = gParts.get(), b = gThread.get();
    if (a === null || b === null) { await setup(); return; }
    await runPrint('printplay', { parts: a, thread: b });
    await setup();
  }

  async function thread(): Promise<void> {
    const kind = make.get();
    if (kind === 'hole') {
      const id = docStore.activeId;
      if (id && await runPrint('printthread')) await guard(() => api.sendInput(id, 'Hole'));
      return;
    }
    if (await runPrint('printthread', { kind, size: size.value.trim(), length: length.get() ?? 20, gap: gThread.get(), mate: mate.get() })) await view3d()?.with3d((vp) => vp.zoomExtents(false));
  }

  async function send(): Promise<void> {
    if (!host.plate()?.items.length) { toast(t('Prepare the plate first.'), 'info'); return; }
    const r = await guard(() => req<{ path: string; program: string; warnings: string[] }>('POST', url('/send'), {}));
    if (r) toast(r.warnings[0] ?? (r.program ? `${t('Opened in')} ${r.program}` : t('The plate was opened in your slicer.')), r.warnings.length ? 'error' : 'info');
  }

  async function save(): Promise<void> {
    const p = host.plate();
    if (!p?.items.length) { toast(t('Prepare the plate first.'), 'info'); return; }
    const path = await pickPath('save', 'Export', 'plate.3mf', [{ name: '3MF', extensions: ['3mf'] }], 'Export');
    if (!path) return;
    const r = await guard(() => req<{ path: string; warnings?: string[] }>('POST', url('/export'), { kind: '3mf', path }));
    if (r) toast(r.warnings?.[0] ?? `${t('Wrote')} ${r.path}`, r.warnings?.length ? 'error' : 'info');
  }

  async function choose(): Promise<void> {
    const path = await pickPath('open', 'Choose your slicer', '', [{ name: 'Programs', extensions: ['*'] }], 'Choose');
    if (path && await guard(() => req('POST', docAdd('/slicer'), { program: path }))) await setup();
  }

  host.onChange(() => {
    const p = host.plate();
    const key = p ? `${p.bed[0]} ${p.bed[1]} ${host.height()}` : '';
    if (document.activeElement !== bed.input) bed.set(BEDS.some((b) => b[0] === key) ? key : '');
    paintParts();
    if (seen !== docStore.activeId) {
      seen = docStore.activeId ?? '';
      if (on) { layer()?.clear(); on = false; setChecked(show.input as HTMLInputElement, false); view3d()?.vp?.setBodiesHidden(false); }
      report = null;
      paintReport();
      void setup();
    } else if (on && !report && !looking && p?.items.length) void look();
  });
  events.on('doc', (e) => {
    if (!on || e.id !== docStore.activeId || timer) return;
    timer = window.setTimeout(() => { timer = 0; void look(); }, 400);
  });
  paintReport();
  void setup();
  return [main.root, gaps.root];
}
