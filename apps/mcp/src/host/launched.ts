import { READ_TIMEOUT_MS } from '@cad/core/client';
import type { DocumentRead, Launch } from './server';

/**
 * The document read a view's latest launch carried (a launch that shows a document carries its read:
 * `Launch.document`), kept for the view's first open of that document, so its first request is for its bytes: ONE,
 * as the documents keep theirs (`@cad/core`'s `createEngineDocuments`, `keep`). The next launch's replaces it, an open
 * of any other document drops it, and it is taken only within a read's timeout of the launch: a read nobody took in
 * time is never served later. A document is named by its id or by its file's absolute path, either spelling of its
 * slashes.
 */
export interface LaunchedReads {
  /** Keep the read `launch` carries, in place of the one kept; a launch that carries none lets that go. */
  add(launch: Launch): void;
  /** The read kept of the document `ref` names, or null: no longer kept either way. */
  take(ref: string): DocumentRead | null;
}

const spelled = (path: string) => path.replace(/\\/g, '/');

export function createLaunchedReads(): LaunchedReads {
  let kept: { read: DocumentRead; model: string; at: number } | null = null;
  return {
    add(launch) {
      const read = launch.document;
      kept = read && typeof read.id === 'string' ? { read, model: launch.model ?? read.id, at: Date.now() } : null;
    },
    take(ref) {
      const held = kept;
      kept = null;
      if (!held || Date.now() - held.at > READ_TIMEOUT_MS) return null;
      const { read, model } = held;
      return read.id === ref || spelled(model) === spelled(ref) || (read.local?.path !== undefined && spelled(read.local.path) === spelled(ref))
        ? read : null;
    },
  };
}
