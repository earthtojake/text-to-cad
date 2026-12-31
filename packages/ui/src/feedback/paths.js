// A report's words with nothing of this machine in them: a file's path written as its name, a home directory as `~/`.
// A bug report's alert is scrubbed so (`bugReport.js`), and so is the text a picture of the page shows (`pageShot.ts`).

// A path separator as it is written, or as a request's URL spells it; where more than one stand
// together, they are one.
const SLASH = String.raw`(?:[\\/]|%2f|%5c)`;
const SEPARATOR = `${SLASH}+`;
// One word of a name: no separator, no space.
const WORD = String.raw`(?:(?!${SLASH})\S)+`;
// A home directory: `/Users/ada/`, `/home/ada/`, or on a drive `C:\Users\Ada Lovelace\`, whose name may
// hold spaces. A letter is a drive only on its own: what comes before it is kept.
const HOME = new RegExp(String.raw`(?:(^|\W)[a-z](?::|%3a)${SLASH}users${SEPARATOR}${WORD}(?: ${WORD})*|${SLASH}(?:users|home)${SEPARATOR}${WORD})${SEPARATOR}`, "giu");
const homeAsTilde = (text) => text.replace(HOME, (_, before = "") => `${before}~/`);

// One part of a path as a page writes it: no separator, no space, no quote.
const PART = String.raw`[^\s\\/:*?"<>|“”‘’]+`;
// A path from a root (`/`, a drive's, or `~`'s) through at least one directory, standing on its own: after a space, a
// quote, a bracket or a sign, never after a word or a scheme's `:` (a URL's own path is no file's).
const ABSOLUTE = new RegExp(String.raw`(^|[\s"'“‘(\[{<=,;])(?:[a-z]:|~)?[\\/]+(?:${PART}[\\/]+)+(?:${PART})?`, "giu");

const escaped = (text) => text.replace(/[.*+?^${}()|[\]\\]/gu, "\\$&");
// One part of a path as it is written, and as a request's URL spells it (`%20`, or `+`).
const spellings = (part) => {
  let encoded = part;
  try { encoded = encodeURIComponent(part); } catch { /* an unpaired surrogate is written as it is */ }
  return [...new Set([part, encoded, new URLSearchParams({ part }).toString().slice("part=".length)])].map(escaped).join("|");
};

/**
 * What of a text about `file` may leave the machine. `file`, the path the text names the file by
 * (absolute, as the catalog lists it), is written as its name wherever it stands — with either
 * slash, or in a request's URL — and then any home directory left, in a path the failure names (a
 * traceback's, a package's), as `~/`. Returns `file`'s name and the function that does this to a text.
 * Only `file` itself is found: a longer path that happens to end as it does, under another root,
 * keeps its directories.
 *
 * @param {string} [file]
 * @returns {{ name: string, scrub: (text: unknown) => string }}
 */
export function withoutPaths(file) {
  const parts = String(file || "").split(/[\\/]+/u).filter(Boolean);
  const name = parts[parts.length - 1] || "";
  // A path of one part is its name already. Found whole: not after a word or a directory, not before more of a word.
  const path = parts.length > 1
    ? new RegExp(String.raw`(^|[^\w.~/\\-])(?:${SEPARATOR})?${parts.map((part) => `(?:${spellings(part)})`).join(SEPARATOR)}(?![\w-])`, "giu") : null;
  const scrub = (text) => {
    const written = String(text ?? "");
    return homeAsTilde(path ? written.replace(path, (_, before) => `${before}${name}`) : written);
  };
  return { name, scrub };
}

/**
 * `text` with every path a page shows written as its name: a home directory first as `~/`, then any path from a root
 * through a directory (`/work/parts/gear.step`, `C:\models\gear.step`, `~/parts/gear.step`) as its last part. What a
 * page says of a file it does not name (`withoutPaths` finds the one it does, spaces and all); a path whose part holds
 * a space keeps what follows the space.
 *
 * @param {unknown} text
 * @returns {string}
 */
export function pathsAsNames(text) {
  return homeAsTilde(String(text ?? "")).replace(ABSOLUTE, (whole, before) => {
    const parts = whole.slice(before.length).split(/[\\/]+/u).filter((part) => part && !/^(?:[a-z]:|~)$/iu.test(part));
    return `${before}${parts[parts.length - 1]}`;
  });
}
