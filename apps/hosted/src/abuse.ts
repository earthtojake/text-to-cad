/**
 * What abuse handling shares (docs/design/hosted.md, "Reports and takedowns"): the address reports and notices go to,
 * whether a share is down, and whether an account is suspended. A share is down where an operator took it down
 * (`takedowns`), or its owner's account is suspended; a down share answers `410 gone` on every public read, saying
 * no more than that it is no longer available.
 */

import type { Env } from "./env";
import { refuse } from "./http";

/** Where reports, contested removals and copyright notices are sent. */
export const ABUSE_ADDRESS = "contact@cad.fun";

/** How long a resolved report, and an operator's action, are kept: a year. */
export const KEPT_REPORT_MS = 365 * 24 * 3600 * 1000;

/** Whether the share `id` (this service's or the earlier one's) is down: taken down, or its owner suspended. */
export async function shareDown(env: Env, id: string): Promise<boolean> {
  const down = await env.DB.prepare(
    "SELECT EXISTS (SELECT 1 FROM takedowns WHERE share = ?1) OR EXISTS (SELECT 1 FROM shares s JOIN accounts a "
    + "ON a.id = s.account WHERE s.id = ?1 AND a.suspended IS NOT NULL) AS down",
  ).bind(id).first<number>("down");
  return down === 1;
}

/** A down share's answer, the same whatever took it down. */
export function shareGone(): Response {
  return refuse("gone", "This share is no longer available.");
}

/** The line a suspended account is told, or null for an account that is not suspended (or not there). */
export async function suspensionOf(env: Env, account: string): Promise<string | null> {
  const row = await env.DB.prepare("SELECT suspended, suspended_reason FROM accounts WHERE id = ?1").bind(account)
    .first<{ suspended: string | null; suspended_reason: string | null }>();
  return row?.suspended ? suspendedLine(row.suspended_reason) : null;
}

/** What a suspended account is told: why, in the operator's one line, and where to contest it. */
export function suspendedLine(reason: string | null): string {
  return `This account is suspended${reason ? `: ${reason}` : ""}. To contest it, write to ${ABUSE_ADDRESS}.`;
}
