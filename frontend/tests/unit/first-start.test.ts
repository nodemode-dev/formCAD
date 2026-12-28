import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { beforeEach, describe, expect, it } from 'vitest';
import type { DocSummary } from '../../src/io/api';
import { Dialog } from '../../src/ui/dialogs';
import { el } from '../../src/ui/dom';
import { inchPlace } from '../../src/ui/home-units';
import { manualPage } from '../../src/ui/manual-text';
import { readSession, sessionOf } from '../../src/ui/restore-session';
import { wordScore } from '../../src/ui/search-words';
import { inPlane } from '../../src/ui/status';
import { accentInk, contrast, readableAccent, THEMES } from '../../src/ui/themes';
import { fitTools } from '../../src/ui/tool-sets';

const doc = (id: string, path: string | null): DocSummary => ({ id, name: id, path, modified: '', rev: 0, kind: 'drawing', dirty: false });

describe('the units of the first drawing', () => {
  it.each([
    ['America/Chicago', ['en-US'], true], ['Pacific/Honolulu', ['en-US'], true], ['Europe/Berlin', ['en-US', 'de'], false], ['America/Toronto', ['en-CA'], false],
    ['America/Mexico_City', ['es-MX'], false], ['Asia/Tokyo', ['ja'], false], ['UTC', ['en-US'], true], ['Etc/UTC', ['en-GB'], false], ['', ['en'], false],
  ])('%s with %s', (zone, langs, inches) => { expect(inchPlace(zone, langs)).toBe(inches); });
});

describe('the last session', () => {
  beforeEach(() => localStorage.clear());

  it('keeps only drawings that have a file, with the one in front', () => {
    expect(sessionOf([doc('a', '/x/a.fcad'), doc('b', null), doc('c', '/x/c.dxf')], 'c')).toEqual({ open: ['/x/a.fcad', '/x/c.dxf'], active: '/x/c.dxf' });
    expect(sessionOf([doc('b', null)], 'b')).toEqual({ open: [], active: '' });
  });

  it('a broken record opens nothing', () => {
    for (const bad of ['', '[]', 'null', '{"open":4}', '{"open":[1,null,""]}', '{']) {
      localStorage.setItem('formCAD.session', bad);
      expect(readSession().open).toEqual([]);
    }
  });
});

describe('search by words', () => {
  it('puts the exact name first, then a beginning, then words of the label, then other words', () => {
    const scores = [wordScore('undo', 'Undo'), wordScore('undo', 'Undo All'), wordScore('undo', 'Steps to Undo'), wordScore('undo', 'Back', 'undo')] as number[];
    expect([...scores].sort((a, b) => b - a)).toEqual(scores);
    expect(new Set(scores).size).toBe(4);
  });

  it('needs every typed word, in any order, and ignores accents and dots', () => {
    expect(wordScore('ifc export', 'Export IFC...')).toBeGreaterThan(500);
    expect(wordScore('ifc cheese', 'Export IFC...')).toBeNull();
    expect(wordScore('decalage', 'Décalage')).toBe(1000);
  });
});

