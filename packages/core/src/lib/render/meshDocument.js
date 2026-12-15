// A mesh file -- an STL, a 3MF, a GLB -- read from the document it is one of (`CadDocument`, whatever its backend: a
// local engine's, a share's, files in hand): its bytes by `document.read(name)`, the files a GLB names beside it by
// their names among the document's files, and nothing fetched by an address. The bytes a document reads are lent (the
// page's own, shared by every reader): nothing here writes to them or detaches them. An STL is decoded in the STL
// worker where there is one (a copy of its bytes transferred to it), a 3MF and a GLB on the page.
//
// What a mesh file decodes to (its triangles, `meshData`) is kept by what it was decoded from: the document's id, the
// file's name and its version (and, of a GLB, the versions of the files beside it it read), in ONE bounded memory of
// decodes, so a file opened again, or a robot's link mesh no change touched, is decoded once. A version is a state, so
// nothing kept is stale; past its budget the decodes used longest ago go first. A GLB shown as itself (its native
// scene, `loadMeshDocument`) is mutable animation state with one owner, and is never kept.

import { buildGlbDocumentFromBuffer, buildMeshDataFromGlbBuffer } from "./glbMeshData.js";
import { MESH_DATA_ARRAY_FIELDS } from "./meshTransfer.js";
import { buildMeshDataFromStlBuffer } from "./stlMeshData.js";
import { loadStlMeshDataInWorker } from "./stlMeshWorkerClient.js";
import { buildMeshDataFrom3MfBuffer } from "./threeMfMeshData.js";
import { folderOf, joinPath } from "../urdf/meshReference.js";

/** The mesh files a page decodes, by their kind. */
export const MESH_KINDS = Object.freeze(["stl", "3mf", "glb"]);
/** The most bytes of decoded triangles the page keeps. */
export const MESH_DECODE_BYTES = 192 * 2 ** 20;

const GIT_LFS_POINTER_PREFIX = "version https://git-lfs.github.com/spec/v1";
const GIT_LFS_POINTER_SCAN_BYTES = 512;

/** `bytes`' Git LFS pointer (`{ oid, size }`) where they are one -- a checkout's stand-in for the file -- else null. */
export function gitLfsPointerDetails(bytes) {
  const view = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes || new ArrayBuffer(0));
  if (!view.byteLength) return null;
  const preview = new TextDecoder("utf-8").decode(view.subarray(0, Math.min(view.byteLength, GIT_LFS_POINTER_SCAN_BYTES)));
  if (!preview.startsWith(GIT_LFS_POINTER_PREFIX)) return null;
  const oid = preview.match(/^oid sha256:([0-9a-f]{64})\r?$/m)?.[1] || "";
  const sizeText = preview.match(/^size ([0-9]+)\r?$/m)?.[1] || "";
  const size = sizeText ? Number(sizeText) : null;
  return { oid, size: Number.isSafeInteger(size) ? size : null };
}

/** Refused where `bytes` are a Git LFS pointer, not the mesh it stands for: what to fetch, in a sentence. */
export function assertNotGitLfsPointer(bytes, name, label) {
  const pointer = gitLfsPointerDetails(bytes);
  if (!pointer) return;
  const sizeText = pointer.size !== null ? ` Expected LFS object size: ${pointer.size} bytes.` : "";
  const oidText = pointer.oid ? ` sha256:${pointer.oid}.` : "";
  throw new Error(`${label} is a Git LFS pointer, not downloaded mesh data: ${name}.${oidText}${sizeText} Fetch the LFS object for this file and reload the viewer.`);
}

const isAbort = error => error?.name === "AbortError" || error?.code === 20;

// ---- the memory of decodes ------------------------------------------------------------------------------------------

const decodes = new Map();
let decodedBytes = 0;
let decodeBudget = MESH_DECODE_BYTES;

const decodeKey = (id, name, version) => `${id}\u0000${name}\u0000${version}`;
const sizeOf = meshData => MESH_DATA_ARRAY_FIELDS.reduce((sum, field) => sum + (meshData?.[field]?.byteLength || 0), 0);

/** The decodes held now: how many and their bytes (a test's, a measurement's). */
export function meshDecodes() {
  return { count: decodes.size, bytes: decodedBytes, budget: decodeBudget };
}

