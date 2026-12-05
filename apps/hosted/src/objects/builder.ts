import { Container } from "@cloudflare/containers";

import type { Env } from "../env";

/** An account's machine (wrangler.jsonc's `containers`: the image of `builder/`, instance `standard-1`), one an
 * account, named `<account>:0`. Its runner listens on 8080; a request to this object goes to it, starting the
 * machine where it sleeps. It reaches no network, and sleeps 90 s after its last request. Only the account's object
 * speaks to it (`src/objects/account.ts`), one request at a time, and destroys it where it does not answer. */
export class Builder extends Container<Env> {
  override defaultPort = 8080;
  override sleepAfter = "90s";
  override enableInternet = false;
}

/** The machine of `account`. */
export function machineOf(env: Env, account: string): Machine {
  return env.BUILDER.get(env.BUILDER.idFromName(`${account}:0`)) as unknown as Machine;
}

/** What the account's object asks of its machine: a request to the runner, and its end. */
export interface Machine {
  fetch(request: Request): Promise<Response>;
  /** The machine killed at once, every process on it. */
  destroy(): Promise<void>;
}
