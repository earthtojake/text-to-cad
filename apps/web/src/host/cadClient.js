import { createCadClient, createEngineDerived, createEventSocket, createWorkspace } from "@cad/core/client";

/**
 * Whether the page is seen, and its changes (`visibilitychange`), as the event socket asks them.
 * @param {Document} page
 */
export function pageVisibility(page) {
  return {
    hidden: () => page.visibilityState === "hidden",
    subscribe(listener) {
      page.addEventListener?.("visibilitychange", listener);
      return () => page.removeEventListener?.("visibilitychange", listener);
    },
  };
}

/**
 * The web viewer's connection to the engine it was loaded from, at the server's root whichever document's path
 * (`/p/<id>`) the page is at: ONE socket of the engine's events for the tab (`GET /api/events` upgraded to a WebSocket,
 * `createEventSocket`), opened for what the tab shows and watches, closed while the page is hidden and opened again
 * with its cursor the moment it is shown, which says when the engine goes and comes back; the page's documents
 * (`createCadClient`) and its workspace (`createWorkspace`: the home, the settings, the engine), each heard on that
 * socket. Nothing is asked on a timer.
 * What the page derives of a kernel document it looks for, after the browser's own store, in the disk cache of the
 * computer its viewer runs on, and keeps there (`createEngineDerived`).
 * `release`: the release the page was built from, which an `.xbf` it writes of a STEP names as its writer.
 */
export function createWebEngine({ document: page = globalThis.document, WebSocket = globalThis.WebSocket, fetch = globalThis.fetch, release = "" } = {}) {
  const events = typeof WebSocket === "function" ? createEventSocket({ origin: "", WebSocket, fetch, visibility: pageVisibility(page) }) : null;
  const client = createCadClient({ origin: "", fetch, events, derived: createEngineDerived({ origin: "", fetch }), release });
  const workspace = createWorkspace({ origin: "", fetch, events });
  return {
    client,
    workspace,
    dispose() { client.dispose(); events?.dispose(); },
  };
}
