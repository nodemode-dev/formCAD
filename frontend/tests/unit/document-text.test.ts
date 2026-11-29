import { afterEach, describe, expect, it } from 'vitest';
import { NodeView, type WidgetHost } from '../../src/graph/node-view';
import type { NodeRecord } from '../../src/graph/types';
import { DesignTableDialog } from '../../src/part/config-ui';
import { docStore } from '../../src/ui/doc-store';
import { engine, jsonResponse } from './support';

const MARKUP = '"><img src="x" data-from-file="1"><b class="injected">bold</b>';

const host: WidgetHost = {
  edit: () => undefined,
  tree: async () => ({ items: [], total: 0, page: 0 } as never),
  settingsOf: () => ({}),
  node: () => undefined,
};

const record = (name: string): NodeRecord => ({
  id: 'n1', type: 'pack.missing', nickname: '', enabled: true, preview: true,
  inputs: [{ id: 'n1.a', name, access: 'item', mods: {} }],
  outputs: [{ id: 'n1.r', name, access: 'item', mods: {} }],
  settings: {}, x: 0, y: 0,
});

afterEach(() => {
  document.body.replaceChildren();
  docStore.activeId = null;
});

describe('names read from a document are shown as text', () => {
  it('a graph port name with markup in it stays the port name and adds no elements', () => {
    const view = new NodeView(record(MARKUP), undefined, host);
    document.body.append(view.el);
    expect(view.el.querySelector('img, b.injected')).toBeNull();
    const dots = [...view.el.querySelectorAll<HTMLElement>('.gx-dot')];
    expect(dots.map((d) => d.dataset.port)).toEqual([MARKUP, MARKUP]);
    expect(dots.every((d) => d.attributes.length === 3)).toBe(true);
  });

  it('a design table column label with markup in it is shown as the label text', async () => {
    docStore.activeId = 'D1';
    engine((method, url) => {
      if (url.includes('/designtable')) return jsonResponse(200, { active: '', columns: [{ id: `param:${MARKUP}`, kind: 'param', key: MARKUP, label: MARKUP }], rows: [{ name: 'Default', description: '', cells: {} }] });
      if (url.includes('/parameters')) return jsonResponse(200, { parameters: [] });
      if (url.includes('/bodies')) return jsonResponse(200, { bodies: [] });
      return jsonResponse(200, {});
    });
    const dialog = new DesignTableDialog();
    await dialog.showFor();
    const root = dialog.scrim.querySelector('.dt-head') as HTMLElement;
    expect(root).not.toBeNull();
    expect(root.querySelector('img, b.injected')).toBeNull();
    expect([...root.querySelectorAll('.dt-h')].map((h) => h.textContent)).toContain(MARKUP);
  });
});
