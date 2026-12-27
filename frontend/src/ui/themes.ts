export interface ThemeProfile { label: string; vars: Record<string, string>; light?: boolean; oled?: boolean }

export const THEMES: Record<string, ThemeProfile> = {
  'form-dark': { label: 'FORM-DARK', oled: true, vars: { '--bg-primary': '#000000', '--bg-secondary': '#000000', '--bg-tertiary': '#141414', '--bg-node': '#000000', '--border-color': '#262626', '--border-light': '#3a3a3a', '--text-primary': '#ededed', '--text-secondary': '#a6a6a6', '--text-muted': '#858585', '--canvas-bg': '#000000', '--grid-color': '#262626' } },
  'studio': { label: 'Studio Dark', vars: { '--bg-primary': '#111111', '--bg-secondary': '#17151b', '--bg-tertiary': '#222127', '--border-color': '#2a2a2a', '--border-light': '#34333a', '--text-primary': '#f7f7f7', '--text-secondary': '#a4a4a4', '--text-muted': '#717072', '--canvas-bg': '#1c1b1d', '--grid-color': '#5e5e60', '--bg-node': '#191919' } },
  'nodemode-dark': { label: 'NodeMode Dark', vars: { '--bg-primary': '#0a0a0a', '--bg-secondary': '#121218', '--bg-tertiary': '#1a1a24', '--border-color': '#2a2a35', '--border-light': '#3a3a48', '--text-primary': '#e8e8ee', '--text-secondary': '#a8a8b8', '--text-muted': '#6a6a7a', '--canvas-bg': '#0a0a0a', '--grid-color': 'rgba(255,255,255,0.04)', '--node-shadow': '0 6px 18px rgba(0,0,0,0.45)' } },
  'light': { label: 'Light', light: true, vars: { '--bg-primary': '#ecebe6', '--bg-secondary': '#f7f6f1', '--bg-tertiary': '#e2e0d8', '--bg-node': '#f4f3ed', '--border-color': '#d1cdc1', '--border-light': '#beb9aa', '--text-primary': '#26241d', '--text-secondary': '#4c4a40', '--text-muted': '#8b887a', '--canvas-bg': '#e7e5dd', '--grid-color': 'rgba(70,60,30,0.10)', '--node-shadow': '0 5px 14px rgba(96,90,70,0.15)' } },
  'github-dark': { label: 'GitHub Dark', vars: { '--bg-primary': '#0d1117', '--bg-secondary': '#161b22', '--bg-tertiary': '#21262d', '--border-color': '#30363d', '--border-light': '#3d444d', '--text-primary': '#e6edf3', '--text-secondary': '#9198a1', '--text-muted': '#656c76', '--canvas-bg': '#0d1117', '--grid-color': 'rgba(230,237,243,0.05)', '--node-shadow': '0 6px 18px rgba(0,0,0,0.5)' } },
  'midnight': { label: 'Midnight Blue', vars: { '--bg-primary': '#0b1020', '--bg-secondary': '#101830', '--bg-tertiary': '#182242', '--border-color': '#25325c', '--border-light': '#324274', '--text-primary': '#e4e9f7', '--text-secondary': '#9fabd0', '--text-muted': '#63709a', '--canvas-bg': '#0b1020', '--grid-color': 'rgba(160,180,255,0.06)', '--node-shadow': '0 8px 22px rgba(0,0,20,0.55)' } },
  'forest': { label: 'Forest', vars: { '--bg-primary': '#0c130e', '--bg-secondary': '#121c15', '--bg-tertiary': '#1a281e', '--border-color': '#2a4030', '--border-light': '#375441', '--text-primary': '#e4efe7', '--text-secondary': '#a4bdac', '--text-muted': '#6a8674', '--canvas-bg': '#0c130e', '--grid-color': 'rgba(180,230,190,0.05)', '--node-shadow': '0 6px 18px rgba(0,10,0,0.5)' } },
  'ember': { label: 'Ember', vars: { '--bg-primary': '#140d0a', '--bg-secondary': '#1d1310', '--bg-tertiary': '#2a1c16', '--border-color': '#452e22', '--border-light': '#5a3d2e', '--text-primary': '#f2e8e2', '--text-secondary': '#c7ab9c', '--text-muted': '#8f7263', '--canvas-bg': '#140d0a', '--grid-color': 'rgba(255,200,160,0.05)', '--node-shadow': '0 6px 18px rgba(20,5,0,0.55)' } },
  'violet': { label: 'Violet Haze', vars: { '--bg-primary': '#100b1c', '--bg-secondary': '#171129', '--bg-tertiary': '#221a3c', '--border-color': '#382c5e', '--border-light': '#493b78', '--text-primary': '#ece6f9', '--text-secondary': '#b3a6d8', '--text-muted': '#7a6da3', '--canvas-bg': '#100b1c', '--grid-color': 'rgba(210,190,255,0.06)', '--node-shadow': '0 8px 22px rgba(10,0,30,0.55)' } },
  'slate': { label: 'Slate', vars: { '--bg-primary': '#101418', '--bg-secondary': '#171d23', '--bg-tertiary': '#212a32', '--border-color': '#32404c', '--border-light': '#415260', '--text-primary': '#e7edf2', '--text-secondary': '#a3b2bf', '--text-muted': '#6b7a87', '--canvas-bg': '#101418', '--grid-color': 'rgba(200,220,240,0.05)', '--node-shadow': '0 6px 18px rgba(0,5,10,0.5)' } },
  'mono': { label: 'Mono Ink', vars: { '--bg-primary': '#0e0e0e', '--bg-secondary': '#161616', '--bg-tertiary': '#202020', '--border-color': '#333333', '--border-light': '#454545', '--text-primary': '#f0f0f0', '--text-secondary': '#ababab', '--text-muted': '#6e6e6e', '--canvas-bg': '#0e0e0e', '--grid-color': 'rgba(255,255,255,0.05)', '--node-shadow': '0 6px 18px rgba(0,0,0,0.5)' } },
  'sand': { label: 'Sand (light)', light: true, vars: { '--bg-primary': '#efe8da', '--bg-secondary': '#f8f3e9', '--bg-tertiary': '#e6dcc8', '--bg-node': '#f5efe2', '--border-color': '#d4c7ab', '--border-light': '#c2b28e', '--text-primary': '#2a2418', '--text-secondary': '#59503c', '--text-muted': '#8d8168', '--canvas-bg': '#eae2d1', '--grid-color': 'rgba(80,60,10,0.10)', '--node-shadow': '0 5px 14px rgba(100,80,30,0.16)' } },
  'ocean': { label: 'Deep Ocean', vars: { '--bg-primary': '#06131c', '--bg-secondary': '#0a1c29', '--bg-tertiary': '#10293c', '--border-color': '#1d425e', '--border-light': '#285578', '--text-primary': '#e2eef7', '--text-secondary': '#96b6cc', '--text-muted': '#5b7d94', '--canvas-bg': '#06131c', '--grid-color': 'rgba(150,210,255,0.06)', '--node-shadow': '0 8px 22px rgba(0,10,20,0.6)' } },
  'rose': { label: 'Rose Noir', vars: { '--bg-primary': '#170b10', '--bg-secondary': '#211117', '--bg-tertiary': '#301a22', '--border-color': '#4d2b38', '--border-light': '#653a49', '--text-primary': '#f5e7ec', '--text-secondary': '#cfa5b3', '--text-muted': '#966b7b', '--canvas-bg': '#170b10', '--grid-color': 'rgba(255,190,215,0.05)', '--node-shadow': '0 6px 18px rgba(25,0,10,0.55)' } },
  'terminal': { label: 'Terminal Green', vars: { '--bg-primary': '#050d05', '--bg-secondary': '#0a140a', '--bg-tertiary': '#102010', '--border-color': '#1f3d1f', '--border-light': '#2b522b', '--text-primary': '#d8f5d8', '--text-secondary': '#8fce8f', '--text-muted': '#568a56', '--canvas-bg': '#050d05', '--grid-color': 'rgba(120,255,120,0.06)', '--node-shadow': '0 6px 18px rgba(0,10,0,0.6)' } },
  'contrast': { label: 'High Contrast', vars: { '--bg-primary': '#000000', '--bg-secondary': '#0a0a0a', '--bg-tertiary': '#161616', '--border-color': '#555555', '--border-light': '#777777', '--text-primary': '#ffffff', '--text-secondary': '#d8d8d8', '--text-muted': '#9a9a9a', '--canvas-bg': '#000000', '--grid-color': 'rgba(255,255,255,0.10)', '--node-shadow': '0 0 0 1px #666' } },
  'amoled': { label: 'AMOLED Black', oled: true, vars: { '--bg-primary': '#000000', '--bg-secondary': '#000000', '--bg-tertiary': '#000000', '--bg-node': '#000000', '--border-color': '#1f1f1f', '--border-light': '#333333', '--text-primary': '#f2f2f2', '--text-secondary': '#a6a6a6', '--text-muted': '#7a7a7a', '--canvas-bg': '#000000', '--grid-color': '#1f1f1f' } },
  'paper': { label: 'Paper (light)', light: true, vars: { '--bg-primary': '#f4f4f2', '--bg-secondary': '#ffffff', '--bg-tertiary': '#ebebe8', '--bg-node': '#fbfbfa', '--border-color': '#dadad6', '--border-light': '#c6c6c1', '--text-primary': '#1d1d1b', '--text-secondary': '#46463f', '--text-muted': '#85857c', '--canvas-bg': '#efefec', '--grid-color': 'rgba(40,40,30,0.10)', '--node-shadow': '0 5px 14px rgba(60,60,50,0.14)' } },
  'mist': { label: 'Mist (light)', light: true, vars: { '--bg-primary': '#e6eaef', '--bg-secondary': '#f3f6f9', '--bg-tertiary': '#dbe1e8', '--bg-node': '#eef2f6', '--border-color': '#c7d0da', '--border-light': '#b2bcc8', '--text-primary': '#1c232b', '--text-secondary': '#3f4955', '--text-muted': '#7a8592', '--canvas-bg': '#e1e6ec', '--grid-color': 'rgba(30,45,60,0.10)', '--node-shadow': '0 5px 14px rgba(50,65,85,0.15)' } },
  'sage': { label: 'Sage (light)', light: true, vars: { '--bg-primary': '#e5ebe2', '--bg-secondary': '#f3f7f1', '--bg-tertiary': '#d9e1d5', '--bg-node': '#edf2ea', '--border-color': '#c4cfbf', '--border-light': '#afbca9', '--text-primary': '#1d261b', '--text-secondary': '#3f4b3c', '--text-muted': '#7a8676', '--canvas-bg': '#e0e7dc', '--grid-color': 'rgba(35,55,30,0.10)', '--node-shadow': '0 5px 14px rgba(55,75,50,0.15)' } },
  'blossom': { label: 'Blossom (light)', light: true, vars: { '--bg-primary': '#f1e6e8', '--bg-secondary': '#fbf4f5', '--bg-tertiary': '#e8dadd', '--bg-node': '#f7eef0', '--border-color': '#dbc6cb', '--border-light': '#c9b0b6', '--text-primary': '#2a1d21', '--text-secondary': '#523f44', '--text-muted': '#8f7a80', '--canvas-bg': '#ede1e4', '--grid-color': 'rgba(70,35,45,0.10)', '--node-shadow': '0 5px 14px rgba(95,60,70,0.15)' } },
  'graphite': { label: 'Graphite', vars: { '--bg-primary': '#16171a', '--bg-secondary': '#1c1d21', '--bg-tertiary': '#26282d', '--bg-node': '#202226', '--border-color': '#30333a', '--border-light': '#3d4048', '--text-primary': '#eceef1', '--text-secondary': '#a3a7af', '--text-muted': '#71757d', '--canvas-bg': '#1a1b1f', '--grid-color': '#3a3d44' } },
  'dusk': { label: 'Dusk', vars: { '--bg-primary': '#15121c', '--bg-secondary': '#1c1826', '--bg-tertiary': '#272236', '--bg-node': '#211c2e', '--border-color': '#352e4a', '--border-light': '#443b5c', '--text-primary': '#f0ecf7', '--text-secondary': '#aaa2bd', '--text-muted': '#776f8c', '--canvas-bg': '#19151f', '--grid-color': '#3d3552' } },
  'fjord': { label: 'Fjord', vars: { '--bg-primary': '#1b212b', '--bg-secondary': '#222936', '--bg-tertiary': '#2c3544', '--bg-node': '#27303e', '--border-color': '#384356', '--border-light': '#465268', '--text-primary': '#e9eef5', '--text-secondary': '#a7b2c2', '--text-muted': '#76839a', '--canvas-bg': '#1f2531', '--grid-color': '#414c60' } },
  'aurora': { label: 'Aurora', vars: { '--bg-primary': '#0a1716', '--bg-secondary': '#0f1f1e', '--bg-tertiary': '#172d2b', '--bg-node': '#132625', '--border-color': '#21403d', '--border-light': '#2c524e', '--text-primary': '#e7f5f3', '--text-secondary': '#9dbdb8', '--text-muted': '#6a8c87', '--canvas-bg': '#0d1b1a', '--grid-color': '#284a46' } },
  'cocoa': { label: 'Cocoa', vars: { '--bg-primary': '#1a1411', '--bg-secondary': '#221a16', '--bg-tertiary': '#2e241f', '--bg-node': '#281f1b', '--border-color': '#3d3029', '--border-light': '#4d3d34', '--text-primary': '#f4ece7', '--text-secondary': '#b9a89e', '--text-muted': '#87766c', '--canvas-bg': '#1e1714', '--grid-color': '#46382f' } },
  'nineties': { label: '90s', light: true, vars: { '--bg-primary': '#c0c0c0', '--bg-secondary': '#d4d0c8', '--bg-tertiary': '#b4b0a8', '--bg-node': '#d4d0c8', '--border-color': '#808080', '--border-light': '#ffffff', '--text-primary': '#000000', '--text-secondary': '#202020', '--text-muted': '#585858', '--canvas-bg': '#008080', '--grid-color': 'rgba(0,0,0,0.12)', '--node-shadow': '2px 2px 0 rgba(0,0,0,0.45)' } },
  'duck': { label: 'Duck', light: true, vars: { '--bg-primary': '#e9e4f7', '--bg-secondary': '#f4f1fc', '--bg-tertiary': '#d9d2ef', '--bg-node': '#f4f1fc', '--border-color': '#c7bde6', '--border-light': '#b3a6dc', '--text-primary': '#2b2540', '--text-secondary': '#4f4770', '--text-muted': '#7a7299', '--canvas-bg': '#e2dcf2', '--grid-color': 'rgba(90,70,150,0.10)', '--node-shadow': '0 5px 14px rgba(70,50,130,0.16)' } },
  'pro-dark': { label: 'Pro Dark', vars: { '--bg-primary': '#1f1f1f', '--bg-secondary': '#2b2b2b', '--bg-tertiary': '#363636', '--border-color': '#4a4a4a', '--border-light': '#818181', '--text-primary': '#ececec', '--text-secondary': '#bdbdbd', '--text-muted': '#a0a0a0', '--canvas-bg': '#181818', '--grid-color': 'rgba(255,255,255,0.05)' } },
  'pro-medium-grey': { label: 'Pro Medium Gray', vars: { '--bg-primary': '#3a3a3a', '--bg-secondary': '#454545', '--bg-tertiary': '#505050', '--border-color': '#666666', '--border-light': '#a0a0a0', '--text-primary': '#f4f4f4', '--text-secondary': '#d6d6d6', '--text-muted': '#c3c3c3', '--canvas-bg': '#2e2e2e', '--grid-color': 'rgba(255,255,255,0.06)' } },
  'pro-light-grey': { label: 'Pro Light Gray', light: true, vars: { '--bg-primary': '#b9b9b9', '--bg-secondary': '#c9c9c9', '--bg-tertiary': '#aeaeae', '--border-color': '#8c8c8c', '--border-light': '#5a5a5a', '--text-primary': '#121212', '--text-secondary': '#2a2a2a', '--text-muted': '#414141', '--canvas-bg': '#a4a4a4', '--grid-color': 'rgba(0,0,0,0.10)' } },
  'pro-light': { label: 'Pro Light', light: true, vars: { '--bg-primary': '#e3e3e3', '--bg-secondary': '#f2f2f2', '--bg-tertiary': '#d6d6d6', '--border-color': '#b5b5b5', '--border-light': '#767676', '--text-primary': '#1a1a1a', '--text-secondary': '#383838', '--text-muted': '#545454', '--canvas-bg': '#d0d0d0', '--grid-color': 'rgba(0,0,0,0.08)' } },
  'classic': { label: 'Classic', light: true, vars: { '--bg-primary': '#d1d4d9', '--bg-secondary': '#e1e4e8', '--bg-tertiary': '#c2c6cc', '--border-color': '#9ea4ad', '--border-light': '#666c76', '--text-primary': '#14171c', '--text-secondary': '#2c323a', '--text-muted': '#4a515b', '--canvas-bg': '#c0c4ca', '--grid-color': 'rgba(0,0,0,0.09)' } },
  'solarized-dark': { label: 'Solarized Dark', vars: { '--bg-primary': '#002b36', '--bg-secondary': '#073642', '--bg-tertiary': '#0d4452', '--border-color': '#1b5563', '--border-light': '#768e97', '--text-primary': '#fdf6e3', '--text-secondary': '#bcc6c6', '--text-muted': '#9bb0b3', '--canvas-bg': '#00212b', '--grid-color': 'rgba(147,161,161,0.08)' } },
  'adwaita-light': { label: 'Adwaita Light', light: true, vars: { '--bg-primary': '#ebebeb', '--bg-secondary': '#fafafa', '--bg-tertiary': '#dedde0', '--border-color': '#c0bfbc', '--border-light': '#77767b', '--text-primary': '#241f31', '--text-secondary': '#3d3846', '--text-muted': '#5e5c64', '--canvas-bg': '#f6f5f4', '--grid-color': 'rgba(0,0,0,0.07)' } },
  'adwaita-dark': { label: 'Adwaita Dark', vars: { '--bg-primary': '#242424', '--bg-secondary': '#303030', '--bg-tertiary': '#3a3a3a', '--border-color': '#4a4a4a', '--border-light': '#858585', '--text-primary': '#ffffff', '--text-secondary': '#deddda', '--text-muted': '#b4b3b0', '--canvas-bg': '#1e1e1e', '--grid-color': 'rgba(255,255,255,0.05)' } },
  'breeze-dark': { label: 'Breeze Dark', vars: { '--bg-primary': '#232629', '--bg-secondary': '#31363b', '--bg-tertiary': '#3b4045', '--border-color': '#4d5359', '--border-light': '#828c94', '--text-primary': '#eff0f1', '--text-secondary': '#c5cacd', '--text-muted': '#a4adb3', '--canvas-bg': '#1b1e20', '--grid-color': 'rgba(239,240,241,0.06)' } },
  'soft-light': { label: 'Soft Light', light: true, vars: { '--bg-primary': '#e8ebef', '--bg-secondary': '#f4f6f8', '--bg-tertiary': '#dce0e6', '--border-color': '#c3c9d2', '--border-light': '#777d89', '--text-primary': '#2b323c', '--text-secondary': '#454d59', '--text-muted': '#5b6370', '--canvas-bg': '#dfe3e8', '--grid-color': 'rgba(43,50,60,0.08)' } },
  'soft-dark': { label: 'Soft Dark', vars: { '--bg-primary': '#22262b', '--bg-secondary': '#2b3036', '--bg-tertiary': '#353b43', '--border-color': '#454c56', '--border-light': '#7c8693', '--text-primary': '#e1e6ec', '--text-secondary': '#b9c1cb', '--text-muted': '#9ca6b2', '--canvas-bg': '#1b1e22', '--grid-color': 'rgba(225,230,236,0.06)' } },
};

