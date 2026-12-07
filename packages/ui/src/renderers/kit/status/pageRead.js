// What a view that reads its document in the page, by the view core (WebAssembly in a Worker), says of the read: a
// 3D document's view and a drawing's alike. The core's refusals are named by their codes, as `loadAlerts.js` names them.

/** A read the person stopped (the loading line's Stop): its error's `code`. */
export const READ_STOPPED = "view-core-cancelled";
/** How long a first read runs before the loading line says how long it has, and offers Stop. */
export const LONG_READ_MS = 10_000;

/**
 * Whether a read's failure is final for the bytes it read: the core trapped on them or answered what is no document's
 * (`VIEW_CORE_UNREADABLE`), they need more memory than this device lets the reader take (`VIEW_CORE_TOO_LARGE`), or
 * this page cannot run the reader at all (`VIEW_CORE_UNAVAILABLE`). Anything else -- the reader stopped (a deadline,
 * its Worker lost), the bytes did not arrive, the engine answered an error, the page is of an earlier build than its
 * server's (`view-core-stale`: a reload reads it) -- may read on another try.
 */
export const finalForBytes = error => ["view-core-unreadable", "view-core-too-large", "view-core-unavailable"].includes(error?.code);
