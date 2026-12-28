import { PHRASES } from './ask-phrases';

/** One tool as the finder sees it. */
export interface Tool { id: string; label: string; more: string; about: string; place: number }

const SMALL = new Set(('a an and the to of in on for with how do does did i my me we our you your it its is are was be been this that these those there here so then than as at by or if but into from not no out up down can could would should will shall may might want ' +
  'need like please get got have has had make makes making made let lets help know see show tell give put add use using some any all just also only very really too bit little about around over off one two three four five six seven eight nine ten first thing things something ' +
  'someone what which where when who why them they he she his her am im id ill dont doesnt cant isnt thats whats now new again still while because each every same other another more much many own right good way').split(' '));
/** Units and shop words that say how much and not what. */
const AMOUNT = /^(mm|cm|m|km|metre|meter|centimetre|centimeter|millimetre|millimeter|inch|inche|feet|foot|ft|yard|percent|kg|x|\d.*)$/;
/** Words that mean the same to a person who asks. */
const SAME: Readonly<Record<string, string>> = {
  remove: 'delete', erase: 'delete', rid: 'delete', undelete: 'undo', circular: 'circle', round: 'round', rounded: 'round', smooth: 'round', soften: 'round', square: 'square', rectangular: 'rectangle', oblong: 'rectangle', cuboid: 'block', brick: 'brick',
  duplicate: 'copy', clone: 'copy', replicate: 'copy', repeat: 'repeat', flip: 'mirror', reflect: 'mirror', symmetric: 'mirror', symmetrical: 'mirror', symmetry: 'mirror', turn: 'turn', rotate: 'turn', spin: 'turn', shift: 'move', drag: 'move', slide: 'move', relocate: 'move',
  bigger: 'big', larger: 'big', enlarge: 'big', large: 'big', smaller: 'small', shrink: 'small', resize: 'scale', thicker: 'thick', thickness: 'thick', thickn: 'thick', wider: 'wide', width: 'wide', taller: 'tall', higher: 'tall', height: 'tall', high: 'tall', deeper: 'deep', depth: 'deep', thin: 'thick', thinner: 'thick', low: 'tall', lower: 'tall', narrow: 'wide', narrower: 'wide', broad: 'wide', longer: 'long', length: 'long', shorter: 'short', shorten: 'short', heavy: 'weight', weigh: 'weight', mass: 'weight',
  picture: 'picture', photo: 'picture', image: 'picture', colour: 'color', paint: 'paint', words: 'text', word: 'text', wording: 'text', write: 'text', writing: 'text', letter: 'letter', caption: 'text', comment: 'note', remark: 'note', annotate: 'note', annotation: 'note', reminder: 'note', message: 'note',
  dimension: 'size', measurement: 'size', measure: 'measure', center: 'middle', centre: 'middle', central: 'middle', storey: 'storey', story: 'storey', level: 'storey', upstair: 'storey', staircase: 'stair', step: 'stair', stairway: 'stair', stairwell: 'stair',
  excel: 'spreadsheet', csv: 'spreadsheet', sum: 'total', cost: 'price', quote: 'offer', bid: 'offer', quotation: 'offer', proposal: 'offer', estimate: 'estimate', hollow: 'hollow', bore: 'hole', drill: 'hole', drilled: 'hole', perforate: 'hole', slanted: 'slant', sloped: 'slope', sloping: 'slope', slanting: 'slant', diagonal: 'slant', angled: 'angle', beveled: 'bevel', bevelled: 'bevel', chamfered: 'chamfer',
  pillar: 'column', post: 'column', pole: 'column', cylindrical: 'cylinder', rod: 'cylinder', tube: 'pipe', tubing: 'pipe', bathroom: 'room', bedroom: 'room', kitchen: 'kitchen', living: 'room', lounge: 'room', hallway: 'room', restroom: 'room', sofa: 'furniture', couch: 'furniture', chair: 'furniture', bed: 'furniture', fridge: 'furniture', stove: 'furniture', wardrobe: 'furniture', cupboard: 'furniture', cabinet: 'furniture', desk: 'furniture', toilet: 'furniture', bathtub: 'furniture', shower: 'furniture',
  tally: 'count', number: 'number', lamp: 'light', socket: 'socket', outlet: 'socket', plug: 'socket', sheet: 'page', mistake: 'mistake', error: 'mistake', wrong: 'wrong', incorrect: 'wrong', house: 'house', cottage: 'house', cabin: 'house', shed: 'house', garage: 'house', timber: 'wood', wooden: 'wood', evenly: 'even', equal: 'even', equally: 'even', spaced: 'gap', spacing: 'gap', apart: 'gap', between: 'gap', distance: 'far',
  kill: 'delete', scrap: 'delete', drop: 'delete', discard: 'delete', wipe: 'delete', eliminate: 'delete', vanish: 'disappear', gone: 'disappear', disappeared: 'disappear', litre: 'volume', liter: 'volume', capacity: 'volume', gram: 'weight', kilo: 'weight', kilogram: 'weight', skin: 'hollow', ear: 'handle', grip: 'handle', lug: 'handle', entrance: 'door', gate: 'door', doorway: 'door', entry: 'door',
  scribble: 'scribble', doodle: 'scribble', ok: 'approved', okay: 'approved', approve: 'approved', approval: 'approved', agree: 'approved', confirm: 'approved', budget: 'price', charge: 'price', expense: 'price', euro: 'price', dollar: 'price', pound: 'price', money: 'price', expensive: 'price', merchant: 'customer', client: 'customer', buyer: 'customer',
  shove: 'push', tip: 'turn', flipped: 'mirror', electrical: 'electric', electricity: 'electric', wire: 'cable', wiring: 'cable', chop: 'cut', snip: 'cut', saw: 'cut', overhang: 'stick', overhanging: 'stick', hanging: 'stick', carpenter: 'workshop', joiner: 'workshop', craftsman: 'workshop', machinist: 'workshop', factory: 'workshop', brass: 'metal', copper: 'metal', bronze: 'metal', chrome: 'metal', iron: 'metal', warm: 'heat', heating: 'heat', heated: 'heat', cold: 'heat', temperature: 'heat', energy: 'heat', remarks: 'note', cooker: 'furniture', freezer: 'furniture', washbasin: 'furniture', bookcase: 'furniture', nightstand: 'furniture', worktop: 'table', tabletop: 'table', countertop: 'table', collide: 'clash', collision: 'clash', plank: 'board', recess: 'pocket', cavity: 'pocket', indent: 'pocket', dent: 'pocket', passage: 'opening', passageway: 'opening', archway: 'opening', initial: 'letter', monogram: 'letter', bump: 'boss', knob: 'knob', pointy: 'sharp', pointed: 'sharp', spiky: 'sharp', fat: 'thick', bold: 'thick', slim: 'thick', huge: 'big', tiny: 'small', stripe: 'slant', dash: 'dash', gutter: 'gutter', surface: 'area', space: 'gap', clearance: 'gap', swap: 'swap', position: 'move', reposition: 'move', closer: 'move', nudge: 'move', push: 'push', pull: 'pull', stretch: 'stretch', extend: 'extend', elongate: 'long', lengthen: 'long', sized: 'size', sizing: 'size',
  conservatory: 'glass', greenhouse: 'glass', television: 'furniture', tv: 'furniture', oven: 'furniture', sink: 'furniture', basin: 'furniture', bath: 'furniture', armchair: 'furniture', bench: 'furniture', shelve: 'furniture', dresser: 'furniture', washer: 'washer', radiator: 'furniture', dishwasher: 'furniture', office: 'room', nursery: 'room', hall: 'room', corridor: 'room', pantry: 'room',
  tread: 'stair', riser: 'stair', hexagon: 'hexagon', hexagonal: 'hexagon', oval: 'ellipse', elliptical: 'ellipse', egg: 'ellipse', arch: 'arc', bow: 'arc', arched: 'arc', curved: 'curve', bent: 'bend', bending: 'bend', wavy: 'wave', horizontally: 'horizontal', vertically: 'vertical', upright: 'upright', hanger: 'hook', filament: 'print', slicer: 'print', router: 'mill', milling: 'mill', cnc: 'mill', laser: 'laser', aluminum: 'aluminium',
  mail: 'send', email: 'send', correct: 'correct', fix: 'correct', nonsense: 'mistake', typo: 'mistake', leak: 'damaged', damage: 'damaged', broken: 'damaged', transparent: 'transparent', spiral: 'spiral', seat: 'furniture', table: 'table', leaflet: 'page', beneath: 'below', underneath: 'below', under: 'below',
  highlighter: 'highlight', yellow: 'color', red: 'color', blue: 'color', green: 'color', grey: 'color', gray: 'color', black: 'color', white: 'color', brown: 'color', pink: 'color', purple: 'color', semicircle: 'arc', semicircular: 'arc', vault: 'arc', facade: 'facade', mark: 'mark', signature: 'sign', section: 'section', slice: 'section', slicing: 'section', see: 'see', join: 'join', attach: 'join', connect: 'join', merge: 'join', combine: 'join', fuse: 'join', glue: 'join', unite: 'join', weld: 'join', fasten: 'screw', bolt: 'screw', mount: 'screw', dashed: 'dash', dotted: 'dash', fence: 'fence', railing: 'railing', handrail: 'railing', banister: 'railing', balustrade: 'railing', veranda: 'terrace', patio: 'terrace', deck: 'terrace', porch: 'terrace',
  stl: 'stl', printer: 'print', printing: 'print', printed: 'print', pdfs: 'pdf', revision: 'version', newer: 'version', older: 'version', different: 'difference', differences: 'difference', changed: 'difference', perimeter: 'around', skirting: 'skirting', baseboard: 'skirting', tile: 'tile', tiling: 'tile', flooring: 'tile', carpet: 'tile', laminate: 'tile', parquet: 'tile', window: 'window', windows: 'window', glazed: 'glass', glazing: 'glass',
};

