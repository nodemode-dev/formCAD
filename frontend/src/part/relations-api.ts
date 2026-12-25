import { ApiError, token } from '../io/api';

/** Whether new sketch geometry gets relations; with a value, sets it first. */
export async function sketchRelations(id: string, on?: boolean): Promise<boolean> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  const tok = token();
  if (tok) headers['X-FormCAD-Token'] = tok;
  const res = await fetch(`/api/docs/${encodeURIComponent(id)}/constraintsettings`, on === undefined ? { headers } : { method: 'PUT', headers, body: JSON.stringify({ values: { sketch_infer: on ? 1 : 0 } }) });
  const data = await res.json().catch(() => ({})) as { settings?: { sketch_infer?: number }; detail?: unknown };
  if (!res.ok) throw new ApiError(res.status, typeof data.detail === 'string' ? data.detail : res.statusText);
  return data.settings?.sketch_infer !== 0;
}
