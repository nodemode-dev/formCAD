import { beforeEach, describe, expect, it, vi } from 'vitest';

describe('the kind of a file on the start page', () => {
  beforeEach(() => { localStorage.clear(); vi.resetModules(); });

  it('is kept over a restart, names its trade and tells the panels before the file opens', async () => {
    const first = (await import('../../src/ui/trade/trade-list')).fileKinds;
    expect(first.label('/p/frame.fcad')).toBeUndefined();
    first.note('/p/frame.fcad', 'steel');
    first.note('/p/house.fcad', 'bim');
    first.note('/p/plate.fcad', 'part');
    vi.resetModules();
    const again = (await import('../../src/ui/trade/trade-list')).fileKinds;
    expect([again.label('/p/frame.fcad')?.[0], again.label('/p/house.fcad')?.[0], again.label('/p/plate.fcad')?.[0]]).toEqual(['Steel', 'Building', 'Part']);
    const areas: string[] = [];
    again.area = (a) => areas.push(a);
    for (const p of ['/p/frame.fcad', '/p/house.fcad', '/p/plate.fcad', '/p/unknown.fcad']) again.expect(p);
    expect(areas).toEqual(['steel', 'model']);
  });

  it('forgets the oldest files first', async () => {
    const { fileKinds } = await import('../../src/ui/trade/trade-list');
    for (let i = 0; i < 320; i++) fileKinds.note(`/p/${i}.fcad`, 'part');
    expect(fileKinds.label('/p/0.fcad')).toBeUndefined();
    expect(fileKinds.label('/p/319.fcad')?.[0]).toBe('Part');
    expect(Object.keys(JSON.parse(localStorage.getItem('formCAD.fileKinds') ?? '{}')).length).toBe(300);
  });
});

describe('grid lines in the view', () => {
  it('run where the building has them, straight, skewed and curved', async () => {
    const { linePoints } = await import('../../src/ui/trade/grid-points');
    expect(linePoints({ axis: 'x', offset: 6000, start: -2000, end: 14000 })).toEqual([[6000, -2000], [6000, 14000]]);
    expect(linePoints({ axis: 'y', offset: 6000, start: -2000, end: 20000 })).toEqual([[-2000, 6000], [20000, 6000]]);
    expect(linePoints({ axis: 'free', kind: 'line', p0: [0, 0], p1: [5, 7] })).toEqual([[0, 0], [5, 7]]);
    const arc = linePoints({ axis: 'free', kind: 'arc', center: [100, 0], radius: 50, a0: 0, a1: 90 });
    expect(arc[0]).toEqual([150, 0]);
    expect(arc[arc.length - 1][0]).toBeCloseTo(100);
    expect(arc[arc.length - 1][1]).toBeCloseTo(50);
    for (const [x, y] of arc) expect(Math.hypot(x - 100, y)).toBeCloseTo(50);
  });
});

describe('an error on the missing geometry kernel', () => {
  beforeEach(() => { localStorage.clear(); vi.resetModules(); document.body.innerHTML = '<div id="toast-root"></div>'; });

  it('comes once, with a button that installs it', async () => {
    const { toast, noticeHistory } = await import('../../src/ui/toast');
    const { commands } = await import('../../src/ui/commands');
    const { kernelOffer } = await import('../../src/ui/guide/kernel-offer');
    const install = vi.fn();
    commands.add({ id: 'install-kernel', label: 'Install Kernel...', run: install });
    toast('The file could not be read.', 'error');
    toast('Extrude1: No kernel is installed.', 'error');
    await Promise.resolve();
    const shown = Array.from(document.querySelectorAll<HTMLElement>('.cv-toast'));
    expect(shown.map((n) => n.dataset.text)).toEqual(['The file could not be read.', 'Extrude1: No kernel is installed.']);
    expect(shown[0].querySelector('.cv-toast-action')).toBeNull();
    const button = shown[1].querySelector<HTMLElement>('.cv-toast-action');
    expect(button?.textContent).toBe('Install kernel');
    expect(noticeHistory().length).toBe(2);
    button?.click();
    expect(install).toHaveBeenCalledTimes(1);
    expect(kernelOffer.installing).toBe(true);
  });
});
