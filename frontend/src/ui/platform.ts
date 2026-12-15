export type FormFactor = 'desktop' | 'tablet' | 'phone';
export type RenderTier = 'webgpu' | 'webgl2' | 'cpu';

interface Platform { os?: string; form?: string; keyboard?: boolean }

const FORMS: readonly FormFactor[] = ['desktop', 'tablet', 'phone'];

const given = (): Platform | null => (window as unknown as { __FORM_PLATFORM__?: Platform }).__FORM_PLATFORM__ ?? null;

export const onAndroid = (): boolean => given()?.os === 'android';

export function formFactor(): FormFactor | null {
  const got = given();
  return got && FORMS.includes(got.form as FormFactor) ? (got.form as FormFactor) : null;
}

let tier: RenderTier | null = null;

export function renderTier(): RenderTier {
  if (tier) return tier;
  const gpu = (navigator as unknown as { gpu?: unknown }).gpu;
  if (gpu) tier = 'webgpu';
  else {
    let gl: WebGL2RenderingContext | null = null;
    try { gl = document.createElement('canvas').getContext('webgl2'); } catch { gl = null; }
    tier = gl ? 'webgl2' : 'cpu';
    gl?.getExtension('WEBGL_lose_context')?.loseContext();
  }
  return tier;
}

function apply(): void {
  const now = formFactor();
  const root = document.documentElement;
  for (const f of FORMS) {
    const want = f === now;
    if (root.classList.contains(`cv-form-${f}`) !== want) root.classList.toggle(`cv-form-${f}`, want);
  }
  const keys = given()?.keyboard === true;
  if (root.classList.contains('cv-form-keyboard') !== keys) root.classList.toggle('cv-form-keyboard', keys);
}

export function startPlatform(): void {
  if (!given()) return;
  apply();
  if (onAndroid()) document.documentElement.dataset.render = renderTier();
  window.addEventListener('form-platform', apply);
}
