import { MEDIA } from '../canvas/media';
import { commands } from '../ui/commands';
import { docStore } from '../ui/doc-store';
import type { DockPanel } from '../ui/dock';
import { el, patchList, q, setClass, setHidden, setText, setTitle } from '../ui/dom';
import { t } from '../ui/i18n';
import { icon } from '../ui/icons';
import { toast } from '../ui/toast';
import { button, buttons, checkCtl, numberCtl, section } from '../u8/ui';
import { view3d } from '../view3d/mount';
import { bodiesOf, direct, walk, type Node } from './api';
import { brush, brushButtons, materialRow, pictureRows } from './brush';
import type { DirectLive } from './live';
import type { DirectTools } from './manager';
import { PhotoTool } from './photo';
import { PlaceTool } from './place';

interface Row { n: Node; depth: number }

export function directPanel(tools: () => DirectTools | null, live: () => DirectLive | null): DockPanel {
  return {
    id: 'direct', label: 'Outliner', icon: 'viewList', order: 15,
    build(body) {
      const shut = new Set<string>();
      const picked = new Set<string>();
      const run = (command: string, args: Record<string, unknown>): void => { const h = tools(); if (h) void h.run(command, args); };
      const chosen = (): Node[] => {
        const out: Node[] = [];
        const look = (rows: Node[]): void => { for (const n of rows) { if (picked.has(n.id)) out.push(n); if (n.kids) look(n.kids); } };
        look(direct.state?.items ?? []);
        return out;
      };
      const handles = (): number[] => {
        const got = chosen().flatMap(bodiesOf);
        return got.length ? [...new Set(got)] : [...(view3d()?.vp?.sel.bodies ?? [])];
      };
      const need = (fn: (h: number[]) => void): void => { const h = handles(); if (h.length) fn(h); else toast(t('Select the bodies first.')); };

      const root = el('<div class="dx-panel"></div>');
      const tree = section('Model');
      const list = el('<div class="dx-list" role="tree"></div>');
      const none = el('<p class="u8-note"></p>');
      setText(none, t('Nothing here yet. Draw on the ground and pull it up.'));
      tree.body.append(list, none, buttons(
        button('Component', () => need((h) => run('component', { handles: h }))),
        button('Group', () => need((h) => run('bodygroup', { handles: h }))),
        button('Edit in place', () => need((h) => run('compedit', { handles: h })))), buttons(
        button('Make unique', () => need((h) => run('compunique', { handles: h }))),
        button('Ungroup', () => need((h) => run('compexplode', { handles: h }))),
        button('Delete', () => need((h) => { picked.clear(); run('bodydelete', { handles: h }); }))));

      const name = (row: HTMLElement, now: string, commit: (v: string) => void): void => {
        const text = q(row, '.dx-name');
        const box = el<HTMLInputElement>('<input class="cv-input dx-rename" type="text" spellcheck="false">');
        box.value = now;
        let done = false;
        const end = (ok: boolean): void => { if (done) return; done = true; box.replaceWith(text); const v = box.value.trim(); if (ok && v && v !== now) commit(v); };
        box.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') end(true); else if (e.key === 'Escape') end(false); });
        box.addEventListener('blur', () => end(true));
        text.replaceWith(box);
        box.focus();
        box.select();
      };

      const rowsNow = new Map<string, Row>();
      const make = (r: Row): HTMLElement => {
        const n = el<HTMLElement>(`<div class="dx-row" role="treeitem" tabindex="-1"><button class="dx-fold" type="button">${icon('chevronDown', 12)}</button><span class="dx-ico">${icon(r.n.kind === 'body' ? 'cube' : r.n.kind === 'group' ? 'array' : 'block', 14)}</span><span class="dx-name"></span><span class="dx-uses"></span><button class="dx-eye" type="button">${icon('eye', 14)}</button></div>`);
        const id = r.n.id;
        const at = (): Node | undefined => rowsNow.get(id)?.n;
        setTitle(q(n, '.dx-eye'), t('Show or hide'));
        setTitle(q(n, '.dx-fold'), t('Fold'));
        q(n, '.dx-fold').addEventListener('click', (e) => { e.stopPropagation(); if (shut.has(id)) shut.delete(id); else shut.add(id); paint(); });
        q(n, '.dx-eye').addEventListener('click', (e) => { e.stopPropagation(); const x = at(); if (x) run(x.hidden ? 'unisolateobjects' : 'hideobjects', { handles: bodiesOf(x) }); });
        n.addEventListener('click', (e) => {
          const add = e.ctrlKey || e.metaKey || e.shiftKey;
          if (!add) picked.clear();
          if (add && picked.has(id)) picked.delete(id); else picked.add(id);
          view3d()?.vp?.setSelection({ bodies: [...new Set(chosen().flatMap(bodiesOf))], faces: [], edges: [] }, true);
          paint();
        });
        q(n, '.dx-name').addEventListener('dblclick', () => { const x = at(); if (x) name(n, x.name, (v) => run('bodyrename', { item: x.kind === 'body' ? x.handle : x.id, name: v })); });
        n.addEventListener('pointerenter', () => { const x = at(); if (x && !tools()?.tool) view3d()?.vp?.light([], [], bodiesOf(x)); });
        n.addEventListener('pointerleave', () => { if (!tools()?.tool) view3d()?.vp?.light([]); });
        return n;
      };
      const fill = (n: HTMLElement, r: Row): void => {
        setText(n.querySelector('.dx-name'), r.n.name);
        setText(q(n, '.dx-uses'), (r.n.uses ?? 1) > 1 ? `x${r.n.uses}` : '');
        n.style.setProperty('--dx-depth', String(r.depth));
        setClass(n, 'has-kids', !!r.n.kids?.length);
        setClass(n, 'is-shut', shut.has(r.n.id));
        setClass(n, 'is-off', r.n.hidden);
        setClass(n, 'is-selected', picked.has(r.n.id));
        setClass(n, 'is-open', !!direct.state?.inside && direct.state.inside === r.n.id);
      };

      const lib = section('Components');
      const libList = el('<div class="dx-list is-short"></div>');
      const libNone = el('<p class="u8-note"></p>');
      setText(libNone, t('Select bodies and choose Component. Every copy follows when one is edited.'));
      const cuts = button('Cut an opening', () => {
        const one = definition();
        if (one) run('compopening', { component: one.id, on: !one.opening });
        else toast(t('Select a component, such as a window, first.'));
      });
      setTitle(cuts, t('The component cuts its own opening into the solid it stands on, and so does every copy'));
      const definition = (): { id: string; opening?: unknown } | undefined => {
        const sel = new Set(view3d()?.vp?.sel.bodies ?? []);
        let id = chosen().find((n) => n.kind === 'component')?.definition;
        if (!id && sel.size) walk(direct.state?.items ?? [], (n) => { if (!id && n.kind === 'component' && bodiesOf(n).some((h) => sel.has(h))) id = n.definition; });
        const rows = direct.state?.library ?? [];
        return rows.find((d) => d.id === (id || PlaceTool.component)) ?? (rows.length === 1 ? rows[0] : undefined);
      };
      lib.body.append(libList, libNone, buttons(cuts));

      const scenes = section('Scenes');
      const sceneList = el('<div class="dx-list is-short"></div>');
      const play = button('Play', () => { const l = live(); if (!l) return; if (l.playing) l.stop(); else void view3d()?.with3d(() => l.play(direct.state?.scenes ?? [])); });
      scenes.body.append(sceneList, buttons(button('Add scene', () => { const vp = view3d()?.vp; if (vp) run('viewscene', { action: 'add', camera: vp.getCamera() }); }), play));

      const sun = section('Sun and shadows');
      const cast = checkCtl('Shadows', false, () => run('sunlight', { shadows: cast.get() }));
      const date = el('<label class="cv-field"><span></span><input class="cv-input" type="date"></label>');
      setText(q(date, 'span'), t('Date'));
      const day = q<HTMLInputElement>(date, 'input');
      const time = el('<label class="cv-field"><span></span><input class="u8-slider" type="range" min="0" max="1439" step="5"></label>');
      const hour = q<HTMLInputElement>(time, 'input');
      const clock = (m: number): string => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
      const lat = numberCtl('Latitude', 0, () => run('sunlight', { lat: lat.get() ?? 0 }));
      const lon = numberCtl('Longitude', 0, () => run('sunlight', { lon: lon.get() ?? 0 }));
      day.addEventListener('change', () => { if (day.value) run('sunlight', { date: day.value }); });
      hour.addEventListener('input', () => setText(q(time, 'span'), `${t('Time')} ${clock(Number(hour.value))}`));
      hour.addEventListener('change', () => run('sunlight', { time: clock(Number(hour.value)) }));
      sun.body.append(cast.el, date, time, lat.el, lon.el);

      const boxes = section('Section boxes');
      const boxList = el('<div class="dx-list is-short"></div>');
      boxes.body.append(boxList, buttons(button('Section box', () => { void tools()?.choose('sectionbox'); }), button('Show everything', () => run('sectionbox', { show: '' }))));

      const photos = section('Site photos');
      const photoList = el('<div class="dx-list is-short"></div>');
      photos.body.append(photoList, buttons(button('Match a photo...', () => { commands.run('dx-photo'); })));

      const paintBox = section('Paint');
      const chips = el('<div class="dx-swatches" role="listbox"></div>');
      const own = el<HTMLInputElement>('<input type="color" class="dx-own">');
      setTitle(own, t('Own colour'));
      const armed = (on: boolean): void => { const h = tools(); if (h && (h.current === 'paint') !== on) void h.choose('paint'); };
      const take = (c: string): void => { brush.take({ kind: 'colour', colour: c }); armed(true); };
      for (const c of MEDIA.paints) {
        const b = el<HTMLButtonElement>('<button class="dx-swatch" type="button" role="option"></button>');
        b.dataset.colour = c;
        b.style.setProperty('--dx-swatch', c);
        setTitle(b, c);
        b.addEventListener('click', () => take(c));
        chips.appendChild(b);
      }
      own.addEventListener('change', () => take(own.value));
      chips.appendChild(own);
      const material = materialRow(() => armed(true));
      const picture = pictureRows(() => armed(true));
      const acts = brushButtons(() => tools()?.current === 'paint', armed);
      const swatches = (): void => {
        const now = brush.now.kind === 'colour' ? brush.now.colour : '';
        for (const b of Array.from(chips.querySelectorAll<HTMLElement>('.dx-swatch'))) setClass(b, 'is-on', b.dataset.colour === now);
        for (const p of [material, picture, acts]) p.paint();
      };
      brush.onChange(swatches);
      paintBox.body.append(chips, material.el, acts.el, picture.el);

      const simple = (host: HTMLElement, rows: Array<{ id: string; name: string; on: boolean; note: string }>, open: (id: string) => void, drop: ((id: string) => void) | null, renamed: ((id: string, v: string) => void) | null): void => {
        patchList(host, rows, {
          key: (r) => r.id,
          create: (r) => {
            const n = el<HTMLElement>(`<div class="dx-row is-plain" tabindex="-1"><span class="dx-name"></span><span class="dx-uses"></span>${drop ? `<button class="dx-eye" type="button">${icon('close', 12)}</button>` : ''}</div>`);
            n.addEventListener('click', () => open(r.id));
            if (renamed) q(n, '.dx-name').addEventListener('dblclick', () => name(n, q(n, '.dx-name').textContent ?? '', (v) => renamed(r.id, v)));
            const x = n.querySelector('.dx-eye');
            if (x && drop) { setTitle(x as HTMLElement, t('Remove')); x.addEventListener('click', (e) => { e.stopPropagation(); drop(r.id); }); }
            return n;
          },
          update: (n, r) => { setText(n.querySelector('.dx-name'), r.name); setText(q(n, '.dx-uses'), r.note); setClass(n, 'is-selected', r.on); },
        });
      };

      const paint = (): void => {
        const s = direct.state;
        const rows: Row[] = [];
        const lay = (items: Node[], depth: number): void => { for (const n of items) { rows.push({ n, depth }); if (n.kids && !shut.has(n.id)) lay(n.kids, depth + 1); } };
        lay(s?.items ?? [], 0);
        rowsNow.clear();
        for (const r of rows) rowsNow.set(r.n.id, r);
        patchList(list, rows, { key: (r) => r.n.id, create: make, update: fill });
        setHidden(none, rows.length > 0);
        setHidden(libNone, !!s?.library.length);
        const cut = !!definition()?.opening;
        setClass(cuts, 'is-on', cut);
        if (cuts.getAttribute('aria-pressed') !== String(cut)) cuts.setAttribute('aria-pressed', String(cut));
        simple(libList, (s?.library ?? []).map((d) => ({ id: d.id, name: d.name, on: PlaceTool.component === d.id && tools()?.current === 'place', note: `${d.opening ? `${t('opening')} · ` : ''}x${d.uses}` })), (id) => {
          PlaceTool.component = id;
          const h = tools();
          if (h?.current === 'place') h.set(null);
          void h?.choose('place');
          paint();
        }, null, (id, v) => run('bodyrename', { item: id, name: v }));
        simple(sceneList, (s?.scenes ?? []).map((c) => ({ id: c.id, name: c.name, on: false, note: '' })), (id) => { const c = direct.state?.scenes.find((x) => x.id === id); if (c) void view3d()?.with3d(() => live()?.show(c)); }, (id) => run('viewscene', { action: 'remove', id }), (id, v) => run('viewscene', { action: 'rename', id, name: v }));
        simple(boxList, (s?.boxes ?? []).map((b) => ({ id: b.id, name: b.name, on: b.on, note: '' })), (id) => run('sectionbox', { show: direct.state?.boxes.find((b) => b.id === id)?.on ? '' : id }), (id) => run('sectionbox', { remove: id }), null);
        simple(photoList, (s?.photos ?? []).map((p) => ({ id: p.id, name: p.name, on: tools()?.current === 'photo' && PhotoTool.id === p.id, note: '' })), (id) => {
          PhotoTool.id = id;
          const h = tools();
          if (h?.current === 'photo') h.set(null);
          void h?.choose('photo');
        }, (id) => { tools()?.set(null); view3d()?.vp?.setPhoto(null); run('photomatch', { remove: id }); }, null);
        if (s) {
          cast.set(s.sun.shadows);
          if (document.activeElement !== day && day.value !== s.sun.date) day.value = s.sun.date;
          const m = s.sun.time.split(':').map(Number);
          if (document.activeElement !== hour) hour.value = String((m[0] || 0) * 60 + (m[1] || 0));
          setText(q(time, 'span'), `${t('Time')} ${clock(Number(hour.value))}`);
          lat.set(s.sun.lat);
          lon.set(s.sun.lon);
        }
        setText(play, t(live()?.playing ? 'Stop' : 'Play'));
      };

      root.append(tree.root, lib.root, scenes.root, paintBox.root, sun.root, boxes.root, photos.root);
      body.appendChild(root);
      let doc = docStore.activeId;
      docStore.onChange(() => {
        if (docStore.activeId === doc) return;
        doc = docStore.activeId;
        picked.clear();
        shut.clear();
        PlaceTool.component = '';
        PhotoTool.id = '';
        paint();
        swatches();
      });
      direct.onChange(paint);
      document.addEventListener('formcad:direct', () => { paint(); swatches(); });
      document.addEventListener('formcad:selection', () => {
        const sel = new Set(view3d()?.vp?.sel.bodies ?? []);
        if (!sel.size) { if (picked.size) { picked.clear(); paint(); } return; }
        const mine = new Set(chosen().flatMap(bodiesOf));
        if (mine.size === sel.size && [...mine].every((h) => sel.has(h))) return;
        picked.clear();
        const look = (rows: Node[]): void => { for (const n of rows) { const b = bodiesOf(n); if (b.length && b.every((h) => sel.has(h))) picked.add(n.id); else if (n.kids) look(n.kids); } };
        look(direct.state?.items ?? []);
        paint();
      });
      swatches();
      paint();
      return { show: () => { if (!direct.state) direct.refresh(0); void brush.load(true); paint(); } };
    },
  };
}
