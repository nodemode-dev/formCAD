import { token } from '../io/api';
import { docStore } from './doc-store';
import { OPEN_KINDS } from './file-dialogs';
import { t } from './i18n';
import { failure } from './output/output-api';
import { toast } from './toast';

const OPENABLE = new Set(OPEN_KINDS[0].extensions);
const BESIDE = new Set(['bin', 'mtl', 'png', 'jpg', 'jpeg', 'tif', 'tiff', 'bmp', 'shx']);
const ext = (name: string): string => (/\.([^.]+)$/.exec(name)?.[1] ?? '').toLowerCase();
let turn: Promise<void> = Promise.resolve();

async function keep(file: File, group: string): Promise<string> {
  const tok = token();
  const res = await fetch(`/api/window/drop?${new URLSearchParams({ group, name: file.name }).toString()}`, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream', ...(tok ? { 'X-FormCAD-Token': tok } : {}) }, body: file });
  const got = (await res.json().catch(() => ({}))) as { path?: string; detail?: string };
  if (!res.ok || !got.path) throw new Error(got.detail || t('The file could not be read.'));
  return got.path;
}

async function open(files: File[], folders: string[]): Promise<void> {
  const papers = files.filter((f) => ext(f.name) === 'pdf');
  const known = files.filter((f) => OPENABLE.has(ext(f.name)) || papers.includes(f));
  const beside = known.length ? files.filter((f) => BESIDE.has(ext(f.name))) : [];
  const odd = files.filter((f) => !known.includes(f) && !beside.includes(f)).map((f) => f.name);
  if (odd.length) toast(`${t('FormCAD cannot open this type of file')}: ${odd.join(', ')}`, 'error');
  if (folders.length) toast(`${t('Drop the files inside a folder, not the folder')}: ${folders.join(', ')}`, 'error');
  const whole = known.some((f) => ext(f.name) === 'sldasm' || ext(f.name) === 'slddrw');
  const group = Array.from(crypto.getRandomValues(new Uint8Array(10)), (b) => b.toString(16).padStart(2, '0')).join('');
  const paths: string[] = [];
  for (const f of [...beside, ...known]) {
    try {
      const path = await keep(f, group);
      const kind = ext(f.name);
      const part = whole && kind === 'sldprt' || kind === 'sldasm' && known.some((k) => ext(k.name) === 'slddrw');
      if (known.includes(f) && !part) paths.push(path);
    } catch (e) {
      toast(`${f.name}: ${failure(e)}`, 'error');
    }
  }
  const sheets = paths.filter((p) => ext(p) === 'pdf');
  for (const p of paths) if (!sheets.includes(p)) await docStore.openPath(p);
  if (sheets.length) await (await import('./trade/trades')).openPapers(sheets);
}

export function openDropped(files: File[], folders: string[]): void {
  turn = turn.then(() => open(files, folders)).catch((e) => { toast(failure(e), 'error'); });
}
