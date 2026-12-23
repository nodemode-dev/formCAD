import { el, q, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, keyedList, note, numberCtl, readout, section, selectCtl, textField } from './kit';
import { bim, type Json } from './store';
import { choices } from './systems-parts';

const enc = encodeURIComponent;
const three = (v: unknown): string => ((v ?? []) as number[]).map((c) => (Math.round(c * 1000) / 1000).toString()).join(', ');

export function linksPart(selected: () => string): { roots: HTMLElement[]; paint(): void } {
  let info: Json | null = null;
  let sig = '';
  let seq = 0;
  const link = (): Json | undefined => ((info?.links ?? []) as Json[]).find((x) => x.id === selected());

  const sv = section('Shared coordinates and true north');
  const E = numberCtl('Easting of the project origin (m)', 0), N = numberCtl('Northing of the project origin (m)', 0), H = numberCtl('Height of the project origin (m)', 0), turn = numberCtl('Turn from project north to true north (deg)', 0);
  const crs = textField('Coordinate system (EPSG code)', '');
  const save = (): void => void bim.call('POST', 'survey', { E: E.get() ?? 0, N: N.get() ?? 0, H: H.get() ?? 0, turn: turn.get() ?? 0, crs: crs.get() });
  for (const c of [E, N, H, turn]) c.input.addEventListener('change', save);
  crs.input.addEventListener('change', save);
  const posn = selectCtl('Saved position', [['', 'None saved']]);
  const pname = textField('Position name', '');
  const ask = textField('Point (x, y, z in mm)', '0, 0, 0');
  const got = readout('In shared coordinates (m)');
  const back = (): void => {
    const p = ask.get().split(',').map((x) => Number(x.trim()));
    if (p.some((x) => !Number.isFinite(x))) return;
    void bim.call<Json>('POST', 'coordinates', { point: [p[0] ?? 0, p[1] ?? 0, p[2] ?? 0] }).then((r) => { if (r) got.set(three(r.shared)); });
  };
  ask.input.addEventListener('change', back);
  sv.body.append(E.el, N.el, H.el, turn.el, crs.el, buttons(button('Take over from the selected model', () => { if (selected()) void bim.call('POST', 'survey', { from: selected() }); }, 'primary')), ask.el, got.el, posn.el, pname.el, buttons(
    button('Save this position', () => { if (pname.get()) void bim.call('POST', `positions/${enc(pname.get())}`, {}); }), button('Use it', () => { if (posn.get()) void bim.call('POST', `positions/${enc(posn.get())}`, { use: true }); }), button('Forget it', () => { if (posn.get()) void bim.call('POST', `positions/${enc(posn.get())}`, { remove: true }); }, 'danger')));

  const pl = section('Where the selected model sits');
  const mode = selectCtl('Placed', [['origin', 'Origin on origin'], ['shared', 'By shared coordinates'], ['manual', 'By hand']], () => place({}));
  const x = numberCtl('X (mm)', 0), y = numberCtl('Y (mm)', 0), z = numberCtl('Z (mm)', 0), a = numberCtl('Rotation (degrees)', 0);
  const place = (more: Json): void => { if (link()) void bim.call('POST', `models/${enc(selected())}/position`, { mode: mode.get(), ...(mode.get() === 'manual' ? { at: [x.get() ?? 0, y.get() ?? 0, z.get() ?? 0], turn: a.get() ?? 0 } : {}), ...more }); };
  for (const c of [x, y, z, a]) c.input.addEventListener('change', () => { mode.set('manual'); place({}); });
  const pnote = note('');
  pl.body.append(mode.el, x.el, y.el, z.el, a.el, pnote.el);

  const mo = section('Copy and watch levels and grids');
  const lv = checkCtl('Levels', true), gr = checkCtl('Grids', true);
  const mnote = note(t('Copies the levels and grids of the selected model and tells you when they move there.'));
  const list = el('<div class="bim-list" role="list"></div>');
  let changes: Json[] = [];
  const act = (action: string, guids?: string[]): Promise<void> => bim.docCall<Json>('POST', `bim/models/${enc(selected())}/monitor`, { action, ...(guids ? { guids } : {}), what: [...(lv.get() ? ['storey'] : []), ...(gr.get() ? ['grid'] : [])] }).then(async (r) => {
    if (!r) return;
    const v = r.result as Json;
    if (action === 'copy') mnote.set(`${v.storeys} ${t('levels')}, ${v.grids} ${t('grids')} ${t('copied')}, ${v.matched} ${t('matched to yours')}`);
    if (action !== 'stop') await check(); else { changes = []; rows([]); mnote.set(t('No longer watched.')); }
  });
  const check = async (): Promise<void> => {
    const r = await bim.docCall<Json>('GET', `bim/models/${enc(selected())}/monitor`, undefined, false);
    if (!r) return;
    changes = (r.changes ?? []) as Json[];
    rows(changes);
    mnote.set(changes.length ? `${changes.length} ${t('differences')}` : `${r.watched} ${t('watched, nothing moved.')}`);
  };
  const rows = keyedList<Json>(list, () => {
    const r = el('<div class="bim-row" role="listitem"><span class="bim-name"></span><span class="bim-meta"></span><span class="bim-acts"><button class="bim-mini" type="button" data-a="accept"></button><button class="bim-mini" type="button" data-a="ignore"></button></span></div>');
    setText(q(r, '[data-a="accept"]'), t('Accept'));
    setText(q(r, '[data-a="ignore"]'), t('Ignore'));
    r.addEventListener('click', (e) => { const k = (e.target as Element).closest<HTMLElement>('[data-a]')?.dataset.a; if (k) void act(k, [r.dataset.id ?? '']); });
    return r;
  }, (r, c) => { r.dataset.id = String(c.guid); setText(q(r, '.bim-name'), `${t(c.what === 'grid' ? 'Grid' : 'Level')} ${c.name}`); setText(q(r, '.bim-meta'), String(c.text)); r.title = String(c.text); }, (c) => `${c.guid}|${c.change}`);
  mo.body.append(lv.el, gr.el, buttons(button('Copy', () => { if (selected()) void act('copy'); }, 'primary'), button('Check for moves', () => { if (selected()) void check(); }), button('Accept all', () => { if (changes.length) void act('accept'); }), button('Stop', () => { if (selected()) void act('stop'); }, 'danger')), mnote.el, list);

  bim.onSwitch(() => { info = null; changes = []; rows([]); });

  const show = (): void => {
    const s = (info?.survey ?? {}) as Json;
    for (const [c, k] of [[E, 'E'], [N, 'N'], [H, 'H'], [turn, 'turn']] as const) if (document.activeElement !== c.input) c.set(Number(s[k] ?? 0));
    crs.set(String(s.crs ?? ''));
    choices(posn.input as HTMLSelectElement, [['', t(Object.keys(info?.positions ?? {}).length ? 'Pick one' : 'None saved')], ...Object.keys((info?.positions ?? {}) as Json).map((k) => [k, k] as const)]);
    const l = link();
    const p = (l?.place ?? {}) as Json;
    mode.set(String(p.mode ?? 'origin'));
    const at = (p.at ?? [0, 0, 0]) as number[];
    [x, y, z].forEach((c, i) => { if (document.activeElement !== c.input) c.set(Math.round(at[i] * 10) / 10); });
    if (document.activeElement !== a.input) a.set(Math.round(Number(p.turn ?? 0) * 1e6) / 1e6);
    pnote.set(l ? (l.georef ? `${t('It says it lies at')} E ${(l.georef as Json).E} N ${(l.georef as Json).N} H ${(l.georef as Json).H}` : t('It holds no shared coordinates.')) : t('Pick a linked model above.'));
    for (const r of [pl.root, mo.root]) setClass(r, 'is-off', !l);
  };
  const paint = (): void => {
    const models = ((bim.sum?.models ?? []) as Json[]).filter((m) => !m.native);
    const next = `${bim.docId}|${selected()}|${bim.sum?.rev}|${models.length}`;
    if (next === sig || !bim.docId || !bim.sum) return;
    sig = next;
    const my = ++seq;
    void bim.docCall<Json>('GET', 'bim/links', undefined, false).then((r) => { if (r && my === seq) { info = r; show(); } });
  };
  return { roots: [sv.root, pl.root, mo.root], paint };
}