/** Verbs that carry little when a noun stands beside them, and words found with nearly every tool. */
const LIGHT: Readonly<Record<string, number>> = { back: 0.3, open: 0.7, whole: 0.6, measure: 1.5, delete: 1.5, count: 1.4, list: 1.4, price: 1.3, amount: 0.8, change: 0.8, print: 1.3, mirror: 1.3, move: 1.2, copy: 1.2, draw: 0.35, create: 0.2, place: 0.35, insert: 0.4, line: 0.8, side: 0.6, plan: 0.5, drawing: 0.5, part: 0.4, shape: 0.5, house: 0.6, wall: 0.75, room: 0.75, middle: 0.5, long: 0.6, wide: 0.55, tall: 0.6, far: 0.7, thick: 0.75, gap: 0.6, top: 0.5, corner: 0.8, edge: 0.8, block: 0.7, page: 0.6, pdf: 0.7, big: 0.7, small: 0.6, floor: 0.8, plate: 0.6, deep: 0.6 };

export const plain = (s: string): string => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').normalize('NFC').replace(/['\u2019]/g, '').replace(/[^\p{L}\p{N}\p{M}]+/gu, ' ').trim();
const EAST = /[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0e00-\u0e7f]/;

function stem(w: string): string {
  if (SAME[w]) return SAME[w];
  if (MEANT.has(w)) return w;
  let s = w;
  if (s.length > 4 && s.endsWith('ies')) s = `${s.slice(0, -3)}y`;
  else if (s.length > 4 && /(sh|ch|ss|x)es$/.test(s)) s = s.slice(0, -2);
  else if (s.length > 3 && s.endsWith('s') && !/(ss|us|is)$/.test(s)) s = s.slice(0, -1);
  if (SAME[s]) return SAME[s];
  const cut = s.length > 5 && s.endsWith('ing') ? s.slice(0, -3) : s.length > 4 && s.endsWith('ed') ? s.slice(0, -2) : '';
  if (cut) {
    const bare = /([bdgmnprt])\1$/.test(cut) ? cut.slice(0, -1) : cut;
    return SAME[bare] ?? SAME[`${bare}e`] ?? (MEANT.has(`${bare}e`) ? `${bare}e` : MEANT.has(bare) ? bare : bare.replace(/e$/, ''));
  }
  return s.length > 4 ? s.replace(/e$/, '') : s;
}
const MEANT = new Set(Object.values(SAME));
const KEYS = new Map<string, string>();
const key = (w: string): string => { let k = KEYS.get(w); if (k === undefined) KEYS.set(w, k = stem(w)); return k; };

