/** Other words people type for a command; the first is another name for it. Words of the label and the menu group are found without being listed here. */
export const WORDS: Readonly<Record<string, string>> = {
  'undo': 'back revert step history',
  'redo': 'again forward history',
  'new': 'create blank file',
  'open': 'load import file pdf dwg dxf step ifc',
  'save': 'store write',
  'save-as': 'store copy dwg dxf format convert',
  'export-ifc': 'ifc bim building model exchange save as ifc',
  'x:export': 'convert save step stl dxf dwg svg png obj 3mf glb',
  'x:exportpdf': 'save as pdf print',
  'x:import': 'insert load bring in step stl dwg dxf',
  'x:plot': 'plot printer paper pdf',
  'x:publish': 'batch pdf all sheets several print',
  'x:drawingrecovery': 'recover autosave crash lost backup unsaved',
  'x:recover': 'repair damaged broken file',
  'settings': 'options settings configuration setup preferences customize',
  'prefs-units': 'units inches millimetres metric imperial decimals',
  'prefs-files': 'autosave backup save format',
  'prefs-guided': 'help beginner learn assistant tips new to cad',
  'guided-round': 'tour introduction start beginner where is',
  'prefs-snaps':'osnap snap grid polar tracking',
  'prefs-interface': 'theme colour dark light language text size',
  'x:units': 'inches millimetres metric imperial feet',
  'theme-dark': 'dark mode night theme',
  'theme-light': 'light mode day theme',
  'language': 'translate translation german french spanish chinese japanese',
  'ui-zoom-in': 'bigger text larger scale interface',
  'ui-zoom-out': 'smaller text scale interface',
  'manual': 'help handbook documentation guide user how to',
  'help': 'shortcuts keys keyboard list help commands',
  'about': 'version licence license',
  'check-updates': 'upgrade newest latest version download new release',
  'report-issue': 'bug fault feedback support',
  'install-kernel': '3d download solid modelling engine',
  'zoom-fit': 'zoom all extents whole everything view fit',
  'win-layers': 'layer list',
  'win-properties': 'properties palette panel inspector',
  'x:dist': 'measure length distance ruler',
  'x:area': 'measure area perimeter',
  'x:erase': 'delete remove',
  'x:dimlinear': 'dimension measure size horizontal vertical',
  'x:dimaligned': 'dimension size',
  'x:mtext': 'text note paragraph label write',
  'x:text': 'text label write note',
  'x:mleader': 'leader arrow note callout',
  'x:rectang': 'rectangle square box',
  'x:pline': 'polyline path',
  'x:hatch': 'fill pattern shade',
  'x:fillet': 'round rounded corner radius',
  'x:chamfer': 'bevel corner',
  'x:explode': 'break apart split ungroup',
  'x:insert': 'block symbol place',
  'x:table': 'spreadsheet schedule list',
  'pt-extrude': 'pull boss pad extrude 3d',
  'pt-extrude-cut': 'pocket cut remove',
  'pt-hole': 'drill bore thread',
  'pt-shell': 'hollow thin wall',
  'pt-mass': 'weight mass volume centre of gravity',
  'pt-materials': 'steel aluminium plastic density',
  'dx-push': 'push pull extrude face',
  'p12-print-panel': '3d print slicer additive stl 3mf',
  'p12-cam-panel': 'cnc gcode toolpath milling machining',
  'p12-turn-panel': 'lathe turning',
  'p13-study-panel': 'fea stress simulation load strength',
  'trade-review': 'pdf markup redline comment punch list',
  'trade-takeoff': 'estimate estimating quantities quantity measure count area pdf price cost bid',
  'trade-civil': 'survey points terrain contour road site land cut fill earthworks grading parcel lot boundary drainage pipe alignment corridor',
  'trade-steel': 'beam column connection rebar reinforcement structure shop drawing fabrication nc1 bolt weld',
  'p16-new-project': 'building bim house architecture door window wall schedule room floor roof stair',
  'p16-draw-door': 'opening',
  'p16-issues-panel': 'punch list defect clash bcf topic snag',
  'tr-ground': 'cut fill earthworks volume surface contour grading terrain',
  'tr-roads': 'alignment corridor profile street',
  'tr-land': 'parcel lot boundary property plot',
  'tr-water': 'drainage storm sewer pipe',
  'tr-survey': 'points import coordinates total station field book',
  'tr-shop': 'shop drawing fabrication nc1 cutting list',
  'tr-export-takeoff': 'estimate workbook excel price cost quantities',
  'tr-symbols': 'count symbol',
  'pt-fillet': 'rounded round corner radius edge',
  'pt-chamfer': 'bevel edge corner',
  'x:sketchdim': 'smart dimension size sketch',
  'live-panel': 'team share together collaborate',
  'agent-dock': 'ai assistant claude chat robot',
  'x:script': 'automation batch run',
  'x:lispconsole': 'code autolisp routine',
  'home': 'start page home recent templates',
};

const plain = (s: string): string => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();

const SMALL = new Set(['a', 'an', 'and', 'the', 'to', 'of', 'in', 'on', 'for', 'with', 'how', 'do', 'i', 'my']);

/** How well what was typed fits by whole words or their beginnings. Nothing when a typed word is found nowhere. */
export function wordScore(query: string, label: string, more = ''): number | null {
  const want = plain(query), name = plain(label);
  if (!want) return 0;
  if (name === want) return 1000;
  const every = want.split(' '), named = every.filter((w) => !SMALL.has(w)), typed = named.length ? named : every, own = name.split(' '), all = [...own, ...plain(more).split(' ')];
  const fits = (words: string[]): boolean => typed.every((w) => words.some((x) => x.startsWith(w)));
  if (name.startsWith(want)) return 900 - Math.min(90, name.length);
  if (fits(own)) return 800 - Math.min(90, name.length);
  if (!fits(all)) return null;
  const whole = typed.filter((w) => all.includes(w)).length, near = typed.filter((w) => own.some((x) => x.startsWith(w))).length;
  return 500 + 60 * whole / typed.length + 120 * near / typed.length - Math.min(60, name.length) / 2;
}