export const FAMILY_THEMES: readonly string[] = Object.keys(THEMES).slice(0, 26);
export const DEFAULT_THEME = 'form-dark';
export const SAVED_DEFAULT_THEME = 'studio';
export const DEFAULT_ACCENT = '#9a7bd8';

export function accentInk(hex: string): '#000000' | '#ffffff' {
  const h = hex.replace('#', '');
  const full = h.length === 3 ? h.split('').map((c) => c + c).join('') : h.slice(0, 6);
  const n = parseInt(full, 16);
  if (Number.isNaN(n)) return '#ffffff';
  const lin = (c: number): number => { const s = c / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; };
  const lum = 0.2126 * lin((n >> 16) & 255) + 0.7152 * lin((n >> 8) & 255) + 0.0722 * lin(n & 255);
  return (lum + 0.05) / 0.05 >= 1.05 / (lum + 0.05) ? '#000000' : '#ffffff';
}

const rgb = (hex: string): number[] => {
  const h = hex.replace('#', ''), full = h.length === 3 ? h.split('').map((c) => c + c).join('') : h;
  return [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16));
};
const light = (c: readonly number[]): number => c.map((v) => v / 255).map((s) => (s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4)).reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
export function contrast(a: string, b: string): number {
  const [x, y] = [light(rgb(a)), light(rgb(b))].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

const READABLE = 4.6;

/** The chosen accent, moved towards the text colour of the theme only as far as words in it need to be read on its surfaces. */
export function readableAccent(accent: string, theme: ThemeProfile): string {
  const grounds = ['--bg-primary', '--bg-secondary', '--bg-tertiary', '--bg-node'].map((k) => theme.vars[k]).filter(Boolean);
  const from = rgb(accent), to = rgb(theme.vars['--text-primary']);
  if (from.some(Number.isNaN)) return accent;
  for (let step = 0; step <= 20; step++) {
    const c = `#${from.map((v, i) => Math.round(v + (to[i] - v) * step / 20).toString(16).padStart(2, '0')).join('')}`;
    if (grounds.every((g) => contrast(c, g) >= READABLE)) return c;
  }
  return theme.vars['--text-primary'];
}

export const OLD_DEFAULT_ACCENTS: readonly string[] = ['#aba0d3', '#f97316'];
export const DEFAULT_INTENSITY = 1;
export const STORAGE_KEY = 'nodemode_ui_settings';
export const APPEARANCE = 4;

export interface ThemeChoice { theme: string; accentColor: string; intensity?: number }

const clampIntensity = (v: unknown): number => (typeof v === 'number' && Number.isFinite(v) ? Math.min(1.5, Math.max(0, v)) : DEFAULT_INTENSITY);

let skinEscape = false;
try { skinEscape = /[?&]no-skin(?:[=&]|$)/.test(location.search); } catch { skinEscape = false; }
export const skinEscaped = (): boolean => skinEscape;

export function readChoice(): ThemeChoice {
  if (skinEscape) return { theme: DEFAULT_THEME, accentColor: DEFAULT_ACCENT, intensity: DEFAULT_INTENSITY };
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const saved = JSON.parse(raw) as Partial<ThemeChoice> & { appearance?: number };
      if (saved.appearance === APPEARANCE) return { theme: saved.theme && THEMES[saved.theme] ? saved.theme : SAVED_DEFAULT_THEME, accentColor: saved.accentColor || DEFAULT_ACCENT, intensity: clampIntensity(saved.intensity) };
      if (saved.appearance === 3 || saved.appearance === 2) return { theme: saved.theme && THEMES[saved.theme] ? saved.theme : SAVED_DEFAULT_THEME, accentColor: !saved.accentColor || OLD_DEFAULT_ACCENTS.includes(saved.accentColor) ? DEFAULT_ACCENT : saved.accentColor, intensity: saved.appearance === 3 ? clampIntensity(saved.intensity) : DEFAULT_INTENSITY };
    }
  } catch (e) {
    console.error('[theme] read failed:', e);
  }
  return { theme: DEFAULT_THEME, accentColor: DEFAULT_ACCENT, intensity: DEFAULT_INTENSITY };
}

