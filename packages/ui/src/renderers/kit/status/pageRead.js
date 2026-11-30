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
 * its Worker lost), the bytes did not arrive, the engine answered an error -- may read on another try.
 */
export const finalForBytes = error => ["view-core-unreadable", "view-core-too-large", "view-core-unavailable"].includes(error?.code);

/**
 * Whether a document's read failed because the engine no longer holds it (its file deleted while it is
 * open, among others): the file viewer then opens the file again, which says so in the document's
 * own words ("This model is not saved"), not as a load that failed.
 */
export const goneFromEngine = error => Number(error?.status) === 404;
