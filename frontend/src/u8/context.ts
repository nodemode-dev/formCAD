import * as THREE from 'three';
import type { DocSummary } from '../io/api';
import { docStore } from '../ui/doc-store';
import { el, q, setHidden, setText } from '../ui/dom';
import { t } from '../ui/i18n';
import { toast } from '../ui/toast';
import type { Palette } from '../view3d/kit';
import type { ViewLayer } from '../view3d/layer';
import { onView3d, snapSources, view3d } from '../view3d/mount';
import { parseScene } from '../view3d/scene-format';
import type { SnapPoint, Vec3 } from '../view3d/types';
import type { Viewport3D } from '../view3d/viewport';
import { ContextLinks } from './context-links';
import { buffer, docUrl, req, text } from './net';

type Ctx = NonNullable<DocSummary['in_context']>;

export class ContextLayer implements ViewLayer {
  readonly group = new THREE.Group();
  private readonly mat = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.18, depthWrite: false });
  private readonly edgeMat = new THREE.LineBasicMaterial({ transparent: true, opacity: 0.35 });
  private readonly bar: HTMLElement;
  private readonly links: ContextLinks;
  private rev = -1;
  private doc = '';
  private gen = 0;
  snaps: SnapPoint[] = [];

  constructor(private readonly vp: Viewport3D) {
    this.group.renderOrder = -1;
    this.bar = el(
      '<div class="u8-ctx-bar" role="toolbar" hidden>' +
      '<span class="u8-ctx-text"></span>' +
      '<button class="u8-ctx-save" type="button"></button>' +
      '<button class="u8-ctx-leave" type="button"></button>' +
      '</div>');
    q(this.bar, '.u8-ctx-save').addEventListener('click', () => void this.finish(true));
    q(this.bar, '.u8-ctx-leave').addEventListener('click', () => void this.finish(false));
    vp.host.append(this.bar);
    this.links = new ContextLinks(vp, this.bar);
    docStore.onChange(() => this.follow());
    this.follow();
  }

  private current(): Ctx | null {
    return docStore.current()?.in_context ?? null;
  }

  private follow(): void {
    const id = docStore.activeId ?? '';
    const ctx = this.current();
    setHidden(this.bar, !ctx);
    if (ctx) {
      setText(q(this.bar, '.u8-ctx-text'), `${t('Editing')} ${ctx.label} ${t('in')} ${ctx.host_name}`);
      setText(q(this.bar, '.u8-ctx-save'), t('Save and return'));
      setText(q(this.bar, '.u8-ctx-leave'), t('Return'));
      this.links.words();
    }
    const rev = ctx ? docStore.current()?.rev ?? 0 : -1;
    if (rev !== this.rev || (ctx ? id : '') !== this.doc) {
      this.rev = rev;
      void this.links.load();
    }
    const want = ctx ? id : '';
    if (want === this.doc) return;
    this.doc = want;
    this.group.visible = !!want;
    if (want) void this.load(want);
    else this.clear();
  }

  async load(id: string): Promise<void> {
    const gen = ++this.gen;
    let buf: ArrayBuffer | null = null;
    try { buf = await buffer(docUrl(id, 'assembly/context')); } catch { buf = null; }
    if (gen !== this.gen || !buf) return;
    const parsed = parseScene(buf);
    const next = new THREE.Group();
    const snaps: SnapPoint[] = [];
    const near: Array<{ mesh: THREE.Mesh; key: string; triFace: Uint32Array }> = [];
    for (const b of parsed.bodies) {
      if (!b.positions.length) continue;
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(b.positions, 3));
      g.setIndex(new THREE.BufferAttribute(b.indices, 1));
      const mesh = new THREE.Mesh(g, this.mat);
      next.add(mesh);
      if (b.instance) near.push({ mesh, key: b.instance, triFace: b.triFace });
      next.add(new THREE.LineSegments(new THREE.EdgesGeometry(g, 30), this.edgeMat));
      for (const s of b.snaps) snaps.push({ ...s, body: -1 });
    }
    this.clear();
    for (const c of [...next.children]) this.group.add(c);
    this.group.add(this.links.shine);
    this.links.set(near);
    this.snaps = snaps;
    this.vp.invalidate();
    void view3d()?.refresh();
  }

  private clear(): void {
    this.group.remove(this.links.shine);
    this.links.set([]);
    for (const c of [...this.group.children]) {
      this.group.remove(c);
      const g = (c as THREE.Mesh).geometry;
      if (g) g.dispose();
    }
    this.snaps = [];
    this.vp.invalidate();
  }

  snapsFor(doc: string): SnapPoint[] {
    return doc === this.doc ? this.snaps : [];
  }

  private async finish(save: boolean): Promise<void> {
    const id = docStore.activeId;
    const ctx = this.current();
    if (!id || !ctx) return;
    try {
      await req('POST', docUrl(id, 'assembly/context/finish'), { save });
      await docStore.refresh();
      docStore.switchTo(ctx.host);
    } catch (e) {
      toast(text(e), 'error');
    }
  }

  bounds(): { min: Vec3; max: Vec3 } | null {
    if (!this.group.children.length) return null;
    const b = new THREE.Box3().setFromObject(this.group);
    return { min: [b.min.x, b.min.y, b.min.z], max: [b.max.x, b.max.y, b.max.z] };
  }

  palette(pal: Palette): void {
    this.mat.color.copy(pal.edgeSoft);
    this.edgeMat.color.copy(pal.edgeSoft);
    this.links.palette(pal);
    this.vp.invalidate();
  }

  dispose(): void {
    this.clear();
    this.links.dispose();
    this.mat.dispose();
    this.edgeMat.dispose();
    this.bar.remove();
  }
}

export let contextLayer: ContextLayer | null = null;

function attach(vp: Viewport3D): void {
  if (contextLayer) return;
  contextLayer = new ContextLayer(vp);
  vp.addLayer(contextLayer);
  contextLayer.palette(vp.kit.palette);
}

snapSources.push((doc) => contextLayer?.snapsFor(doc) ?? []);
document.addEventListener('formcad:view3d-created', (e) => { attach((e as CustomEvent<{ vp: Viewport3D }>).detail.vp); });
onView3d((c) => { if (c.vp) attach(c.vp); });

export async function editInContext(host: string, cid: string): Promise<void> {
  try {
    const r = await req<{ doc: DocSummary }>('POST', docUrl(host, `assembly/components/${encodeURIComponent(cid)}/edit-in-context`), {});
    await docStore.refresh();
    docStore.switchTo(r.doc.id);
  } catch (e) {
    toast(text(e), 'error');
  }
}
