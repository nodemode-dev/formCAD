const PLAIN = ['properties', 'layers'];

export const DOCK_SETS: Readonly<Record<string, readonly string[]>> = {
  drafting: PLAIN,
  drawing: [...PLAIN, 'drawviews', 'viewprops'],
  part: ['features', 'direct', 'configurations', 'refgeo', 'properties'],
  assembly: ['asm-tree', 'asm-mates', 'joints', 'asm-bom'],
  surface: [...PLAIN, 'analysis3d'],
  form: ['form', ...PLAIN],
  graph: PLAIN,
  manufacture: ['cam', 'camsim', 'camtools'],
  simulate: ['sim', 'simresult', 'simcalc'],
  render: ['render', 'an1-board'],
  electronics: ['ecsch', 'ecpcb', 'ecout'],
  bim: ['bimbuild', 'bimtree', 'bimprops'],
  'bim:coordinate': ['bimmodels', 'bimtree', 'bimprops', 'bimissues', 'bimcoord', 'team'],
  'bim:model': ['bimbuild', 'bimpick', 'bimtypes', 'bimtree', 'bimprops'],
  'bim:sheets': ['bimsheets', 'bimtree'],
  'bim:data': ['bimdata', 'bimprops', 'bimtree'],
  'bim:review': ['bimreview', 'bimrequests', 'bimissues'],
  'bim:takeoff': ['bimtakeoff'],
  'bim:steel': ['bimsteel', 'bimpick', 'bimprops'],
  'bim:site': ['bimsite'],
  'bim:concept': ['bimconcept', 'direct'],
  'bim:systems': ['bimsystems', 'bimelectrical', 'bimprops'],
  'bim:perform': ['bimperform'],
};

export const DOCK_HEIGHTS: Readonly<Record<string, number>> = { cam: 360, sim: 360 };

const GENERAL = 'General';
const GROUPS: ReadonlyArray<readonly [string, readonly string[]]> = [
  [GENERAL, ['properties', 'layers', 'doc-info', 'sysvars', 'quickcalc', 'knowledge', 'assistant', 'toolbox', 'vault', 'team']],
  ['Drawing', ['drawviews', 'viewprops']],
  ['Part', ['features', 'direct', 'configurations', 'refgeo', 'sm-cutlist', 'weld', 'plastic', 'mold', 'pmi', 'inspect', 'check', 'cost']],
  ['Assembly', ['asm-tree', 'asm-mates', 'joints', 'motion', 'asm-explode', 'asm-check', 'asm-bom', 'harness', 'pipes', 'schem']],
  ['Surface', ['analysis3d', 'bool-diag', 'meshws']],
  ['Form', ['form']],
  ['Manufacture', ['cam', 'camtools', 'camsim', 'camnest', 'camturn', 'additive']],
  ['Simulate', ['sim', 'simresult', 'simcalc', 'gen']],
  ['Render', ['render', 'an1-board']],
  ['Electronics', ['ecsch', 'ecpcb', 'ecout']],
  ['BIM', ['bimbuild', 'bimpick', 'bimtypes', 'bimtree', 'bimprops', 'bimmodels', 'bimissues', 'bimcoord', 'bimsheets', 'bimdata', 'bimplanning', 'bimreview', 'bimrequests', 'bimtakeoff', 'bimsteel', 'bimsite', 'bimconcept', 'bimsystems', 'bimelectrical', 'bimperform']],
];

export const dockSet = (space: string): readonly string[] => DOCK_SETS[space] ?? DOCK_SETS[space.split(':')[0]] ?? PLAIN;

export function dockGroups(ids: readonly string[]): Array<{ label: string; ids: string[] }> {
  const named = new Set(GROUPS.flatMap(([, list]) => list));
  return GROUPS.map(([label, list]) => ({ label, ids: [...list.filter((id) => ids.includes(id)), ...(label === GENERAL ? ids.filter((id) => !named.has(id)) : [])] })).filter((g) => g.ids.length);
}
