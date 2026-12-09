// /redirects.json: the site's redirects, which whatever serves the site answers for a path that is no file of it
// (the hosted service's function: apps/hosted/README.md). Each is `{source, destination, status}`.
import { SHOP_LINK_PREFIX, shopLinks } from "@/lib/shop-links";

export const dynamic = "force-static";

// 307 is a redirect that may change, 308 one that will not.
const redirects = [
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
  return Response.json(redirects);
}
