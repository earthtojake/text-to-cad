/**
 * The host's links (`ViewerHost.links`, built by `viewerLinks` in `links.js`), as the viewer follows them. Settings'
 * About (`settingsSections.js`) holds the version (its release notes), GitHub and "Made by @…" (the host's X
 * account), beside Send feedback (the feedback dialog, no link); the navbar's own buttons Donate and Discord (`CommunityButtons.jsx`), over a
 * file and on the home alike. Every link opens the host's way: a page that can open one itself follows an ordinary
 * link to a new tab; a page in a frame that cannot hands it to `links.open` (the host's own browser).
 */

/**
 * How a link is followed: the ordinary way, or through the host's `links.open`.
 * @param {import("../../host/types.js").ViewerLinks | undefined} links
 * @param {(error: Error) => void} [onError]
 */
export function useFollow(links, onError) {
  if (!links?.open) return undefined;
  return (event) => {
    event.preventDefault();
    const url = event.currentTarget.href;
    void Promise.resolve().then(() => links.open(url)).catch((error) => onError?.(error instanceof Error ? error : new Error(String(error))));
  };
}
