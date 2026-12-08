// The code of a document its backend cannot read (it refused it, 422), or that this page cannot use what its backend
// answered of (a structure, a part, a drawing that does not read): final for the bytes it was read from, said as such
// (`@cad/ui`'s `kit/status/pageRead.js` and `loadAlerts.js`, which read it by this value).
export const DOCUMENT_UNREADABLE = "view-core-unreadable";
