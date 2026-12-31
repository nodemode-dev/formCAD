import { call } from '../io/api';
import { stored, store } from './dom';
import { review } from './exit-guard';
import { isNews } from './guide/kernel-news';
import { t } from './i18n';
import { loadPrefs, updatePrefs } from './prefs';
import { openAddress } from './report-issue';
import { toast, type NoticeAction } from './toast';

export interface UpdateState { have: string; latest: string; newer: boolean; page: string }
type Way = 'self' | 'portal' | 'page';

const NOTE ='FormCAD can look for a new version when it starts. It asks GitHub for the newest number. Nothing about you or your work is sent.';
const ASKED = 'formCAD.updateAsked';
const NEWS = 'formCAD.updateNews';
const SLOW = 600;

let checking = false;
let spoken = false;
let loading = false;
let ready = '';
let drop: (() => void) | null = null;

const why = (e: unknown): string => (e instanceof Error ? e.message : String(e));
const later: NoticeAction = { label: 'Later', run: () => undefined };

/** One notice of an update at a time; the next takes the place of the last. */
function tell(text: string, kind: 'info' | 'error', actions: NoticeAction[]): void {
  drop?.();
  drop = toast(text, kind, { ms: 0, actions: actions.map((a) => ({ ...a, label: t(a.label) })) });
}

async function shell<T>(command: string): Promise<T> {
  const { invoke } = await import('@tauri-apps/api/core');
  return invoke<T>(command);
}

async function way(): Promise<Way> {
  if (!('__TAURI_INTERNALS__' in window)) return 'page';
  try { return await shell<Way>('update_way'); } catch { return 'page'; }
}

const open = (page: string): void => { openAddress(page).catch(() => toast(page, 'error', { ms: 0 })); };
const toPage = (s: UpdateState): NoticeAction => ({ label: 'Open the download page', run: () => open(s.page) });

function offerRestart(s: UpdateState): void {
  tell(t(`FormCAD ${ready} is ready. It starts after a restart, and asks about unsaved work first.`), 'info', [{ label: 'Restart and update', run: () => { void restart(s); } }, later]);
}

async function restart(s: UpdateState): Promise<void> {
  if (!(await review())) return;
  try {
    await shell('update_install');
  } catch (e) {
    tell(`${t('The new version could not be installed.')} ${why(e)}`, 'error', [toPage(s), later]);
  }
}

async function download(s: UpdateState): Promise<void> {
  if (loading) return;
  loading = true;
  tell(t(`FormCAD ${s.latest} is being downloaded. You can go on working.`), 'info', []);
  try {
    ready = (await shell<string | null>('update_download')) ?? '';
    if (ready) offerRestart(s);
    else offerPage(s);
  } catch (e) {
    tell(`${t('The new version could not be installed.')} ${why(e)}`, 'error', [toPage(s), later]);
  } finally {
    loading = false;
  }
}

const isOut = (s: UpdateState): string => t(`FormCAD ${s.latest} is out. You have ${s.have}.`);
const offerPage = (s: UpdateState): void => tell(isOut(s), 'info', [toPage(s), later]);

async function offer(s: UpdateState): Promise<void> {
  const how = await way();
  const news: NoticeAction = { label: 'What is new', run: () => open(s.page) };
  if (how === 'page') offerPage(s);
  else if (how === 'portal') tell(`${isOut(s)} ${t('FormPortal installed this copy, so update it there.')}`, 'info', [news, later]);
  else tell(isOut(s), 'info', [{ label: 'Update', run: () => { void download(s); } }, news, later]);
}

/** Help, Check for Updates. A quiet check speaks only of a version that was not told yet this week. */
export async function checkForUpdates(quiet = false): Promise<void> {
  if (!quiet) spoken = true;
  if (checking || loading) return;
  checking = true;
  spoken = !quiet;
  let looking: (() => void) | null = null;
  const slow = quiet ? 0 : window.setTimeout(() => { looking = toast(t('Checking...'), 'info', { ms: 0 }); }, SLOW);
  try {
    const s = await call<UpdateState>('POST', '/api/updates/check');
    if (ready && ready === s.latest) offerRestart(s);
    else if (s.newer) { if (spoken || isNews(s.latest, Date.now(), localStorage, NEWS)) await offer(s); }
    else if (spoken) toast(t(`You have the newest FormCAD, ${s.have}.`));
  } catch (e) {
    if (spoken) toast(t(why(e)), 'error');
  } finally {
    window.clearTimeout(slow);
    (looking as (() => void) | null)?.();
    checking = false;
  }
}

/** At the start of the desktop app: looks when the person said so, and asks once whether it may. */
export function lookAtStart(): void {
  if (loadPrefs().updatesAtStart) { void checkForUpdates(true); return; }
  if (stored(ASKED)) return;
  store(ASKED, '1');
  tell(t(NOTE), 'info', [
    { label: 'Look for a new version at start', run: () => { updatePrefs({ updatesAtStart: true }); void checkForUpdates(); } },
    { label: 'No', run: () => undefined },
  ]);
}
