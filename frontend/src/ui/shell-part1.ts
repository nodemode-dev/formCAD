import { onCapabilities, onShellMounted, type AppContext } from '../app';
import { byTouch, onForm } from '../touch/form';
import { api,ApiError, type Capabilities, type CommandLineState } from '../io/api';
import { CaptionButtons, movesOldTitleBarChoice, onLinuxShell, setDesktopTitleBar, usesDesktopTitleBar } from './caption-buttons';
import { commands, type Command } from './commands';
import { DEMOS, openDemo, type DemoId } from './demos';
import { docStore } from './doc-store';
import { setDockHome } from './dock';
import { interceptCommand } from './dialogs/intercept';
import { watchExitRequests } from './exit-guard';
import { setClass, stored, store } from './dom';
import { openDropped } from './drop-files';
import { onOpenPaths, pickPath } from './file-dialogs';
import { exportIfc, IFC_OUT, isProject } from './ifc-export';
import { restoreSession } from './restore-session';
import { HomeScreen, DropOverlay } from './home';
import { showAbout, showCommandReference } from './info-dialogs';
import { MenuBar, PopupMenu } from './menu';
import { buildMenus, ENGINE_COMMANDS, RECENT_SLOTS, registerEngineCatalogue } from './menu-spec';
import { NativeMenus, noteObjectsCopied, textFieldTakes,wantsNativeMenus } from './native-menu';
import { loadPrefs, pinToolLook, updatePrefs } from './prefs';
import { StatusBar } from './status';
import { DRAFT_TOGGLES, sysvars } from './sysvar-store';
import { JobTracker } from './jobs-list';
import { Tabs } from './tabs';
import { readChoice, setTheme, THEMES } from './themes';
import { toast } from './toast';
import { TitleTools, WORKSPACE_LOCK_KEY, WORKSPACES } from './titlebar-tools';
import { onLanguage } from './i18n';
import { ToolBar } from './tool-bar';
import { WorkspaceFollow } from './workspace-follow';

const VIEW_KEY = 'formCAD.view';
const VIEW_FLAGS = ['tabs', 'status', 'rail', 'menubar'] as const;
type ViewFlag = (typeof VIEW_FLAGS)[number];

const NO_DOC = new Set(['import', 'appload', 'plottermanager', 'stylesmanager', 'aliasedit', 'recover', 'drawingrecovery', 'publish', 'sheetbooks']);

let caps: Capabilities | null = null;
let status: StatusBar | null = null;
let home: HomeScreen | null = null;
let tools: TitleTools | null = null;
let toolBar: ToolBar | null = null;
let follow: WorkspaceFollow | null = null;
let captions: CaptionButtons | null = null;
let root: HTMLElement | null = null;

const jobs = new JobTracker();
const hasDoc = (): boolean => !!docStore.current();
const ui = (action: string): void => { document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action } })); };

function addOnce(cmd: Command): void {
  if (!commands.get(cmd.id)) commands.add(cmd);
}

function viewFlags(): Record<ViewFlag, boolean> {
  const out = { tabs: false, status: false, rail: false, menubar: false };
  try {
    const v: unknown = JSON.parse(stored(VIEW_KEY) ?? '{}');
    if (v && typeof v === 'object') for (const k of VIEW_FLAGS) out[k] = (v as Record<string, unknown>)[k] === true;
  } catch {
    return out;
  }
  return out;
}

function applyView(): void {
  if (!root) return;
  const f = viewFlags();
  for (const k of VIEW_FLAGS) setClass(root, `is-${k}-hidden`, f[k]);
}

function flipView(k: ViewFlag): void {
  const f = viewFlags();
  f[k] = !f[k];
  store(VIEW_KEY, JSON.stringify(f));
  applyView();
}

function applyChrome(): void {
  if (!root) return;
  const p = loadPrefs();
  setClass(root, 'is-dock-hidden', !p.showDock);
  setClass(root, 'is-cmd-hidden', !p.showCommandLine);
  setClass(root, 'is-labelled', p.toolLook === 'labelled');
}

