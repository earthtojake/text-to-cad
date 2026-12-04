/** What the machine's tests share: an account of their own each, its object, and its stub machine. */

import { env } from "cloudflare:workers";

import type { AccountCalls } from "../src/api/builds";
import { newId } from "../src/ids";
import { timing } from "../src/objects/account";
import { account, call } from "./hosted";
import type { Planned, Seen } from "./main";

/** The stub machine, as the tests drive it over RPC. */
export interface Stub {
  plan(...answers: Planned[]): Promise<void>;
  requests(): Promise<Seen[]>;
  destructions(): Promise<number>;
  holding(): Promise<boolean>;
  release(answer: Planned): Promise<void>;
}

/** An account of its own. */
export function fresh(): Promise<string> {
  return account(newId());
}

/** The account's machine: the stub its object reaches. */
export function machine(id: string): Stub {
  return env.BUILDER.get(env.BUILDER.idFromName(`${id}:0`)) as unknown as Stub;
}

export function object(id: string): AccountCalls & { usage(): Promise<{ used: number; limit: number }> } {
  return env.ACCOUNT.get(env.ACCOUNT.idFromName(id)) as unknown as ReturnType<typeof object>;
}

/** Until `check` holds, 5 s at most. */
export async function until(check: () => Promise<boolean>): Promise<void> {
  const ends = Date.now() + 5000;
  while (!(await check())) {
    if (Date.now() > ends) throw new Error("it never held");
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
}

/** A build of `name` with `code`: the route's answer. */
export function build(as: string, body: Record<string, unknown>, wait = 0, bindings?: typeof env): Promise<Response> {
  return call(`/v1/builds?wait=${wait}`, { method: "POST", as, body, bindings });
}

/** The build's result, once it ends (10 s at most). */
export async function ended(as: string, id: string): Promise<Record<string, any>> {
  const answer = await call(`/v1/builds/${id}?wait=10`, { as });
  return answer.json();
}

/** The object's clock and margins as they were, after a test that changed them. */
const ORIGINAL = { ...timing };
export function resetTiming(): void {
  Object.assign(timing, ORIGINAL);
}