describe('the manual window', () => {
  const page = manualPage(readFileSync(resolve(__dirname, '../../../docs/MANUAL.md'), 'utf8'));
  const host = document.createElement('div');
  host.innerHTML = page.html;

  it('shows every chapter of the manual once, with its own place to jump to', () => {
    const source = readFileSync(resolve(__dirname, '../../../docs/MANUAL.md'), 'utf8');
    const heads = source.split('\n').filter((l) => /^#{2,3} /.test(l));
    expect(page.chapters.length).toBe(heads.length);
    expect(new Set(page.chapters.map((c) => c.id)).size).toBe(heads.length);
    for (const c of page.chapters) expect(host.querySelectorAll(`#${CSS.escape(`mn-${c.id}`)}`).length).toBe(1);
  });

  it('loses no words and shows no markdown signs', () => {
    const source = readFileSync(resolve(__dirname, '../../../docs/MANUAL.md'), 'utf8');
    const words = (s: string): number => (s.match(/[A-Za-z]{4,}/g) ?? []).length;
    expect(Math.abs(words(host.textContent ?? '') - words(source.replace(/\]\([^)]*\)/g, ']'))) / words(source)).toBeLessThan(0.002);
    const outside = host.cloneNode(true) as HTMLElement;
    outside.querySelectorAll('code').forEach((n) => n.remove());
    expect((outside.textContent ?? '').match(/\*\*|^#{1,6} /gm)).toBeNull();
  });

  it('html in the text stays text and only safe links lead out', () => {
    const made = manualPage('# A\n\n<img src=x onerror=alert(1)> [x](javascript:alert(1)) [ok](https://example.org)\n\n| a | b |\n| --- | --- |\n| `1` | 2 |');
    const box = document.createElement('div');
    box.innerHTML = made.html;
    expect(box.querySelector('img')).toBeNull();
    expect(Array.from(box.querySelectorAll('a'), (a) => a.getAttribute('href'))).toEqual(['https://example.org']);
    expect(box.querySelectorAll('td').length).toBe(2);
  });
});

describe('small text can be read in every theme', () => {
  const light = (h: string): number => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)).reduce((s, c, i) => s + c * [0.2126, 0.7152, 0.0722][i], 0);
  const ratio = (a: string, b: string): number => { const [x, y] = [light(a), light(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const mix = (a: string, b: string, p: number): string => `#${[1, 3, 5].map((i) => Math.round(parseInt(a.slice(i, i + 2), 16) * p + parseInt(b.slice(i, i + 2), 16) * (1 - p)).toString(16).padStart(2, '0')).join('')}`;
  const css = readFileSync(resolve(__dirname, '../../src/styles/tokens.css'), 'utf8');
  const shares = Array.from(css.matchAll(/--text-muted: color-mix\(in srgb, var\(--text-secondary\) (\d+)%/g), (m) => Number(m[1]) / 100);

  it.each(Object.entries(THEMES))('%s', (_id, theme) => {
    const v = theme.vars;
    expect(shares.length).toBe(2);
    const ink = theme.oled ? v['--text-muted'] : mix(v['--text-secondary'], v['--bg-primary'], theme.light ? shares[0] : shares[1]);
    for (const k of ['--bg-primary', '--bg-secondary', '--bg-tertiary', '--bg-node']) if (v[k]) expect(ratio(ink, v[k])).toBeGreaterThanOrEqual(4.5);
  });
});

describe('Tab in a dialog', () => {
  it('goes round inside the window', () => {
    document.body.innerHTML = '<button id="behind">x</button><div id="overlay-root"></div>';
    Element.prototype.getClientRects = function rects() { return [{}] as unknown as DOMRectList; };
    const d = new Dialog('Test');
    const field = el<HTMLInputElement>('<input>');
    d.body.append(field);
    const ok = d.button('OK', 'primary', () => d.close());
    (document.getElementById('behind') as HTMLElement).focus();
    d.open(field);
    const tab = (shiftKey = false): boolean => (document.activeElement as HTMLElement).dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', shiftKey, bubbles: true, cancelable: true }));
    ok.focus();
    expect(tab()).toBe(false);
    expect(document.activeElement).toBe(d.scrim.querySelector('[data-close]'));
    tab(true);
    expect(document.activeElement).toBe(ok);
    ok.blur();
    tab();
    expect(d.scrim.contains(document.activeElement)).toBe(true);
    d.close();
    expect(document.activeElement?.id).toBe('behind');
  });
});

describe('words in the accent colour can be read', () => {
  it.each(Object.entries(THEMES))('%s', (_id, theme) => {
    for (const accent of ['#9a7bd8', '#f97316', '#ffe14d', '#1d4ed8', '#7c7c7c']) {
      const c = readableAccent(accent, theme);
      for (const k of ['--bg-primary', '--bg-secondary', '--bg-tertiary', '--bg-node']) if (theme.vars[k]) expect(contrast(c, theme.vars[k])).toBeGreaterThanOrEqual(4.5);
      expect(contrast(c, accentInk(c))).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('an accent that can be read already stays as chosen', () => {
    expect(readableAccent('#9a7bd8', THEMES['form-dark'])).toBe('#9a7bd8');
    expect(readableAccent('#9a7bd8', THEMES['light'])).not.toBe('#9a7bd8');
  });
});

describe('folding tools', () => {
  const widths = [[60, 60, 60, 60], [60, 60, 60, 60, 60, 60, 60, 60], [60, 60, 60], [120, 60]], heads = [60, 60, 60, 60];
  const total = (counts: number[]): number => counts.reduce((sum, n, g) => sum + Math.max(heads[g], widths[g].slice(0, n).reduce((a, b) => a + b, 0)) + 17, 0);

  it('fits every width down to one tool for each group and shows all when there is room', () => {
    expect(fitTools(widths, heads, 2000, 17)).toEqual([4, 8, 3, 2]);
    for (let room = 370; room < 1200; room += 10) {
      const counts = fitTools(widths, heads, room, 17);
      expect(total(counts)).toBeLessThanOrEqual(room);
      expect(Math.min(...counts)).toBeGreaterThanOrEqual(1);
    }
    expect(Math.min(...fitTools(widths, heads, 640, 17))).toBe(2);
  });
});

describe('the pointer in a coordinate system of your own', () => {
  it('is counted from its origin and along its axes', () => {
    const p = inPlane({ x: 10, y: 60, z: 3 }, { origin: [10, 20, 1], angle: 90 });
    expect([p.x, p.y, p.z].map((v) => Math.round(v * 1e9) / 1e9)).toEqual([40, 0, 2]);
    expect(inPlane({ x: 1, y: 2 }, null)).toEqual({ x: 1, y: 2, z: 0 });
  });
});
