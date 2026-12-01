import type { DocumentRead, Launch } from './server';

/** How many launches' reads a view keeps at once: the newest, as the agent shows one model after another. */
export const LAUNCHED_KEPT = 8;

/**
 * The document reads a view's launches carried (a launch that shows a document carries its read: `Launch.document`),
 * kept for whoever opens that document first, so its first request is for its bytes. A document is named by its id or
 * by its file's absolute path, either spelling of its slashes.
 */
export interface LaunchedReads {
  /** Keep the read `launch` carries, where it carries one. */
  add(launch: Launch): void;
  /** The read kept of the document `ref` names, or null; it stays kept. */
  read(ref: string): DocumentRead | null;
  /** The read kept of the document `ref` names, or null, and no longer kept: the first opener's. */
  take(ref: string): DocumentRead | null;
}

const spelled = (path: string) => path.replace(/\\/g, '/');

export function createLaunchedReads(): LaunchedReads {
  // Oldest first; each with the path its launch named it by.
  const kept: { read: DocumentRead; model: string }[] = [];
  const find = (ref: string) => kept.findIndex(({ read, model }) => read.id === ref || spelled(model) === spelled(ref)
    || (read.local?.path !== undefined && spelled(read.local.path) === spelled(ref)));
  return {
    add(launch) {
      const read = launch.document;
      if (!read || typeof read.id !== 'string') return;
      const before = kept.findIndex(entry => entry.read.id === read.id);
      if (before >= 0) kept.splice(before, 1);
      kept.push({ read, model: launch.model ?? read.id });
      if (kept.length > LAUNCHED_KEPT) kept.splice(0, kept.length - LAUNCHED_KEPT);
    },
    read(ref) {
      const at = find(ref);
      return at >= 0 ? kept[at].read : null;
    },
    take(ref) {
      const at = find(ref);
      return at >= 0 ? kept.splice(at, 1)[0].read : null;
    },
  };
}
