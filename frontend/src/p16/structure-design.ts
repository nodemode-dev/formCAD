import { el, setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { docUrl, req, text } from '../u8/net';
import { keyedList, reportBox, section, selectCtl } from './kit';
import { bim, type Json } from './store';

const CHECK_NAMES: Record<string, string> = { tension: 'Tension', compression: 'Compression', bending_y: 'Bending, strong axis', bending_z: 'Bending, weak axis', shear_z: 'Shear', shear_y: 'Shear, weak axis', section: 'Section, combined', buckling_y: 'Buckling, strong axis', buckling_z: 'Buckling, weak axis', lateral_torsional: 'Lateral torsional buckling', interaction_y: 'Buckling interaction (6.61)', interaction_z: 'Buckling interaction (6.62)' };
const MATERIALS: [string, string][] = [['concrete', 'Concrete'], ['timber', 'Timber'], ['steel', 'Steel']];
const MAT: Record<string, string> = Object.fromEntries(MATERIALS);
Object.assign(CHECK_NAMES, { bending: 'Bending', bending_strong: 'Bending, strong axis', bending_weak: 'Bending, weak axis', bending_biaxial: 'Bending, both axes', torsion: 'Torsion', bending_tension: 'Bending with tension',
  bending_compression: 'Bending with compression', bending_compression_limit: 'Bending with compression, limit', lateral_torsional_compression: 'Lateral torsional buckling with compression', slenderness: 'Slenderness',
  deflection_inst: 'Deflection, instantaneous', deflection_fin: 'Deflection, final' });
const PART: Record<string, string> = { top: 'Top', bottom: 'Bottom', links: 'Links' };
const checkName = (k: unknown): string => {
  const s = String(k ?? '');
  const named = CHECK_NAMES[s];
  if (named) return t(named);
  const plain = s.replace(/_/g, ' ').trim();
  return t(plain ? plain[0].toUpperCase() + plain.slice(1) : '');
};
const mm2 = (v: unknown): string => (v === undefined || v === null || v === '' ? '' : String(Math.round(Number(v))));

interface Opt { mat: string; key: string; label: string; unit: string; kind: string; choices: [string, string][]; value: string }
interface Line { key: string; sub: boolean; row: Json; check?: Json; text?: string }

export function memberDesign(): { root: HTMLElement; load(rid: string): Promise<void>; refreshOptions(): Promise<void> } {
  const s = section('Member design');
  const family = selectCtl('Design codes', [['EN', 'Eurocodes'], ['US', 'US codes']], () => void put({ family: family.get() }));
  const orep = reportBox(1);
  const owrap = el('<div class="bim-table-wrap"><table class="bim-table bim-map"><thead><tr></tr></thead><tbody></tbody></table></div>');
  (owrap.querySelector('thead tr') as HTMLElement).replaceChildren(...['Material', 'Option', 'Value'].map((h) => { const th = el('<th></th>'); setText(th, t(h)); return th; }));
  const send = (o: Opt, v: string | boolean): void => {
    const value = typeof v === 'boolean' || o.kind === 'choice' || !Number.isFinite(Number(v)) ? v : Number(v);
    void put({ materials: { [o.mat]: { [o.key]: value } } });
  };
  const opts = keyedList<Opt>(owrap.querySelector('tbody') as HTMLElement, (o) => {
    const tr = el('<tr><td></td><td></td><td></td></tr>');
    const ctl = o.kind === 'choice' ? el<HTMLSelectElement>('<select class="cv-input"></select>')
      : o.kind === 'bool' ? el<HTMLInputElement>('<input type="checkbox">') : el<HTMLInputElement>('<input class="bim-cell" type="text" inputmode="decimal" spellcheck="false" autocomplete="off">');
    ctl.setAttribute('aria-label', o.label);
    ctl.addEventListener('change', () => { const cur = tr.dataset.opt; if (cur) send(JSON.parse(cur) as Opt, ctl instanceof HTMLInputElement && ctl.type === 'checkbox' ? ctl.checked : ctl.value); });
    ctl.addEventListener('keydown', (e) => { e.stopPropagation(); if ((e as KeyboardEvent).key === 'Enter') (ctl as HTMLElement).blur(); });
    tr.children[2].append(ctl);
    return tr;
  }, (tr, o) => {
    setText(tr.children[0] as HTMLElement, t(MAT[o.mat] ?? o.mat));
    const label = `${t(o.label)}${o.unit ? ` (${o.unit})` : ''}`;
    setText(tr.children[1] as HTMLElement, label);
    if ((tr.children[1] as HTMLElement).title !== label) (tr.children[1] as HTMLElement).title = label;
    const sig = JSON.stringify(o);
    if (tr.dataset.opt !== sig) tr.dataset.opt = sig;
    const ctl = tr.children[2].firstElementChild as HTMLSelectElement | HTMLInputElement;
    if (ctl instanceof HTMLSelectElement) {
      const cs = JSON.stringify(o.choices);
      if (ctl.dataset.sig !== cs) { ctl.dataset.sig = cs; ctl.replaceChildren(...o.choices.map(([v, l]) => new Option(t(l), v))); }
    }
    if (ctl instanceof HTMLInputElement && ctl.type === 'checkbox') { const on = o.value === 'true'; if (ctl.checked !== on) ctl.checked = on; }
    else if (document.activeElement !== ctl && ctl.value !== o.value) ctl.value = o.value;
  }, (o) => `${o.mat}|${o.key}|${o.kind}`);

  const drep = reportBox(3);
  const dwrap = el('<div class="bim-table-wrap"><table class="bim-table"><thead><tr></tr></thead><tbody></tbody></table></div>');
  (dwrap.querySelector('thead tr') as HTMLElement).replaceChildren(...['Member', 'Ratio', 'Governing check', 'Code', 'Material', 'As top mm2', 'As bottom mm2', 'Links mm2/m'].map((h) => { const th = el('<th></th>'); setText(th, t(h)); return th; }));
  const open = new Set<string>();
  let last: Json[] = [];
  const lines = keyedList<Line>(dwrap.querySelector('tbody') as HTMLElement, () => {
    const tr = el('<tr><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr>');
    tr.addEventListener('click', () => {
      const m = tr.dataset.member;
      if (!m || tr.dataset.sub === '1') return;
      if (open.has(m)) open.delete(m); else open.add(m);
      paintLines();
    });
    return tr;
  }, (tr, ln) => {
    const r = ln.row;
    const cells = (() => {
      if (!ln.sub) {
        const rf = (r.reinforcement ?? {}) as Json;
        const mark = open.has(String(r.member)) ? '- ' : '+ ';
        return [`${mark}${r.member}`, Number(r.ratio).toFixed(2), checkName(r.governing), String(r.code ?? ''), t(MAT[String(r.material)] ?? String(r.material ?? '')), mm2(rf.top_mm2), mm2(rf.bottom_mm2), mm2(rf.links_mm2_per_m)];
      }
      if (ln.check) return ['', Number(ln.check.ratio).toFixed(2), checkName(ln.check.name), ln.check.clause ? `${t('clause')} ${ln.check.clause}` : '', '', '', '', ''];
      return ['', '', ln.text ?? '', '', '', '', '', ''];
    })();
    cells.forEach((v, i) => setText(tr.children[i] as HTMLElement, v));
    if (tr.dataset.member !== String(r.member)) tr.dataset.member = String(r.member);
    const sub = ln.sub ? '1' : '0';
    if (tr.dataset.sub !== sub) tr.dataset.sub = sub;
    setClass(tr, 'is-sub', ln.sub);
    setClass(tr, 'is-over', ln.sub ? !!ln.check && Number(ln.check.ratio) > 1 : !r.ok);
    const title = ln.sub ? '' : t('Click to show or hide its checks.');
    if (tr.title !== title) tr.title = title;
  }, (ln) => ln.key);
  const extra = (r: Json): string[] => {
    const out: string[] = [];
    const rf = (r.reinforcement ?? null) as Json | null;
    const bars = (label: string, b: unknown): void => {
      if (!b) return;
      out.push(`${t(label)}: ${typeof b === 'object' ? Object.entries(b as Json).map(([k, v]) => `${t(PART[k] ?? k)} ${v}`).join(', ') : String(b)}`);
    };
    bars('Provided', rf?.provided);
    bars('Suggested', rf?.suggested);
    const col = (r.column ?? null) as Json | null;
    if (col) out.push(`As ${mm2(col.As_mm2)} mm2 (${col.bars} ${t('bars')}), ${t('links')} ${col.links ?? ''}`);
    for (const [ax, sm] of Object.entries((r.interaction ?? {}) as Json)) {
      if (!sm || typeof sm !== 'object') continue;
      const b = (sm.balanced ?? {}) as Json;
      out.push(`${t('N-M interaction')} ${ax}: N [${sm.N_min_kN}, ${sm.N_max_kN}] kN, ${t('balanced')} ${b.N_kN} kN ${b.M_kNm} kNm, M0 ${sm.M0_kNm} kNm`);
    }
    if (r.class !== undefined || r.profile) out.push([r.class !== undefined ? `${t('Class')} ${r.class}` : '', r.profile ? `${r.profile} ${r.grade ?? ''}` : ''].filter(Boolean).join(' · '));
    if (r.note) out.push(String(r.note));
    return out;
  };
  const paintLines = (): void => {
    const out: Line[] = [];
    for (const r of last) {
      const m = String(r.member);
      out.push({ key: m, sub: false, row: r });
      if (!open.has(m)) continue;
      ((r.checks ?? []) as Json[]).forEach((c, i) => out.push({ key: `${m}|c${i}`, sub: true, row: r, check: c }));
      extra(r).forEach((x, i) => out.push({ key: `${m}|x${i}`, sub: true, row: r, text: x }));
    }
    lines(out);
  };

  s.body.append(family.el, owrap, orep.el, dwrap, drep.el);

  const paintOptions = (o: Json): void => {
    if (document.activeElement !== family.input) family.set(String(o.family ?? 'EN'));
    const fam = String(o.family ?? 'EN');
    const values = (((o.values ?? {}) as Json).materials ?? {}) as Record<string, Json>;
    const list: Opt[] = [];
    for (const [mat] of MATERIALS) {
      for (const x of ((o.materials ?? {}) as Record<string, unknown[]>)[mat] ?? []) {
        if (!x || typeof x !== 'object') continue;
        const d = x as Json;
        if (d.family && d.family !== 'both' && d.family !== fam) continue;
        const choices = ((d.choices ?? []) as unknown[]).map((c): [string, string] => (Array.isArray(c) ? [String(c[0]), String(c[1] ?? c[0])] : [String(c), String(c)]));
        const v = values[mat]?.[String(d.key)] ?? d.value ?? d.default ?? '';
        const kind = d.kind === 'bool' ? 'bool' : d.kind === 'choice' || choices.length ? 'choice' : 'number';
        list.push({ mat, key: String(d.key), label: String(d.label ?? d.key), unit: String(d.unit ?? ''), kind, choices, value: String(v) });
      }
    }
    opts(list);
    orep.set([list.length ? t('Options apply to every member of that material; per-member buckling lengths stay as set.') : t('No design options are available.')]);
  };
  const put = async (body: Json): Promise<void> => {
    try {
      const r = await req<Json>('PUT', docUrl(bim.docId, 'structure/design-options'), body);
      paintOptions((r.result ?? r) as Json);
      if (rid) await load(rid);
    } catch (e) { orep.set([text(e)], true); }
  };
  const refreshOptions = async (): Promise<void> => {
    if (!bim.docId || !bim.isBim()) return;
    try { paintOptions(await req<Json>('GET', docUrl(bim.docId, 'structure/design-options'))); } catch (e) { orep.set([text(e)], true); }
  };
  let rid = '';
  let seq = 0;
  const load = async (id: string): Promise<void> => {
    rid = id;
    const my = ++seq;
    if (!id) { last = []; paintLines(); drep.set([]); return; }
    let dr: Json;
    try { dr = await req<Json>('GET', docUrl(bim.docId, `structure/design/${encodeURIComponent(id)}?limit=500`)); } catch (e) { if (my === seq) drep.set([text(e)], true); return; }
    if (my !== seq) return;
    last = (dr.members ?? []) as Json[];
    for (const m of [...open]) if (!last.some((r) => String(r.member) === m)) open.delete(m);
    paintLines();
    const fam = (dr.families ?? {}) as Json;
    const codes = Object.entries(fam).filter(([, v]) => typeof v === 'string').map(([k, v]) => `${t(MAT[k] ?? k)} ${v}`).join(' · ') || String(dr.code ?? 'EN 1993-1-1');
    const asm = Object.entries((dr.assumptions && typeof dr.assumptions === 'object' ? dr.assumptions : {}) as Json).map(([k, v]) => `${t(MAT[k] ?? k)}: ${v}`).join(' · ');
    drep.set([codes, `${dr.failing} ${t('failing')} · ${((dr.skipped ?? []) as Json[]).length} ${t('not checked')}`,
      asm || (typeof dr.assumptions === 'string' ? String(dr.assumptions) : t('Partial factors 1.0; buckling lengths are the member lengths unless set; check the assumptions before relying on the result.'))], Number(dr.failing) > 0);
  };
  return { root: s.root, load, refreshOptions };
}