/** Every decode let go, and the budget set (`MESH_DECODE_BYTES` unless a test asks another). */
export function resetMeshDecodes({ budget = MESH_DECODE_BYTES } = {}) {
  decodes.clear();
  decodedBytes = 0;
  decodeBudget = budget;
}

/** A decode held of `key` whose files beside it are still at the versions it read, else null; used now: the last to go. */
function heldDecode(key, listed) {
  const found = decodes.get(key);
  if (!found || !found.beside.every(([name, version]) => listed.get(name) === version)) return null;
  decodes.delete(key);
  decodes.set(key, found);
  return found;
}

function keepDecode(key, decode) {
  if (decodes.has(key)) { decodedBytes -= decodes.get(key).bytes; decodes.delete(key); }
  if (decode.bytes > decodeBudget) return;
  decodes.set(key, decode);
  decodedBytes += decode.bytes;
  for (const [oldest, value] of decodes) {
    if (decodedBytes <= decodeBudget) break;
    decodes.delete(oldest);
    decodedBytes -= value.bytes;
  }
}

// ---- reading -----------------------------------------------------------------------------------------------------------

/** `uri` as a GLB at `from` names a file beside it: its name among the document's files, or refused. */
function besideName(from, uri) {
  let decoded = uri;
  try { decoded = decodeURIComponent(uri.split("#")[0].split("?")[0]); } catch { /* as written */ }
  // In its own folder or below it: no scheme, no absolute path, no step out of the folder.
  if (/^[a-z][a-z0-9+.-]*:/i.test(decoded) || decoded.startsWith("/") || decoded.includes("\\") || decoded.split("/").includes("..")) {
    throw new Error(`${from} names ${uri}: a mesh may load only a file beside it.`);
  }
  return joinPath(folderOf(from), decoded);
}

/**
 * How a GLB at `from` among `document`'s files reads a file it names beside it: by its name among them, each read
 * recorded in `read` (its name and version), refused where the document lists no such file.
 */
function besideReader(document, from, listed, read, signal) {
  return async (uri) => {
    const name = besideName(from, uri);
    if (!listed.has(name)) throw new Error(`${from} names ${uri}, and no file is at ${name}.`);
    read.set(name, listed.get(name));
    return document.read(name, { signal });
  };
}

/** `bytes`' whole buffer, to parse and never to write: a view over part of a buffer is copied. */
const bufferOf = bytes => (bytes.byteOffset === 0 && bytes.byteLength === bytes.buffer.byteLength ? bytes.buffer : bytes.slice().buffer);

/**
 * An STL's bytes decoded: in the STL worker, a copy of them transferred to it, else here. A worker that fails (it could
 * not start, it was ended, it refused the bytes) leaves them to the page: a file that is no STL is refused here.
 */
async function decodeStl(bytes, signal) {
  const inWorker = loadStlMeshDataInWorker(bytes, { signal });
  if (inWorker) {
    try { return await inWorker; } catch (error) { if (signal?.aborted || isAbort(error)) throw error; }
  }
  // The decode may write a whole facet count into the buffer it reads (`readableStlBuffer`): it reads a copy of it.
  return buildMeshDataFromStlBuffer(bytes.slice().buffer);
}

const LABELS = Object.freeze({ stl: "STL file", "3mf": "3MF file", glb: "GLB file" });

/**
 * The triangles of the mesh file `name` among `document`'s files (`format`: `stl`, `3mf`, `glb`, flattened), as
 * `{ meshData, beside }` (`beside`: the name of each file beside a GLB it read): `previous`, the decode of the same file
 * of `previousDocument` (the document as it was read before), where neither it nor a file beside it moved since; else
 * the page's memory of decodes'; else read and decoded now. A Git LFS pointer is refused, saying so.
 * @param {import("../../client/types.js").CadDocument} document
 * @param {string} name
 * @param {string} format
 * @param {{ signal?: AbortSignal, previous?: { meshData: object, beside: string[] } | null,
 *   previousDocument?: import("../../client/types.js").CadDocument | null }} [options]
 * @returns {Promise<{ meshData: object, beside: string[] }>}
 */
