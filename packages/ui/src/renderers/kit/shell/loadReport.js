import { viewerLoadingState } from "../status/loadingState.js";

/**
 * What the shell asks the status kit about one document load, in one pure
 * function: the loading presentation over the viewport.
 *
 * The shell knows four things about a load — whether the renderer is busy, what
 * it has on screen, what failed and how far it has got. Each is the page's own: a
 * build of the file is no load of the page's until the file it writes is read.
 *
 * @param {object} options
 * @param {{ busy?: boolean, updating?: boolean, progress?: object | null,
 *   finding?: boolean }} options.load
 *   The renderer's document load. `finding`: the file itself is still being located.
 * @param {object | null} options.alert  The blocking/failing alert the shell resolved.
 * @param {boolean} options.busy  The shell's own reasons to be busy, beside `load.busy`.
 * @param {boolean} options.previousView  A complete view of this file is already on screen.
 * @param {boolean} options.preparing
 */
export function shellLoadReport({ load, alert = null, busy = false, previousView = false, preparing = false }) {
  return viewerLoadingState({
    busy: Boolean(load.busy) || Boolean(load.updating) || busy,
    finding: load.finding === true,
    previousView,
    error: alert,
    progress: load.progress || null,
    preparing
  });
}
