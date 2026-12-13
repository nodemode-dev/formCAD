import { onShellMounted } from '../app';
import { events } from '../io/events';
import { docStore } from '../ui/doc-store';
import { el, setClass, setText, setTitle } from '../ui/dom';
import { t } from '../ui/i18n';
import { docUrl, req } from '../u8/net';

type Json = Record<string, any>;
const STUDIOS = new Set(['part', 'assembly', 'manufacture']);

onShellMounted((ctx) => {
  const root = ctx.hosts.root;
  const engine = root.querySelector<HTMLElement>('.cv-st-engine');
  if (!engine?.parentElement) return;
  const out = el('<span class="cv-st-cost is-off" aria-live="polite"></span>');
  engine.parentElement.insertBefore(out, engine);
  let timer = 0;
  let seq = 0;
  const on = (): boolean => STUDIOS.has(root.dataset.workspace ?? '') && !!docStore.activeId && docStore.current()?.kind !== 'bim';
  const load = async (): Promise<void> => {
    timer = 0;
    if (!on()) { setClass(out, 'is-off', true); return; }
    const id = docStore.activeId ?? '';
    const mine = ++seq;
    try {
      const est = await req<Json>('GET', docUrl(id, 'costing/estimate'));
      if (mine !== seq || id !== docStore.activeId) return;
      const n = Number(est.total);
      if (!Number.isFinite(n) || !Number(est.parts)) { setClass(out, 'is-off', true); return; }
      setText(out, `${t('Cost')} ${n.toFixed(2)} ${String(est.currency ?? '')}${est.placeholder ? '*' : ''}`);
      setTitle(out, est.placeholder ? t('Estimated with example rates; set your rates in the Cost panel.') : t('Live estimate from the Cost panel rates.'));
      setClass(out, 'is-off', false);
    } catch {
      if (mine === seq) setClass(out, 'is-off', true);
    }
  };
  const soon = (delay = 1200): void => { if (timer) clearTimeout(timer); timer = window.setTimeout(() => void load(), delay); };
  new MutationObserver(() => soon(200)).observe(root, { attributes: true, attributeFilter: ['data-workspace'] });
  docStore.onChange(() => soon(200));
  events.on('doc', (e) => { if (e.id === docStore.activeId) soon(); });
  soon(400);
});
