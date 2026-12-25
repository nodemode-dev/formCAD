import { call } from '../io/api';
import { Dialog } from './dialogs';
import { el, setText } from './dom';
import { t } from './i18n';

export type LossChoice = 'fcad' | 'anyway' | 'cancel';
interface SaveCheck { dropped: Record<string, number>; types: Array<{ name: string; count: number }>; more: number; agreed: boolean }

const names = (): Record<string, string> => ({
  solidbody: t('Solids and surfaces'), meshbody: t('Meshes'), nurbscurve: t('3D curves'), subdbody: t('Subdivision bodies'), sketch: t('Sketches'),
  building: t('Building elements'), underlay: t('Attached sheets'), IMAGE: t('Pictures'), layouts: t('Layouts'), hatch: t('Hatches'),
});

export const holdsLess = (path: string): boolean => /\.(dxf|dwg|dwt)$/i.test(path.trim());

class SaveLoss extends Dialog {
  private readonly question = el('<p class="cv-note"></p>');
  private readonly list = el('<div></div>');
  private readonly advice = el('<p class="cv-note"></p>');
  private readonly first: HTMLButtonElement;
  private resolve: ((v: LossChoice) => void) | null = null;

  constructor() {
    super('Objects Left Out', 460);
    this.body.append(this.question, this.list, this.advice);
    this.first = this.button('Save as .fcad', 'primary', () => this.finish('fcad'));
    this.button('Save anyway', 'ghost', () => this.finish('anyway'));
    this.button('Cancel', 'ghost', () => this.finish('cancel'));
    this.onClose = () => this.finish('cancel');
  }

  ask(file: string, found: SaveCheck): Promise<LossChoice> {
    const words = names();
    setText(this.question, t('{file} cannot hold everything in this drawing. These objects are left out:').replace('{file}', () => file));
    const rows = found.types.map((k) => `${words[k.name] ?? k.name.replace(/_/g, ' ')}: ${k.count}`);
    if (found.more) rows.push(t('and {n} more').replace('{n}', String(found.more)));
    this.list.replaceChildren(...rows.map((text) => { const row = el('<p class="cv-note"></p>'); setText(row, text); return row; }));
    setText(this.advice, t('A FormCAD file (.fcad) keeps everything.'));
    this.open(this.first);
    return new Promise((done) => { this.resolve = done; });
  }

  private finish(v: LossChoice): void {
    const done = this.resolve;
    this.resolve = null;
    if (this.isOpen) this.close();
    done?.(v);
  }
}

let dialog: SaveLoss | null = null;

/** Asks before a save that leaves objects out of the file. A drawing that fits, or a loss already agreed to, passes without a question. */
export async function askLoss(id: string, path: string): Promise<LossChoice> {
  if (!holdsLess(path)) return 'anyway';
  const base = `/api/docs/${encodeURIComponent(id)}/save-check`;
  let found: SaveCheck;
  try {
    found = await call<SaveCheck>('GET', `${base}?path=${encodeURIComponent(path)}`);
  } catch {
    return 'anyway';
  }
  if (found.agreed || !found.types.length) return 'anyway';
  const choice = await (dialog ??= new SaveLoss()).ask(path.split(/[\\/]/).pop() ?? path, found);
  if (choice === 'anyway') await call('POST', `${base}/agree`, { path }).catch(() => undefined);
  return choice;
}
