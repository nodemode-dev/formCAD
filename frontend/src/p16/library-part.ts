import { el, setClass } from '../ui/dom';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { docUrl, req } from '../u8/net';
import { button, buttons, note, numberCtl, section, selectCtl } from './kit';
import { bim, type Json } from './store';
import type { Part } from './systems-parts';
import { tools } from './tools';

const FILES: FileKind[] = [{ name: '3D object', extensions: ['obj', 'stl'] }, { name: 'Graph definition', extensions: ['graph'] }];
const WORDS: Record<string, string> = { width: 'Width (mm)', depth: 'Depth (mm)', height: 'Height (mm)', length: 'Length (mm)', seat: 'Seat height (mm)' };

export function libraryPart(): Part {
  const s = section('Furniture and fittings');
  const o = tools.options;
  let list: Json[] = [];
  let sig = '';
  const pick = selectCtl('Object', [['table', 'Table']], () => { o.object = pick.get(); o.objectParams = {}; sizes(); tools.refresh(); });
  const slot = el('<div class="bim-slot bim-pick-fields"></div>');
  const turn = numberCtl('Object rotation (degrees)', 0, () => { o.rotation = turn.get() ?? 0; });
  const unit = selectCtl('The file is in', [['mm', 'Millimetres'], ['cm', 'Centimetres'], ['m', 'Metres'], ['in', 'Inches']]);
  const rep = note('');
  const sizes = (): void => {
    const spec = (list.find((x) => x.name === pick.get())?.params ?? []) as Json[];
    slot.replaceChildren(...spec.map((p) => {
      const c = numberCtl(WORDS[String(p.name)] ?? String(p.name), Number(p.default ?? 0), () => { o.objectParams = { ...(o.objectParams as Json), [String(p.name)]: c.get() ?? p.default }; tools.refresh(); });
      return c.el;
    }));
    o.objectSize = ['width', 'length', 'depth'].reduce<Record<string, number>>((a, k) => { const p = spec.find((x) => x.name === k); if (p) a[k] = Number(p.default); return a; }, {});
    setClass(slot, 'is-off', !spec.length);
  };
  s.body.append(pick.el, slot, turn.el, buttons(button('Place in the view', () => tools.set('object'), 'primary'), button('Add from a file...', () => void pickPath('open', 'Add an Object to the Library', '', FILES, 'Add').then(async (p) => {
    if (!p) return;
    const name = (p.split(/[\\/]/).pop() ?? 'object').replace(/\.[^.]+$/, '');
    const r = await bim.build<Json>('POST', 'objects', { path: p, name, unit: unit.get() });
    if (!r) return;
    const x = r.result as Json;
    rep.set(`${x.name}${x.size ? ` · ${(x.size as number[]).join(' x ')} mm` : ''}`);
    o.object = x.name;
  }))), unit.el, rep.el);
  const paint = (): void => {
    const next = `${bim.docId}|${bim.building?.object_names ?? ''}`;
    if (!bim.docId || !bim.building || next === sig) return;
    sig = next;
    void req<Json>('GET', docUrl(bim.docId, 'building/objects')).then((r) => {
      list = (r.objects ?? []) as Json[];
      const groups = new Map<string, HTMLOptGroupElement>();
      for (const x of list) {
        const g = String(x.group ?? 'This project');
        if (!groups.has(g)) { const n = document.createElement('optgroup'); n.label = t(g); groups.set(g, n); }
        groups.get(g)?.append(new Option(t(String(x.label ?? x.name)), String(x.name)));
      }
      const sel = pick.input as HTMLSelectElement;
      sel.replaceChildren(...groups.values());
      sel.value = list.some((x) => x.name === o.object) ? String(o.object) : 'table';
      sizes();
    }).catch(() => undefined);
  };
  return { root: s.root, paint };
}
