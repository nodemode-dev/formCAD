import { el, q, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { onOwnSizes, ownSizes, showSizeTables, useOwnSize, type OwnSize } from '../ui/size-tables';

export interface GaugeRow { row: HTMLElement; load(): Promise<void>; keep(): Promise<void> }

/** Picks a sheet thickness from the person's own gauge table. */
export function gaugeRow(take: (mm: number) => void): GaugeRow {
  const row = el('<div class="pp-row pp-enum pp-gauge"><span class="pp-lab"></span><select class="cv-input pp-in"></select><button class="cv-btn" type="button"></button></div>');
  const pick = q<HTMLSelectElement>(row, 'select');
  setText(q(row, '.pp-lab'), t('Gauge'));
  pick.setAttribute('aria-label', t('Gauge'));
  setText(q(row, 'button'), t('My sizes...'));
  q(row, 'button').addEventListener('click', () => showSizeTables());
  let sizes: OwnSize[] = [];
  const load = async (): Promise<void> => {
    try { sizes = await ownSizes('gauge'); } catch { sizes = []; }
    sizes.sort((a, b) => (a.values.t ?? 0) - (b.values.t ?? 0));
    pick.replaceChildren(new Option(sizes.length ? t('Typed thickness') : t('No gauges of your own yet'), ''), ...sizes.map((s) => new Option(`${s.name} · ${Number((s.values.t ?? 0).toFixed(3))} mm${s.material ? ` · ${s.material}` : ''}`, s.key)));
  };
  pick.addEventListener('change', () => { const s = sizes.find((x) => x.key === pick.value); if (s?.values.t) take(s.values.t); });
  onOwnSizes(() => { void load(); });
  return { row, load, keep: async () => { if (pick.value) await useOwnSize('gauge', pick.value).catch(() => undefined); } };
}
