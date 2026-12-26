import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { button, buttons, checkCtl, note, reportBox, selectCtl, stacked, textField } from './kit';
import { q } from '../ui/dom';
import { ask, chart, choice, gridTable, lines, m, pick, placeCtl, rows, section, site, type Section } from './site-forms';
import { siteView } from './site-view';
import { bim, type Json } from './store';

const TXT: FileKind[] = [{ name: 'Text report', extensions: ['txt'] }];
const grounds = (): Array<[string, string]> => rows('surfaces').map((s) => [String(s.id), `${s.id} ${s.name}`]);
const lots = (): Array<[string, string]> => rows('parcels').map((p) => [String(p.id), String(p.name)]);
const big = (v: unknown, d = 1): string => Number(v).toLocaleString(undefined, { maximumFractionDigits: d });

export function measureSection(): Section {
  const s = section('Volumes, slopes and spot levels');
  const before = choice('Ground before', grounds, 'Make a surface first', undefined, false), after = choice('Ground after', grounds, 'Make a surface first');
  const zone = choice('Only inside parcel', lots, 'Everywhere', undefined, false);
  const rep = reportBox(4);
  const slopes = gridTable([{ key: 'a', label: 'Slope %' }, { key: 'b', label: 'Area m²' }, { key: 'c', label: 'Share %' }], undefined, true);
  const levels = gridTable([{ key: 'a', label: 'Level m' }, { key: 'b', label: 'Area m²' }, { key: 'c', label: 'Share %' }], undefined, true);
  const spots = gridTable([{ key: 'z', label: 'Level m' }, { key: 's', label: 'Slope %' }, { key: 'e', label: 'East' }, { key: 'n', label: 'North' }], undefined, true);
  let picked: number[][] = [];
  const fill = (g: typeof slopes, list: Json[]): void => g.set(list.map((r) => ({ a: r.to === null ? `${r.from} +` : `${r.from} - ${r.to}`, b: r.area_m2, c: r.percent })));
  const level = (p: number[][]): void => {
    picked = p;
    void ask('spots', { points: p }).then((r) => {
      if (!r) return;
      const legs = r.legs as Json[];
      spots.set((r.spots as Json[]).map((x) => ({ z: x.z === null ? '' : m(x.z, 3), s: x.slope_percent ?? '', e: x.east, n: x.north })));
      rep.set(legs.length ? legs.slice(0, 4).map((g) => (g.rise_m === null ? t('One end has no ground.') : `${g.length_m} m · ${t('rises')} ${g.rise_m} m · ${t('grade')} ${g.grade_percent} %`)) : [(r.spots as Json[])[0].z === null ? t('There is no ground at that place.') : `${t('Level')} ${m((r.spots as Json[])[0].z, 3)} m`]);
    });
  };
  s.body.append(before.el, after.el, zone.el, buttons(button('Cut and fill between them', () => void ask('surface_compare', { base: before.get(), top: after.get(), parcel: zone.get() }).then((r) => {
    if (r) rep.set([`${t('Cut')} ${big(r.cut_m3)} m³ · ${t('Fill')} ${big(r.fill_m3)} m³`, `${t('Net')} ${big(r.net_m3)} m³ ${t('over')} ${big(r.area_m2)} m²`, `${t('Deepest cut')} ${r.deepest_cut_m} m · ${t('deepest fill')} ${r.deepest_fill_m} m`]);
  }), 'primary'), button('Areas by slope and level', () => void ask('surface_report', { id: after.get(), parcel: zone.get() }).then((r) => {
    if (!r) return;
    fill(slopes, r.slopes as Json[]);
    fill(levels, r.levels as Json[]);
    rep.set([`${t('Plan area')} ${big(r.plan_area_m2)} m² · ${t('on the slope')} ${big(r.slope_area_m2)} m²`, `${t('Levels')} ${r.lowest_m} - ${r.highest_m} m · ${t('mean')} ${r.mean_m} m`, `${t('Mean slope')} ${r.mean_slope_percent} % · ${t('steepest')} ${r.steepest_percent} %`]);
  }))), buttons(button('Level at a place', () => pick('point', 'Click the place to read its level.', level)), button('Grade between places', () => pick('line', 'Click the places in order, then Finish.', level)), button('Keep as spot levels', () => {
    if (!picked.length) { rep.set([t('Read a level first.')], true); return; }
    void site('spots_keep', { points: picked }).then((r) => { if (r) rep.set([`${r.made} ${t('points')} · SPOT`]); });
  })), rep.el, spots.el, slopes.el, levels.el);
  bim.onSwitch(() => { picked = []; for (const g of [spots, slopes, levels]) g.set([]); });
  return { root: s.root, body: s.body, paint: () => { before.paint(); after.paint(); zone.paint(); if (!before.get()) before.set(grounds()[0]?.[0] ?? ''); } };
}

