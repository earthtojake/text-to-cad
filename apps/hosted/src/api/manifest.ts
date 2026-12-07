/**
 * A revision's manifest, `cad-file/1`: the share manifest (`cad-share/3`) unsealed, under its own format name, held
 * to the share service's rules for its shape and its paths (docs/design/hosted.md, "Files"), and to the file it is a
 * revision of: its document is of the kind the file's name says.
 */

import type { Manifest, ManifestFile, PiecesIndex } from "../storage";
import { collisionKey, folded, type Kind, pathProblem, sourceName } from "./names";

export const FORMAT = "cad-file/1";
/** The longest manifest's JSON, in bytes. */
export const MAX_MANIFEST_BYTES = 16 * 1024 * 1024;
/** The most files a manifest lists, its files and its source together. */
export const MAX_FILES = 200_000;
/** The most packs one manifest names, as many as one `POST /v1/packs/missing` asks after. */
export const MAX_PACKS = 10_000;

/** The document kind (a type's id, as a manifest's `document.kind` says it) of each kind of file. */
export const DOCUMENT_KINDS: Record<Kind, string> = {
  xbf: "xbf", step: "step", stl: "stl", "3mf": "threemf", glb: "glb", dxf: "dxf", py: "py",
};

const MEMBERS = ["format", "name", "document", "files", "source"];
const REQUIRED = ["format", "name", "document", "files"];
const MEMBERS_TEXT = `${MEMBERS.slice(0, -1).join(", ")} and ${MEMBERS.at(-1)}`;
const MAPS = ["files", "source"] as const;
const MAX_NAME_CHARACTERS = 200;
const MAX_PATH_BYTES = 1024;
const DOCUMENT_MEMBERS = ["kind", "name", "file", "urdf", "packages", "references", "leftOut"];
const KIND = /^[a-z0-9_]{1,32}$/;
const CONTROL = /\p{Cc}/u;
const HEX_SHA256 = /^[0-9a-f]{64}$/;
const STRICT_UTF8 = new TextDecoder("utf-8", { fatal: true, ignoreBOM: false });
const SOURCE_PROBLEM = "a source's path has no hidden segment (.), no __pycache__, nothing Windows cannot name, "
  + "no file Python, a loader or Windows runs without reading it as text (.pyc, .pyo, .so, .pyd, .fwork, .dll, "
  + ".dylib, .pth, .exe, .com, .bat, .cmd, .ps1) "
  + "and none Python runs at start-up or an agent reads as its instructions (sitecustomize.py, AGENTS.md, CLAUDE.md "
  + "and the like)";
const BARE_PROBLEM = "a path is in no repository's bare form (HEAD beside objects and refs), whose settings would run "
  + "commands where the files are written";

/** The format of a revision's pieces' index (`PiecesIndex`). */
export const PIECES_FORMAT = "cad-pieces/1";
/** The pieces a revision's index may hold, each with the most bytes one may be here, as kept and read: a document's
 * structure and a part's mesh. 32 MiB, some eight times the largest of the largest model measured (the hypercar's
 * 706 parts: its largest mesh 4.0 MiB, its structure 1.8 MiB; the robot arm's largest mesh 0.5 MiB); a longer one the
 * page derives. (A local viewer keeps up to 256 MiB of each, cad's `derived.KINDS`.) */
export const PIECE_KINDS = { structure: 32 * 1024 * 1024, mesh: 32 * 1024 * 1024 } as const;
/** The most pieces a revision's index holds: past it, a document has none. Some seven times the hypercar's 694 meshes,
 * and its JSON some 1 MiB at most, so the indexes read at once in one isolate (one a read of another revision) stay far
 * inside its memory (one of 20,000 was some 7 MiB parsed). */
export const PIECES_MOST = 5_000;
/** The shortest a piece's gzip member is: its header (10 bytes), an empty block and the last (6), its trailer (8). */
export const MEMBER_LEAST = 24;

