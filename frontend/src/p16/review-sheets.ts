import { commands } from '../ui/commands';
import { confirmAction } from '../ui/dialogs';
import { pickPath, type FileKind } from '../ui/file-dialogs';
import { t } from '../ui/i18n';
import { PopupMenu } from '../ui/menu';
import { toast } from '../ui/toast';
import { docUrl, EngineError, req, text } from '../u8/net';
import { pagesOf } from './review-kit';
import { allMarks } from './review-marks';
import { twin } from './review-twin';
import { bim, type Json } from './store';

const PDF: FileKind[] = [{ name: 'PDF', extensions: ['pdf'] }];
const enc = encodeURIComponent;
let page = 1;

const isPdf = (): boolean => bim.reviewSet()?.kind === 'pdf' && bim.reviewSet()?.here !== false;
const place = (): number => pagesOf().findIndex((p) => Number(p.n) === page);

/** Writes the sheets in a new order to a new PDF, and the set goes on with that one. */
async function arrange(pages: Json[], drop = false, path = ''): Promise<void> {
  const s = bim.reviewSet();
  if (!s) return;
  const to = path || await pickPath('save', 'Save the Changed Set as', `${s.name}-changed.pdf`, PDF, 'Save');
  if (!to) return;
  try {
    await req('POST', docUrl(bim.docId, `review/sets/${enc(String(s.id))}/arrange`), { path: to, pages, use: true, drop });
    bim.schedule(0);
    toast(`${to} · ${t('The markups went with their sheets. Undo goes back to the old file.')}`, 'info');
  } catch (e) {
    if (!drop && e instanceof EngineError && e.status === 400 && allMarks().some((m) => m.set === s.id && !pages.some((p) => Number(p.page) === Number(m.page)))) {
      if (await confirmAction(t('Remove the work on this sheet too?'), text(e), t('Remove'), true)) await arrange(pages, true, to);
      return;
    }
    toast(text(e), 'error');
  }
}

const now = (): Json[] => pagesOf().map((p) => ({ page: Number(p.n) }));

function moved(by: number): void {
  const list = now(), i = place();
  list.splice(i + by, 0, ...list.splice(i, 1));
  void arrange(list);
}

async function insert(): Promise<void> {
  const file = await pickPath('open', 'Insert Sheets from', '', PDF, 'Insert'), list = now();
  if (!file) return;
  list.splice(place() + 1, 0, { file, pages: '' });
  await arrange(list);
}

async function join(): Promise<void> {
  const to = await pickPath('save', 'Combine the Sets into One PDF', 'combined.pdf', PDF, 'Save');
  if (!to) return;
  try {
    await req('POST', docUrl(bim.docId, 'review/combine'), { path: to, items: pdfSets().map((s) => ({ set: s.id, pages: '' })) });
    toast(to, 'info');
  } catch (e) { toast(text(e), 'error'); }
}

async function linked(): Promise<void> {
  const s = bim.reviewSet(), to = s && await pickPath('save', 'Save the Set with Links', `${s.name}-linked.pdf`, PDF, 'Save');
  if (!s || !to) return;
  try {
    const r = await req<Json>('POST', docUrl(bim.docId, `review/sets/${enc(String(s.id))}/linked`), { path: to });
    toast(`${to} · ${r.links} ${t('links')}${r.bookmarks ? ` · ${r.bookmarks} ${t('bookmarks')}` : ''}`, 'info');
  } catch (e) { toast(text(e), 'error'); }
}

const pdfSets = (): Json[] => ((bim.review?.sets ?? []) as Json[]).filter((s) => s.kind === 'pdf' && s.here !== false);

commands.add(
  { id: 'rvw-sheet-beside', label: 'Open Beside', group: 'Review', run: () => twin.open(bim.rset, page), enabled: () => pagesOf().length > 0 },
  { id: 'rvw-sheet-right', label: 'Turn to the Right', group: 'Review', run: () => void arrange(now().map((p) => (p.page === page ? { ...p, turn: 90 } : p))), enabled: isPdf },
  { id: 'rvw-sheet-left', label: 'Turn to the Left', group: 'Review', run: () => void arrange(now().map((p) => (p.page === page ? { ...p, turn: 270 } : p))), enabled: isPdf },
  { id: 'rvw-sheet-up', label: 'Move Up', group: 'Review', run: () => moved(-1), enabled: () => isPdf() && place() > 0 },
  { id: 'rvw-sheet-down', label: 'Move Down', group: 'Review', run: () => moved(1), enabled: () => isPdf() && place() >= 0 && place() < pagesOf().length - 1 },
  { id: 'rvw-sheet-insert', label: 'Insert Sheets from a PDF...', group: 'Review', run: () => void insert(), enabled: isPdf },
  { id: 'rvw-sheet-remove', label: 'Remove the Sheet', group: 'Review', run: () => void arrange(now().filter((p) => p.page !== page)), enabled: () => isPdf() && pagesOf().length > 1 },
  { id: 'rvw-sheet-join', label: 'Combine the Sets into One PDF...', group: 'Review', run: () => void join(), enabled: () => pdfSets().length > 1 },
  { id: 'rvw-sheet-linked', label: 'Save with Links Between the Sheets...', group: 'Review', run: () => void linked(), enabled: isPdf },
);

let menu: PopupMenu | null = null;

export function sheetMenu(e: MouseEvent, n: number): void {
  page = n;
  menu ??= new PopupMenu(commands, null, true);
  menu.setItems(['rvw-sheet-beside', '-', 'rvw-sheet-right', 'rvw-sheet-left', 'rvw-sheet-up', 'rvw-sheet-down', '-', 'rvw-sheet-insert', 'rvw-sheet-remove', '-', 'rvw-sheet-linked', 'rvw-sheet-join']);
  menu.openAt(e.clientX, e.clientY);
}