export const labelledTools = (): ToolBar | null => (loadPrefs().toolLook === 'labelled' ? toolBar : null);

function report(label: string, state: CommandLineState, doc: string): void {
  document.dispatchEvent(new CustomEvent('formcad:command-state', { detail: { doc, state } }));
  const last = state.history[state.history.length - 1] ?? '';
  if (/unknown command/i.test(last)) toast(`${label}: ${last}`, 'error');
}

async function runEngine(label: string, name: string, option?: string): Promise<void> {
  let doc = docStore.current();
  if (!doc) doc = await docStore.create();
  else if (home?.isShown && !NO_DOC.has(name)) home.hide();
  if (!doc) return;
  if (!option && interceptCommand(name)) return;
  try {
    const asks = name === 'zoom' && (option === 'window' || option === 'object');
    report(label, await api.runCommand(doc.id, name, asks ? { inputs: [option] } : option ? { option } : { inputs: [] }), doc.id);
  } catch (e) {
    toast(e instanceof ApiError || e instanceof Error ? e.message : 'The engine did not answer', 'error');
  }
}

async function stepHistory(kind: 'undo' | 'redo'): Promise<void> {
  const doc = docStore.current();
  if (!doc) return;
  try {
    if (kind === 'undo') await api.undo(doc.id); else await api.redo(doc.id);
    void docStore.refresh();
  } catch (e) {
    toast(e instanceof ApiError || e instanceof Error ? e.message : 'The engine did not answer', 'error');
  }
}

const listedRecent = (): typeof docStore.recent => docStore.recent.slice(0, loadPrefs().recentFileCount);

async function sendIfc(): Promise<void> {
  if (commands.run('p16-export-ifc')) return;
  const name = (docStore.current()?.name ?? 'Building').replace(/\.[^.]+$/, '');
  const path = await pickPath('save', 'Export IFC', `${name}.ifc`, IFC_OUT, 'Export');
  if (path) await exportIfc(path);
}

async function sample(id: DemoId): Promise<void> {
  try {
    const doc = await openDemo(id);
    await docStore.refresh();
    docStore.switchTo(doc.id);
  } catch (e) {
    toast(e instanceof Error ? e.message : 'The sample could not be opened', 'error');
  }
}

