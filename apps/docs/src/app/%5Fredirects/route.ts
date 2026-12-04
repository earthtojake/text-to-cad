// /_redirects: the site's redirects, one a line, which the Worker's static assets follow (apps/docs/README.md,
// "Build and deploy") and never serve as a file.
import { SHOP_LINK_PREFIX, shopLinks } from "@/lib/shop-links";

export const dynamic = "force-static";

// 307 is a redirect that may change, 308 one that will not.
const redirects = [
  // texttocad.dev/install: the short link to the install box in the hero (`#install`). Temporary, so it can move.
  { source: "/install", destination: "/#install", status: 307 },
  // The reference's page of commands was /docs/reference/commands before it was generated.
  { source: "/docs/reference/commands", destination: "/docs/reference/cli", status: 308 },
  { source: "/docs/reference/commands.md", destination: "/docs/reference/cli.md", status: 308 },
  // The Shop's links to stores (src/lib/shop-links.ts). Temporary, so a store's address can change.
  ...Object.entries(shopLinks).map(([slug, destination]) => ({
    source: `${SHOP_LINK_PREFIX}${slug}`,
    destination,
    status: 307,
  })),
];

export function GET() {
  const lines = redirects.map(({ source, destination, status }) => `${source} ${destination} ${status}`);
  return new Response(`${lines.join("\n")}\n`, { headers: { "content-type": "text/plain; charset=utf-8" } });
}