/** The longest a piece's gzip member of `bytes` bytes is: deflate's worst case for any of its settings (zlib's
 * `deflateBound`, with its sync flush), its last block, header and trailer. A longer one inflates to more than it
 * says (a deflate stream inflates to up to 1032 times its length), and is none. */
export function memberMost(bytes: number): number {
  return bytes + Math.ceil(bytes / 8) + Math.ceil(bytes / 64) + 5 + 5 + 2 + 18;
}
/** The longest name a piece has (cad's `derived.ID_LENGTH`). */
export const PIECE_ID_LENGTH = 512;
/** What made a revision's meshes or its structure, as cad names it (`kept.mesher_folder`, `kept.structurer_folder`). */
const MAKER_NAME = /^[0-9a-f]{20}$/;

/** A checked manifest: the manifest, and each pack it names with the end of the furthest range read there. */
export type Checked = { manifest: Manifest; packs: Map<string, number> } | { problem: string };

/** A body's JSON, or null where it is not JSON in UTF-8. */
export function parseJson(body: Uint8Array): { value: unknown } | null {
  try {
    return { value: JSON.parse(STRICT_UTF8.decode(body)) };
  } catch {
    return null;
  }
}

/** `manifest` as a manifest of a file of `kind`, or what is not of its shape, said as a refusal's hint. */
export function checkManifest(manifest: unknown, kind: Kind): Checked {
  if (!isObject(manifest)) return { problem: `A manifest is a JSON object of ${MEMBERS_TEXT}.` };
  const other = Object.keys(manifest).find((name) => !MEMBERS.includes(name));
  if (other !== undefined) return { problem: `A manifest holds ${MEMBERS_TEXT}, and no ${quote(other)}.` };
  const absent = REQUIRED.find((name) => !Object.hasOwn(manifest, name));
  if (absent !== undefined) return { problem: `A manifest holds ${REQUIRED.join(", ")}: this one has no ${absent}.` };
  if (manifest.format !== FORMAT) return { problem: `A manifest's format is "${FORMAT}".` };
  if (!isText(manifest.name, 1, MAX_NAME_CHARACTERS) || CONTROL.test(manifest.name as string)) {
    return { problem: `A manifest's name is its document's: text of 1 to ${MAX_NAME_CHARACTERS} characters, no control character.` };
  }
  for (const map of MAPS) {
    if (map in manifest && !isObject(manifest[map])) return { problem: `A manifest's ${map} is an object: each file by its path.` };
  }
  const files = manifest.files as Record<string, unknown>;
  const source = (manifest.source ?? {}) as Record<string, unknown>;
  const count = Object.keys(files).length + Object.keys(source).length;
  if (count > MAX_FILES) return { problem: `A manifest lists at most ${MAX_FILES} files, its files and its source together.` };
  const document = documentProblem(manifest.document, files);
  if (document) return { problem: document };
  const documentKind = (manifest.document as { kind: string }).kind;
  if (documentKind !== DOCUMENT_KINDS[kind]) {
    return { problem: `A ${kind} file's manifest is of a document of kind "${DOCUMENT_KINDS[kind]}", not "${documentKind}".` };
  }
  if (Object.keys(source).length && documentKind !== "xbf") {
    return { problem: "A manifest holds a source only beside a model's .xbf: no other document names what made it." };
  }
  const packs = new Map<string, number>();
  for (const map of MAPS) {
    for (const [path, entry] of Object.entries((manifest[map] ?? {}) as Record<string, unknown>)) {
      const problem = pathProblem(path) ?? entryProblem(entry, packs);
      if (problem) return { problem: `${map}[${quote(path)}]: ${problem}.` };
      if (map === "source" && Object.hasOwn(files, path)) {
        return { problem: `source[${quote(path)}]: a path is in the files or in the source, never both.` };
      }
      if (map === "source" && !sourceName(path)) return { problem: `source[${quote(path)}]: ${SOURCE_PROBLEM}.` };
    }
  }
  if (packs.size > MAX_PACKS) return { problem: `A manifest names at most ${MAX_PACKS} packs.` };
  // Both are written into one folder, by the zip and by a clone.
  const bare = bareHead([...Object.keys(files), ...Object.keys(source)]);
  if (bare !== null) return { problem: `[${quote(bare)}]: ${BARE_PROBLEM}.` };
  // No two of them one file where a system compares names without their case.
  const seen = new Map<string, string>();
  for (const path of [...Object.keys(files), ...Object.keys(source)]) {
    const key = collisionKey(path);
    if (seen.has(key)) {
      return { problem: `[${quote(path)}]: ${quote(seen.get(key)!)} and it are one file where a system compares names without their case.` };
    }
    seen.set(key, path);
  }
  return { manifest: manifest as unknown as Manifest, packs };
}

