// A KiCad board or schematic as every host serves it (`CadKicadDocument`): the files of its project the page reads
// (`read`: the document's own and, by their paths relative to one folder, the `.kicad_pro` beside it and, for a
// schematic, every sheet of its hierarchy), the version they are together, and, where the files can change (an
// engine's), the wait for the next (`next`). The page draws it from those files itself: `plot` hands them to the
// page's KiCad reader (`lib/kicad/plotWorkerClient.js`, a Worker held to a deadline), which makes the plot payload
// the board's and the schematic's views draw. No host is asked for a plot.
//
// The hosts give the files two ways, each its own module's: an engine by its routes (`client.js`: the project's
// listing, `<api>/project`, and each file, `<api>/source?name=`), and a set of files read in the page (`localFiles.js`:
// files in hand, or a share's).

import { sharedKicadPlotter } from '../lib/kicad/plotWorkerClient.js';

/** The kinds a page reads from their project's files: a board, a schematic. */
export const KICAD_KINDS = Object.freeze(['kicad_pcb', 'kicad_sch']);

/** The kind of a KiCad file by its name's suffix, or null. */
export function kicadKindOf(path) {
  const found = /\.(kicad_pcb|kicad_sch)$/i.exec(String(path || ''));
  return found ? found[1].toLowerCase() : null;
}

/**
 * A KiCad document over `read` (its project's files and their version: `{ path, files, version }`, `path` the
 * document's among `files`, a Map of paths to bytes) and, where they can change, `next` (the engine's version wait).
 * `plotter`: the reader that makes the payload, by default the page's (`sharedKicadPlotter`).
 * @param {{ doc: string, kind: string, name?: string,
 *   read: (options?: { signal?: AbortSignal }) => Promise<{ path: string, files: Map<string, Uint8Array>, version: string }>,
 *   next?: import('./types.js').CadEngineDocument['next'], plotter?: { plot: Function } | null }} options
 * @returns {import('./types.js').CadKicadDocument}
 */
export function kicadDocument({ doc, kind, name = '', read, next, plotter = null }) {
  if (!KICAD_KINDS.includes(kind)) throw new TypeError(`A KiCad document is a board or a schematic, not a ${kind}.`);
  return {
    doc, kind, name, read,
    ...(typeof next === 'function' ? { next } : {}),
    async plot({ signal, sheet, index } = {}) {
      const project = await read({ signal });
      const request = { kind, path: project.path, files: [...project.files], sheet: typeof sheet === 'string' && sheet ? sheet : null,
        index: index !== false };
      let payload;
      try {
        payload = await (plotter || sharedKicadPlotter()).plot(request, { signal });
      } catch (error) {
        // A refusal names the version it is of: a view waits past it, for the next.
        if (error && typeof error === 'object' && !('version' in error)) error.version = project.version;
        throw error;
      }
      return { payload, version: project.version };
    },
  };
}
