// What a view that reads its document from what its backend makes of it says of the read: a 3D document's view and a
// drawing's alike. A refusal is named by its code, as `loadAlerts.js` names it.
import { DOCUMENT_UNREADABLE } from "@cad/core/lib/unreadable.js";

/** A read the person stopped (the loading line's Stop): its error's `code`. */
export const READ_STOPPED = "view-core-cancelled";
/** How long a first read runs before the loading line says how long it has, and offers Stop. */
export const LONG_READ_MS = 10_000;

/**
 * Whether a read's failure is final for the bytes it read: what its backend made of them is no document's
 * (`DOCUMENT_UNREADABLE`). Anything else -- the read stopped, the pieces did not arrive, the backend answered an error
 * or has none of the version yet -- may read on another try.
 */
export const finalForBytes = error => error?.code === DOCUMENT_UNREADABLE;

/**
 * Whether an element's facts that failed are final for the document's version on screen: its part's table is no
 * table (`DOCUMENT_UNREADABLE`), or names no such element (`status` 404). Anything else -- the table not read yet, its
 * read failed, the version moved -- is asked again at the next need.
 */
export const finalForFacts = error => error?.code === DOCUMENT_UNREADABLE || (error instanceof Error && error.status === 404);