/** Each pack a checked manifest names, in its files and in its source (or its files alone). */
export function packsOf(manifest: Manifest, withSource = true): Set<string> {
  const named = new Set<string>();
  for (const map of withSource ? [manifest.files, manifest.source] : [manifest.files]) {
    for (const entry of Object.values(map ?? {})) {
      for (const [pack] of entry.at) named.add(pack);
    }
  }
  return named;
}

/** `index` as a revision's pieces' index, with each pack it names and the end of the furthest range read there, or
 * what is not of its shape. */
export function checkPieces(index: unknown): { index: PiecesIndex; packs: Map<string, number> } | { problem: string } {
  const shape = `A pieces' index is {"format": "${PIECES_FORMAT}", "structurer", "mesher", "document", "pieces": {"structure", "mesh"}}`;
  if (!isObject(index) || index.format !== PIECES_FORMAT || Object.keys(index).length !== 5) return { problem: `${shape}.` };
  if (typeof index.document !== "string" || !HEX_SHA256.test(index.document)) {
    return { problem: `${shape}: its document a SHA-256.` };
  }
  if (typeof index.structurer !== "string" || !MAKER_NAME.test(index.structurer)
      || typeof index.mesher !== "string" || !MAKER_NAME.test(index.mesher)) {
    return { problem: `${shape}: its structurer and its mesher each 20 hexadecimal digits.` };
  }
  const pieces = index.pieces;
  if (!isObject(pieces) || Object.keys(pieces).some((kind) => !Object.hasOwn(PIECE_KINDS, kind))) {
    return { problem: `${shape}: its pieces by kind, ${Object.keys(PIECE_KINDS).join(" and ")}.` };
  }
  const packs = new Map<string, number>();
  let count = 0;
  for (const [kind, named] of Object.entries(pieces)) {
    if (!isObject(named)) return { problem: `${shape}: each kind's pieces an object, each by its id.` };
    for (const [id, entry] of Object.entries(named)) {
      if ((count += 1) > PIECES_MOST) return { problem: `A pieces' index holds at most ${PIECES_MOST} pieces.` };
      const problem = id.length === 0 || [...id].length > PIECE_ID_LENGTH ? `an id is 1 to ${PIECE_ID_LENGTH} characters`
        : entryProblem(entry, packs);
      if (problem) return { problem: `pieces.${kind}[${quote(id)}]: ${problem}.` };
      const { bytes, at: ranges } = entry as ManifestFile;
      if (bytes > PIECE_KINDS[kind as keyof typeof PIECE_KINDS]) {
        return { problem: `pieces.${kind}[${quote(id)}]: a ${kind} is at most ${PIECE_KINDS[kind as keyof typeof PIECE_KINDS]} bytes.` };
      }
      const stored = ranges.reduce((sum, [, , length]) => sum + length, 0);
      if (stored < MEMBER_LEAST || stored > memberMost(bytes)) {
        return { problem: `pieces.${kind}[${quote(id)}]: its member is ${MEMBER_LEAST} to ${memberMost(bytes)} bytes long.` };
      }
    }
  }
  if (packs.size > MAX_PACKS) return { problem: `A pieces' index names at most ${MAX_PACKS} packs.` };
  return { index: index as unknown as PiecesIndex, packs };
}