/** Turns of speech whose small words carry the meaning. */
const TURNS: ReadonlyArray<readonly [RegExp, string]> = [
  [/\b(black|blank)(ed|ing)? (it |this |that |the |a )?(\w+ )?(\w+ )?out\b/g, ' redact $4 $5 '], [/\b(remove|delete|erase|hide|take|cut|gone)\b(?!.{0,40}\b(comment|mark|note)s?\b)(.{0,40})\b(for good|for ever|forever|permanently)\b/g, ' redact $3 '],
  [/\b(hide|cover|remove|blacken|censor)\b(.{0,40})\bbefore (i|we|it|this|the \w+)( (send|share|publish|post|mail|hand|give|goes|go|is|gets)\b)/g, ' redact $2 '], [/\b(nobody|no one|none) (can|could|should|may|must) (ever )?(read|see|get|recover|find)\b/g, ' redact '],
  [/\bno longer (want|need|like|wanted|needed)\b/g, ' delete '], [/\b(dont|don.t|do not|never) (want|need|like) (.{2,40}?)\b(any ?more|any longer|after all|back)\b/g, ' undo delete $3 '], [/\b(turned|came|comes|come) out (too )?(\w+)\b/g, ' change $3 '], [/\b(clicked|counted|marked|measured|drew|placed) (.{1,20}? )?(twice|double|two times)\b/g, ' undo delete '],
  [/\b(save|export|ready|file)\b.{0,16}\bfor (a |the )?(3 ?d|three d) ?print\w*/g, ' export file printer '], [/\b(how (many|much) )?cubic (met(re|er)s?|feet|foot|yards?|cm|centimet(re|er)s?|inch(es)?)\b/g, ' amount volume '], [/\bzoom(ing)? (in|out|closer|nearer)( closer| nearer| a bit| more)?/g, ' zoom $2 '],
  [/\b(shape|form|copy) of (this|that|the|a|one) (\w+) (out of|from)\b/g, ' subtract $3 '], [/\b(take|cut|subtract|remove) (this|that|the|a|one) (cylinder|ball|sphere|cone|body|solid|block|box|tube|shape) (out of|from|away from)\b/g, ' subtract $3 '],
  [/\b(write|show|put|say) (down |on |in )?(the |its |their )?(length|width|height|size|distance|dimension)s?\b/g, ' dimension size '], [/\b(in|into|through|onto) (the|this|that|my|each|every|both) (?=(\w+ ){0,1}(wall|roof|floor|ceiling|house|room|building|plate|block|part|box|drawing)s?\b)/g, ' where '],
  [/\b(change|make|turn|paint|colou?r)?\b ?.{0,30}\b(should|must|ought to|has to|needs? to) be (a )?(red|green|blue|yellow|black|white|grey|gray|orange|purple|pink|brown)\b.{0,12}$/g, ' change color property '],
  [/\bis (this|that|it|the) (\w+ )?(\w+er) than\b/g, ' measure $2 $3 '], [/\b(what|whats) (is )?the (thickness|width|height|length|depth|size|diameter)\b/g, ' measure $3 '],
  [/\bhow many\b|\bnumber of\b/g, ' count '], [/\bhow (far|long|wide|tall|high|deep|thick|broad|big)\b/g, ' measure $1 '], [/\bhow heavy\b/g, ' weight '], [/\bhow much (is|does|do|will|would) (it|this|that|the \w+) (cost|weigh)/g, ' $3 '], [/\bhow much\b/g, ' amount '],
  [/\b(start|begin) (me |it )?(off )?(with|by)\b/g, ' '], [/\b(stops?|ends?) (too )?(early|short|before)\b/g, ' extend reach '], [/\b(swap|switch|exchange|reverse)\b.{0,18}\bleft and right\b/g, ' mirror mirrored '],
  [/\bby (mistake|accident)\b|\baccident(al)?ly\b|\boops\b|\bdid ?n.?t mean\b/g, ' undo mistake '], [/\b(screen|page|window|view|everything) is (empty|blank|white|black|gone)\b|\bwhere (is|has|did) (my|the) (whole )?(drawing|plan|model|part)\b|\bcan ?(not|n.?t) (see|find) (my|the) (drawing|plan|model|part|whole)\b/g, ' lost disappear '],
  [/\b(work|draw|drawing|measurements?|sizes?|numbers?) in (inches|feet|metres|meters|millimet(re|er)s|centimet(re|er)s|mm|cm)\b/g, ' unitsystem '], [/\blooks? like\b/g, ' looklike '],
  [/\b(look|see|view|get|come|go) (it |this )?(a bit |a little |much )?(closer|nearer)\b/g, ' zoom close '], [/\bfurther (in|inside|inward|inwards|out|outside|outward|outwards)\b/g, ' offset inside '],
  [/\bhow many ((milli|centi|kilo)?met(re|er)s?|mm|cm|inch(es)?|feet|yards?)\b/g, ' measure long '], [/\bhow (many|much) (brick|tile|board|plasterboard|slate|paver|stone|panel|roll|plank|insulation|wallpaper|turf|gravel|cement|concrete|plaster)s?\b/g, ' amount $2 '],
  [/\b(like the (first|other)|like this one|the same as)\b/g, ' copy same '],
  [/\bpull (it|this|that|these|the|one|a) ?(\w+ )?(\w+ )?out\b/g, ' pull $2 $3 raise '], [/\b(switch|turn)(ed|ing)? (it |this |that |these |them |the )?(\w+ )?(\w+ )?(on|off)\b/g, ' hide $4 $5 '], [/\b(3 ?d|three d|three dimension\w*)\b/g, ' solidview '],
  [/\b(what|where) (did|has|have) \w+ (\w+ )?(changed?|alter(ed)?)\b|\bsince (last|the last|yesterday)\b/g, ' compare difference version '], [/\b(give|hand|pass|mail) (it|this|that|them|the \w+) back\b|\breturn (it|this|them|the \w+)\b/g, ' send $2 '],
  [/\b(whether|if|do|does|where) ((\w+ ){1,3})(run|go|cut|pass|stand)s? (through|into|in)\b/g, ' clash $2 '],
  [/\b(take|taken|taking|took|knock|pull|tear) (it|this|that|these|those|them|the|the last|one|a) ?(\w+ )?(\w+ )?(away|off|out|down)\b/g, ' delete $3 $4 '], [/\btake (away|off|out)\b|\bget rid of\b|\bthrow (away|out)\b/g, ' delete '], [/\b(cross|strike)(ed)? (\w+ )?(\w+ )?(out|through)\b/g, ' crossout '],
  [/\bhow (many|much) (litre|liter|bag|roll|box|bucket|tin|can|sack|packet|pack|ton|kilo|square metre|square meter|sheet|board)s? (of )?/g, ' amount '], [/\bwithout saving\b|\bnot saved\b|\bdid ?n.?t save\b|\bforgot to save\b|\bcrash(ed)?\b/g, ' unsaved lost '],
  [/\b(longer|shorter|wider|narrower|taller|higher|lower|deeper|thinner|bigger|larger|smaller)\b/g, ' change $1 '], [/\b(should|must) (be|have been)\b|\binstead of\b/g, ' change '], [/\b(leave|leaving) out\b|\bdo(es)? not count\b|\bnot be counted\b/g, ' deduct '],
  [/\btoo (big|large|small|thin|thick|low|high|narrow|wide|short|long|tall|deep|weak)\b/g, ' change $1 '], [/\b(change|make) (it|this|that|the \w+|the \w+ \w+) (\w+er)\b/g, ' change $2 $3 '], [/\b1 ?[:/] ?\d+\b|\b(1|one) (to|by) (ten|twenty|fifty|a hundred|hundred|two hundred|five hundred|\d+)\b/g, ' scale ratio '],
  [/\b(ground|first|second|third|upper|lower|top|next|another|more|extra) floors?\b|\b(attic|loft|cellar|basement|upstairs|downstairs)\b/g, ' storey '], [/\b(up|down) to the\b|\bget (up|down)\b/g, ' climb '], [/\bsee through\b/g, ' transparent '], [/\bfrom (above|below|underneath|behind)\b/g, ' view $1 '], [/\bupside down\b/g, ' turn upside '], [/\bother (side|way|half)\b/g, ' mirror '], [/\bboth (sides|halves)\b|\btwo halves\b/g, ' mirror both '],
  [/\b(more|further|closer|over) to (the )?(left|right|side|middle|centre|center|front|back|wall|\w+)\b/g, ' move '], [/\b(numbers?|sizes|measurements?|lengths?) (is|are|come out|look|seem) (\w+ )?(\w+ )?(wrong|off|big|small)\b/g, ' scale wrong '], [/\bno (material|filling) inside\b|\bempty inside\b/g, ' hollow '], [/\b(whats|what is|who|where) .*\b(changed?|different)\b|\bnew version\b|\bwhere did (he|she|they|it) change\b/g, ' compare difference version '],
  [/\b(not|isnt|arent) (right|correct|true)\b/g, ' wrong '], [/\b(dont|don.t|do not|without) (include|count|including|counting)\b/g, ' deduct '], [/\bstick(s|ing)? out\b/g, ' raise '],
  [/\banother (?!(program|name|format|version|language|colour|color|file|project|sheet|page|pdf))/g, ' copy '], [/\b(hard|difficult|impossible) to read\b|\bcan ?(not|n.?t) read\b|\bunreadable\b/g, ' change small read '],
  [/\b(sent|gave|emailed|mailed) me\b|\bi (got|received)\b/g, ' open load '], [/\b(does|do|will|would) ((the|this|my|it|they|these) ?(\w+ )?)(really )?fit\b/g, ' clash measure fit '],
  [/\bline(d)? up\b/g, ' align '], [/\bfill(ed)? (it |this |that |the \w+ )?in\b/g, ' fill '], [/\bside by side\b|\bnext to each other\b/g, ' beside '], [/\ball (the way )?(round|around)\b/g, ' around '],
];

