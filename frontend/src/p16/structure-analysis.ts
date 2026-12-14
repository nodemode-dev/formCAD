import { setDisabled } from '../ui/dom';
import { t } from '../ui/i18n';
import { buffer, docUrl, text } from '../u8/net';
import { checkCtl, numberCtl, reportBox, selectCtl } from './kit';
import { bim, type Json } from './store';
import { num, structureView } from './structure-view';
import { secondMessage } from './structure-words';

export const RESULTS_MODEL = 'A';
const KINDS: Record<string, string> = { global: 'Frame', member: 'Member', panel: 'Slab, wall or roof' };

export function analysisKind(): { els: HTMLElement[]; after: HTMLElement[]; body(): Json; paint(r: Json | null, rid: string): void } {
  const kind = selectCtl('Analysis', [['first', 'First order'], ['second', 'Second order (P-delta)'], ['buckling', 'Buckling']], () => sync());
  const modes = numberCtl('Buckling modes', 4);
  const shape = selectCtl('Shape in the view', [['0', 'Deflected shape']], () => void pickMode());
  const rep = reportBox(3);
  let bcase = '';
  let modesSig = '';
  let seeded = '';
  let seq = 0;
  const torsion = checkCtl('Include torsion-bending terms', false);
  const segments = numberCtl('Segments per member', 4);
  const sync = (): void => { setDisabled(modes.input, kind.get() !== 'buckling'); setDisabled(torsion.input as HTMLInputElement, kind.get() !== 'buckling'); setDisabled(segments.input, kind.get() === 'first'); };
  sync();
  const pickMode = async (): Promise<void> => {
    const m = Number(shape.get());
    const my = ++seq;
    if (!m || !bcase) { structureView.clearMode(); structureView.setHidden('mode', []); return; }
    try {
      const buf = await buffer(docUrl(bim.docId, `structure/buckling/${encodeURIComponent(bcase)}/${m}`));
      if (my !== seq) return;
      if (structureView.showMode(buf)) structureView.setHidden('mode', [RESULTS_MODEL]);
      else { structureView.setHidden('mode', []); rep.set([t('The mode shape is not available; solve again.')], true); }
    } catch (e) {
      if (my === seq) rep.set([text(e)], true);
    }
  };
  const paint = (r: Json | null, id: string): void => {
    const a = String(r?.analysis ?? 'first');
    if (r && seeded !== bim.docId) { seeded = bim.docId; if (document.activeElement !== kind.input) { kind.set(a); sync(); } }
    const b = (a === 'buckling' ? r?.buckling ?? null : null) as Json | null;
    const factors = ((b?.factors ?? []) as number[]).map(Number);
    const kinds = (b?.kinds ?? []) as string[];
    bcase = String(b?.case ?? id);
    const sig = `${bcase}|${factors.join(',')}|${kinds.join(',')}`;
    if (sig !== modesSig) {
      modesSig = sig;
      const sel = shape.input as HTMLSelectElement;
      const keep = sel.value;
      sel.replaceChildren(new Option(t('Deflected shape'), '0'), ...factors.map((f, i) => new Option(`${t('Mode')} ${i + 1}: αcr ${num(f)}${kinds[i] ? ` (${t(KINDS[kinds[i]] ?? 'Member')})` : ''}`, String(i + 1))));
      sel.value = Number(keep) <= factors.length ? keep : '0';
      void pickMode();
    }
    setDisabled(shape.input as HTMLSelectElement, !factors.length);
    if (!r) { rep.set([]); return; }
    const s = (a === 'second' ? r.second ?? null : null) as Json | null;
    const lines: string[] = [];
    if (s) {
      const amp = (s.amplification ?? {}) as Json;
      lines.push(`${s.iterations} ${t('iterations')}${s.segments ? `, ${s.segments} ${t('segments per member')}` : ''}, ${s.converged ? t('converged') : t('not converged')}, ${t('amplification')} ${num(Number(amp.displacement ?? 1))} (${t('displacement')}), ${num(Number(amp.moment ?? 1))} (${t('moment')})`);
      lines.push(s.message ? secondMessage(String(s.message)) : t('Second order: equilibrium on the deformed frame.'));
    } else if (b) {
      const g = b.global_factor === null || b.global_factor === undefined ? null : Number(b.global_factor);
      lines.push(`${b.case}: ${factors.length} ${t('modes')}, ${t('lowest')} αcr ${num(Math.min(...factors))}`);
      lines.push(g === null ? t('No sway mode of the frame among the modes found.') : `${t('Frame')} αcr ${num(g)} · ${g < 10 ? t('Below 10: run a second-order analysis.') : t('10 or more: first order is enough.')}`);
    } else {
      lines.push(t('First order: loads on the undeformed frame.'));
    }
    if (((s ?? b)?.linear_parts as unknown[] | undefined)?.length) lines.push(t('Slabs and walls stay linear in this analysis.'));
    rep.set(lines, !!s && !s.converged);
  };
  return {
    els: [kind.el, segments.el, modes.el, torsion.el],
    after: [shape.el, rep.el],
    body: () => {
      const a = kind.get();
      const seg = Math.max(1, Math.min(16, Math.round(segments.get() ?? 4)));
      return a === 'buckling' ? { analysis: a, modes: Math.max(1, Math.min(20, Math.round(modes.get() ?? 4))), torsion: torsion.get(), segments: seg } : a === 'second' ? { analysis: a, segments: seg } : { analysis: a };
    },
    paint,
  };
}
