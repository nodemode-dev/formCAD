import type { Commands } from './commands';
import { t } from './i18n';
import { itemsOf, type MenuDef, type MenuItem as MenuSpec } from './menu';

export const wantsNativeMenus = (): boolean => '__TAURI_INTERNALS__' in window && /Mac/.test(navigator.platform);

export function accelerator(combo: string | undefined): string | null {
  if (!combo) return null;
  const parts = combo.endsWith('++') ? [...combo.slice(0, -2).split('+'), 'Plus'] : combo.split('+');
  const names: Record<string, string> = { Mod: 'CmdOrCtrl', Alt: 'Alt', Shift: 'Shift', Ctrl: 'Ctrl', '=': '=', '-': '-', '[': '[', ']': ']', Delete: 'Delete', Backspace: 'Backspace', Escape: 'Escape', Enter: 'Enter', Tab: 'Tab', Space: 'Space', Plus: 'Plus' };
  const out: string[] = [];
  for (const p of parts) {
    if (names[p]) out.push(names[p]);
    else if (/^[A-Za-z0-9]$/.test(p)) out.push(p.toUpperCase());
    else if (/^F([1-9]|1[0-2])$/.test(p)) out.push(p);
    else return null;
  }
  return out.join('+');
}

type MenuApi = typeof import('@tauri-apps/api/menu');

const TEXT_EDITS = new Set(['undo', 'redo', 'cut', 'copy', 'paste', 'select-all']);
const NOT_TEXT = new Set(['button', 'checkbox', 'radio', 'range', 'color', 'file', 'submit', 'reset', 'image']);

export function textFieldFocused(): boolean {
  const a = document.activeElement;
  if (a instanceof HTMLTextAreaElement) return !a.readOnly && !a.disabled;
  if (a instanceof HTMLInputElement) return !NOT_TEXT.has(a.type) && !a.readOnly && !a.disabled;
  return a instanceof HTMLElement && a.isContentEditable;
}

let objectsCopied = false;
export const noteObjectsCopied = (): void => { objectsCopied = true; };
for (const ev of ['copy', 'cut'] as const) document.addEventListener(ev, () => { objectsCopied = false; });
window.addEventListener('blur', () => { objectsCopied = false; });

export function textFieldTakes(id: string): boolean {
  if (!textFieldFocused()) return false;
  const a = document.activeElement as HTMLInputElement;
  if (!a.classList.contains('cv-cmd-input') || a.value !== '') return true;
  return id === 'paste' && !objectsCopied;
}

const BARE_KEY =/^(F\d{1,2}|Delete|Backspace|Escape|Enter|Tab|Space)$/;

export class NativeMenus {
  private items: Array<{ id: string; item: { setEnabled(on: boolean): Promise<void>; setChecked?(on: boolean): Promise<void> } }> = [];
  private building = false;
  private again = false;
  private stateTimer = 0;

  constructor(private readonly commands: Commands, private readonly menus: () => MenuDef[]) {
    for (const ev of ['pointerup', 'keyup', 'focusin', 'focusout'] as const) window.addEventListener(ev, () => { if (this.items.length) this.refresh(); }, { passive: true });
  }

  async build(): Promise<void> {
    if (this.building) { this.again = true; return; }
    this.building = true;
    try {
      const api: MenuApi = await import('@tauri-apps/api/menu');
      const items: typeof this.items = [];
      const make = async (spec: MenuSpec): Promise<unknown> => {
        if (spec === '-') return api.PredefinedMenuItem.new({ item: 'Separator' });
        if (typeof spec === 'object') {
          const inner = (await Promise.all(spec.items.map(make))).filter(Boolean);
          return api.Submenu.new({ text: t(spec.label), items: inner as never[] });
        }
        const cmd = this.commands.get(spec);
        if (!cmd) return null;
        const first = cmd.keys?.[0];
        const acc = first && !BARE_KEY.test(first) ? accelerator(first) : null;
        const opts = {
          text: t(this.commands.label(cmd)),
          enabled: this.enabled(spec),
          action: () => {
            if (TEXT_EDITS.has(spec) && textFieldTakes(spec)) void import('@tauri-apps/api/core').then((m) => m.invoke('text_edit', { action: spec })).catch(() => { document.execCommand(spec === 'select-all' ? 'selectAll' : spec); });
            else this.commands.run(spec);
            this.refresh();
          },
        };
        let item;
        if (cmd.checked) {
          const copts = { ...opts, checked: !!cmd.checked() };
          try { item = await api.CheckMenuItem.new(acc ? { ...copts, accelerator: acc } : copts); } catch { item = await api.CheckMenuItem.new(copts); }
        } else {
          try { item = await api.MenuItem.new(acc ? { ...opts, accelerator: acc } : opts); } catch { item = await api.MenuItem.new(opts); }
        }
        items.push({ id: spec, item });
        return item;
      };
      const top: unknown[] = [];
      top.push(await api.Submenu.new({ text: 'FormCAD', items: [
        await api.PredefinedMenuItem.new({ item: { About: { name: 'FormCAD' } }, text: t('About FormCAD') }),
        await api.PredefinedMenuItem.new({ item: 'Separator' }),
        ...(this.commands.get('settings') ? [await make('settings')] : []),
        await api.PredefinedMenuItem.new({ item: 'Separator' }),
        await api.PredefinedMenuItem.new({ item: 'Hide' }),
        await api.MenuItem.new({ id: 'app-quit', text: 'Quit FormCAD', accelerator: 'CmdOrCtrl+Q' }),
      ] as never[] }));
      for (const def of this.menus()) {
        const list = itemsOf(def);
        top.push(await api.Submenu.new({ text: t(def.label), items: (await Promise.all(list.map(make))).filter(Boolean) as never[] }));
      }
      const menu = await api.Menu.new({ items: top as never[] });
      await menu.setAsAppMenu();
      this.items = items;
      document.documentElement.classList.add('has-native-menus');
    } finally {
      this.building = false;
      if (this.again) { this.again = false; void this.build(); }
    }
  }

  private enabled(id: string): boolean {
    if (TEXT_EDITS.has(id) && textFieldTakes(id)) return true;
    const cmd = this.commands.get(id);
    return !!cmd && this.commands.enabled(cmd);
  }

  refresh(): void {
    if (this.stateTimer) return;
    this.stateTimer = window.setTimeout(() => {
      this.stateTimer = 0;
      for (const { id, item } of this.items) {
        const cmd = this.commands.get(id);
        if (!cmd) continue;
        void item.setEnabled(this.enabled(id)).catch(() => undefined);
        if (cmd.checked && item.setChecked) void item.setChecked(!!cmd.checked()).catch(() => undefined);
      }
    }, 150);
  }
}
