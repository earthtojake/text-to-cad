import { noteFollowedUpdate } from '@cad/ui/update';

/**
 * The engine's app, of the release an update moved it to, loaded in place of this one (`from`, its release) by the
 * shell that loaded it (`host/shell.ts`'s `reload`); with no shell (this page is the resource itself), the page
 * loaded again. Either way the app loaded is told it followed the update (`@cad/ui/update`'s `noteFollowedUpdate`):
 * the shell's app reads the note in the realm they share, a page loaded again in its tab's session storage, which a
 * sandbox may refuse (then the page loaded says nothing). False where neither can be: a shell kept from a release
 * before it could load another app in its place, whose card is then closed and opened again.
 */
export function loadNextRelease(from: string): boolean {
  const shell = globalThis.__cadShell;
  if (shell && typeof shell.reload !== 'function') return false;
  noteFollowedUpdate(from);
  if (shell) void shell.reload!().catch(() => window.location.reload());
  else window.location.reload();
  return true;
}
