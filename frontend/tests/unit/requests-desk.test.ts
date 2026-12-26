import { expect, it } from 'vitest';
import { dueWord, matches, names, nextUp, tone } from '../../src/p16/rfi-parts';

const open = { number: 'RFI-001', title: 'Duct', question: 'Through the beam?', status: 'Open', kind: 'rfi', due: '2030-01-02', days_left: 3, late: false, mine: false, turn: { who: ['Anna'], what: 'answer' }, answers: [{ text: 'At grid C' }] };

it('the list shows who is next, how late it is and what belongs to a view', () => {
  expect([nextUp(open), nextUp({ ...open, mine: true }), nextUp({ ...open, turn: null })]).toEqual(['Anna to answer', 'You to answer', '']);
  expect([3, 0, -1, -4].map((days_left) => dueWord({ ...open, days_left }))).toEqual(['due 2030-01-02', 'due today', '1 day late', '4 days late']);
  expect(dueWord({ ...open, status: 'Draft' })).toBe('');
  expect([open, { ...open, late: true }, { ...open, mine: true }, { ...open, status: 'Closed' }, { ...open, verdict: 'Rejected' }].map(tone)).toEqual(['open', 'late', 'mine', 'done', 'back']);
  expect(['mine', 'open', 'late', 'all'].map((v) => matches(open, v, '', ''))).toEqual([false, true, false, true]);
  expect([matches(open, 'all', '', 'grid beam'), matches(open, 'all', '', 'grid door'), matches(open, 'all', 'round', '')]).toEqual([true, false, false]);
  expect(names(' Eva, Omar ;; Tom')).toEqual(['Eva', 'Omar', 'Tom']);
});