/** Turns of speech that need their numbers, read before the numbers go. */
const NUMBERED: ReadonlyArray<readonly [RegExp, string]> = [
  [/\b(\d+([.,]\d+)?|one|an?) ?(mm|cm|centimet(re|er)s?|millimet(re|er)s?|inch(es)?|in)\b.{0,24}\b(is|are|equals?|means?|stands? for|represents?)\b.{0,16}\b(\d+([.,]\d+)?|one|an?|ten|two|five) ?(m|met(re|er)s?|cm|centimet(re|er)s?|feet|foot|ft|yards?|km)\b/g, ' set the scale '],
  [/\b(go|get|jump|skip|move|turn|straight) (straight |directly |right |over )?(to|on) (the )?(page|sheet|number|no) ?(number |no )?\d+/g, ' goto page '],
];

/** After these words comes the place of a thing, not the thing. */
const PLACE = new Set(['between', 'under', 'over', 'behind', 'beside', 'near', 'above', 'below', 'from', 'for', 'towards', 'toward', 'next', 'at', 'against', 'along', 'when', 'inside', 'outside', 'where']);

/** The words that say what is wanted, in their order. Text without spaces is taken two signs at a time. */
export function wanted(text: string, aside?: Set<string>): string[] {
  const out: string[] = [];
  let said = NUMBERED.reduce((s, [a, b]) => s.replace(a, b), text.toLowerCase()).replace(/\b1 ?([:/]|to|in) ?\d{1,4}\b/g, ' one to ten ').replace(/\b\d+([.,]\d+)?( ?(mm|cm|m|metres?|meters?))? ?(x|by) ?\d+([.,]\d+)?/g, ' oblongsize ').replace(/\d( ?(mm|cm|m|metres?|meters?|centimet(re|er)s?|millimet(re|er)s?))? (wide|long|deep)\b.{0,12}\d( ?(mm|cm|m|metres?|meters?|centimet(re|er)s?|millimet(re|er)s?))? (high|tall|wide|deep)\b/g, ' oblongsize ').replace(/\b\d+([.,]\d+)?( ?(x|by) ?\d+([.,]\d+)?)+/g, ' ').replace(/(?<![:/\d])\b\d+([.,]\d+)?(?! ?[:/]) ?(mm|cm|km|m|metres?|meters?|centimet(re|er)s?|millimet(re|er)s?|inch(es)?|feet|foot|degrees?|percent|%)?(?!\w)/g, ' '), after = false;
  for (const [a, b] of TURNS) said = said.replace(a, b);
  for (const w of plain(said).split(' ')) {
    if (PLACE.has(w) && out.length) after = true;
    if (!w || SMALL.has(w) || AMOUNT.test(w)) continue;
    if (EAST.test(w)) { for (let i = 0; i < Math.max(1, w.length - 1); i += 1) out.push(w.slice(i, i + 2)); continue; }
    const k = key(w);
    if (!SMALL.has(k) && !AMOUNT.test(k)) { if (after && !out.includes(k)) aside?.add(k); out.push(k); }
  }
  return out;
}

