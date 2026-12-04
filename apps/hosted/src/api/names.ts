/**
 * A file's name in an account: a relative, `/`-separated path (`parts/bracket.xbf`) by the rules every share's
 * paths follow -- `cad`'s (`sharing.name_key`, `sharing.collision_key`, `sharing.source_name`), the share service's
 * and the page's, held alike by one table their tests and this one's read (`share-names.json`) -- and a suffix of one
 * of the kinds a file is. A name follows a share's source rules too: an account's files are written into a folder,
 * a computer's or a machine's, as a share's source is, and its modules are run there. Two names of one collision
 * key are one name.
 */

/** The kinds of file an account keeps, each with its suffixes: six a document's, and `py`, a module's. */
export const KINDS = {
  xbf: [".xbf"],
  step: [".step", ".stp"],
  stl: [".stl"],
  "3mf": [".3mf"],
  glb: [".glb"],
  dxf: [".dxf"],
  py: [".py"],
} as const;

export type Kind = keyof typeof KINDS;

/** The longest path, in UTF-8 bytes. */
export const MAX_PATH_BYTES = 1024;

const UTF8 = new TextEncoder();

// The folders of a version control, whose settings name commands that an ordinary command run in the folder, or
// below it, runs (git's `core.fsmonitor`, a hook): no path holds one. Each as `folded` spells it, and Windows' short
// names of them (`GIT~1`).
const VERSION_CONTROL = new Set([".git", ".hg", ".svn", ".bzr", "_darcs", ".jj", ".pijul", ".fslckout", "_fossil_"]);
const CONTROL_SHORT = /^(?:git|hg|svn|bzr|jj|pijul|fslcko)~[0-9]+$/;
// The code points HFS+ ignores in a name: `.g\u200cit` opens `.git` there.
const IGNORED = /[\u200c-\u200f\u202a-\u202e\u206a-\u206f\ufeff]/gu;
// What no path holds, by explicit ranges of code points, so every runtime judges alike whatever Unicode tables it
// carries: C0 and C1 controls and DEL, every space but the ASCII one, the invisible and format characters, surrogates
// and the two noncharacters at a plane's end.
const UNPRINTABLE = /[\u0000-\u001f\u007f-\u00a0\u00ad\u034f\u061c\u115f-\u1160\u1680\u17b4-\u17b5\u180b-\u180f\u2000-\u200f\u2028-\u202f\u205f-\u206f\u3000\u3164\ud800-\udfff\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb\ufffe-\uffff\u{1bca0}-\u{1bca3}\u{1d173}-\u{1d17a}\u{e0000}-\u{e0fff}]/u;
// What Python runs at start-up, and each agent's instructions file, which an agent started where they are written
// would take for its instructions.
const UNSAFE = new Set(["sitecustomize.py", "usercustomize.py", "agents.md", "agents.override.md", "agent.md",
  "claude.md", "claude.local.md", "gemini.md", "warp.md", "qwen.md", "crush.md", "copilot-instructions.md"]);
// The suffixes of what Python, a loader or Windows runs without reading it as text.
const EXECUTED = /\.(?:pyc|pyo|so|pyd|fwork|dll|dylib|pth|exe|com|bat|cmd|ps1)$/;
// The names Windows gives its devices, which no file there takes.
const DEVICES = new Set(["con", "prn", "aux", "nul", "conin$", "conout$",
  ...["com", "lpt"].flatMap((port) => [..."0123456789\u00b9\u00b2\u00b3"].map((digit) => port + digit))]);

/** A path's segment as every rule of a name compares it: without the code points HFS+ ignores, before an NTFS
 * stream's `:`, in Unicode's compatibility form (NFKC), `İ` and `ı` as `i`, without the dots and spaces Windows drops
 * from a name's end, its ASCII letters in lower case. */
export function folded(segment: string): string {
  return segment.replace(IGNORED, "").split(":")[0].normalize("NFKC").replace(/[\u0130\u0131]/g, "i")
    .replace(/[. ]+$/, "").replace(/[A-Z]/g, (letter) => letter.toLowerCase());
}

/** The key two paths are one file by where a system compares names without their case: each segment folded, in
 * Unicode's lowercase. */
export function collisionKey(path: string): string {
  return path.split("/").map((segment) => folded(segment).toLowerCase()).join("/");
}

function isControl(segment: string): boolean {
  const name = folded(segment);
  return VERSION_CONTROL.has(name) || CONTROL_SHORT.test(name);
}

/** Whether Windows holds a file of the name `segment`: none of `<>"|?*`, no dot or space at its end, and no
 * device's name before its first dot. */
function windowsHolds(segment: string): boolean {
  return segment !== "" && !/[<>"|?*]/.test(segment) && !/[. ]$/.test(segment)
    && !DEVICES.has(folded(segment).split(".")[0].replace(/^ +| +$/g, ""));
}

/** What is wrong with `path` as a path among a share's files, or null. */
export function pathProblem(path: string): string | null {
  if (!path.isWellFormed()) return "a path is text";
  if (UTF8.encode(path).byteLength > MAX_PATH_BYTES) return `a path is at most ${MAX_PATH_BYTES} bytes`;
  if (path.startsWith("/") || path.includes("\\") || /^[A-Za-z]:/.test(path)) return "a path is relative and / separated";
  if (path.split("/").some((segment) => segment === "" || segment === "." || segment === "..")) {
    return "a path has no empty, . or .. segment";
  }
  if (path.split("/").some(isControl)) {
    return "a path is in no version control's folder (.git, .hg, .svn and the like)";
  }
  if (path.includes(":") || UNPRINTABLE.test(path)) return "a path holds no : and no character that does not print";
  return null;
}

/** Whether a share's source may hold a file at `path`, a path `pathProblem` takes: no hidden segment, no
 * `__pycache__`, nothing Windows cannot name, nothing run without being read as text, and nothing Python runs at
 * start-up or an agent reads as its instructions. */
export function sourceName(path: string): boolean {
  const parts = path.split("/");
  const name = folded(parts.at(-1)!);
  return parts.every((part) => !part.startsWith(".") && windowsHolds(part) && folded(part) !== "__pycache__")
    && !UNSAFE.has(name) && !EXECUTED.test(name);
}

/** The kind a name's suffix says, in any case, or null. */
export function kindOf(name: string): Kind | null {
  const lower = name.toLowerCase();
  for (const [kind, suffixes] of Object.entries(KINDS) as [Kind, readonly string[]][]) {
    if (suffixes.some((suffix) => lower.endsWith(suffix) && lower.length > suffix.length)) return kind;
  }
  return null;
}

/** A name, its kind and its collision key; or what is wrong with it, said as a refusal's hint. */
export type Named = { name: string; kind: Kind; key: string } | { problem: string };

export function named(name: string): Named {
  const problem = pathProblem(name);
  if (problem) return { problem: `${problem}: ${quote(name)} is no file's name.` };
  if (!sourceName(name)) {
    return { problem: `${quote(name)} is no file's name: a name has no hidden segment (.), no __pycache__, nothing `
      + "Windows cannot name, nothing run without being read as text, and is no file Python runs at start-up or "
      + "an agent reads as its instructions." };
  }
  const kind = kindOf(name);
  if (!kind) {
    const suffixes = Object.values(KINDS).flat().join(", ");
    return { problem: `${quote(name)} is no file's name: a name ends in ${suffixes}.` };
  }
  return { name, kind, key: collisionKey(name) };
}

/** A name as a hint quotes it: in JSON, and cut short where it is long. */
function quote(text: string): string {
  return JSON.stringify(text.length > 80 ? `${text.slice(0, 80)}...` : text);
}
