import { api } from '../io/api';
import { VERSION } from '../version';
import { WEB } from '../web/host';
import type { Commands } from './commands';
import { el, patchList, q, setHidden, setText } from './dom';
import { Dialog } from './dialogs';
import { t } from './i18n';
import { toast } from './toast';

interface RefRow { key: string; text: string; keys: string | null }

let about: Dialog | null = null;
let aboutEngine: HTMLElement | null = null;

export function showAbout(engineVersion: string | null): void {
  if (!about) {
    about = new Dialog('About FormCAD', 420);
    about.body.append(
      el(`<p class="cv-about-name" translate="no"><img class="cv-about-mark" src="${import.meta.env.BASE_URL}favicon.png" width="28" height="28" alt="" draggable="false">FormCAD <span>by nodemode.ai</span></p>`),
      el('<p class="cv-note cv-about-line" data-line="app"></p>'),
      el('<p class="cv-note cv-about-line" data-line="engine"></p>'),
      el('<p class="cv-note">Parametric drafting and modeling.</p>'),
      thirdPartyNotices());
    aboutEngine = q(about.body, '[data-line="engine"]');
    setText(q(about.body, '[data-line="app"]'), `${t('Version')} ${VERSION}`);
    if (!WEB) about.button('Check for Updates...', 'ghost', () => { void import('./updates').then((m) => m.checkForUpdates()).catch(() => toast('Engine offline', 'error')); });
    about.button('Close', 'primary', () => about?.close());
  }
  if (aboutEngine) {
    setText(aboutEngine, engineVersion ? `${t('Engine')} ${engineVersion}` : t('Engine offline'));
  }
  about.open();
}

const NOTICES_FAILED = 'The notices could not be loaded. THIRD-PARTY-NOTICES.txt in the app folder holds the same text.';

function thirdPartyNotices(): HTMLElement {
  const section = el<HTMLDetailsElement>('<details class="cv-about-notices"><summary>Licences and third-party notices</summary><pre class="cv-about-notices-text" tabindex="0">Loading the notices...</pre></details>');
  const text = q(section, '.cv-about-notices-text');
  let asked = false;
  section.addEventListener('toggle', () => {
    if (!section.open || asked) return;
    asked = true;
    api.notices()
      .then((body) => setText(text, body))
      .catch(() => {
        asked = false;
        setText(text, NOTICES_FAILED);
      });
  });
  return section;
}

let reference: Dialog | null = null;

export function showCommandReference(commands: Commands): void {
  if (!reference) {
    reference = new Dialog('Command Reference', 560);
    reference.body.append(
      el('<input class="cv-input cv-ref-filter" type="search" placeholder="Filter commands" aria-label="Filter commands" spellcheck="false">'),
      el('<div class="cv-ref-list" role="list"></div>'),
      el('<p class="cv-note cv-ref-empty" hidden>No command matches the filter.</p>'));
    reference.button('Close', 'primary', () => reference?.close());
    const filter = q<HTMLInputElement>(reference.body, '.cv-ref-filter');
    filter.addEventListener('input', () => paint(commands));
  }
  q<HTMLInputElement>(reference.body, '.cv-ref-filter').value = '';
  paint(commands);
  reference.open(q(reference.body, '.cv-ref-filter'));
}

function paint(commands: Commands): void {
  if (!reference) return;
  const list = q(reference.body, '.cv-ref-list');
  const needle = q<HTMLInputElement>(reference.body, '.cv-ref-filter').value.trim().toLowerCase();
  const shown = commands.all()
    .filter((c) => commands.label(c) && (!needle || t(commands.label(c)).toLowerCase().includes(needle)))
    .sort((a, b) => (a.group ?? '').localeCompare(b.group ?? '') || commands.label(a).localeCompare(commands.label(b)));
  const rows: RefRow[] = [];
  let group = '\u0000';
  for (const c of shown) {
    const g = c.group ?? 'General';
    if (g !== group) {
      group = g;
      rows.push({ key: `g:${g}`, text: t(g), keys: null });
    }
    rows.push({ key: `c:${c.id}`, text: t(commands.label(c)), keys: commands.keyLabel(c) });
  }
  const paintRow = (node: HTMLElement, r: RefRow): void => {
    if (r.keys === null) { setText(node, r.text); return; }
    setText(q(node, '.cv-ref-label'), r.text);
    setText(q(node, '.cv-ref-keys'), r.keys);
  };
  patchList(list, rows, {
    key: (r) => r.key,
    update: paintRow,
    create: (r) => {
      const node = r.keys === null
        ? el('<div class="cv-ref-group"></div>')
        : el('<div class="cv-ref-row" role="listitem"><span class="cv-ref-label"></span><span class="cv-ref-keys"></span></div>');
      paintRow(node, r);
      return node;
    },
  });
  setHidden(q(reference.body, '.cv-ref-empty'), shown.length > 0);
}
