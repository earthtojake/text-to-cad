declare global {
  // eslint-disable-next-line no-var
  var __cadFollowedUpdate: string | undefined;
}

/**
 * The note that a page followed an update through its engine's restart (`useUpdate`'s phase `restarting`, or the engine
 * gone while the release installed), and the release it followed it from: the page loaded after it -- reloaded in its
 * tab, or loaded in its place in the same realm (an app's shell loading the new release's app) -- follows the update
 * still (`useUpdate`'s `followed`): a spinner while the update's end is written, then its failure, or, on another
 * release, that it is updated, once. Kept in the realm and in the tab's own session storage, which a private window,
 * blocked site data or a sandbox may refuse: then the page loaded follows nothing, and says the update's failure from
 * the engine's record all the same.
 */
const KEY = 'text-to-cad.update.followed';

const storage = (): Storage | null => {
  try { return globalThis.sessionStorage ?? null; } catch { return null; }
};

/** The note made: this page follows an update from `release` through its engine's restart. */
export function noteFollowedUpdate(release: string) {
  globalThis.__cadFollowedUpdate = release || '?';
  try { storage()?.setItem(KEY, release || '?'); } catch { /* the page loaded says nothing */ }
}

/**
 * The release the page this one replaced followed an update from, or null. Only read: React renders twice in strict
 * mode, so the note is forgotten apart (`forgetFollowedUpdate`).
 */
export function followedUpdate(): string | null {
  if (globalThis.__cadFollowedUpdate) return globalThis.__cadFollowedUpdate;
  try { return storage()?.getItem(KEY) || null; } catch { return null; }
}

/** The note gone: taken by the page loaded, or the update ended on the page that made it. */
export function forgetFollowedUpdate() {
  globalThis.__cadFollowedUpdate = undefined;
  try { storage()?.removeItem(KEY); } catch { /* nothing kept, nothing to forget */ }
}