export function saveChoice(choice: ThemeChoice): void {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    const merged = { ...(raw ? JSON.parse(raw) : {}), ...choice, appearance: APPEARANCE };
    localStorage.setItem(STORAGE_KEY, JSON.stringify(merged));
  } catch (e) {
    console.error('[theme] save failed:', e);
  }
}

function hexToRgba(hex: string, alpha: number): string {
  const h = hex.replace('#', '');
  const full = h.length === 3 ? h.split('').map((c) => c + c).join('') : h;
  const n = parseInt(full.slice(0, 6), 16);
  if (Number.isNaN(n)) return `rgba(154,123,216,${alpha})`;
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${alpha})`;
}

export function applyTheme(choice: ThemeChoice = readChoice()): void {
  const root = document.documentElement;
  const theme = THEMES[choice.theme] || THEMES[DEFAULT_THEME];
  for (const [k, v] of Object.entries(theme.vars)) root.style.setProperty(k, v);
  document.body.classList.toggle('theme-light', !!theme.light);
  root.toggleAttribute('data-oled', !!theme.oled);
  root.style.background = theme.vars['--bg-primary'];
  root.style.setProperty('--bg-node', theme.vars['--bg-node'] || theme.vars['--bg-secondary']);
  root.style.setProperty('--shadow-lg', theme.light ? '0 4px 14px rgba(96, 90, 70, 0.16)' : '0 8px 32px rgba(0, 0, 0, 0.5)');
  const accent = readableAccent(choice.accentColor, theme);
  root.style.setProperty('--accent-color', accent);
  root.style.setProperty('--accent-contrast', accentInk(accent));
  root.style.setProperty('--accent-color-dim', accent + '33');
  root.style.setProperty('--accent-color-hover', `color-mix(in srgb, ${accent} 82%, #ffffff)`);
  root.style.setProperty('--accent-intensity', String(clampIntensity(choice.intensity)));
  root.style.setProperty('--accent-tint', hexToRgba(choice.accentColor, 0.06));
  root.style.setProperty('--accent-tint-strong', hexToRgba(choice.accentColor, 0.10));
}

