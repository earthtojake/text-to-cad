import { readDocumentId } from "../client/workbench/fileParam.js";

/** @typedef {{ documentId: string, selector: string }} PartLink */
/** @typedef {import("@cad/ui/renderers/workspace").ViewerCommands} ViewerCommands */

/** The URL's fragment is the existing CAD selector grammar, decoded exactly once.
 * @returns {PartLink | null}
 */
export function readPartLink(pathname, hash) {
  const documentId = readDocumentId(pathname);
  if (!documentId || !hash.startsWith("#")) return null;
  try {
    const selector = decodeURIComponent(hash.slice(1));
    return selector.trim() && !/[\u0000-\u001f\u007f]/.test(selector) ? { documentId, selector } : null;
  } catch { return null; }
}

/** Last selection wins; a stale acknowledgement never consumes another document's request.
 * @param {(error: string | null) => void} report
 */
export function createPartLinkCommands(report) {
  /** @type {ViewerCommands} */
  let snapshot = {};
  let key = 0;
  const listeners = new Set();
  const change = next => {
    snapshot = next;
    for (const listener of [...listeners]) listener();
  };
  return {
    getSnapshot: () => snapshot,
    subscribe(listener) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    /** @param {PartLink} link */
    request(link) {
      report(null);
      change({ selectReference: { ...link, key: ++key } });
    },
    discardExcept(documentId) {
      if (snapshot.selectReference && snapshot.selectReference.documentId !== documentId) change({});
    },
    reject(message) { change({}); report(message); },
    /**
     * @param {keyof ViewerCommands} kind
     * @param {string | number} acknowledged
     * @param {string} [error]
     */
    acknowledge(kind, acknowledged, error) {
      if (kind !== "selectReference" || snapshot.selectReference?.key !== acknowledged) return;
      change({});
      if (error) report(error);
    }
  };
}

/** A selection is a one-shot action. Consume the hash so a second click on the same link works,
 * and keep the signed query exactly as it was. Only the page's own document receives the action.
 * @param {ReturnType<typeof createPartLinkCommands>} commands
 * @param {Window} page
 * @param {() => string} invalidMessage
 */
export function listenForPartLinks(commands, page, invalidMessage) {
  const read = () => {
    const { pathname, search, hash } = page.location;
    if (!hash || !readDocumentId(pathname)) return;
    const link = readPartLink(pathname, hash);
    page.history.replaceState(page.history.state, "", pathname + search);
    if (link) commands.request(link);
    else commands.reject(invalidMessage());
  };
  page.addEventListener("hashchange", read);
  page.addEventListener("popstate", read);
  read();
  return () => {
    page.removeEventListener("hashchange", read);
    page.removeEventListener("popstate", read);
  };
}
