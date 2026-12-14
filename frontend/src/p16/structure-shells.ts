import { el, setDisabled, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { docUrl, req, text } from '../u8/net';
import { checkCtl, keyedList, numberCtl, reportBox, section, selectCtl } from './kit';
import { bim, NATIVE, type Json } from './store';
import { num, structureView } from './structure-view';
import { unitLabel } from './structure-words';

const FIELDS: [string, string][] = [
  ['', 'Off'], ['w', 'Deflection'], ['mx', 'Moment mx'], ['my', 'Moment my'], ['mxy', 'Twisting moment mxy'], ['nx', 'Membrane force nx'], ['ny', 'Membrane force ny'], ['nxy', 'Membrane shear nxy'],
  ['vm', 'Von Mises stress'], ['as_x_bot', 'Reinforcement x, bottom'], ['as_x_top', 'Reinforcement x, top'], ['as_y_bot', 'Reinforcement y, bottom'], ['as_y_top', 'Reinforcement y, top'],
];
const LABEL: Record<string, string> = Object.fromEntries(FIELDS);
const KIND: Record<string, string> = { slab: 'Slab', wall: 'Wall' };

export function shellResults(): { root: HTMLElement; load(r: Json | null, rid: string): Promise<void>; settings(): Promise<void> } {
  const s = section('Slab and wall results');
  const field = selectCtl('Colour by', FIELDS, () => void show());
  const face = selectCtl('Face', [['true', 'Top'], ['false', 'Bottom']], () => void show());
  const rep = reportBox(2);
  const wrap = el('<div class="bim-table-wrap"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
  (wrap.querySelector('thead tr') as HTMLElement).replaceChildren(...['Panel', 'Kind', 'Elements', 'Max deflection mm', 'Max moment kNm/m', 'Reinforcement mm2/m'].map((h) => { const th = el('<th></th>'); setText(th, t(h)); return th; }));
  const rows = keyedList<Json>(wrap.querySelector('tbody') as HTMLElement, () => el('<tr><td></td><td></td><td></td><td></td><td></td><td></td></tr>'), (tr, p) => {
    const as = p.as_req;
    const asText = as === undefined || as === null ? '' : typeof as === 'object' ? Object.values(as as Record<string, number>).map((v) => Math.round(Number(v))).join(' / ') : String(Math.round(Number(as)));
    [String(p.parent), t(KIND[String(p.kind)] ?? String(p.kind)), String(p.elements), num(Number(p.max_w)), num(Number(p.max_m)), asText].forEach((v, i) => setText(tr.children[i] as HTMLElement, v));
  }, (p) => String(p.parent));
  const on = checkCtl('Analyse slabs and walls as plates', false, () => void putSettings({ on: on.get() }));
  const size = numberCtl('Mesh size (mm)', 500, () => { const v = size.get(); if (v !== null) void putSettings({ size: v }); });
  const putSettings = async (b: Json): Promise<void> => {
    try {
      const r = await req<Json>('PUT', docUrl(bim.docId, 'structure/shells/settings'), b);
      paintSettings((r.result ?? r) as Json);
      rep.set([t('Solve again to see the plate results.')]);
      bim.schedule(0);
    } catch (e) { rep.set([text(e)], true); }
  };
  const paintSettings = (st: Json): void => {
    on.set(!!st.on);
    if (document.activeElement !== size.input) size.set(Number(st.size ?? 500));
    setDisabled(size.input, !st.on);
  };
  const settings = async (): Promise<void> => {
    if (!bim.docId || !bim.isBim()) return;
    try { paintSettings(await req<Json>('GET', docUrl(bim.docId, 'structure/shells/settings'))); } catch { /* the plate settings are optional */ }
  };
  s.body.append(on.el, size.el, field.el, face.el, rep.el, wrap);
  let rid = '';
  let has = false;
  let seq = 0;
  const sync = (): void => setDisabled(face.input as HTMLSelectElement, field.get() !== 'vm');
  sync();
  const show = async (): Promise<void> => {
    sync();
    const f = field.get();
    const my = ++seq;
    if (!f || !rid || !has) {
      structureView.showField(null);
      structureView.setHidden('shells', []);
      if (has) rep.set([t('Pick a result to colour the slabs and walls.')]);
      return;
    }
    try {
      const q = new URLSearchParams({ field: f });
      if (f === 'vm') q.set('top', face.get());
      const c = await req<Json>('GET', docUrl(bim.docId, `structure/shells/${encodeURIComponent(rid)}?${q.toString()}`));
      if (my !== seq) return;
      const unit = unitLabel(String(c.unit ?? ''));
      structureView.showField({ field: f, label: t(LABEL[f] ?? f), unit, min: Number(c.min), max: Number(c.max), positions: (c.positions ?? []) as number[], indices: (c.indices ?? []) as number[], values: (c.values ?? []) as number[] });
      structureView.setHidden('shells', [NATIVE]);
      rep.set([`${t(LABEL[f] ?? f)}: ${t('min')} ${num(Number(c.min))} · ${t('max')} ${num(Number(c.max))}${unit ? ` ${unit}` : ''}`, t('The building is hidden while the colours show; pick Off to bring it back.')]);
    } catch (e) {
      if (my === seq) { structureView.showField(null); structureView.setHidden('shells', []); rep.set([text(e)], true); }
    }
  };
  const load = async (r: Json | null, id: string): Promise<void> => {
    rid = id;
    const sh = ((r?.parts ?? {}) as Json).shells as Json | undefined;
    has = !!sh && Number(sh.elements ?? 0) > 0;
    setDisabled(field.input as HTMLSelectElement, !has);
    if (!has) {
      rows([]);
      rep.set(r ? [t('No slab or wall is in the analysis model.')] : []);
      void show();
      return;
    }
    const sum = await req<Json>('GET', docUrl(bim.docId, `structure/shells/${encodeURIComponent(id)}/summary`)).catch((e) => { rep.set([text(e)], true); return null; });
    if (id !== rid) return;
    if (sum) rows((sum.panels ?? []) as Json[]);
    await show();
  };
  return { root: s.root, load, settings };
}
