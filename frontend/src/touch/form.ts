export type Form = 'desktop' | 'tablet' | 'phone';

interface Given { os?: string; form?: string; keyboard?: boolean }

const PHONE = 600;
const LOW = 480;

export function formFor(width: number, height: number, coarse: boolean): Form {
  if (width < PHONE || (coarse && height < LOW)) return 'phone';
  return coarse ? 'tablet' : 'desktop';
}

const slot = window as unknown as { __FORM_PLATFORM__?: Given };
const shell = !!slot.__FORM_PLATFORM__;
const coarse = window.matchMedia?.('(pointer: coarse)');
let typing = 0;

function measure(): void {
  const height = Math.max(window.innerHeight, typing);
  const form = formFor(window.innerWidth, height, !!coarse?.matches);
  if (slot.__FORM_PLATFORM__?.form === form) return;
  slot.__FORM_PLATFORM__ = { os: 'web', form };
  window.dispatchEvent(new Event('form-platform'));
}

if (!shell) {
  measure();
  window.addEventListener('resize', measure);
  window.addEventListener('focusin', (e) => { if (e.target instanceof HTMLElement && /^(INPUT|TEXTAREA)$/.test(e.target.tagName)) typing = Math.max(typing, window.innerHeight); });
  window.addEventListener('focusout', () => { typing = 0; });
  window.addEventListener('orientationchange', () => { typing = 0; });
  coarse?.addEventListener('change', measure);
}

export const form = (): Form => (slot.__FORM_PLATFORM__?.form as Form) ?? 'desktop';
export const byTouch = (): boolean => form() !== 'desktop';

export function onForm(fn: () => void): void {
  window.addEventListener('form-platform', fn);
}