export function deedSection(): Section {
  const s = section('Deeds: bearings and distances');
  const help = note(t('One course to a line: N 45°30\'15" E 100.00, or curve right 50 78.54 with the radius and the arc length.'));
  const text = stacked(lines('Courses', '', 6));
  const unit = selectCtl('Lengths in', [['m', 'Metres'], ['ft', 'International feet'], ['us-ft', 'US survey feet']]);
  const start = placeCtl('Start at', 'Click the point of beginning.');
  const name = textField('Name', '');
  const even = checkCtl('Spread what it misses by over the courses', true);
  const lot = choice('Parcel to describe', lots, 'No parcel');
  const out = stacked(lines('Description', '', 7));
  const rep = reportBox(3);
  const said = (r: Json): void => rep.set([`${t('Misses by')} ${r.misclosure} ${r.unit} ${t('over')} ${r.length} ${r.unit}`, r.precision ? `${t('Precision')} 1 : ${Number(r.precision).toLocaleString()}` : t('It closes exactly.'), `${t('Area')} ${big(r.area, 2)} ${r.unit}²`]);
  const so = reportBox(4);
  const fig = chart('Courses as typed', 130);
  let wait = 0, turn = 0;
  const follow = (): void => {
    window.clearTimeout(wait);
    wait = window.setTimeout(() => {
      const n = ++turn;
      if (!text.get().trim()) { so.set([]); fig.set([]); return; }
      void ask('closure_live', { courses: text.get(), unit: unit.get() }).then((r) => {
        if (!r || n !== turn) return;
        const c = r.closure as Json | null, bad = r.bad as Json[];
        fig.set([{ cls: 'sc-design', pts: r.points as number[][] }], { equal: true, unitX: `${r.courses} ${t('courses')}` });
        so.set([c ? `${t('Misses by')} ${c.misclosure} ${r.unit} ${t('over')} ${c.length} ${r.unit}${c.precision ? ` · 1 : ${Number(c.precision).toLocaleString()}` : ''}` : '', r.back ? `${t('Back to the start')}: ${r.back} ${r.unit}` : c ? t('It closes exactly.') : '', c ? `${t('Area')} ${big(c.area, 2)} ${r.unit}²` : '', bad.length ? `${bad[0].line ? `${t('Line')} ${bad[0].line}: ` : ''}${bad[0].why}` : ''], bad.length > 0);
      });
    }, 200);
  };
  q<HTMLTextAreaElement>(text.el, 'textarea').addEventListener('input', follow);
  unit.input.addEventListener('change', follow);
  const input = (): Json => ({ courses: text.get(), unit: unit.get(), at: start.get() ?? [0, 0], name: name.get(), balance: even.get() });
  const describe = (path = ''): void => {
    if (!lot.get()) { rep.set([t('Pick a parcel first.')], true); return; }
    void ask('parcel_legal', { id: lot.get(), unit: unit.get(), ...(path ? { path } : {}) }).then((r) => {
      if (!r) return;
      out.set(String(r.text).trim());
      rep.set([String(r.seal), path ? String(r.path) : '']);
    });
  };
  s.body.append(help.el, unit.el, text.el, so.el, fig.el, start.el, name.el, even.el, buttons(button('Check the closure', () => void ask('closure', input()).then((r) => { if (r) said(r); })), button('Make the parcel', () => { const v = siteView(); if (v && !lots().length) v.fitNext = true; void site('parcel_courses', input()).then((r) => {
    if (!r) return;
    said(r);
    lot.paint();
    lot.set(String(r.id));
  }); }, 'primary')), lot.el, buttons(button('Write the description', () => describe()), button('Save the description...', () => void pickPath('save', 'Save the Description', 'parcel.txt', TXT, 'Save').then((p) => { if (p) describe(p); }))), rep.el, out.el);
  bim.onSwitch(() => { text.set(''); out.set(''); turn++; so.set([]); fig.set([]); });
  return { root: s.root, body: s.body, paint: () => lot.paint() };
}
