import '../../styles/plotting.css';
import { sets } from '../../sheetset/api';
import { Dialog } from '../dialogs';
import { checkField } from '../dialogs/fields';
import { docStore } from '../doc-store';
import { el, patchList, q, setChecked, setDisabled, setHidden, setText } from '../dom';
import { PLOT_KINDS, pickPath, pickPlotPath, type FileKind } from '../file-dialogs';
import { t } from '../i18n';
import { icon } from '../icons';
import { toast } from '../toast';
import { followJob } from './job-feed';
import { failure, out, type LayoutList } from './output-api';

interface Sheet { key: string; name: string; meta: string; file?: string }

const DRAWINGS: FileKind[] = [{ name: 'Drawings', extensions: ['fcad', 'dxf', 'dwg'] }];
const tail = (p: string): string => p.split(/[\\/]/).pop() ?? p;

export class PublishDialog extends Dialog {
  private readonly list: HTMLElement;
  private readonly count: HTMLElement;
  private readonly err: HTMLElement;
  private readonly go: HTMLButtonElement;
  private readonly apart = checkField('One file for each sheet');
  private sheets: Sheet[] = [];
  private on = new Set<string>();
  private doc = '';
  private busy = false;

  constructor() {
    super('Batch Publish', 560);
    this.body.appendChild(el('<p class="cv-note op-pub-note"></p>'));
    this.body.appendChild(el('<div class="op-pub-tools"><button class="cv-btn" type="button" data-all></button><button class="cv-btn" type="button" data-none></button><button class="cv-btn" type="button" data-more></button><span class="cv-note op-pub-count"></span></div>'));
    this.body.appendChild(el('<div class="cv-list op-pub-list"></div>'));
    this.body.appendChild(this.apart.el);
    this.body.appendChild(el('<p class="u2-message op-note" hidden></p>'));
    this.list = q(this.body, '.op-pub-list');
    this.count = q(this.body, '.op-pub-count');
    this.err = q(this.body, '.op-note');
    setText(q(this.body, '[data-all]'), t('Select All'));
    setText(q(this.body, '[data-none]'), t('Select None'));
    setText(q(this.body, '[data-more]'), t('Add Drawing...'));
    q(this.body, '[data-all]').addEventListener('click', () => { this.on = new Set(this.sheets.map((s) => s.key)); this.paint(); });
    q(this.body, '[data-none]').addEventListener('click', () => { this.on.clear(); this.paint(); });
    q(this.body, '[data-more]').addEventListener('click', () => void this.addDrawing());
    this.button('Cancel', 'ghost', () => this.close());
    this.go = this.button('Publish...', 'primary', () => void this.publish());
    this.apart.change = () => this.explain();
    this.explain();
    docStore.onChange(() => { if (this.isOpen && docStore.activeId !== this.doc) this.close(); });
  }