export async function readMeshFile(document, name, format, { signal, previous = null, previousDocument = null } = {}) {
  const listed = new Map(document.files.map(file => [file.name, file.version]));
  const version = listed.get(name);
  if (version === undefined) throw Object.assign(new Error(`${name} is no file of this document.`), { status: 404 });
  if (previous && previousDocument && unmoved(previousDocument, listed, [name, ...previous.beside])) return previous;
  const key = version ? decodeKey(document.id, name, version) : "";
  const held = key ? heldDecode(key, listed) : null;
  if (held) return { meshData: held.meshData, beside: held.beside.map(([file]) => file) };
  const read = new Map();
  const bytes = await document.read(name, { signal });
  signal?.throwIfAborted();
  assertNotGitLfsPointer(bytes, name, LABELS[format] || "Mesh file");
  let meshData;
  if (format === "stl") meshData = await decodeStl(bytes, signal);
  else if (format === "3mf") meshData = await buildMeshDataFrom3MfBuffer(bufferOf(bytes));
  else if (format === "glb") meshData = await buildMeshDataFromGlbBuffer(bufferOf(bytes), { beside: besideReader(document, name, listed, read, signal), signal });
  else throw new Error(`${name} is no mesh file this page decodes (${format || "no format"}).`);
  signal?.throwIfAborted();
  if (key) keepDecode(key, { meshData, beside: [...read], bytes: sizeOf(meshData) });
  return { meshData, beside: [...read.keys()] };
}

/** Whether every file of `names` is listed by `before` at the version `listed` has it at now. */
function unmoved(before, listed, names) {
  const was = new Map(before.files.map(file => [file.name, file.version]));
  return names.every(name => listed.has(name) && was.get(name) === listed.get(name));
}

/**
 * A primitive's triangles (a GLB the page made itself: a robot's box, cylinder or sphere), by its digest: decoded once
 * for every robot and every document, kept with the page's decodes.
 * @param {string} digest  Its GLB's SHA-256.
 * @param {Uint8Array} bytes  Its GLB.
 */
export async function readMeshPrimitive(digest, bytes) {
  const key = decodeKey("", "primitive", digest);
  const held = heldDecode(key, new Map());
  if (held) return { meshData: held.meshData, beside: [] };
  const meshData = await buildMeshDataFromGlbBuffer(bufferOf(bytes));
  keepDecode(key, { meshData, beside: [], bytes: sizeOf(meshData) });
  return { meshData, beside: [] };
}

/**
 * What `loadMeshDocument` would answer of an STL or a 3MF `document` with no read, where the page still holds its
 * decode (`{ kind, meshData }`); else null (a GLB's native document is never held).
 * @param {import("../../client/types.js").CadDocument} document
 */
export function peekMeshDocument(document) {
  const kind = String(document?.kind || "").toLowerCase();
  const own = document?.files?.[0];
  if ((kind !== "stl" && kind !== "3mf") || !own?.version) return null;
  const held = heldDecode(decodeKey(document.id, own.name, own.version), new Map(document.files.map(file => [file.name, file.version])));
  return held ? { kind, meshData: held.meshData } : null;
}

/**
 * A mesh document read as what a viewer shows of it (`document.kind`: `stl`, `3mf`, `glb`): an STL's or a 3MF's
 * triangles (`{ kind, meshData }`, kept with the page's decodes), or a GLB's native document (`{ kind, glb }`: its
 * hierarchy, materials and clips, `buildGlbDocumentFromBuffer`, with the files it names beside it read from the
 * document; never kept: its scene is one owner's, who disposes it).
 * @param {import("../../client/types.js").CadDocument} document
 * @param {{ signal?: AbortSignal }} [options]
 */
export async function loadMeshDocument(document, { signal } = {}) {
  const kind = String(document.kind || "").toLowerCase();
  const own = document.files[0]?.name || document.name;
  if (kind === "stl" || kind === "3mf") return { kind, meshData: (await readMeshFile(document, own, kind, { signal })).meshData };
  if (kind !== "glb") throw new Error(`${document.name} is no mesh file: a ${kind || "file of no kind"}.`);
  const bytes = await document.read(own, { signal });
  signal?.throwIfAborted();
  assertNotGitLfsPointer(bytes, own, LABELS.glb);
  const listed = new Map(document.files.map(file => [file.name, file.version]));
  const glb = await buildGlbDocumentFromBuffer(bufferOf(bytes), { beside: besideReader(document, own, listed, new Map(), signal), signal });
  return { kind, glb };
}
