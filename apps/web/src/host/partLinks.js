import { readDocumentId } from "../client/workbench/fileParam.js";

/** @typedef {{ documentId: string, selector: string }} PartLink */
/** @typedef {import("@cad/ui/renderers/workspace").ViewerCommands} ViewerCommands */

const CHANNEL = "text-to-cad-part-links-v1";
const PREFIX = "#select=";
const validSelector = value => typeof value === "string" && value.length > 0 && value.length <= 2048 && !/[\u0000-\u001f\u007f]/.test(value);

/** Only an existing document id and a bounded nonempty selector. The renderer resolves it.
 * @returns {PartLink | null}
 */
export function readPartLink(pathname, hash) {
  const documentId = readDocumentId(pathname);
  if (!documentId || !hash.startsWith(PREFIX)) return null;
  try {
    const selector = decodeURIComponent(hash.slice(PREFIX.length));
    return validSelector(selector) ? { documentId, selector } : null;
  } catch { return null; }
}

/** Last request wins; an old acknowledgement cannot erase a newer one.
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

/** The browser owns its URL and its cross-tab channel. No credential leaves the page.
 * @param {ReturnType<typeof createPartLinkCommands>} commands
 */
export function listenForPartLinks(commands, page = window) {
  let channel = null;
  try { if (typeof page.BroadcastChannel === "function") channel = new page.BroadcastChannel(CHANNEL); } catch { /* optional */ }
  const read = () => {
    const link = readPartLink(page.location.pathname, page.location.hash);
    if (!link) return;
    // Consume the action so repeated clicks work; preserve the credential-bearing query.
    page.history.replaceState(page.history.state, "", page.location.pathname + page.location.search);
    commands.request(link);
    channel?.postMessage(link);
  };
  const receive = event => {
    const link = event.data;
    if (!link || link.documentId !== readDocumentId(page.location.pathname) || !validSelector(link.selector)) return;
    commands.request({ documentId: link.documentId, selector: link.selector });
  };
  channel?.addEventListener("message", receive);
  page.addEventListener("hashchange", read);
  page.addEventListener("popstate", read);
  read();
  return () => {
    page.removeEventListener("hashchange", read);
    page.removeEventListener("popstate", read);
    channel?.close();
  };
}
