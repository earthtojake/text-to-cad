import { SiteHeaderClient } from "@/components/site-header-client";
import { getGitHubStars } from "@/lib/github";

/** The site's header: the C mark and "text-to-cad", linking home, then at the right Shop, Docs and GitHub with its
 * star count, Sign in (the service's page) and Get started (the homepage's tabs). No theme toggle. `wide`: as wide
 * as the documentation's columns. `plain`: the homepage's, part of the page under it: no rule, no fill of its own,
 * and it scrolls away with the first screen. */
export async function SiteHeader({ wide = false, plain = false }: { wide?: boolean; plain?: boolean }) {
  const githubStars = await getGitHubStars();
  return <SiteHeaderClient githubStars={githubStars} wide={wide} plain={plain} />;
}
