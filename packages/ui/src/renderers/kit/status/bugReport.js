// What a bug report carries of the alert card it came from (`ViewerAlertCard`'s Report bug): the card's words, with
// nothing of this machine in them, cut to what the project's API takes of each.

import { withoutPaths } from "../../../feedback/paths.js";

/** The most of each part the API takes: a longer one is cut from its end, and marked. */
export const ALERT_LIMITS = Object.freeze({ title: 200, message: 2000, reason: 2000, details: 16000, file: 255 });

/**
 * `text` in at most `length` characters: cut from its end and marked so (a line's, `…`; a text of lines', on a line of
 * its own) — never between a surrogate pair's halves.
 */
function clip(text, length, mark = "\n… (truncated)") {
  if (text.length <= length) return text;
  const end = length - mark.length;
  const code = text.charCodeAt(end - 1);
  return `${text.slice(0, code >= 0xd800 && code <= 0xdbff ? end - 1 : end)}${mark}`;
}

/**
 * A bug report's `alert` (`CadFeedbackAlert`, `@cad/core/client`) from the card's alert: its title, message,
 * failure (`reason`) and Details as the card shows them, and the file by its name. Nothing of this machine goes
 * with it: the file's path is written as its name wherever the card writes it, and a home directory in anything
 * else as `~/`. Each part is scrubbed whole, then cut to what the API takes (`ALERT_LIMITS`): a path cut in half
 * is no longer one to find. A part the card does not have is left out.
 *
 * @param {{ title: string, message?: string, reason?: string, details?: string }} alert
 *   The card's alert, its `title` as the card shows it.
 * @param {{ file?: string }} [about] The file's path as the alert names it (absolute).
 * @returns {{ title: string, message?: string, reason?: string, details?: string, file?: string }}
 */
export function alertReport(alert, { file = "" } = {}) {
  const { name, scrub } = withoutPaths(file);
  const part = (key, text) => clip(scrub(text).trim(), ALERT_LIMITS[key], key === "title" ? "…" : undefined);
  const report = { title: part("title", alert.title) };
  for (const key of ["message", "reason", "details"]) {
    const text = part(key, alert[key]);
    if (text) report[key] = text;
  }
  if (name) report.file = clip(name, ALERT_LIMITS.file, "…");
  return report;
}
