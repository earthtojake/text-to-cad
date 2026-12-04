import { DurableObject } from "cloudflare:workers";

import type { Env } from "../env";
import { finished, refuse } from "../http";

/** An account's object, one an account by its id: where its build queue, its machine's lease, its meters and its
 * waits will be kept. It holds nothing yet, and answers every request 404. */
export class Account extends DurableObject<Env> {
  override async fetch(request: Request): Promise<Response> {
    return finished(refuse("not_found", `Nothing is at ${new URL(request.url).pathname}.`));
  }
}
