import { isMac } from './dom';

export interface Command {
  id: string;
  label: string | (() => string);
  keys?: string[];
  icon?: string;
  run: (params?: Record<string, unknown>) => unknown;
  enabled?: () => boolean;
  checked?: () => boolean;
  group?: string;
  description?: string;
  /** What the tool wants next while it runs in the view and not in the command line. */
  step?: () => string;
}

const CODE_KEYS: Record<string, string> = {
  BracketLeft: '[', BracketRight: ']', Equal: '=', Minus: '-', NumpadAdd: '=', NumpadSubtract: '-',
  Backspace: 'Backspace', Delete: 'Delete', Enter: 'Enter', Escape: 'Escape', Space: 'Space',
  ArrowUp: 'Up', ArrowDown: 'Down', ArrowLeft: 'Left', ArrowRight: 'Right', Slash: '/', Tab: 'Tab',
};

export function comboOf(e: KeyboardEvent): string {
  let key: string;
  if (/^Key[A-Z]$/.test(e.code)) key = e.code.slice(3);
  else if (/^Digit\d$/.test(e.code)) key = e.code.slice(5);
  else if (/^Numpad\d$/.test(e.code)) key = e.code.slice(6);
  else if (e.code in CODE_KEYS) key = CODE_KEYS[e.code];
  else if (/^F\d{1,2}$/.test(e.code)) key = e.code;
  else key = e.key;
  const mod = isMac ? e.metaKey : e.ctrlKey;
  return (e.altKey ? 'Alt+' : '') + (e.shiftKey ? 'Shift+' : '') + (mod ? 'Mod+' : '') + key;
}

const GLYPHS: Record<string, string> = {
  Mod: '⌘', Shift: '⇧', Alt: '⌥', Backspace: '⌫', Delete: '⌦', Enter: '↵',
  Up: '↑', Down: '↓', Left: '←', Right: '→', Escape: 'Esc',
};

export function formatKeys(combo: string): string {
  const parts = combo.endsWith('++') ? [...combo.slice(0, -2).split('+'), '+'] : combo.split('+');
  if (isMac) return parts.map((p) => GLYPHS[p] ?? p).join('');
  return parts.map((p) => (p === 'Mod' ? 'Ctrl' : p)).join('+');
}

export class Commands {
  onRun: ((cmd: Command, label: string) => void) | null = null;
  onChange: (() => void) | null = null;
  gate: ((cmd: Command) => boolean) | null = null;
  blocked: ((cmd: Command) => string) | null = null;
  private readonly map = new Map<string, Command>();
  private readonly byKey = new Map<string, Command>();
  private readonly defaults = new Map<string, string[]>();

  add(...cmds: Command[]): void {
    for (const cmd of cmds) {
      if (this.map.has(cmd.id)) throw new Error(`duplicate command: ${cmd.id}`);
      this.map.set(cmd.id, cmd);
      this.defaults.set(cmd.id, [...(cmd.keys ?? [])]);
      for (const k of cmd.keys ?? []) this.byKey.set(k, cmd);
    }
    this.onChange?.();
  }

  remove(id: string): void {
    const c = this.map.get(id);
    if (!c) return;
    this.map.delete(id);
    for (const k of c.keys ?? []) if (this.byKey.get(k) === c) this.byKey.delete(k);
    this.onChange?.();
  }

  setKeys(id: string, keys: string[]): void {
    const cmd = this.map.get(id);
    if (!cmd) return;
    for (const k of cmd.keys ?? []) if (this.byKey.get(k) === cmd) this.byKey.delete(k);
    for (const k of keys) {
      const had = this.byKey.get(k);
      if (had && had !== cmd) had.keys = (had.keys ?? []).filter((x) => x !== k);
      this.byKey.set(k, cmd);
    }
    cmd.keys = [...keys];
  }

  applyOverrides(map: Record<string, string[]>): void {
    for (const [id, keys] of Object.entries(map)) this.setKeys(id, keys);
  }

  overrides(): Record<string, string[]> {
    const out: Record<string, string[]> = {};
    for (const [id, cmd] of this.map) {
      const d = this.defaults.get(id) ?? [], k = cmd.keys ?? [];
      if (d.length !== k.length || d.some((x, i) => x !== k[i])) out[id] = [...k];
    }
    return out;
  }

  resetKeys(): void {
    this.byKey.clear();
    for (const [id, cmd] of this.map) {
      cmd.keys = [...(this.defaults.get(id) ?? [])];
      for (const k of cmd.keys) this.byKey.set(k, cmd);
    }
  }

  forCombo(combo: string): Command | undefined { return this.byKey.get(combo); }
  forEvent(e: KeyboardEvent): Command | undefined { return this.byKey.get(comboOf(e)); }
  defaultKeys(id: string): string[] { return [...(this.defaults.get(id) ?? [])]; }
  get(id: string): Command | undefined { return this.map.get(id); }
  all(): Command[] { return [...this.map.values()]; }
  label(cmd: Command): string { return typeof cmd.label === 'function' ? cmd.label() : cmd.label; }
  why(cmd: Command): string { return this.blocked ? this.blocked(cmd) : ''; }
  enabled(cmd: Command): boolean { return !this.why(cmd) && (!this.gate || this.gate(cmd)) && (cmd.enabled ? cmd.enabled() : true); }
  checked(cmd: Command): boolean { return cmd.checked ? cmd.checked() : false; }
  keyLabel(cmd: Command): string { return cmd.keys && cmd.keys.length ? formatKeys(cmd.keys[0]) : ''; }

  run(id: string, params?: Record<string, unknown>): boolean {
    const cmd = this.map.get(id);
    if (!cmd || !this.enabled(cmd)) return false;
    const label = this.label(cmd);
    cmd.run(params);
    this.onRun?.(cmd, label);
    return true;
  }

  async call(id: string, params?: Record<string, unknown>): Promise<{ ran: boolean; result?: unknown }> {
    const cmd = this.map.get(id);
    if (!cmd || !this.enabled(cmd)) return { ran: false };
    const label = this.label(cmd);
    const result = await cmd.run(params);
    this.onRun?.(cmd, label);
    return { ran: true, result };
  }
}

export const commands = new Commands();