  async showFor(): Promise<void> {
    const id = docStore.activeId;
    if (!id) return;
    const same = this.doc === id;
    this.doc = id;
    this.say('');
    try {
      const lays: LayoutList = await out.layouts(id);
      const own: Sheet[] = [{ key: 'Model', name: 'Model', meta: t('Model space') }, ...lays.layouts.map((l) => ({ key: l.name, name: l.name, meta: l.paper.replace(/ \(.*$/, '') }))];
      const kept = same ? this.sheets.filter((s) => s.file || own.some((o) => o.key === s.key)) : [];
      this.sheets = [...kept.map((s) => own.find((o) => o.key === s.key) ?? s), ...own.filter((o) => !kept.some((s) => s.key === o.key))];
      const still = same ? [...this.on].filter((k) => this.sheets.some((s) => s.key === k)) : [];
      this.on = new Set(still.length ? still : this.sheets.filter((s) => s.key !== 'Model').map((s) => s.key));
      this.paint();
    } catch (e) {
      this.say(failure(e));
    }
    this.open(this.go);
  }

  private explain(): void {
    setText(q(this.body, '.op-pub-note'), this.apart.get() ? t('Each checked sheet becomes a file of its own, named after the drawing and the layout.') : t('Each checked sheet becomes one page of a single PDF file, in the order listed.'));
  }

  private say(text: string): void {
    setText(this.err, text);
    setHidden(this.err, !text);
  }

  private async addDrawing(): Promise<void> {
    const file = await pickPath('open', 'Add Drawing', '', DRAWINGS, 'Add');
    if (!file) return;
    try {
      const { layouts } = await sets.layouts(file);
      const more = layouts.map((name) => ({ key: `${file}|${name}`, name, meta: tail(file), file })).filter((m) => !this.sheets.some((s) => s.key === m.key));
      this.sheets.push(...more);
      for (const m of more) this.on.add(m.key);
      this.say(layouts.length ? '' : `${tail(file)}: ${t('This drawing has no layouts.')}`);
      this.paint();
    } catch (e) {
      this.say(failure(e));
    }
  }

  private shift(key: string, by: number): void {
    const at = this.sheets.findIndex((s) => s.key === key);
    const to = at + by;
    if (at < 0 || to < 0 || to >= this.sheets.length) return;
    [this.sheets[at], this.sheets[to]] = [this.sheets[to], this.sheets[at]];
    this.paint();
  }

  private paint(): void {
    patchList<Sheet>(this.list, this.sheets, {
      key: (s) => s.key,
      create: (s) => {
        const row = el<HTMLElement>(`<div class="op-pub-drag"><label class="cv-list-row op-pub-row"><input type="checkbox"><span class="cv-list-name"></span><span class="cv-list-meta"></span></label><span class="op-pub-moves"><button class="cv-btn" type="button" data-up>${icon('chevronUp', 14)}</button><button class="cv-btn" type="button" data-down>${icon('chevronDown', 14)}</button></span></div>`);
        setText(q(row, '.cv-list-name'), s.name);
        setText(q(row, '.cv-list-meta'), s.meta);
        for (const [mark, label, by] of [['[data-up]', 'Move up', -1], ['[data-down]', 'Move down', 1]] as const) {
          const b = q(row, mark);
          b.setAttribute('aria-label', `${t(label)}: ${s.name}`);
          b.title = t(label);
          b.addEventListener('click', () => this.shift(s.key, by));
        }
        setChecked(q<HTMLInputElement>(row, 'input'), this.on.has(s.key));
        q<HTMLInputElement>(row, 'input').addEventListener('change', (e) => {
          if ((e.target as HTMLInputElement).checked) this.on.add(s.key); else this.on.delete(s.key);
          this.sync();
        });
        return row;
      },
      update: (row, s) => setChecked(q<HTMLInputElement>(row, 'input'), this.on.has(s.key)),
    });
    this.sync();
  }

  private sync(): void {
    setText(this.count, `${this.on.size} / ${this.sheets.length}`);
    setDisabled(this.go, this.on.size === 0 || this.busy);
  }

  private async publish(): Promise<void> {
    const picked = this.sheets.filter((s) => this.on.has(s.key));
    if (!picked.length || this.busy) return;
    const base = (docStore.current()?.name ?? 'Drawing').replace(/\.[^.]+$/, '');
    const apart = this.apart.get() === true;
    const path = apart ? await pickPath('save', 'Publish', `${base}.pdf`, [PLOT_KINDS.pdf, PLOT_KINDS.png, PLOT_KINDS.svg], 'Publish') : await pickPlotPath(`${base}.pdf`, 'pdf');
    if (!path) return;
    this.busy = true;
    this.sync();
    this.say('');
    try {
      const sheets = picked.map((s) => (s.file ? { layout: s.name, file: s.file } : { layout: s.name }));
      const job = await out.plot(this.doc, { sheets, path, ...(apart ? { separate: true } : {}) }, apart ? 'plot' : 'pdf');
      const done = await followJob(job, `${t('Publish')} ${picked.length}`);
      if (done.state === 'done') {
        toast(`${t('Published')} ${done.pages?.length ?? picked.length} ${t('sheets to')} ${done.path || path}`);
        if (done.notes?.length) this.say(done.notes.join(' ')); else this.close();
      } else {
        this.say(done.message);
      }
    } catch (e) {
      this.say(failure(e));
    } finally {
      this.busy = false;
      this.sync();
    }
  }
}