function registerCommands(): void {
  const doc = (): boolean => hasDoc();
  const onScreen = (): boolean => hasDoc() && !home?.isShown;
  const edit = (id: string) => (): boolean => onScreen() && !textFieldTakes(id);
  const recentAt = (i: number) => listedRecent()[i];
  const list: Command[] = [
    { id: 'new', label: 'New Drawing...', keys: ['Mod+N'], icon: 'newFile', group: 'File', run: () => void docStore.create(sysvars.text('QNEWTEMPLATE') || undefined) },
    { id: 'new-from-template', label: 'New from Template...', icon: 'sheet', group: 'File', run: () => home?.show('templates') },
    { id: 'save-kind-dxf', label: 'DXF', group: 'File', checked: () => loadPrefs().saveFormat !== 'dwg', run: () => { updatePrefs({ saveFormat: 'dxf' }); } },
    { id: 'save-kind-dwg', label: 'DWG', group: 'File', checked: () => loadPrefs().saveFormat === 'dwg', run: () => { updatePrefs({ saveFormat: 'dwg' }); } },
    { id: 'system-cursor', label: 'Show System Cursor', group: 'View', checked: () => loadPrefs().systemCursor, run: () => { updatePrefs({ systemCursor: !loadPrefs().systemCursor }); } },
    ...DEMOS.map((m) => ({ id: `sample-${m.id}`, label: m.title, group: 'Help', run: () => void sample(m.id) })),
    { id: 'open', label: 'Open...', keys: ['Mod+O'], icon: 'folderOpen', group: 'File', run: () => void docStore.openByPrompt() },
    { id: 'save', label: 'Save', keys: ['Mod+S'], icon: 'save', group: 'File', enabled: doc, run: () => void docStore.save() },
    { id: 'save-as', label: 'Save As...', keys: ['Shift+Mod+S'], icon: 'saveAs', group: 'File', enabled: doc, run: () => void docStore.saveAs() },
    { id: 'save-all', label: 'Save All', group: 'File', enabled: () => docStore.docs.some((d) => d.dirty), run: () => { void (async () => { for (const d of docStore.docs) if (d.dirty) await docStore.save(d.id); })(); } },
    { id: 'export-ifc', label: 'Export IFC...', icon: 'exportFile', group: 'File', enabled: () => isProject(), description: 'Write the building of this project as an IFC file', run: () => void sendIfc() },
    { id: 'close', label: 'Close', keys: ['Mod+W'], group: 'File', enabled: onScreen, run: () => void docStore.close() },
    { id: 'close-all', label: 'Close All', group: 'File', enabled: doc, run: () => void docStore.closeAll() },
    { id: 'close-others', label: 'Close All Other Drawings', group: 'File', enabled: () => docStore.docs.length > 1, run: () => void docStore.closeAll(docStore.activeId ?? undefined) },
    { id: 'copy-path', label: 'Copy Full File Path', group: 'File', enabled: () => !!docStore.current()?.path, run: () => { void navigator.clipboard?.writeText(docStore.current()?.path ?? '').catch(() => undefined); } },
    { id: 'clear-recent', label: 'Clear Recent Files', group: 'File', enabled: () => docStore.recent.length > 0, run: () => docStore.clearRecent() },
    { id: 'undo', label: 'Undo', keys: ['Mod+Z'], icon: 'undo', group: 'Edit', enabled: edit('undo'), run: () => void stepHistory('undo') },
    { id: 'redo', label: 'Redo', keys: ['Shift+Mod+Z', 'Mod+Y'], icon: 'redo', group: 'Edit', enabled: edit('redo'), run: () => void stepHistory('redo') },
    { id: 'cut', label: 'Cut', keys: ['Mod+X'], icon: 'cut', group: 'Edit', enabled: edit('cut'), run: () => { noteObjectsCopied(); void runEngine('Cut', 'cutclip'); } },
    { id: 'copy', label: 'Copy', keys: ['Mod+C'], icon: 'duplicate', group: 'Edit', enabled: edit('copy'), run: () => { noteObjectsCopied(); void runEngine('Copy', 'copyclip'); } },
    { id: 'paste', label: 'Paste', keys: ['Mod+V'], icon: 'paste', group: 'Edit', enabled: edit('paste'), run: () => void runEngine('Paste', 'pasteclip') },
    { id: 'select-all', label: 'Select All', keys: ['Mod+A'], group: 'Edit', enabled: edit('select-all'), run: () => void runEngine('Select All', 'selectall') },
    { id: 'language', label: 'Interface Language...', group: 'Edit', run: () => { if (!commands.run('settings', { section: 'language' })) toast('Preferences are not available yet', 'error'); } },
    { id: 'home', label: 'Start', icon: 'home', group: 'Window', run: () => { if (home?.isShown && docStore.docs.length) home.hide(); else home?.show(); } },
    { id: 'manual', label: 'Manual', icon: 'help', group: 'Help', description: 'The whole manual, with a search. It opens without a network too.', run: (p) => { void import('./manual').then((m) => m.showManual(typeof p?.words === 'string' ? p.words : '')); } },
    { id: 'help', label: 'Command Reference', keys: ['F1'], icon: 'help', group: 'Help', run: () => showCommandReference(commands) },
    { id: 'size-tables', label: 'Your Own Size Tables...', icon: 'info', group: 'Tools', description: 'Import sheet metal gauges and beam, channel, tee, tube, angle and hollow section sizes from a CSV or Excel file of your own.', run: () => { void import('./size-tables').then((m) => m.showSizeTables()); } },
    { id: 'report-issue', label: 'Report or Review...', icon: 'info', group: 'Help', description: 'Write a fault or a review of an engineering result, and open it as a new issue on GitHub in your browser. FormCAD sends nothing itself.', run: () => { void import('./report-issue').then((m) => m.showIssue()); } },
    { id: 'check-updates', label: 'Check for Updates...', icon: 'refresh', group: 'Help', enabled: () => !!caps && caps.platform !== 'emscripten', description: 'Asks GitHub for the newest FormCAD and offers it when yours is older.', run: () => { void import('./updates').then((m) => m.checkForUpdates()).catch(() => toast('Engine offline', 'error')); } },
    { id: 'about', label: 'About FormCAD', icon: 'info', group: 'Help', run: () => showAbout(caps?.version ?? null) },
    { id: 'jobs', label: 'Jobs', icon: 'viewList', group: 'Window', checked: () => !!status?.jobsOpen, run: () => status?.toggleJobs() },
    { id: 'install-kernel', label: 'Install Kernel...', icon: 'kernel', group: 'Model', enabled: () => !!caps && !caps.kernel.available, run: () => status?.installKernel() },
    { id: 'desktop-title-bar', label: 'Use the Desktop\'s Titlebar', group: 'View', enabled: onLinuxShell, checked: usesDesktopTitleBar, run: () => { void setDesktopTitleBar(!usesDesktopTitleBar()).then(() => captions?.sync()).catch(() => toast('The titlebar could not be changed.', 'error')); } },
    { id: 'theme-system', label: 'Use System Setting', group: 'View', checked: () => loadPrefs().themeMode === 'system', run: () => { updatePrefs({ themeMode: 'system' }); const p = loadPrefs(); setTheme(matchMedia('(prefers-color-scheme: dark)').matches ? p.themeDark : p.themeLight); } },
    { id: 'theme-light', label: 'Light', group: 'View', checked: () => loadPrefs().themeMode === 'fixed' && !!THEMES[readChoice().theme]?.light, run: () => { const p = updatePrefs({ themeMode: 'fixed' }); setTheme(p.themeLight); } },
    { id: 'theme-dark', label: 'Dark', group: 'View', checked: () => loadPrefs().themeMode === 'fixed' && !THEMES[readChoice().theme]?.light, run: () => { const p = updatePrefs({ themeMode: 'fixed' }); setTheme(p.themeDark); } },
    { id: 'anim-system', label: 'Use System Setting', group: 'View', checked: () => loadPrefs().animations && loadPrefs().reduceMotion === matchMedia('(prefers-reduced-motion: reduce)').matches, run: () => { updatePrefs({ animations: true, reduceMotion: matchMedia('(prefers-reduced-motion: reduce)').matches }); } },
    { id: 'anim-on', label: 'On', group: 'View', checked: () => loadPrefs().animations && !loadPrefs().reduceMotion, run: () => { updatePrefs({ animations: true, reduceMotion: false }); } },
    { id: 'anim-off', label: 'Off', group: 'View', checked: () => !loadPrefs().animations, run: () => { updatePrefs({ animations: false }); } },
    { id: 'win-toolsets', label: 'Tool Sets', keys: ['Mod+3'], group: 'Window', checked: () => !viewFlags().rail, run: () => flipView('rail') },
    { id: 'toggle-tool-names', label: 'Tool Names', icon: 'text', group: 'Window', description: 'Show tools as a row of named buttons, or as icons only', checked: () => loadPrefs().toolLook === 'labelled', run: () => { updatePrefs({ toolLook: loadPrefs().toolLook === 'labelled' ? 'compact' : 'labelled' }); } },
    { id: 'win-properties', label: 'Properties Inspector', keys: ['Mod+1'], group: 'Window', checked: () => loadPrefs().showDock, run: () => { updatePrefs({ showDock: !loadPrefs().showDock }); applyChrome(); ui('palette:properties'); } },
    { id: 'win-layers', label: 'Layers Palette', group: 'Window', run: () => { updatePrefs({ showDock: true }); applyChrome(); ui('palette:properties'); } },
    { id: 'win-filetabs', label: 'File Tab', group: 'Window', checked: () => !viewFlags().tabs, run: () => flipView('tabs') },
    { id: 'win-statusbar', label: 'Status Bar', group: 'Window', checked: () => !viewFlags().status, run: () => flipView('status') },
    { id: 'win-cmdline', label: 'Command Line', keys: ['Mod+9'], group: 'Window', checked: () => loadPrefs().showCommandLine, run: () => { updatePrefs({ showCommandLine: !loadPrefs().showCommandLine }); applyChrome(); } },
    { id: 'win-cmdhistory', label: 'Command History', keys: ['F2'], group: 'Window', run: () => ui('command-history') },
    { id: 'win-menubar', label: 'In-window Menu Bar', group: 'Window', checked: () => !viewFlags().menubar, run: () => flipView('menubar') },
    { id: 'win-hide-palettes', label: 'Hide Palettes', group: 'Window', run: () => { updatePrefs({ showDock: false }); applyChrome(); } },
    { id: 'win-reset-palettes', label: 'Reset Palettes', group: 'Window', run: () => { store(VIEW_KEY, '{}'); updatePrefs({ showDock: true, showCommandLine: true }); applyView(); applyChrome(); ui('reset-palettes'); } },
    { id: 'win-reset-layout', label: 'Reset Panel Layout', group: 'Window', run: () => { updatePrefs({ showDock: true }); applyChrome(); ui('reset-layout'); } },
  ];
  for (let i = 0; i < RECENT_SLOTS; i++) {
    list.push({ id: `recent-${i}`, label: () => recentAt(i)?.name ?? '', group: 'File', enabled: () => !!recentAt(i), run: () => { const r = recentAt(i); if (r) void docStore.openPath(r.path); } });
  }
  for (const w of WORKSPACES) {
    list.push({ id: `workspace-${w.id}`, label: w.label, group: 'Window', checked: () => tools?.currentId() === w.id, run: () => tools?.choose(w.id) });
  }
  for (const x of DRAFT_TOGGLES) {
    list.push({
      id: x.id, label: x.label, keys: x.keys, icon: x.icon, group: 'Drafting',
      enabled: () => sysvars.ready,
      checked: () => sysvars.ready && x.on(sysvars.num(x.name, x.fallback)),
      run: () => { void sysvars.set(x.name, x.flip(sysvars.num(x.name, x.fallback))); },
    });
  }
  registerEngineCatalogue();
  for (const e of ENGINE_COMMANDS.values()) {
    list.push({
      id: e.id, label: e.label, keys: e.keys, group: e.group,
      enabled: NO_DOC.has(e.name) ? undefined : doc,
      run: () => void runEngine(e.label, e.name, e.option),
    });
  }
  for (const cmd of list) addOnce(cmd);
}

