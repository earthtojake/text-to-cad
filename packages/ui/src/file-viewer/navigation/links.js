/**
 * What Settings and the navbar link to, in every app: the running version (its release notes), the
 * source, the community and where to donate. `@cad/ui/links` — pure, with no imports, so a
 * host's own build configuration and its unit tests read the same defaults the navbar draws.
 *
 * A host supplies the version it runs, and the id of its build where that is not the release's
 * own (`@cad/ui/build-id`), and hands `viewerLinks(...)` to its `ViewerHost.links`. It
 * may point the links elsewhere (the web reads its build's environment), and say how a link is
 * followed (`open`, for a page in a frame that cannot open one itself). Nothing here fetches or
 * navigates.
 */

export const TEXT_TO_CAD_LINKS = Object.freeze({
  x: "https://x.com/earthtojake",
  github: "https://github.com/earthtojake/text-to-cad",
  discord: "https://discord.gg/5FGB9DwJYU",
  donate: "https://ko-fi.com/earthtojake",
  docs: "https://texttocad.dev/docs/viewer"
});

/** A version as the navbar shows and compares it: `v0.7.4`, or a `refs/tags/` ref, is `0.7.4`. */
export function releaseVersion(value = "") {
  return String(value ?? "").trim().replace(/^refs\/tags\//iu, "").replace(/^v(?=\d)/iu, "");
}

/** A release's notes on its repository: `0.7.4` is tagged `v0.7.4`. */
export function releaseNotesUrl(repository, version) {
  const bare = releaseVersion(version);
  const base = String(repository || "").trim().replace(/\/+$/u, "");
  return bare && base ? `${base}/releases/tag/${encodeURIComponent(`v${bare}`)}` : "";
}

/**
 * The navbar's links for a host running `version`: the defaults, with whatever the host changes.
 * A custom build of it (`build`, the id its Vite config names: `@cad/ui/build-id`) runs
 * `0.7.15-dev.<build>`, which Settings' About shows; its release notes are still
 * those of the release it was built on.
 *
 * @param {object} options
 * @param {string} options.version The version this host runs.
 * @param {string} [options.build] The id of a custom build of it; "" (the release's own build) for none.
 * @param {string} [options.x]
 * @param {string} [options.github]
 * @param {string} [options.discord]
 * @param {string} [options.donate] Where a person donates to the project (the navbar's Donate); "" offers none.
 * @param {string} [options.docs] The viewer's page of the documentation (Settings' Help); "" offers none.
 * @param {string} [options.release] This version's release notes; by default its tag on `github`.
 * @param {(url: string) => Promise<void>} [options.open]
 */
export function viewerLinks({ version, build = "", x = TEXT_TO_CAD_LINKS.x, github = TEXT_TO_CAD_LINKS.github, discord = TEXT_TO_CAD_LINKS.discord,
  donate = TEXT_TO_CAD_LINKS.donate, docs = TEXT_TO_CAD_LINKS.docs, release, open } = {}) {
  const bare = releaseVersion(version);
  const custom = String(build ?? "").trim();
  return {
    version: bare && custom ? `${bare}-dev.${custom}` : bare, x, github, discord, donate, docs,
    release: release || releaseNotesUrl(github, bare),
    ...(open ? { open } : {})
  };
}
