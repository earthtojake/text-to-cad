// What a bug report carries of the alert card it came from (`ViewerAlertCard`'s Report bug): the card's words, with
// nothing of this machine in them, cut to what the project's API takes of each.

/** The most of each part the API takes: a longer one is cut from its end, and marked. */
export const ALERT_LIMITS = Object.freeze({ title: 200, message: 2000, reason: 2000, details: 16000, file: 255 });

// A path separator as it is written, or as a request's URL spells it; where more than one stand
// together, they are one.
const SLASH = String.raw`(?:[\\/]|%2f|%5c)`;
const SEPARATOR = `${SLASH}+`;
// One word of a name: no separator, no space.
const WORD = String.raw`(?:(?!${SLASH})\S)+`;
// A home directory: `/Users/ada/`, `/home/ada/`, or on a drive `C:\Users\Ada Lovelace\`, whose name may
// hold spaces. A letter is a drive only on its own: what comes before it is kept.
const HOME = new RegExp(String.raw`(?:(^|\W)[a-z](?::|%3a)${SLASH}users${SEPARATOR}${WORD}(?: ${WORD})*|${SLASH}(?:users|home)${SEPARATOR}${WORD})${SEPARATOR}`, "giu");

const escaped = (text) => text.replace(/[.*+?^${}()|[\]\\]/gu, "\\$&");
// One part of a path as it is written, and as a request's URL spells it (`%20`, or `+`).
const spellings = (part) => {
  let encoded = part;
  try { encoded = encodeURIComponent(part); } catch { /* an unpaired surrogate is written as it is */ }
  return [...new Set([part, encoded, new URLSearchParams({ part }).toString().slice("part=".length)])].map(escaped).join("|");
};

/**
 * What of the card's text may leave the machine. `file`, the path the alert names the file by
 * (absolute, as the catalog lists it), is written as its name wherever it stands — with either
 * slash, or in a request's URL — and then any home directory left, in a path the failure names (a
 * traceback's, a package's), as `~/`. Returns `file`'s name and the function that does this to a text.
 * Only `file` itself is found: a longer path that happens to end as it does, under another root,
 * keeps its directories.
 */
function withoutPaths(file) {
  const parts = String(file || "").split(/[\\/]+/u).filter(Boolean);
  const name = parts[parts.length - 1] || "";
  // A path of one part is its name already. Found whole: not after a word or a directory, not before more of a word.
  const path = parts.length > 1
    ? new RegExp(String.raw`(^|[^\w.~/\\-])(?:${SEPARATOR})?${parts.map((part) => `(?:${spellings(part)})`).join(SEPARATOR)}(?![\w-])`, "giu") : null;
  const scrub = (text) => {
    const written = String(text ?? "");
    return (path ? written.replace(path, (_, before) => `${before}${name}`) : written).replace(HOME, (_, before = "") => `${before}~/`);
  };
  return { name, scrub };
}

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
