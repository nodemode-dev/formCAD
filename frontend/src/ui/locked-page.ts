import { windowKeyReady, type Lock } from '../io/window-key';
import { mountOnce, q, revealApp, setText } from './dom';
import { t } from './i18n';

const WORDS: Record<Exclude<Lock, ''>, readonly [string, string]> = {
  soon: ['One moment', 'FormCAD was open in another tab and moves here.'],
  tab: ['FormCAD is open in another tab', 'Close that tab, and this one takes over by itself.'],
  elsewhere: ['FormCAD is open in another browser', 'Go on in the window that was opened first. To use FormCAD here instead, quit it, start it again and open this page before the other one.'],
};

/** Stands in place of the app where the engine already has its window, so that nothing shows that cannot work. */
export function showLocked(why: Exclude<Lock, ''>): void {
  const host = document.getElementById('app');
  if (!host) return;
  mountOnce(host, '<main class="cv-locked" role="status"><img src="/favicon.png" width="48" height="48" alt=""><h1></h1><p></p></main>');
  setText(q(host, 'h1'), t(WORDS[why][0]));
  setText(q(host, 'p'), t(WORDS[why][1]));
  revealApp();
  if (why === 'soon') void windowKeyReady().then(() => { location.reload(); });
}
