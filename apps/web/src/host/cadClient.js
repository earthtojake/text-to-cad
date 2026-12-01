import { createCadClient, createEventStream } from "@cad/core/client";

/**
 * Whether the page is seen, and its changes (`visibilitychange`), as the event stream asks them.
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
 * The web viewer's connection to the server it was loaded from. Its documents are followed through ONE stream of the
 * engine's events for the tab (`GET /api/events`, `createEventStream`): opened for what the tab shows, closed while the
 * page is hidden and opened again, a resync, the moment it is shown; it says when the engine goes and comes back.
 * Its catalog is read every two seconds while the page is seen. A hidden page asks nothing: it is read again the
 * moment it is shown (`CadViewer` refreshes the catalog on visibility and focus), so a tab in the background is
 * current when it is shown, and a build's feed reads the catalog itself when the build settles. The CAD app polls
 * nothing and holds no stream; this is the web's alone.
 */
export function createWebCadClient({ document: page = globalThis.document, EventSource = globalThis.EventSource, ...options } = {}) {
  // The page is the engine's one page, at its origin: every request goes to the server's root,
  // whichever document's path (`/<id>`) the page is at.
  const events = typeof EventSource === "function" ? createEventStream({ origin: "", EventSource, visibility: pageVisibility(page) }) : null;
  const client = createCadClient({ origin: "", ...options, events, shouldPoll: () => page.visibilityState !== "hidden" });
  const dispose = client.dispose;
  client.dispose = () => { dispose(); events?.dispose(); };
  return client;
}
