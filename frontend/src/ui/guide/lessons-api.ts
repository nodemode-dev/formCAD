import { call, type DocSummary } from '../../io/api';
import type { CourseInfo } from './sessions';

export type Mark = Record<string, unknown> | null;
export interface Started { doc: DocSummary; step: number; waiting: boolean; mark: Mark }
export interface Looked { step: number; passed: number; mark: Mark; over: boolean; files?: string[] }

const url = (course: string, lesson: string, what: string): string => `/api/demos/courses/${encodeURIComponent(course)}/${encodeURIComponent(lesson)}/${what}`;

let known: Promise<CourseInfo[]> | null = null;

export const lessonsApi = {
  courses(): Promise<CourseInfo[]> {
    known ??= call<{ courses: CourseInfo[] }>('GET', '/api/demos/courses').then((r) => r.courses).catch((e: unknown) => { known = null; throw e; });
    return known;
  },
  start: (course: string, lesson: string, step: number, beside: number): Promise<Started> => call('POST', url(course, lesson, 'start'), { step, beside }),
  prepare: (course: string, lesson: string, doc: string, step: number): Promise<{ step: number; waiting: boolean; mark: Mark }> => call('POST', url(course, lesson, 'prepare'), { doc, step }),
  look: (course: string, lesson: string, doc: string, step: number, mark: Mark, made: readonly string[]): Promise<Looked> => call('POST', url(course, lesson, 'look'), { doc, step, mark, made }),
  act: (course: string, lesson: string, doc: string, step: number, mark: Mark): Promise<Looked> => call('POST', url(course, lesson, 'do'), { doc, step, mark }),
};