/** A wish may hold several steps: each is looked up by itself, and the whole as well. */
function steps(text: string): string[] {
  const parts = text.split(/[.;!?\n]+|,?\s+(?:and then|then|and after that|after that|afterwards|before)\s+|,\s*(?:and|but|with)?\s*|\s+(?:and|but|so that|so|because|since)\s+/i).map((s) => s.trim()).filter((s) => wanted(s).length > 0);
  return parts.length > 1 ? parts : [];
}

interface Said { id: string; words: Set<string>; pairs: Set<string>; own: number }
export interface Index { rows: Said[]; rare: Map<string, number>; tools: Map<string, Tool>; cut: number }

const pairsOf = (w: string[]): Set<string> => new Set(w.slice(1).map((x, i) => `${w[i]} ${x}`));

/** Reads the tools once; asking is quick after that. In other languages the beginnings of words are compared, because their endings change. */
/** How much the name of a tool counts. A wish that begins with it and gives two sizes means that tool. */
const NAME = 0.95;

export function learnTools(tools: readonly Tool[], english = true): Index {
  const cut = english ? 99 : 6;
  const rows: Said[] = [], held = new Map<string, Set<string>>();
  for (const t of tools) {
    const all = new Set<string>();
    const add = (text: string, own: number): void => {
      const w = wanted(text).map((x) => x.slice(0, cut));
      if (!w.length) return;
      for (const x of w) all.add(x);
      rows.push({ id: t.id, words: new Set(w), pairs: pairsOf(w), own });
    };
    add(t.label, NAME);
    for (const p of (PHRASES[t.id] ?? '').split('/')) add(p, 1);
    add(t.more, 0.3);
    add(t.about, english ? 0.25 : 0.6);
    for (const x of all) { let s = held.get(x); if (!s) held.set(x, s = new Set()); s.add(t.label); }
  }
  const n = Math.max(2, tools.length), rare = new Map<string, number>();
  for (const [w, s] of held) rare.set(w, Math.log(1 + n / s.size) * (LIGHT[w] ?? 1));
  return { rows, rare, tools: new Map(tools.map((t) => [t.id, t])), cut };
}

