/**
 * What a view says where its chat carries none of its calls to CAD's server, or the server refused its
 * capability and gave it no other (`host/resume.ts`): one line, by why and by whether it was to show a model, and
 * the way on, which is the person's or the agent's: the CAD app opens no other page. The app's notice says it
 * (`Notice.tsx`'s `Unreachable`), and so does the shell (`host/shell.ts`) where the app itself cannot
 * be loaded, its words taken from the same dictionaries when it is built (`scripts/shell-words.mjs`).
 */

/** Every key the notice says. */
export const UNREACHABLE_KEYS = Object.freeze(['cad.unreachable.model', 'cad.unreachable.home',
  'cad.unreachable.staleModel', 'cad.unreachable.staleHome']);

/**
 * Why a card cannot reach CAD's server, where the server said (its refusal's `structuredContent.refused`,
 * `cad/_mcp/server.py`'s `_app_only`): `capability`, the card's call carried none; `stale`, it carried one the
 * server does not take (an earlier release launched the view, whose key was its process's own; or the user's key
 * was removed since). Any other refusal says nothing here.
 * @param {{ isError?: boolean, structuredContent?: Record<string, unknown> } | undefined} result
 * @returns {'capability' | 'stale' | null}
 */
export function refusalOf(result) {
  const refused = result?.isError ? result.structuredContent?.refused : undefined;
  return refused === 'capability' || refused === 'stale' ? refused : null;
}

/**
 * The line's key: a view CAD no longer recognizes (`stale`) is shown again by the agent, or opened with `cad viewer`;
 * any other is opened with `cad viewer`, for this chat carries nothing to CAD's server.
 * @param {boolean} model
 * @param {'capability' | 'stale' | null} [refused]
 */
export function unreachableKey(model, refused = null) {
  if (refused === 'stale') return model ? 'cad.unreachable.staleModel' : 'cad.unreachable.staleHome';
  return model ? 'cad.unreachable.model' : 'cad.unreachable.home';
}