function documentProblem(document: unknown, files: Record<string, unknown>): string | null {
  const shape = "A manifest's document is its kind, its name and its own file among its files";
  if (!isObject(document)) return `${shape}.`;
  const other = Object.keys(document).find((name) => !DOCUMENT_MEMBERS.includes(name));
  if (other !== undefined) return `${shape}, and no ${quote(other)}.`;
  if (typeof document.kind !== "string" || !KIND.test(document.kind)) return `${shape}: its kind is a type's id.`;
  if (!isText(document.name, 1, MAX_NAME_CHARACTERS) || CONTROL.test(document.name as string)) {
    return `${shape}: its name is text of 1 to ${MAX_NAME_CHARACTERS} characters, no control character.`;
  }
  if (typeof document.file !== "string" || !Object.hasOwn(files, document.file)) return `${shape}: its file is one of its files.`;
  if ("urdf" in document && !(typeof document.urdf === "string" && Object.hasOwn(files, document.urdf))) {
    return `${shape}: its urdf is one of its files.`;
  }
  for (const name of ["packages", "references"]) {
    if (name in document && !(isObject(document[name]) && Object.entries(document[name] as object).every(
      ([key, value]) => isText(key, 1, MAX_PATH_BYTES) && isText(value, 1, MAX_PATH_BYTES)))) {
      return `${shape}: its ${name} names each a path.`;
    }
  }
  if ("leftOut" in document && !(Array.isArray(document.leftOut) && document.leftOut.length <= MAX_FILES
    && document.leftOut.every((left) => isObject(left)
      && ["name", "reason", "said"].every((key) => isText(left[key], 0, MAX_PATH_BYTES))))) {
    return `${shape}: its leftOut is each file left out, its name, reason and said.`;
  }
  return null;
}

/** The path of a `HEAD` among `paths` that sits beside an `objects` and a `refs` folder, which git takes for a
 * repository wherever it lies; or null. */
function bareHead(paths: string[]): string | null {
  const folders = new Map<string, Map<string, string>>();
  for (const path of paths) {
    const parts = path.split("/");
    parts.forEach((part, depth) => {
      const folder = parts.slice(0, depth).join("/");
      if (!folders.has(folder)) folders.set(folder, new Map());
      const names = folders.get(folder)!;
      const name = folded(part);
      if (!names.has(name)) names.set(name, depth === parts.length - 1 ? path : "");
    });
  }
  for (const names of folders.values()) {
    if (names.get("head") && names.has("objects") && names.has("refs")) return names.get("head")!;
  }
  return null;
}

function entryProblem(entry: unknown, packs: Map<string, number>): string | null {
  if (!isObject(entry)) return "a file is an object: its sha256, bytes and at";
  const other = Object.keys(entry).find((name) => name !== "sha256" && name !== "bytes" && name !== "at");
  if (other !== undefined) return `a file holds sha256, bytes and at, and no ${quote(other)}`;
  if (typeof entry.sha256 !== "string" || !HEX_SHA256.test(entry.sha256)) return "sha256 is 64 lowercase hex characters";
  if (!isWhole(entry.bytes)) return "bytes is a whole number";
  if (!Array.isArray(entry.at) || entry.at.length === 0) return "at is one or more [pack id, offset, length]";
  for (const range of entry.at) {
    if (!Array.isArray(range) || range.length !== 3 || typeof range[0] !== "string" || !HEX_SHA256.test(range[0])
        || !isWhole(range[1]) || !isWhole(range[2])) {
      return "each of at is [pack id, offset, length]: 64 lowercase hex characters, then two whole numbers";
    }
    const [pack, offset, size] = range as [string, number, number];
    packs.set(pack, Math.max(packs.get(pack) ?? 0, offset + size));
  }
  return null;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isWhole(value: unknown): boolean {
  return Number.isSafeInteger(value) && (value as number) >= 0;
}

function isText(value: unknown, least: number, most: number): boolean {
  if (typeof value !== "string" || !value.isWellFormed() || value.length > 2 * most) return false;
  const characters = [...value].length;
  return characters >= least && characters <= most;
}

function quote(text: string): string {
  return JSON.stringify(text.length > 80 ? `${text.slice(0, 80)}...` : text);
}
