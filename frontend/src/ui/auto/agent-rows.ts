import { ApiError } from '../../io/api';
import { agentsApi, type AgentsChoice, type AgentsGranted, type AgentsPatch, type AgentsState } from '../../io/api-agents';
import { events } from '../../io/events';
import { el, q, setChecked, setHidden, setText } from '../dom';
import { onLanguage, t } from '../i18n';
import { selectRow } from '../panels/controls';
import { enable, segRow } from '../panels/pref-rows';
import { grantRows } from './agent-grants';

type Settings = Pick<AgentsState, 'choice' | 'profile' | 'headless' | 'changedOutside'>;

const CHOICES: ReadonlyArray<readonly [AgentsChoice, string, string]> = [
  ['ask', 'Ask, except for what is allowed below', 'FormCAD shows a question in the window when an outside agent wants to change a drawing or write a file.'],
  ['allowed', 'Always allow every outside agent', 'Every outside agent on this computer may change your drawings without asking. Writing files is still asked.'],
  ['blocked', 'Block all outside agents', "Every outside agent is refused, FormCAD's own agent tabs included."],
];
const UNREACHABLE = 'The FormCAD engine is not reachable, so this setting cannot be read or changed now.';

function note(text: string, cls = ''): HTMLElement {
  const n = el(`<p class="cv-note ${cls}"></p>`);
  const paint = (): void => setText(n, t(text));
  paint();
  onLanguage(paint);
  return n;
}

function choiceGroup(onPick: (v: AgentsChoice) => void): { el: HTMLElement; set(v: string): void } {
  const root = el('<div class="cv-field ag-choices" role="radiogroup"></div>');
  root.setAttribute('aria-label', t('Outside agents'));
  const name = `ag-choice-${Math.random().toString(36).slice(2, 7)}`;
  const inputs = CHOICES.map(([value, label, help]) => {
    const item = el<HTMLLabelElement>('<label class="ag-choice"><input type="radio"><span class="ag-choice-text"><span class="ag-choice-label"></span><span class="cv-note ag-choice-help"></span></span></label>');
    const input = q<HTMLInputElement>(item, 'input');
    input.name = name;
    input.value = value;
    setText(q(item, '.ag-choice-label'), t(label));
    setText(q(item, '.ag-choice-help'), t(help));
    input.addEventListener('change', () => { if (input.checked) onPick(value); });
    root.append(item);
    return input;
  });
  return { el: root, set(v) { for (const i of inputs) setChecked(i, i.value === v); } };
}

export function agentRows(register: (sync: () => void) => void): HTMLElement[] {
  const controls = el('<div class="ag-controls"></div>');
  const changed = note('The Outside agents setting was changed outside FormCAD, so FormCAD asks again.', 'ag-msg');
  const error = note(UNREACHABLE, 'ag-msg is-bad');
  changed.setAttribute('role', 'status');
  error.setAttribute('role', 'status');
  let current: Settings | null = null;

  const apply = (s: Settings & Partial<AgentsGranted>): void => {
    current = { choice: s.choice, profile: s.profile, headless: s.headless, changedOutside: s.changedOutside };
    grants.apply(s);
    choice.set(s.choice);
    profile.set(s.profile);
    headless.set(s.headless);
    setHidden(changed, !s.changedOutside);
    setHidden(error, true);
    enable(controls, true);
  };
  const fail = (err: unknown): void => {
    const reachable = err instanceof ApiError && err.status !== 0 && err.status < 500;
    setText(error, reachable ? err.message : t(UNREACHABLE));
    setHidden(error, false);
    enable(controls, reachable);
    if (current) { choice.set(current.choice); profile.set(current.profile); headless.set(current.headless); }
  };
  const pull = (): void => { agentsApi.get().then(apply, fail); };
  const write = (patch: AgentsPatch): void => { agentsApi.set(patch).then(apply, fail); };

  const grants = grantRows();
  const choice = choiceGroup((v) => write({ choice: v }));
  const profile = selectRow(t('Tools offered to agents'), [['standard', t('Standard')], ['full', t('Full')], ['restricted', t('Restricted')], ['readonly', t('Read only')]], (v) => write({ profile: v as Settings['profile'] }));
  const headless = segRow(t('When no window is open'), [['allow', t('Allow')], ['refuse', t('Refuse')]], (v) => write({ headless: v as Settings['headless'] }));
  controls.append(
    choice.el,
    grants.el,
    profile.el,
    note('Standard offers the tools made for agents and every command that only reads. Full offers every command. Restricted is Standard without files or folders the agent chooses: no opening, exporting or saving to a new path, and no free command line. Agent tabs always get Full.'),
    headless.el,
    note('Whether agents may change a drawing while FormCAD runs without its window, for example as an MCP server started by the agent. Agents still read and write files only in the folders you grant.'),
  );
  setHidden(changed, true);
  setHidden(error, true);

  events.on('consent', (e) => { if (e.event === 'choice') apply(e); });
  register(pull);
  return [
    note('Outside agents are AI programs on this computer, such as Claude Code, Codex or Cursor, that reach FormCAD through its MCP server.'),
    controls,
    changed,
    error,
  ];
}