/** Words that say what to do: at the front of a wish they count for more than the thing it is done to. */
const FIRST = new Set(['delete', 'measure', 'move', 'copy', 'count', 'turn', 'mirror', 'change', 'print', 'send', 'join', 'price', 'compare', 'fill', 'align', 'hollow', 'rename', 'highlight', 'cut', 'export', 'save', 'deduct', 'correct', 'round', 'bend', 'split']);
const ASIDE = 0.55;

function weigh(ix: Index, text: string): Map<string, number> {
  const aside = new Set<string>(), w = wanted(text, aside).map((x) => meant(ix, x.slice(0, ix.cut))), q = new Set(w), pairs = pairsOf(w), best = new Map<string, number[]>();
  const heavy = (x: string): number => ix.rare.get(x) ?? 1.5, less = (x: string): number => (aside.has(x) ? ASIDE : x === w[0] && FIRST.has(x) || x === 'change' ? 1.6 : 1);
  let whole = 0;
  for (const x of q) whole += (ix.rare.has(x) ? heavy(x) : 0.6) * less(x);
  if (!whole) return new Map();
  for (const r of ix.rows) {
    let hit = 0, size = 0;
    for (const x of r.words) { const v = heavy(x); size += v; if (q.has(x)) hit += v * less(x); }
    if (!hit) continue;
    let near = 0;
    for (const p of r.pairs) if (pairs.has(p)) near += 1;
    const said = hit / size, told = hit / whole;
    const called = r.own === NAME && q.has('oblongsiz') && r.words.size === 1 && r.words.has(w[0]) ? 1.8 : 1;
    const v = called * (r.own < 0.9 ? r.own * told : r.own * (0.5 * said + 0.5 * told)) * (hit / (hit + 2.5)) * (1 + 0.12 * Math.min(3, near));
    const list = best.get(r.id);
    if (list) list.push(v); else best.set(r.id, [v]);
  }
  const out = new Map<string, number>();
  for (const [id, v] of best) { v.sort((a, b) => b - a); out.set(id, (v[0] + 0.25 * (v[1] ?? 0) + 0.1 * (v[2] ?? 0)) * (ix.tools.get(id)?.place ?? 1)); }
  return out;
}

