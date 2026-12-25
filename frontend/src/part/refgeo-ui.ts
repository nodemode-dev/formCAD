import { events } from '../io/events';
import type { DockPanel } from '../ui/dock';
import { docStore } from '../ui/doc-store';
import { fillSelect } from '../p12/kit';
import { el, patchList, q, setClass, setText, setTitle } from '../ui/dom';
import { t } from '../ui/i18n';
import { icon } from '../ui/icons';
import { gate, MODEL } from '../ui/panel-gate';
import { toast } from '../ui/toast';
import { view3d } from '../view3d/mount';
import type { Viewport3D } from '../view3d/viewport';
import { part, type RefGeoItem } from './api';
import { messageOf } from './store';

const KIND_ICON: Record<string, string> = { plane: 'ftPlane', axis: 'ftAxis', point: 'point', cs: 'ftCs' };

let items: RefGeoItem[] = [];
let doc = '';
let timer = 0;
let seq = 0;
const watchers = new Set<() => void>();

/** Planes have no end, so each is drawn over the middle of the model instead of around the world origin. */
function placed(vp: Viewport3D): RefGeoItem[] {
  if (!vp.model.bodies.length) return items;
  const { min, max } = vp.bounds();
  const mid = min.map((v, i) => (v + max[i]) / 2);
  return items.map((it) => {
    const g = it.geometry, o = g.origin, z = g.z;
    if (it.kind !== 'plane' || !o || !z || !mid.every(Number.isFinite)) return it;
    const off = z.reduce((s, c, i) => s + c * (mid[i] - o[i]), 0);
    return { ...it, geometry: { ...g, origin: mid.map((v, i) => v - off * z[i]) as [number, number, number] } };
  });
}

function push(): void {
  const show = (): void => { const vp = view3d()?.vp; if (vp) vp.setReference(placed(vp)); };
  if (view3d()?.vp) show();
  else window.setTimeout(show, 600);
}

export async function loadReference(): Promise<void> {
  const id = docStore.activeId;
  const n = ++seq;
  if (!id) { items = []; doc = ''; push(); for (const w of watchers) w(); return; }
  try {
    const list = await part.refgeo(id);
    if (n !== seq || id !== docStore.activeId) return;
    items = list.items;
    doc = id;
  } catch {
    items = [];
  }
  push();
  for (const w of watchers) w();
}

export const referenceItems = (): RefGeoItem[] => items;

const refAllow = gate(['refgeo', 'features'], MODEL, () => later());

function later(): void {
  window.clearTimeout(timer);
  timer = window.setTimeout(() => { if (refAllow()) void loadReference(); }, 140);
}

export function watchReference(): void {
  events.on('doc', (e) => { if (e.id === docStore.activeId) later(); });
  let last = docStore.activeId;
  docStore.onChange(() => { if (docStore.activeId !== last) { last = docStore.activeId; seq++; items = []; push(); for (const w of watchers) w(); later(); } });
  document.addEventListener('formcad:view3d', later);
  later();
}

const FACE = 'face:';
const MIDDLE = 'middle:';
let from: HTMLSelectElement | null = null;
let far: HTMLInputElement | null = null;

function choices(): void {
  if (!from) return;
  const planes = items.filter((i) => i.kind === 'plane').map((i): [string, string] => [i.name, i.name]);
  fillSelect(from, [['XY', t('Top plane')], ['XZ', t('Front plane')], ['YZ', t('Right plane')], [FACE, t('The selected face')], [MIDDLE, t('Middle of two selected faces')], ...planes]);
}

function newPlane(): HTMLElement {
  const box = el<HTMLElement>(
    '<div class="rg-new"><label class="pp-row"><span class="pp-lab"></span><select class="cv-input pp-in"></select></label>' +
    '<label class="pp-row"><span class="pp-lab"></span><input class="cv-input pp-in" type="text" inputmode="decimal" spellcheck="false" autocomplete="off" value="10"></label>' +
    '<button class="cv-btn cv-btn-primary rg-add" type="button"></button></div>');
  const labels = box.querySelectorAll('.pp-lab');
  setText(labels[0], t('Parallel to'));
  setText(labels[1], t('Distance'));
  setText(q(box, '.rg-add'), t('New plane'));
  from = q<HTMLSelectElement>(box, 'select');
  far = q<HTMLInputElement>(box, 'input');
  from.addEventListener('change', () => { if (far && from) far.disabled = from.value === MIDDLE; });
  q(box, '.rg-add').addEventListener('click', () => { void makePlane(); });
  far.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); void makePlane(); } });
  return box;
}

