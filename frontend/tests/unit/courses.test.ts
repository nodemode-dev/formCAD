import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { CourseInfo } from '../../src/ui/guide/sessions';

const lesson = (id: string, steps: number) => ({ id, title: id, line: '', template: '', area: '', kernel: false, view: null, steps: Array.from({ length: steps }, () => ({ title: '', text: '', keys: [], tool: '', path: [] })) });
const course: CourseInfo = { id: 'plan', title: 'Drafting', line: '', end: '', lessons: [lesson('plan', 7), lesson('plate', 5), lesson('sheet', 5)] };
const load = () => import('../../src/ui/guide/sessions');

describe('the place in a course', () => {
  beforeEach(() => { localStorage.clear(); vi.resetModules(); });

  it('is the first lesson, then where it was left, then the next one that is not finished', async () => {
    const s = await load();
    expect(s.placeIn(course)).toEqual({ lesson: 'plan', step: 0 });
    s.keepPlace('plan', { lesson: 'plan', step: 4, path: '/p/plan.fcad' });
    vi.resetModules();
    const again = await load();
    expect(again.placeIn(course)).toEqual({ lesson: 'plan', step: 4, path: '/p/plan.fcad' });
    again.keepPlace('plan', null);
    again.finishLesson(course, 'plan');
    expect(again.placeIn(course)).toEqual({ lesson: 'plate', step: 0 });
    again.keepPlace('plan', { lesson: 'gone', step: 1 });
    expect(again.placeIn(course).lesson).toBe('plate');
  });

  it('a course is finished only when all its lessons are', async () => {
    const s = await load();
    s.finishLesson(course, 'plan');
    s.finishLesson(course, 'sheet');
    expect(s.finishedGuides()).toEqual([]);
    s.finishLesson(course, 'plate');
    expect(s.finishedGuides()).toEqual(['plan']);
    expect(s.placeIn(course)).toEqual({ lesson: 'plan', step: 0 });
  });

  it('a session finished in an earlier version counts as the first lesson of its course', async () => {
    localStorage.setItem('formCAD.guidesDone', '["plan"]');
    const s = await load();
    expect(s.lessonsDone()).toEqual(['plan/plan']);
    expect(s.finishedGuides()).toEqual([]);
    expect(s.placeIn(course).lesson).toBe('plate');
  });
});
