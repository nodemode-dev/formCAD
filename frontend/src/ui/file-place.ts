import { appContext } from '../app';
import { api } from '../io/api';
import { docStore } from './doc-store';

const full = (p: string): boolean => /^(\/|~|[A-Za-z]:[\\/]|\\\\)/.test(p);

/** A name without a folder is meant to lie in the given one, never in the folder the engine runs in. */
export function inFolder(name: string, folder: string): string {
  const said = name.trim();
  if (!said || !folder || full(said)) return said;
  const mark = folder.includes('\\') && !folder.startsWith('/') ? '\\' : '/';
  return `${folder.replace(/[\\/]+$/, '')}${mark}${said.replace(/^\.[\\/]/, '')}`;
}

let projects = '';

/** The folder of the drawing on screen, or the projects folder while it has no file. */
export async function workFolder(): Promise<string> {
  const at = docStore.current()?.path;
  if (at && full(at)) return at.replace(/[\\/][^\\/]*$/, '') || '/';
  projects ||= appContext()?.capabilities?.projectsDir ?? (await api.capabilities().catch(() => null))?.projectsDir ?? '';
  return projects;
}