async function makePlane(): Promise<void> {
  const id = docStore.activeId;
  if (!id || !from || !far) return;
  const faces = (view3d()?.vp?.sel.faces ?? []).map((f) => ({ body: f.body, face: f.face }));
  const want = from.value === MIDDLE ? 2 : from.value === FACE ? 1 : 0;
  if (want && faces.length !== want) {
    toast(t(want === 2 ? 'Select two parallel flat faces in the 3D view first.' : 'Select a flat face in the 3D view first.'));
    return;
  }
  const text = far.value.trim();
  const distance = text !== '' && Number.isFinite(Number(text)) ? Number(text) : text;
  const params = want === 2 ? { planes: faces } : { plane: want ? faces[0] : from.value, distance };
  try {
    await part.refgeoAdd(id, { kind: 'plane', method: want === 2 ? 'midplane' : 'offset', params });
    later();
  } catch (e) {
    toast(messageOf(e), 'error');
  }
}

export function startPlane(): void {
  document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: 'panel:reveal:refgeo' } }));
  window.setTimeout(() => {
    if (!from || !far) return;
    const n = view3d()?.vp?.sel.faces.length ?? 0;
    if (n) { from.value = n === 2 ? MIDDLE : FACE; far.disabled = n === 2; }
    far.focus({ preventScroll: true });
    far.select();
  }, 60);
}

export function refGeoPanel(): DockPanel {
  return {
    id: 'refgeo',
    label: 'Reference Geometry',
    icon: 'ftPlane',
    order: -0.4,
    build: (body) => {
      body.appendChild(el('<div class="rg"><div class="rg-list"></div><p class="rg-empty"></p></div>'));
      const list = q(body, '.rg-list');
      const empty = q(body, '.rg-empty');
      setText(empty, t('No planes, axes, points or coordinate systems yet.'));
      body.appendChild(newPlane());
      const paint = (): void => {
        choices();
        patchList<RefGeoItem>(list, items, {
          key: (i) => i.name,
          create: (i) => {
            const n = el<HTMLElement>(`<div class="rg-row"><span class="rg-ico"></span><span class="rg-name"></span><button class="rg-eye" type="button" aria-label="Show or hide"></button><button class="rg-eye rg-del" type="button">${icon('delete', 14)}</button></div>`);
            const del = q(n, '.rg-del');
            setTitle(del, t('Delete'));
            del.setAttribute('aria-label', t('Delete'));
            del.addEventListener('click', () => {
              const id = docStore.activeId;
              if (id) part.refgeoRemove(id, i.name).then(() => later()).catch((e: unknown) => toast(messageOf(e), 'error'));
            });
            q(n, '.rg-eye').addEventListener('click', () => {
              const id = docStore.activeId;
              const cur = items.find((x) => x.name === i.name);
              if (!id || !cur) return;
              part.refgeoEdit(id, cur.name, { visible: !cur.visible }).then(() => later()).catch((e: unknown) => toast(messageOf(e), 'error'));
            });
            return n;
          },
          update: (n, i) => {
            const ico = q(n, '.rg-ico');
            if (ico.dataset.k !== i.kind) { ico.dataset.k = i.kind; ico.innerHTML = icon(KIND_ICON[i.kind] ?? 'ftPlane', 16); }
            setText(q(n, '.rg-name'), i.name);
            const eye = q(n, '.rg-eye');
            const key = `${i.visible}`;
            if (eye.dataset.v !== key) { eye.dataset.v = key; eye.innerHTML = icon(i.visible ? 'eye' : 'eyeOff', 14); }
            n.title = i.status && i.status !== 'ok' ? (i.message ?? i.status) : `${i.kind} · ${i.method}`;
            setClass(n, 'is-error', i.status === 'error');
            setClass(n, 'is-hidden', !i.visible);
          },
        });
        setClass(empty, 'is-on', items.length === 0);
      };
      watchers.add(paint);
      paint();
      return { show: paint };
    },
  };
}

export const referenceDoc = (): string => doc;
