/**
 * The last version of a document heard after `after`, as its source says it (`source.next`: an engine's KiCad
 * document, whose version is its project's files together, `@cad/core`'s `kicadDocument.js`): "" until a version
 * other than the one on screen is heard, then the latest heard, which stays until the next is (the view's read of it
 * says the version it read, the next `after`). A view keys its read by it, so the next version is read as soon as it is heard: a
 * sibling's change (a board's `.kicad_pro`, a schematic's sheet) re-plots the view as its own file's does. A source
 * without `next` (a share's, files in hand) is final, and none is waited on. Asked at most once a second
 * (`PACE_MS`: the CAD app's host answers each wait at once), and asked again a second after a wait that failed.
 *
 * Importing this module has no environmental effects.
 */
import { useEffect, useState } from "react";

const PACE_MS = 1000;
const RETRY_MS = 1000;

const pause = (ms, signal) => new Promise((resolve) => {
  const timer = setTimeout(resolve, ms);
  signal.addEventListener("abort", () => { clearTimeout(timer); resolve(); }, { once: true });
});

/**
 * @param {{ next?: (after: string, options: { signal: AbortSignal }) => Promise<{ version: string }> } | null} source
 * @param {string} after  The version on screen.
 * @returns {string}
 */
export function useNextVersion(source, after) {
  const [heard, setHeard] = useState("");
  useEffect(() => {
    if (typeof source?.next !== "function" || !after) return undefined;
    const controller = new AbortController();
    const { signal } = controller;
    (async () => {
      while (!signal.aborted) {
        const asked = Date.now();
        try {
          const answer = await source.next(after, { signal });
          if (answer?.version && answer.version !== after) {
            if (!signal.aborted) setHeard(answer.version);
            return;
          }
        } catch {
          if (signal.aborted) return;
          await pause(RETRY_MS, signal);
          continue;
        }
        await pause(Math.max(0, PACE_MS - (Date.now() - asked)), signal);
      }
    })();
    return () => controller.abort();
  }, [source, after]);
  return heard;
}
