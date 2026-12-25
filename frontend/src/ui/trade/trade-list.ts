export type TradeId = 'review' | 'takeoff' | 'civil' | 'steel';

export interface Trade { id: TradeId; area: string; name: string; line: string; icon: string }

export const TRADES: readonly Trade[] = [
  { id: 'review', area: 'review', name: 'Review a PDF', line: 'Mark up and send back', icon: 'revcloud' },
  { id: 'takeoff', area: 'takeoff', name: 'Takeoff', line: 'Measure and count from a plan', icon: 'measure' },
  { id: 'civil', area: 'site', name: 'Civil', line: 'Ground, roads and pipes', icon: 'surface' },
  { id: 'steel', area: 'steel', name: 'Steel and rebar', line: 'Frames, connections and bars', icon: 'bmColumn' },
];

export const tradeOf = (id: string | undefined): Trade | undefined => TRADES.find((x) => x.id === id);

const KEY = 'formCAD.fileKinds';
const MOST = 300;

const LABELS: Readonly<Record<string, readonly [string, string]>> = {
  drawing: ['Drawing', 'drawing'], part: ['Part', 'part'], assembly: ['Assembly', 'assembly'], surface: ['Surface', 'csLoftSrf'], form: ['Form', 'cube'], graph: ['Graph', 'graph'], ecad: ['Electronics', 'ecad'], bim: ['Building', 'bim'],
  review: ['Review', 'revcloud'], takeoff: ['Takeoff', 'measure'], civil: ['Civil', 'surface'], steel: ['Steel', 'bmColumn'],
};

function read(): Record<string, string> {
  try {
    const v: unknown = JSON.parse(localStorage.getItem(KEY) ?? '{}');
    return v && typeof v === 'object' && !Array.isArray(v) ? v as Record<string, string> : {};
  } catch { return {}; }
}

/** What the project files on this computer were used for: the engine lists them all as projects. */
class FileKinds {
  private kept = read();
  area: (area: string) => void = () => undefined;

  label(path: string): readonly [string, string] | undefined { return LABELS[this.kept[path]]; }

  /** Before a file opens: its panels and tools are the ones it was left with. */
  expect(path: string): void {
    const kind = this.kept[path];
    const area = tradeOf(kind)?.area ?? (kind === 'bim' ? 'model' : '');
    if (area) this.area(area);
  }

  note(path: string, kind: string): void {
    if (this.kept[path] === kind) return;
    this.kept = { ...Object.fromEntries(Object.entries(this.kept).filter(([k]) => k !== path).slice(1 - MOST)), [path]: kind };
    try { localStorage.setItem(KEY, JSON.stringify(this.kept)); } catch { return; }
  }
}

export const fileKinds = new FileKinds();
