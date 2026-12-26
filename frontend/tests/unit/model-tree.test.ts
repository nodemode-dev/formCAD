import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../../src/p16/stage', () => ({ bimStage: {} }));

import { flatten } from '../../src/p16/tree-panel';
import { portions, windowed } from '../../src/p16/kit';

const model = (n: number) => ({ id: -1, guid: '', class: 'IfcProject', name: 'P', elements: [], children: [0, 1].map((k) => ({ id: -1, guid: `L${k}`, class: 'IfcBuildingStorey', name: `Level ${k}`, children: [], elements: Array.from({ length: n }, (_, i) => ({ id: k * n + i + 1, guid: `W${k * n + i}`, class: 'IfcWall', name: 'Wall' })) })) });

describe('the list of a very large model', () => {
  let host: HTMLElement;
  beforeEach(() => { host = document.createElement('div'); document.body.replaceChildren(host); Object.defineProperty(host, 'clientHeight', { value: 320 }); });

  it('holds every element, folds a storey and finds by name', () => {
    const all: Parameters<typeof flatten>[2] = [];
    flatten(model(10000), 0, all, '');
    expect(all.length).toBe(20003);
    expect(new Set(all.map((l) => l.key)).size).toBe(20003);
    const folded: typeof all = [];
    flatten(model(10000), 0, folded, '', new Set([all[1].key]));
    expect(folded.length).toBe(10003);
    const found: typeof all = [];
    flatten(model(10000), 0, found, 'w19999');
    expect(found.filter((l) => !l.group).map((l) => l.guid)).toEqual(['W19999']);
  });

  it('has only the rows in the page that are seen, also far down', () => {
    const list = windowed<number>(host, 22, (n) => { const d = document.createElement('p'); d.textContent = String(n); return d; }, () => undefined, String);
    list.set(Array.from({ length: 20000 }, (_, i) => i));
    expect(host.querySelectorAll('p').length).toBeLessThan(50);
    expect((host.firstElementChild as HTMLElement).style.height).toBe('440000px');
    list.show(15000);
    const seen = [...host.querySelectorAll('p')].map((p) => Number(p.textContent));
    expect(seen).toContain(15000);
    expect(seen.length).toBeLessThan(50);
    expect(seen).toEqual([...seen].sort((a, b) => a - b));
    list.set([1, 2]);
    expect(host.querySelectorAll('p').length).toBe(2);
  });

  it('gives a long table out in portions', () => {
    const got: number[] = [];
    const draw = portions<number>(host, (rows) => { got.push(rows.length); });
    draw(Array.from({ length: 5000 }, (_, i) => i));
    host.dispatchEvent(new Event('scroll'));
    expect(got).toEqual([200, 400]);
  });
});
