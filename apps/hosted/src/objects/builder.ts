import { DurableObject } from "cloudflare:workers";

import type { Env } from "../env";
import { finished, refuse } from "../http";

/** An account's machine, the container its builds and reads run on (wrangler.jsonc's `containers`). Nothing starts
 * it yet, and it answers every request 404. */
export class Builder extends DurableObject<Env> {
  override async fetch(request: Request): Promise<Response> {
    return finished(refuse("not_found", `Nothing is at ${new URL(request.url).pathname}.`));
  }
}
