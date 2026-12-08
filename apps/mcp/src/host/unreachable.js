/**
 * What a view says where its chat carries none of its calls to CAD's server, or the server refused its
 * capability and gave it no other (`host/resume.ts`): one line, by whether the launch gave the viewer's page and
 * whether it was to show a model, and the button that opens that page. The app's notice says it
 * (`Notice.tsx`'s `Unreachable`), and so does the shell (`host/shell.ts`) where the app itself cannot
 * be loaded, its words taken from the same dictionaries when it is built (`scripts/shell-words.mjs`).
 */

/** The button that opens the viewer's page. */
export const OPEN_IN_VIEWER = 'cad.openInViewer';

/** Every key the notice says. */
export const UNREACHABLE_KEYS = Object.freeze(['cad.unreachable.openModel', 'cad.unreachable.openViewer',
  'cad.unreachable.askModel', 'cad.unreachable.askViewer', 'cad.unreachable.staleModel', 'cad.unreachable.staleViewer',
  OPEN_IN_VIEWER]);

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
 * The line's key: a view CAD no longer recognizes (`stale`) is shown again; else the page offered where the
 * launch gave one, else the agent asked to open it.
 * @param {boolean} page
 * @param {boolean} model
 * @param {'capability' | 'stale' | null} [refused]
 */
export function unreachableKey(page, model, refused = null) {
  if (refused === 'stale') return model ? 'cad.unreachable.staleModel' : 'cad.unreachable.staleViewer';
  return page ? (model ? 'cad.unreachable.openModel' : 'cad.unreachable.openViewer')
    : (model ? 'cad.unreachable.askModel' : 'cad.unreachable.askViewer');
}

/**
 * The launch's page of the viewer, where the engine gave one.
 * @param {{ browser?: unknown }} launch
 * @returns {string | null}
 */
export function viewerPage(launch) {
  try {
    return typeof launch.browser === 'string' ? new URL(launch.browser).href : null;
  } catch {
    return null;
  }
}