/** How many letters were changed, left out, added or swapped between two words, up to the limit. */
function slips(a: string, b: string, most: number): number {
  if (Math.abs(a.length - b.length) > most) return most + 1;
  let two: number[] = [], one = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i += 1) {
    const row = [i];
    for (let j = 1; j <= b.length; j += 1) {
      const same = a[i - 1] === b[j - 1] ? 0 : 1;
      row[j] = Math.min(one[j] + 1, row[j - 1] + 1, one[j - 1] + same);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) row[j] = Math.min(row[j], two[j - 2] + 1);
    }
    [two, one] = [one, row];
  }
  return one[b.length];
}

/** A word that no tool knows may be a known one with a wrong letter, or two in a long word. The first letter is taken as right, and a word of four letters may only have two of them swapped. */
function meant(ix: Index, word: string): string {
  if (ix.cut < 99 || ix.rare.has(word) || word.length < 4) return word;
  let best = word, least = word.length < 8 ? 1 : 2;
  const seen = (w: string): number => ix.rare.get(SAME[w] ?? w) ?? 0;
  for (const known of [...ix.rare.keys(), ...Object.keys(SAME).filter((k) => ix.rare.has(SAME[k]))]) {
    if (known[0] !== word[0] || known.length < 4 || word.length === 4 && [...known].sort().join('') !== [...word].sort().join('')) continue;
    const n = Math.min(slips(word, known, least), known.endsWith('e') ? slips(word, known.slice(0, -1), least) : 9);
    if (n < least || n === least && (best === word || seen(known) < seen(best))) { best = known; least = n; }
  }
  return SAME[best] ?? best;
}

const LEAST = 0.1, VAGUE = 0.26;
const MAKES = /\b(draw|make|build|create|design|need|want|start|sketch)\b/i;

