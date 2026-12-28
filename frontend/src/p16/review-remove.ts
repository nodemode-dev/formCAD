import { confirmAction } from '../ui/dialogs';
import { pickPath } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { docUrl, req, text } from '../u8/net';
import { button, buttons, checkCtl, note, reportBox, section, textField, tip } from './kit';
import { useTool } from './review-kit';
import { allMarks } from './review-marks';
import { REMOVAL } from './review-math';
import { bim, type Json } from './store';

export const isRemoval = (m: Json): boolean => m.subject === REMOVAL;
const enc = encodeURIComponent;

/** Each word that can still be read, with its places: the ones outside the sheets first, and those of names before those of ordinary words. */
export function stillLines(rows: Json[]): string[] {
  const by = new Map<string, { places: Set<string>; sheets: Set<number>; all: number }>();
  for (const x of rows) {
    const word = String(x.text ?? ''), at = by.get(word) ?? { places: new Set<string>(), sheets: new Set<number>(), all: 0 };
    by.set(word, at);
    if (x.page) { at.sheets.add(Number(x.page)); at.all = Math.max(at.all, Number(x.pages ?? 0)); } else at.places.add(t(String(x.where)));
  }
  return [...by].sort(([, a], [, b]) => b.places.size - a.places.size || a.all - b.all).map(([word, at]) => {
    const some = [...at.sheets].slice(0, 5), all = Math.max(at.all, at.sheets.size);
    const sheets = some.length ? [`${t('page')} ${some.join(', ')}${all > some.length ? `, ... (${all} ${t('sheets')})` : ''}`] : [];
    return `${word ? `${word}: ` : ''}${[...at.places, ...sheets].join(', ')}`;
  });
}

export function removeSection(): { root: HTMLElement; paint(): void } {
  const s = section('Remove for good');
  s.root.classList.add('rvw-removal');
  const words = textField('Words to find', '');
  const whole = checkCtl('Whole words only', true);
  const count = note('');
  const rep = reportBox(10);
  let busy = false;
  const mark = async (): Promise<void> => {
    const list = words.get().split(',').map((w) => w.trim()).filter(Boolean);
    if (!list.length) { words.input.focus(); return; }
    rep.set([t('Searching...')]);
    try {
      const r = (await req<{ result: Json }>('POST', docUrl(bim.docId, `review/sets/${enc(bim.rset)}/redact/mark`), { words: list, whole: whole.get() })).result;
      rep.set([Number(r.places) ? `${r.places} ${t('places marked')} · ${(r.pages as number[]).length} ${t('sheets')}` : t('The words are not in the text of this set. Words in pictures have to be marked by hand.')], !Number(r.places));
      bim.schedule(0);
    } catch (e) { rep.set([text(e)], true); }
  };
  const go = async (): Promise<void> => {
    const set = bim.reviewSet(), n = marked().length;
    if (!set || busy) return;
    if (!n) { rep.set([t('Nothing is marked yet. Draw boxes with the tool, or mark words.')], true); return; }
    const path = await pickPath('save', 'Save the PDF Without the Marked Places', `${set.name}-cleared.pdf`, [{ name: 'PDF', extensions: ['pdf'] }], 'Save');
    if (!path || !(await confirmAction(t('Remove the marked places?'), t('The new file no longer holds the letters, lines and pictures under the boxes, and nobody can bring them back from it. The file you have now stays as it is, with everything in it.'), t('Remove'), true))) return;
    busy = true;
    if (bim.rtool === 'redact') bim.setTool('');
    rep.set([t('Removing and checking...')]);
    try {
      const r = await req<Json>('POST', docUrl(bim.docId, `review/sets/${enc(String(set.id))}/redact`), { path, use: true });
      const still = (r.still ?? []) as Json[], pics = r.as_pictures as number[];
      rep.set([`${String(r.path).split(/[\\/]/).pop()} · ${r.places} ${t('places cleared and checked')}`, `${r.letters} ${t('letters')} · ${r.lines} ${t('lines and areas')} · ${r.pictures} ${t('pictures')} · ${Number(r.notes) + Number(r.fields)} ${t('links, fields and markups')}`,
        pics.length ? `${t('These pages are pictures now, because their contents could not be taken apart:')} ${pics.join(', ')}` : '',
        still.length ? [t('The same words are still in:'), ...stillLines(still)].join('\n') : ''].filter(Boolean), still.length > 0);
      bim.schedule(0);
    } catch (e) { rep.set([text(e)], true); }
    busy = false;
  };
  const marked = (): Json[] => allMarks().filter((m) => m.set === bim.rset && isRemoval(m));
  words.input.addEventListener('keydown', (e) => { if (e.key === 'Enter') void mark(); });
  s.body.append(tip(t('Takes names, prices or details out of a copy of the PDF, not only covers them. First mark the places, then remove them.')), buttons(button('Draw boxes', () => void useTool('redact'))), words.el, whole.el, buttons(button('Mark the words', () => void mark())),
    count.el, buttons(button('Remove the marked places...', () => void go(), 'primary')), rep.el);
  return { root: s.root, paint() { const n = marked(); count.set(n.length ? `${n.length} ${t('places marked')} · ${new Set(n.map((m) => m.page)).size} ${t('sheets')}` : t('No places marked.')); } };
}
