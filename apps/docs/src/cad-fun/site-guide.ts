import { readFileSync } from "node:fs";
import path from "node:path";
import type { ConnectGuide } from "@cad/core/connect";
import { connectGuide } from "@/cad-fun/connect-guide";
import { parseInstallRoutes, type InstallRoutes } from "@/cad-fun/install-routes";
import { DEFAULT_SITE_ORIGIN, siteConfig } from "@/lib/site";

/**
 * The guide to connecting an agent as this site's pages show it (the homepage's tabs, `/install`): made at build time
 * from the repository's install guide and the service's addresses, which are the site's own origin's (the site is the
 * service's signed-out pages). cad.fun is cad's own remote, so its sign-in command names no address; a stage's names
 * its own. The service's home shows the same guide, written out by its deploy from the same sources for the same
 * origin (apps/hosted/site.mjs).
 */

/** The service's MCP server, which a chat app connects to: `/mcp` of the site's own origin. */
export const MCP_URL = `${siteConfig.origin}/mcp`;
/** The command that signs a computer in to the service: `cad login` alone where it is cad's own remote. */
export const LOGIN = siteConfig.origin === DEFAULT_SITE_ORIGIN ? "cad login" : `cad login ${siteConfig.origin}`;

// The repository's install guide: the site is built from the repository, two folders up from the app.
const INSTALL_GUIDE = path.resolve(/*turbopackIgnore: true*/ process.cwd(), "../..", "docs", "install.md");

let read: { guide: ConnectGuide; routes: InstallRoutes } | null = null;

/** The guide, and the install guide's routes it was made from. */
export function siteGuide() {
  if (!read) {
    const routes = parseInstallRoutes(readFileSync(INSTALL_GUIDE, "utf8"));
    read = { guide: connectGuide({ mcpUrl: MCP_URL, login: LOGIN, routes }), routes };
  }
  return read;
}
