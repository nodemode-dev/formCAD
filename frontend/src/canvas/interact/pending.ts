import { api, type CommandLineState } from '../../io/api';

type Args = Record<string, unknown>;

const open = new Map<string, number>();
const settled = new Set<(doc: string) => void>();
let watching = false;

function begin(doc: string): void {
  open.set(doc, (open.get(doc) ?? 0) + 1);
}

/** The state is put on screen in the promise jobs of the caller, so listeners hear of it one task later. */
function end(doc: string): void {
  window.setTimeout(() => {
    const left = (open.get(doc) ?? 1) - 1;
    if (left > 0) open.set(doc, left); else open.delete(doc);
    if (left <= 0) for (const fn of [...settled]) fn(doc);
  }, 0);
}

function counted(doc: string, answer: Promise<CommandLineState>): Promise<CommandLineState> {
  begin(doc);
  return answer.finally(() => end(doc));
}

/** True for a command that goes on asking at the prompt; one that got all its values answers at once. */
const asks = (args?: Args): boolean => args === undefined || Array.isArray(args.inputs);

/** Counts what is on its way to the command line of a drawing, whichever part of the window sent it. */
export function watchInput(): void {
  if (watching) return;
  watching = true;
  const { sendInput, runCommand, cancelCommand, sendCanvasInput } = api;
  api.sendInput = (id, text) => counted(id, sendInput(id, text));
  api.runCommand = (id, command, args) => (asks(args) ? counted(id, runCommand(id, command, args)) : runCommand(id, command, args));
  api.cancelCommand = (id) => counted(id, cancelCommand(id));
  api.sendCanvasInput = (id, body) => counted(id, sendCanvasInput(id, body));
}

export const inputPending = (doc: string): boolean => (open.get(doc) ?? 0) > 0;

export function onInputSettled(fn: (doc: string) => void): () => void {
  settled.add(fn);
  return () => settled.delete(fn);
}