function announce(key: string): void {
  document.dispatchEvent(new CustomEvent('nm:ui-settings-changed', { detail: { key } }));
}

export function setTheme(theme: string): void {
  skinEscape = false;
  const choice = { ...readChoice(), theme };
  saveChoice(choice);
  applyTheme(choice);
  announce('theme');
}

export function setIntensity(intensity: number): void {
  skinEscape = false;
  const choice = { ...readChoice(), intensity: clampIntensity(intensity) };
  saveChoice(choice);
  applyTheme(choice);
  announce('intensity');
}

export function setAccent(accentColor: string): void {
  skinEscape = false;
  const choice = { ...readChoice(), accentColor };
  saveChoice(choice);
  applyTheme(choice);
  announce('accentColor');
}

export function themeSwatchesHtml(active: string = readChoice().theme, accent: string = readChoice().accentColor): string {
  const swatch = (id: string): string => {
    const th = THEMES[id], on = active === id;
    return `<button class="nm-theme-swatch ${on ? 'is-active' : ''}" type="button" title="${th.label}" aria-label="${th.label}" aria-pressed="${on}" data-theme-id="${id}"` +
      ` style="background:${th.vars['--bg-secondary']};border-color:${on ? accent : th.vars['--border-color']}"></button>`;
  };
  const own = Object.keys(THEMES).filter((id) => !FAMILY_THEMES.includes(id));
  return `${FAMILY_THEMES.map(swatch).join('')}<p class="nm-theme-name" role="status"></p><h4 class="nm-theme-more">More looks</h4>${own.map(swatch).join('')}`;
}
