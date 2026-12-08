/**
 * The navbar's links as this Viewer builds them (`ViewerHost.links`): its version, and where GitHub,
 * Discord and Donate are for this build. The navbar draws them the same in every app
 * (`@cad/ui/links`).
 */
import { useMemo } from "react";
import { viewerLinks } from "@cad/ui/links";

import {
  normalizeViewerDiscordUrl,
  normalizeViewerDonateUrl,
  normalizeViewerGithubUrl,
  viewerGithubIssueUrl,
  viewerGithubReleaseUrl
} from "../shared/viewerConfig.mjs";
import viewerPackage from "../../package.json";

// Which build this is, where it is not the release's own: vite.config.mjs names it
// (`@cad/ui/build-id`), and the version then reads `<version>-dev.<build>` (`0.8.0-dev.<build>`).
const BUILD = typeof __CAD_BUILD__ === "string" ? __CAD_BUILD__ : "";

/** This Viewer's `ViewerHost.links`: the version it runs, X, its build's GitHub (and new issues there), Discord and Donate. */
export function useViewerLinks() {
  const version = viewerPackage.version;
  const github = normalizeViewerGithubUrl(import.meta.env?.VIEWER_GITHUB_URL);
  const discord = normalizeViewerDiscordUrl(import.meta.env?.VIEWER_DISCORD_URL);
  const donate = normalizeViewerDonateUrl(import.meta.env?.VIEWER_DONATE_URL);
  return useMemo(() => viewerLinks({
    version, build: BUILD, github, discord, donate, issues: viewerGithubIssueUrl(github), release: viewerGithubReleaseUrl(version, github)
  }), [version, github, discord, donate]);
}
