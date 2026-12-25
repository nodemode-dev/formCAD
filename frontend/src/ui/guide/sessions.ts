import type { Feature } from '../../part/api';
import { stored } from '../dom';

export const DONE_KEY = 'formCAD.guidesDone';

export type GuideId = 'plan' | 'bracket';

export interface GuideEntity { kind: string; owner?: string; closed?: boolean; vertices?: Array<{ p: number[] }>; start?: number[]; end?: number[] }
export interface GuideLook { space: string; entities: readonly GuideEntity[]; features: readonly Feature[]; exports: readonly string[] }
export interface GuideStep {
  title: string;
  text: string;
  keys?: readonly string[];
  tool?: string;
  done: (now: GuideLook, atStart: GuideLook) => boolean;
}
export interface GuideSession {
  id: GuideId;
  title: string;
  line: string;
  icon: string;
  art: string;
  template: string;
  name: string;
  end: string;
  view?: { x: number; y: number; height: number };
  vars?: Readonly<Record<string, number>>;
  kernel?: boolean;
  steps: readonly GuideStep[];
}

type Box = [number, number, number, number];

const points = (e: GuideEntity): number[][] => (e.vertices ? e.vertices.map((v) => v.p) : e.start && e.end ? [e.start, e.end] : []);
const boxOf = (e: GuideEntity): Box => {
  const p = points(e);
  return [Math.min(...p.map((q) => q[0])), Math.min(...p.map((q) => q[1])), Math.max(...p.map((q) => q[0])), Math.max(...p.map((q) => q[1]))];
};
const inside = (a: Box, b: Box): boolean => a[0] > b[0] && a[1] > b[1] && a[2] < b[2] && a[3] < b[3];
const outlines = (l: GuideLook, owner: string): GuideEntity[] => l.entities.filter((e) => e.owner === owner && e.kind === 'lwpolyline' && e.closed && (e.vertices?.length ?? 0) >= 3);
const inSketch = (l: GuideLook): boolean => l.space.startsWith('sketch:');
const built = (l: GuideLook, ...types: string[]): Feature[] => l.features.filter((f) => types.includes(f.type) && (f.state.status === 'ok' || f.state.status === 'warning'));
const sketches = (l: GuideLook): Feature[] => l.features.filter((f) => f.type === 'sketch');
const drawn = (l: GuideLook, kinds: readonly string[]): number => l.entities.filter((e) => e.owner === l.space && kinds.includes(e.kind)).length;
const walls = (l: GuideLook): boolean => {
  const boxes = outlines(l, 'model').map(boxOf);
  return boxes.some((a) => boxes.some((b) => inside(a, b)));
};
const heights = (l: GuideLook): string => built(l, 'extrude').map((f) => `${f.id}:${String(f.params.depth1)}`).join();

export const PLAN: GuideSession = {
  id: 'plan',
  title: 'Draw a small plan',
  line: 'Walls, a partition, dimensions and a room name, then a file to send.',
  icon: 'drawing',
  art: 'guidePlan',
  template: 'drawing-mm-a3',
  name: 'My first plan',
  end: 'That is a dimensioned plan. The same tools draw every other plan: outline, offset, lines, dimensions, text, export.',
  view: { x: 3000, y: 2000, height: 6400 },
  vars: { DIMSCALE: 50, TEXTSIZE: 150 },
  steps: [
    {
      title: 'Draw the outside of the walls',
      text: 'Choose Rectangle, then type the two corners below. Clicking two corners works too. Units are millimetres.',
      keys: ['0,0', '6000,4000'],
      tool: 'x:rectang',
      done: (l) => outlines(l, 'model').length > 0,
    },
    {
      title: 'Give the walls a thickness',
      text: 'Choose Offset and type 200. Click the outline, then click anywhere inside it. Press Enter to finish.',
      keys: ['200'],
      tool: 'x:offset',
      done: walls,
    },
    {
      title: 'Divide the room',
      text: 'Choose Line and type the two points below, then press Enter once more to stop. That is a partition.',
      keys: ['3600,200', '3600,3800'],
      tool: 'x:line',
      done: (l) => l.entities.some((e) => e.owner === 'model' && (e.kind === 'line' || (e.kind === 'lwpolyline' && !e.closed))),
    },
    {
      title: 'Dimension the long side',
      text: 'Choose Linear Dimension. Click the two lower corners of the outline, then click below it to place the number.',
      keys: ['0,0', '6000,0', '3000,-500'],
      tool: 'x:dimlinear',
      done: (l) => l.entities.some((e) => e.owner === 'model' && e.kind === 'dimension'),
    },
    {
      title: 'Dimension the short side',
      text: 'The same again for the two left corners, placed to the left of the plan.',
      keys: ['0,0', '0,4000', '-500,2000'],
      tool: 'x:dimlinear',
      done: (l) => l.entities.filter((e) => e.owner === 'model' && e.kind === 'dimension').length > 1,
    },
    {
      title: 'Name a room',
      text: 'Choose Multiline Text, click two corners of a box inside the plan, type a name and press OK.',
      tool: 'x:mtext',
      done: (l) => l.entities.some((e) => e.owner === 'model' && (e.kind === 'mtext' || e.kind === 'text')),
    },
    {
      title: 'Export it',
      text: 'Choose Export and give the file a name ending in .pdf to print or send it, or .dxf for another program.',
      tool: 'x:export',
      done: (l) => l.exports.length > 0,
    },
  ],
};

