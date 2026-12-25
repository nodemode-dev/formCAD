import { bimStage } from '../../p16/stage';
import { bim, type Json } from '../../p16/store';
import { tools } from '../../p16/tools';
import { commands } from '../commands';
import { docStore } from '../doc-store';
import { el, pendingClass, q, setClass, setHidden, setText, type Disposer } from '../dom';
import { onLanguage, t } from '../i18n';
import { icon } from '../icons';
import { surveyUnit } from './trade-bar';
import { addPapers, bringSurface, bringSurvey, inProject, isPaper, pickPapers, POINT_UNITS, reading } from './trades';

type Kind = '' | 'paper' | 'site' | 'steel';

const SITE_KEYS = ['clouds', 'surfaces', 'alignments', 'corridors', 'pads', 'structures', 'pipes', 'gradings', 'parcels', 'parking', 'maps'];
const words = (text: string): string => `<span data-t="${text}"></span>`;
const act = (a: string, label: string, ic: string, main = false): string => `<button class="cv-btn${main ? ' cv-btn-primary' : ''}" type="button" data-a="${a}">${icon(ic, 14)}${words(label)}</button>`;

/** What to do first in a project that holds nothing yet, in the place where the work will be. */
export class FirstStep {
  private readonly root = el(`<div class="tr-first" hidden>
    <section data-kind="paper" hidden><span class="tr-first-icon">${icon('revcloud', 26)}</span><h2></h2><p></p>
      <div class="tr-first-acts">${act('paper', 'Choose a PDF...', 'folderOpen', true)}</div></section>
    <section data-kind="site" hidden><span class="tr-first-icon">${icon('surface', 26)}</span><h2>${words('Bring in the ground')}</h2><p>${words('Survey points become a surface with contours. A surface from another program comes in as LandXML.')}</p>
      <label class="tr-first-unit">${words('Units of the points file')}<select class="cv-input" data-native>${POINT_UNITS.map(([v, s]) => `<option value="${v}" data-t="${s}"></option>`).join('')}</select></label>
      <div class="tr-first-acts">${act('survey', 'Survey points...', 'importFile', true)}${act('surface', 'Surface (LandXML)...', 'surface')}</div>
      <button class="cv-btn cv-btn-ghost tr-first-skip" type="button" data-a="skip">${words('Start on flat ground')}</button></section>
    <section data-kind="steel" hidden><p>${words('Choose Column, then click the crossings of the grid. Beams go from column to column and sit on top.')}</p>
      <div class="tr-first-acts">${act('column', 'Column', 'bmColumn', true)}${act('levels', 'Grid and Levels', 'sliders')}<button class="cv-icon-btn" type="button" data-a="skip">${icon('close', 14)}</button></div></section>
  </div>`);
  private readonly skipped = new Set<string>();
  private kind: Kind = '';
  private stop: Disposer | null = null;

  constructor(private readonly stage: HTMLElement) {
    stage.append(this.root);
    this.root.addEventListener('click', (e) => { const a = (e.target as Element).closest<HTMLElement>('[data-a]'); if (a) this.act(a.dataset.a ?? ''); });
    const unit = q<HTMLSelectElement>(this.root, '.tr-first-unit select');
    unit.value = surveyUnit.get();
    unit.addEventListener('change', () => surveyUnit.set(unit.value));
    unit.addEventListener('keydown', (e) => e.stopPropagation());
    const say = (): void => { for (const n of this.root.querySelectorAll<HTMLElement>('[data-t]')) setText(n, t(n.dataset.t ?? '')); const x = q(this.root, '[data-kind="steel"] [data-a="skip"]'); x.title = t('Close'); x.setAttribute('aria-label', t('Close')); this.paint(); };
    say();
    onLanguage(say);
    bim.onChange(() => this.paint());
    tools.onChange(() => this.paint());
    docStore.onChange(() => this.paint());
    reading.watch.add(() => this.paint());
  }

  private act(a: string): void {
    if (a === 'paper') void pickPapers().then((p) => { if (p) void addPapers([p]); });
    else if (a === 'survey') void bringSurvey(surveyUnit.get());
    else if (a === 'surface') void bringSurface();
    else if (a === 'column') commands.run('tr-column');
    else if (a === 'levels') commands.run('tr-levels');
    else if (a === 'skip') { this.skipped.add(bim.docId); this.paint(); }
  }

  private now(): Kind {
    if (!inProject()) return '';
    if (isPaper(bim.area)) return bim.rcompare || ((bim.review?.sets ?? []) as Json[]).length ? '' : 'paper';
    if (!bim.loaded || this.skipped.has(bim.docId) || bim.models().length) return '';
    const empty = !((bim.building?.elements ?? []) as Json[]).length;
    if (bim.area === 'steel') return empty && !tools.tool ? 'steel' : '';
    if (bim.area !== 'site' || !bim.site) return '';
    const s = bim.site;
    const held = Number(s.point_count ?? 0) > 0 || SITE_KEYS.some((k) => { const v = s[k] as unknown; return Array.isArray(v) ? v.length > 0 : !!v && typeof v === 'object' && Object.keys(v).length > 0; });
    return held ? '' : 'site';
  }

  private paint(): void {
    const next = this.now();
    setClass(this.stage, 'is-no-sheet', next === 'paper');
    if (next === 'paper') {
      const box = q(this.root, '[data-kind="paper"]'), busy = reading.on;
      setText(q(box, 'h2'), t(busy ? 'Reading the sheets' : bim.area === 'takeoff' ? 'Open the plans to measure' : 'Open the drawings to review'));
      setText(q(box, 'p'), t(busy ? 'A large set takes a moment.' : 'Choose a PDF, or drop it anywhere in the window. DXF and DWG drawings work too.'));
      q<HTMLButtonElement>(box, '[data-a="paper"]').disabled = busy;
      if (busy && !this.stop) this.stop = pendingClass(box); else if (!busy && this.stop) { this.stop(); this.stop = null; }
    } else if (this.stop) { this.stop(); this.stop = null; }
    if (next === this.kind) return;
    this.kind = next;
    for (const s of this.root.querySelectorAll<HTMLElement>('section')) setHidden(s, s.dataset.kind !== next);
    setClass(this.root, 'is-note', next === 'steel');
    setHidden(this.root, !next || (next !== 'paper' && !bimStage.isOpen()));
  }
}