function mount(ctx: AppContext): void {
  const { hosts } = ctx;
  root = hosts.root;
  registerCommands();
  applyView();
  applyChrome();
  document.addEventListener('formcad:prefs-changed', applyChrome);

  const menus = buildMenus(() => listedRecent().length);
  new MenuBar(hosts.menubar, commands, menus);
  if (wantsNativeMenus()) {
    const native = new NativeMenus(commands, () => menus);
    void native.build().catch(() => undefined);
    let sig = '';
    docStore.onChange(() => {
      native.refresh();
      const now = docStore.recent.map((r) => r.path).join('|');
      if (now !== sig) { sig = now; void native.build().catch(() => undefined); }
    });
    onLanguage(() => { void native.build().catch(() => undefined); });
  }

  tools = new TitleTools(hosts.titlebar, {
    commands,
    arrange: (w, byHand) => {
      hosts.root.dataset.workspace = w.id;
      if (byHand) follow?.chosen(w.id);
      toolBar?.show();
    },
    locked: () => stored(WORKSPACE_LOCK_KEY) === '1',
    setLocked: (on) => {
      store(WORKSPACE_LOCK_KEY, on ? '1' : '0');
      setClass(hosts.root, 'is-workspace-locked', on);
      if (!on) follow?.released();
    },
  });
  hosts.root.dataset.workspace = tools.currentId();
  pinToolLook();
  toolBar = new ToolBar(hosts.toolbar, commands, () => tools?.currentId() ?? 'drafting');
  follow = new WorkspaceFollow({ current: () => tools?.currentId() ?? '', locked: () => stored(WORKSPACE_LOCK_KEY) === '1', apply: (id) => tools?.choose(id, false) });
  setClass(hosts.root, 'is-workspace-locked', stored(WORKSPACE_LOCK_KEY) === '1');
  captions = new CaptionButtons(hosts.titlebar, () => !usesDesktopTitleBar());
  if (movesOldTitleBarChoice()) void setDesktopTitleBar(true).then(() => captions?.sync()).catch(() => undefined);

  const tabMenu = new PopupMenu(commands, null, true);
  tabMenu.setItems(['new', 'open', '-', 'save', 'save-as', 'save-all', '-', 'close', 'close-others', '-', 'copy-path']);
  const tabs = new Tabs(hosts.tabStrip, {
    docs: docStore,
    close: (id) => void docStore.close(id),
    menu: (_id, x, y) => tabMenu.openAt(x, y),
    docTitle: hosts.titleDoc,
  });

  home = new HomeScreen(hosts.stage, {
    docs: docStore,
    autoShow: () => loadPrefs().autoShowHome,
    afterClose: () => loadPrefs().homeOnLastClose,
    newFromTemplate: (template) => void docStore.create(template),
    openPath: (path) => void docStore.openPath(path),
  });
  const start = home.root;
  const covered = (): HTMLElement[] => [hosts.docTabs, hosts.toolbar, hosts.rail, hosts.dock, hosts.cmdline, hosts.status, ...(Array.from(hosts.stage.children) as HTMLElement[]).filter((n) => n !== start)];
  const cover = (shown: boolean): void => {
    tabs.setHome(shown);
    setDockHome(shown);
    setClass(document.body, 'cv-home-open', shown);
    for (const n of covered()) { const off = shown && !(n === hosts.docTabs && byTouch()); if (n.inert !== off) n.inert = off; }
  };
  hosts.docTabs.addEventListener('click', (e) => { if (home?.isShown && (e.target as Element).closest('.cv-tab') && !(e.target as Element).closest('.cv-tab-close')) home.hide(); });
  onForm(() => cover(!!home?.isShown));
  home.onVisibility(cover);
  cover(home.isShown);
  requestAnimationFrame(() => cover(!!home?.isShown));
  new DropOverlay(hosts.stage, openDropped);

  status = new StatusBar(hosts.status, { commands, sysvars, docs: docStore, jobs });
  docStore.onChange(() => { sysvars.follow(docStore.activeId); status?.syncToggles(); });
}

onShellMounted(mount);

const LOOK_AFTER = 8000;
let looks = false;

onCapabilities((c) => {
  caps = c;
  status?.setCapabilities(c);
  if (c?.desktop && !looks) {
    looks = true;
    window.setTimeout(() => { void import('./updates').then((m) => m.lookAtStart()).catch(() => undefined); }, LOOK_AFTER);
  }
  if (c) {
    home?.offerIfc(c.ifc !== 'none');
    void docStore.refresh();
    void docStore.refreshRecent();
    void sysvars.load();    void Promise.all([watchExitRequests(), restoreSession()]).then(() => onOpenPaths((paths) => { void (async () => { for (const p of paths) await docStore.openPath(p); })(); }));
  }
});