export const BRACKET: GuideSession = {
  id: 'bracket',
  title: 'Make a bracket',
  line: 'Sketch, extrude, hole and fillet, change a size, then export it.',
  icon: 'part',
  art: 'guideBracket',
  template: 'part',
  kernel: true,
  name: 'My first bracket',
  end: 'That is a parametric part. Every feature stays in the list: double-click one at any time and the part follows.',
  steps: [
    {
      title: 'Start a sketch',
      text: 'Every shape begins as a flat sketch. Choose Start Sketch, then Top plane.',
      tool: 'pt-sketch',
      done: (l) => inSketch(l) || sketches(l).length > 0,
    },
    {
      title: 'Draw the outline',
      text: 'Choose Rectangle and type the two corners below, each followed by Enter. Clicking two corners works too.',
      keys: ['0,0', '80,50'],
      tool: 'x:rectang',
      done: (l) => outlines(l, l.space).length > 0 || drawn(l, ['circle']) > 0 || drawn(l, ['line', 'arc']) > 2 || built(l, 'extrude').length > 0,
    },
    {
      title: 'Finish the sketch',
      text: 'Choose Finish Sketch. The view goes back to 3D.',
      tool: 'pt-finish-sketch',
      done: (l) => !inSketch(l) && sketches(l).length > 0,
    },
    {
      title: 'Give it height',
      text: 'Choose Extrude. The panel on the left shows the sketch; type 12 for Depth and press OK.',
      keys: ['12'],
      tool: 'pt-extrude',
      done: (l) => built(l, 'extrude').length > 0,
    },
    {
      title: 'Sketch on the top face',
      text: 'Click the top face so that it lights up, then choose Start Sketch. A sketch can lie on any flat face.',
      tool: 'pt-sketch',
      done: (l) => sketches(l).length > 1,
    },
    {
      title: 'Mark the centre of the hole',
      text: 'Choose Point and click where the hole belongs, or type the point below. Press Escape when it is placed.',
      keys: ['20,25'],
      tool: 'x:point',
      done: (l) => (inSketch(l) && drawn(l, ['point', 'circle']) > 0) || built(l, 'hole', 'extrude_cut').length > 0,
    },
    {
      title: 'Finish the sketch',
      text: 'Choose Finish Sketch again.',
      tool: 'pt-finish-sketch',
      done: (l) => !inSketch(l) && sketches(l).length > 1,
    },
    {
      title: 'Drill the hole',
      text: 'Choose Hole Builder. Type 10 for Diameter, set End condition to Through and press OK.',
      keys: ['10'],
      tool: 'pt-hole',
      done: (l) => built(l, 'hole', 'extrude_cut').length > 0,
    },
    {
      title: 'Round an edge',
      text: 'Click one of the upright edges at a corner, choose Fillet, type 8 for Radius and press OK.',
      keys: ['8'],
      tool: 'pt-fillet',
      done: (l) => built(l, 'fillet').length > 0,
    },
    {
      title: 'Change a size',
      text: 'Double-click the extrude in the Features list, type another Depth and press OK. The hole and the rounded edge follow.',
      keys: ['20'],
      done: (l, first) => heights(l) !== '' && heights(l) !== heights(first) && l.features.every((f) => f.state.status !== 'error'),
    },
    {
      title: 'Export it',
      text: 'Choose Export and give the file a name ending in .step for another CAD program or .stl for a 3D printer.',
      tool: 'x:export',
      done: (l) => l.exports.length > 0,
    },
  ],
};

export const SESSIONS: readonly GuideSession[] = [PLAN, BRACKET];

export const sessionOf = (id: string | undefined): GuideSession | undefined => SESSIONS.find((s) => s.id === id);

export function nextStep(session: GuideSession, from: number, now: GuideLook, atStart: GuideLook): number {
  return from < session.steps.length && session.steps[from].done(now, atStart) ? from + 1 : from;
}

export function finishedGuides(): string[] {
  try {
    const v: unknown = JSON.parse(stored(DONE_KEY) ?? '[]');
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [];
  } catch {
    return [];
  }
}
