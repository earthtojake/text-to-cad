/**
 * `GET /privacy`: the project's privacy policy, which the OAuth providers' consent screens link to. Its HTML is the
 * docs site's own page rendered as a deploy builds the assets (`build.mjs`, `privacy.mjs`), the asset `privacy.html`,
 * shown here as one of the service's pages: no script, under the pages' policy.
 */

import { refuse } from "../http";
import type { Context } from "../worker";
import { Html, page } from "./page";

export async function privacyPage({ request, env }: Context): Promise<Response> {
  const policy = await env.ASSETS.fetch(new Request(new URL("/privacy.html", request.url), { method: "GET" }));
  if (!policy.ok) {
    await policy.body?.cancel();
    return refuse("not_found", "The privacy policy is not deployed with this service: https://www.texttocad.dev/privacy-policy has it.");
  }
  return page("Privacy Policy", new Html(await policy.text()));
}
