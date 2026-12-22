import { setClass, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { button, buttons, cardTable, keyedList, section, selectCtl, textField, tip } from './kit';
import { bim, type Json } from './store';
import { choices, type Part } from './systems-parts';

const FINISHES: ReadonlyArray<readonly [string, string]> = [['floor', 'Floor finish'], ['base', 'Skirting'], ['wall', 'Wall finish'], ['ceiling', 'Ceiling finish']];
const KINDS: ReadonlyArray<readonly [string, string]> = [['occupancy', 'Occupancy'], ['thermal', 'Thermal'], ['fire', 'Fire'], ['lighting', 'Lighting'], ['rental', 'Rental'], ['security', 'Security'], ['other', 'Other']];
const enc = encodeURIComponent;

export function roomsPart(): Part {
  const s = section('Rooms, finishes and zones');
  const marked = new Set<string>();
  const rooms = (): Json[] => ((bim.building?.elements ?? []) as Json[]).filter((e) => e.kind === 'space');
  const tab = cardTable(['Number', 'Room', 'Area m²', 'Floor finish', 'Zones']);
  const zones = (): Json[] => (bim.building?.zones ?? []) as Json[];
  const rows = keyedList<Json>(tab.body, () => {
    const r = tab.row();
    r.dataset.sub = '0';
    r.addEventListener('click', () => { const id = r.dataset.id ?? ''; if (marked.has(id)) marked.delete(id); else marked.add(id); bim.setTint(marked.size ? 'find' : '', [...marked]); });
    return r;
  }, (tr, e) => {
    tr.dataset.id = String(e.id);
    setClass(tr, 'is-on', marked.has(String(e.id)));
    [String(e.number ?? ''), String(e.name ?? ''), String(e.area_m2 ?? ''), String((e.finishes as Json | undefined)?.floor ?? ''), zones().filter((z) => (z.spaces as string[]).includes(String(e.id))).map((z) => z.name).join(', ')].forEach((v, i) => setText(tr.children[i] as HTMLElement, v));
  }, (e) => String(e.id));
  const each = async (body: (e: Json) => Json): Promise<void> => {
    for (const e of rooms().filter((x) => marked.has(String(x.id)))) if (!await bim.build('PATCH', `elements/${enc(String(e.id))}`, body(e))) return;
  };
  const fin = FINISHES.map(([k, label]) => [k, textField(label, '')] as const);
  const dep = textField('Department', ''), use = textField('Occupancy', '');
  const zname = textField('Zone name', '');
  const zkind = selectCtl('Zone for', KINDS);
  const zsel = selectCtl('Zone', [['', 'No zone yet']]);
  s.body.append(tip(t('Click rooms in the list to mark them, then give the marked rooms finishes or put them in a zone.')),tab.el, ...fin.map(([, c]) => c.el), dep.el, use.el,
    buttons(button('Give to marked rooms', () => void each((e) => ({ finishes: { ...((e.finishes ?? {}) as Json), ...Object.fromEntries(fin.filter(([, c]) => c.get()).map(([k, c]) => [k, c.get()])) }, ...(dep.get() ? { department: dep.get() } : {}), ...(use.get() ? { occupancy: use.get() } : {}) })), 'primary'), button('Mark all', () => { for (const e of rooms()) marked.add(String(e.id)); paint(); }), button('Mark none', () => { marked.clear(); bim.setTint('', []); })),
    zname.el, zkind.el, buttons(button('New zone from marked rooms', () => { if (zname.get()) void bim.build('POST', 'zones', { name: zname.get(), kind: zkind.get(), spaces: [...marked] }).then((r) => { if (r) zname.set(''); }); }, 'primary')),
    zsel.el, buttons(button('Add marked', () => { if (zsel.get()) void bim.build('PATCH', `zones/${enc(zsel.get())}`, { add: [...marked] }); }), button('Take out marked', () => { if (zsel.get()) void bim.build('PATCH', `zones/${enc(zsel.get())}`, { take: [...marked] }); }), button('Remove zone', () => { if (zsel.get()) void bim.build('DELETE', `zones/${enc(zsel.get())}`); }, 'danger')));
  let doc = '';
  const paint = (): void => {
    if (doc !== bim.docId) { doc = bim.docId; marked.clear(); }
    rows(rooms());
    choices(zsel.input as HTMLSelectElement, zones().length ? zones().map((z) => [String(z.id), String(z.name)] as const) : [['', t('No zone yet')]]);
  };
  return { root: s.root, paint };
}
