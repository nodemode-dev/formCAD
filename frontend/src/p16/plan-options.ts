import { el, q, setChecked, setClass, setText, setValue } from '../ui/dom';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import { req } from '../u8/net';
import { lengthOf, rounded } from './lengths';
import { bim, type Json } from './store';
import { tools } from './tools';

interface Field { key: string; label: string; tools: readonly string[]; pick?: ReadonlyArray<readonly [string, string]>; tick?: boolean; text?: boolean; untyped?: boolean }

const WALLS = ['wall', 'arcwall', 'wallbox'];
const TYPES: Record<string, string> = { wall: 'wall', arcwall: 'wall', wallbox: 'wall', door: 'door', window: 'window', slab: 'slab', wallfloor: 'slab', roof: 'roof', column: 'column', beam: 'beam', stair: 'stair', railing: 'railing', curtain: 'curtain', ceiling: 'ceiling', wallceiling: 'ceiling' };
const FIELDS: readonly Field[] = [
  { key: 'thickness', label: 'Thickness', tools: WALLS, untyped: true },
  { key: 'wallLine', label: 'Drawn along', tools: ['wall'], pick: [['centre', 'Middle'], ['left', 'Left face'], ['right', 'Right face']] },
  { key: 'boxLine', label: 'Corners give', tools: ['wallbox'], pick: [['outer', 'Outer faces'], ['inner', 'Inner faces'], ['centre', 'Middle']] },
  { key: 'external', label: 'External', tools: WALLS, tick: true },
  { key: 'boxRoom', label: 'With a room', tools: ['wallbox'], tick: true },
  { key: 'doorWidth', label: 'Width', tools: ['door'], untyped: true },
  { key: 'doorHeight', label: 'Height', tools: ['door'], untyped: true },
  { key: 'doorSwing', label: 'Hinge', tools: ['door'], pick: [['left', 'Left'], ['right', 'Right']] },
  { key: 'windowWidth', label: 'Width', tools: ['window'], untyped: true },
  { key: 'windowHeight', label: 'Height', tools: ['window'], untyped: true },
  { key: 'windowSill', label: 'Sill', tools: ['window'], untyped: true },
  { key: 'stairWidth', label: 'Width', tools: ['stair'], untyped: true },
  { key: 'stairShape', label: 'Shape', tools: ['stair'], pick: [['straight', 'Straight'], ['l', 'Quarter turn'], ['u', 'Half turn'], ['winder', 'Quarter turn with winders'], ['uwinder', 'Half turn with winders'], ['spiral', 'Spiral']] },
  { key: 'stairTurn', label: 'Turn', tools: ['stair'], pick: [['left', 'Left'], ['right', 'Right']] },
  { key: 'name', label: 'Name', tools: ['room', 'space', 'wallbox'], text: true },
];

/** The settings of the tool in hand, beside the drawing. */
export function toolOptions(): { el: HTMLElement; paint(): void } {
  const root = el('<div class="bim-opts is-off"></div>');
  const type = el('<label><span></span><select class="bim-select"></select></label>'), sel = q<HTMLSelectElement>(type, 'select');
  setText(q(type, 'span'), t('Type'));
  sel.addEventListener('change', () => { tools.options.types = { ...(tools.options.types as Json), [TYPES[tools.tool]]: sel.value }; if (tools.tool === 'beam' || tools.tool === 'column') tools.options.profile = ''; tools.refresh(); });
  root.append(type);
  const steel = el('<label><span></span><input class="cv-input is-text" type="text" list="bim-profiles" spellcheck="false" autocomplete="off"><datalist id="bim-profiles"></datalist></label>'), size = q<HTMLInputElement>(steel, 'input');
  setText(q(steel, 'span'), t('Profile'));
  size.placeholder = t('From the type');
  let names: string[] = [], asked = false;
  size.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter' || e.key === 'Escape') { e.preventDefault(); size.blur(); } });
  size.addEventListener('change', () => {
    const want = size.value.trim().toUpperCase().replace(/\s/g, ''), hit = names.find((n) => n.toUpperCase().replace(/\s/g, '') === want);
    if (want && !hit) { toast(t('There is no steel section of that name.'), 'error'); size.value = String(tools.options.profile ?? ''); return; }
    tools.options.profile = hit ?? '';
    tools.refresh();
  });
  root.append(steel);
  const rows = FIELDS.map((f) => {
    const node = el(f.pick ? '<label><span></span><select class="bim-select"></select></label>' : f.tick ? '<label><input type="checkbox"><span></span></label>' : `<label><span></span><input class="cv-input${f.text ? ' is-text' : ''}" type="text" spellcheck="false" autocomplete="off"></label>`);
    setText(q(node, 'span'), t(f.label));
    const input = q<HTMLInputElement | HTMLSelectElement>(node, 'input, select');
    if (f.pick) (input as HTMLSelectElement).append(...f.pick.map(([v, l]) => new Option(t(l), v)));
    input.addEventListener('keydown', (e) => { e.stopPropagation(); if ((e as KeyboardEvent).key === 'Enter' || (e as KeyboardEvent).key === 'Escape') { e.preventDefault(); input.blur(); } });
    input.addEventListener('change', () => {
      if (f.tick) tools.options[f.key] = (input as HTMLInputElement).checked;
      else if (f.pick || f.text) tools.options[f.key] = input.value;
      else {
        const n = lengthOf(input.value);
        if (n !== null && (n > 0 || f.key === 'windowSill')) tools.options[f.key] = rounded(n);
        input.value = String(tools.options[f.key] ?? '');
      }
      tools.refresh();
    });
    root.append(node);
    return { f, node, input };
  });
  let sig = '';
  const paint = (): void => {
    const kind = TYPES[tools.tool], types = kind ? ((bim.building?.types ?? []) as Json[]).filter((x) => x.kind === kind) : [];
    const chosen = String((tools.options.types as Json)?.[kind ?? ''] ?? '');
    const next = `${kind}|${types.map((x) => `${x.id}:${x.name}`).join(',')}`;
    if (next !== sig) { sig = next; sel.replaceChildren(new Option(t('No type'), ''), ...types.map((x) => new Option(String(x.name), String(x.id)))); }
    const has = types.some((x) => x.id === chosen);
    if (sel.value !== (has ? chosen : '')) sel.value = has ? chosen : '';
    setClass(type, 'is-gone', !types.length);
    const member = bim.area === 'steel' && (tools.tool === 'beam' || tools.tool === 'column');
    setClass(steel, 'is-gone', !member);
    if (member) {
      setValue(size, String(tools.options.profile ?? ''));
      if (!asked) {
        asked = true;
        void req<Json>('GET', '/api/steel/profiles').then((r) => { names = ((r.profiles ?? []) as Json[]).map((p) => String(p.name)); q(steel, 'datalist').replaceChildren(...names.map((n) => new Option(n))); }).catch(() => { asked = false; });
      }
    }
    let any = types.length > 0 || member;
    for (const { f, node, input } of rows) {
      const on = f.tools.includes(tools.tool) && !(f.untyped && has);
      setClass(node, 'is-gone', !on);
      any ||= on;
      if (!on) continue;
      if (f.tick) setChecked(input as HTMLInputElement, !!tools.options[f.key]); else setValue(input, String(tools.options[f.key] ?? ''));
    }
    setClass(root, 'is-off', !tools.tool || !any);
  };
  return { el: root, paint };
}