/** The tools that fit a wish in plain words, the best first. A wish with several steps gets the tool for each of them. */
export function askTools(ix: Index, text: string, most: number, usual: readonly string[] = []): string[] {
  const ranked = (s: string): Array<[string, number]> => [...weigh(ix, s)].filter(([, v]) => v >= LEAST).sort((a, b) => b[1] - a[1]);
  const lists = [ranked(text), ...steps(text).slice(0, 4).map(ranked)], out: string[] = [], names = new Set<string>();
  const vague = (lists[0][0]?.[1] ?? 0) < VAGUE && MAKES.test(text);
  const take = (list: Array<[string, number]>): void => {
    for (const [id] of list) {
      const name = ix.tools.get(id)?.label ?? id;
      if (names.has(name)) { if (out.includes(id)) return; continue; }
      names.add(name); out.push(id);
      return;
    }
  };
  const order = lists.length > 1 ? [...lists.slice(1).filter((l) => l.length).sort((a, b) => Number(b[0][1] > 0.3) - Number(a[0][1] > 0.3)), lists[0]] : lists;
  for (const l of order) take(l);
  if (vague) for (const id of usual) if (ix.tools.has(id)) take([[id, 0]]);
  for (let i = 0; i < 40 && out.length < most; i += 1) for (const l of [lists[0], ...order]) { if (out.length < most && l[i]) take([l[i]]); }
  return out.slice(0, most);
}

export type Where = 'drawing' | 'part' | 'assembly' | 'building' | 'review' | 'takeoff' | 'site' | 'steel';
const ALWAYS = /^(undo|redo|save|save-as|open|new|close|home|copy|paste|select-all|zoom-fit|theme-|language|manual|guided-round|settings|help|report-issue|ui-zoom|prefs-|x:(plot|exportpdf|export|units|drawingrecovery|recover)$|live-panel)/;
const TAKEOFF = /^tr-(scale|length|surface|volume|count|hole|symbols|prices|letter|export-takeoff|to-review)$|^dock-panel-bimtakeoff$/, BOTH = /^tr-(add|prev|next|whole|scale|goto|zoom-in|zoom-out)$|^rvw-/;
const SOLID = new Set(['Part', 'Model', 'Sheet Metal', 'Form', 'Mesh']);

/** How much a tool belongs to the kind of work that is open. The tools of another kind stay findable, further down. */
export function placeOfTool(id: string, group: string, where: Where): number {
  if (where === 'review' || where === 'takeoff') {
    if (BOTH.test(id)) return 1;
    if (TAKEOFF.test(id)) return where === 'takeoff' ? 1 : 0.8;
    if (id.startsWith('tr-') && group === 'Review' || id === 'dock-panel-bimreview') return where === 'review' ? 1 : 0.7;
    return ALWAYS.test(id) ? 0.7 : 0.3;
  }
  if (/^trade-/.test(id)) return 0.45;
  if (id.startsWith('tr-') || id.startsWith('rvw-') || /^dock-panel-bim(review|takeoff)$/.test(id)) return where === 'site' && group === 'Civil' || where === 'steel' && group === 'Steel' ? 1 : 0.3;
  const building = id.startsWith('p16-') || id.startsWith('dock-panel-bim') || group === 'BIM' || id === 'export-ifc';
  if (where === 'building' || where === 'site' || where === 'steel') return building || id === 'dx-walk' ? 1 : /^v3-(view|section|home)/.test(id) || ALWAYS.test(id) ? 0.7 : 0.35;
  if (building) return 0.3;
  const solid = SOLID.has(group) || /^(v3-(?!toggle)|pt-|dx-|sm-|fm-|pl-)/.test(id);
  if (where === 'drawing') return id.startsWith('toggle-') || ALWAYS.test(id) ? 0.95 : solid || /^(p1\d|u8-|rn-|an1-|u7-|u9)|^dock-panel-(additive|cam|sim|ec|render|form)/.test(id) || group === 'Assembly' || group === 'Surface' || group === 'Curve' ? 0.4 : group === 'Parametric' || group === 'Sketch' ? 0.6 : 1;
  if (where === 'assembly') return group === 'Assembly' || id.startsWith('u8-') || id.startsWith('p11-') ? 1 : solid ? 0.8 : ALWAYS.test(id) ? 0.9 : 0.5;
  return solid || id === 'v3-toggle' ? 1 : ALWAYS.test(id) || /^(p1[1-5]|rn-)/.test(id) ? 0.9 : group === 'Surface' || group === 'Curve' ? 0.6 : 0.5;
}

/** What a person starts most things with, for a wish that names a thing no tool is called after. */
export const USUAL: Readonly<Partial<Record<Where, readonly string[]>>> = { drawing: ['x:rectang', 'x:pline'], part: ['dx-rect', 'pt-sketch'], building: ['p16-draw-object', 'p16-draw-wall'], review: ['tr-text', 'tr-cloud'], takeoff: ['tr-count', 'tr-surface'] };
