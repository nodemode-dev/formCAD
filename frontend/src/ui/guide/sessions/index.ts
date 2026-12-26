import { stored } from '../../dom';

export const DONE_KEY = 'formCAD.guidesDone';
export const LESSONS_KEY = 'formCAD.lessonsDone';
const PLACES_KEY = 'formCAD.guidePlaces';

export type GuideId = 'plan' | 'bracket' | 'pushpull' | 'print' | 'building' | 'review' | 'takeoff' | 'civil' | 'steel' | 'agents';

export interface GuideSession { id: GuideId; title: string; line: string; icon: string; art: string }

export interface StepInfo { title: string; text: string; keys: string[]; tool: string; path: number[][]; writes?: boolean }
export interface LessonInfo { id: string; title: string; line: string; template: string; area: string; kernel: boolean; view: { x: number; y: number; height: number } | null; steps: StepInfo[] }
export interface CourseInfo { id: GuideId; title: string; line: string; end: string; lessons: LessonInfo[] }
export interface Place { lesson: string; step: number; path?: string }

/** The courses as the start page and the menus show them; their lessons come from the engine when one is opened. */
export const SESSIONS: readonly GuideSession[] = [
  { id: 'plan', title: 'Drafting', line: 'Draw a plan, change it, use layers and blocks, and plot it to scale.', icon: 'drawing', art: 'guidePlan' },
  { id: 'bracket', title: 'Parts', line: 'Sketch, extrude, turn, hollow out and change parts that remember every size.', icon: 'part', art: 'guideBracket' },
  { id: 'pushpull', title: 'Push and pull', line: 'Draw on any face, pull it into shape and use copies that follow.', icon: 'dxPush', art: 'dxPush' },
  { id: 'print', title: '3D printing', line: 'Get a part ready, lay it on the bed the best way and write the file for the printer.', icon: 'layers', art: 'layers' },
  { id: 'building', title: 'Buildings', line: 'Draw a house, name its rooms, and let it draw its own plans and lists.', icon: 'bim', art: 'bim' },
  { id: 'review', title: 'Drawing review', line: 'Mark up a PDF, answer comments and send the file back.', icon: 'revcloud', art: 'revcloud' },
  { id: 'takeoff', title: 'Takeoff and estimating', line: 'Measure areas, lengths and counts on a PDF and turn them into a price.', icon: 'measure', art: 'measure' },
  { id: 'civil', title: 'Civil', line: 'Ground from survey points, a pad, a road and drains.', icon: 'surface', art: 'surface' },
  { id: 'steel', title: 'Steel and rebar', line: 'Build a frame, connect it, reinforce a beam and write the files for the shop.', icon: 'bmColumn', art: 'bmColumn' },
  { id: 'agents', title: 'Agents and scripts', line: 'Type and script commands, and let an agent do the drawing while you check it.', icon: 'agent', art: 'agent' },
];

export const sessionOf = (id: string | undefined): GuideSession | undefined => SESSIONS.find((s) => s.id === id);

function words(key: string): string[] | null {
  try {
    const v: unknown = JSON.parse(stored(key) ?? 'null');
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : null;
  } catch {
    return null;
  }
}

/** Before there were courses, a finished session was the first lesson of what is now its course. */
export function lessonsDone(): string[] {
  return words(LESSONS_KEY) ?? (words(DONE_KEY) ?? []).filter((id) => id === 'plan' || id === 'bracket').map((id) => `${id}/${id}`);
}

export function finishedGuides(): string[] { return words(LESSONS_KEY) ? words(DONE_KEY) ?? [] : []; }

export function places(): Partial<Record<string, Place>> {
  try {
    const v: unknown = JSON.parse(stored(PLACES_KEY) ?? '{}');
    return v && typeof v === 'object' && !Array.isArray(v) ? v as Partial<Record<string, Place>> : {};
  } catch {
    return {};
  }
}

/** Where a course goes on: the place it was left at, else its first lesson that is not finished, else its beginning. */
export function placeIn(course: CourseInfo): Place {
  const kept = places()[course.id];
  const lesson = course.lessons.find((l) => l.id === kept?.lesson);
  if (kept && lesson && kept.step >= 0 && kept.step < lesson.steps.length) return kept;
  const done = lessonsDone();
  return { lesson: (course.lessons.find((l) => !done.includes(`${course.id}/${l.id}`)) ?? course.lessons[0]).id, step: 0 };
}

export function keepPlace(course: string, place: Place | null): void {
  const { [course]: _old, ...rest } = places();
  try { localStorage.setItem(PLACES_KEY, JSON.stringify(place ? { ...rest, [course]: place } : rest)); } catch { return; }
}

export function finishLesson(course: CourseInfo, lesson: string): void {
  const done = [...new Set([...lessonsDone(), `${course.id}/${lesson}`])];
  const whole = finishedGuides();
  if (course.lessons.every((l) => done.includes(`${course.id}/${l.id}`)) && !whole.includes(course.id)) whole.push(course.id);
  try {
    localStorage.setItem(LESSONS_KEY, JSON.stringify(done));
    localStorage.setItem(DONE_KEY, JSON.stringify(whole));
  } catch { return; }
}
