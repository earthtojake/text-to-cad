// ONE document opened from files held in the page, as the viewer's CAD service, with no engine behind it: the view
// bundle's service over one document (`bundle.js`), the bundle being made here, in memory, from the files in hand.
// What it opens, by kind (its suffix, or `kind`):
//
// - a kernel document (a STEP, an `.xbf`): its file alone, read by the view core in the page (`document.<kind>`),
//   its exports the page's, its parameters read only;
// - a DXF: its file alone (`document.dxf`), drawn by the view core in the page;
// - a mesh file (an STL, a GLB, a 3MF): its file (`source.<ext>`), and the files beside it a GLB names (an external
//   buffer or image, by its URI relative to the GLB), each read from the file set at the path the GLB gives;
// - a robot description (a URDF, an SRDF): the description and the files it names (its paired URDF, its link
//   meshes and the files beside a GLB it names, a `package.xml`), under `files/` by their paths in the set, as a
//   share's view holds a robot's files, which the page's resolver resolves (`robotDocument.js`,
//   `lib/urdf/robotDescription.js`); they are found by resolving it here once, so a description that does not
//   resolve is refused as it opens;
// - a KiCad board or schematic (a `.kicad_pcb`, a `.kicad_sch`): its project's files the page's reader plots, under
//   `files/` by their paths in the set, as a share's view holds them (`kicadDocument.js`): the board and the
//   `.kicad_pro` beside it; the schematic's project file and every sheet of its hierarchy from the root, which is found
//   as the reader finds it (`lib/kicad/projectFiles.js`). A board opened here is drawn in 2D: its parts' 3D models are
//   found on an engine's disk, and no file in hand names where.
//
// The files are given as `files` (their paths to their bytes: a Map or a record of ArrayBuffers, typed arrays or
// Blobs), or as `read(path)` (a path's bytes, or null where there is no such file) with `list()` (the paths, where
// it can say them: an SRDF finds its URDF beside it by listing). Every file is read once, when the document opens;
// nothing changes after (no `next`), and the version is a digest of everything read.

import { createViewBundleClient, readViewBundleManifest, VIEW_BUNDLE_FORMAT, viewBundleMemorySource, VIEW_BUNDLE_ORIGIN } from './bundle.js';
import { xbfDigest } from '../lib/xbf/xbfDocument.js';
import { resolveRobotDescription, robotFileSet } from '../lib/urdf/robotDescription.js';
import { folderOf, joinPath, normalizePath, posixName } from '../lib/urdf/meshReference.js';
import { kicadProjectFiles } from '../lib/kicad/projectFiles.js';
import { KICAD_FILES, KICAD_KINDS } from './kicadDocument.js';
import { ROBOT_FILES } from './robotDocument.js';

// The kinds a page opens with no engine, by suffix, and how the bundle holds the document's own file.
const SUFFIXES = Object.freeze({ step: 'step', stp: 'step', xbf: 'xbf', dxf: 'dxf', stl: 'stl', glb: 'glb', '3mf': '3mf', urdf: 'urdf', srdf: 'srdf',
  kicad_pcb: 'kicad_pcb', kicad_sch: 'kicad_sch' });
// The documents held as their file alone, which the view core reads (`bundle.js`'s).
const KERNEL_FILES = Object.freeze({ xbf: 'document.xbf', step: 'document.step', dxf: 'document.dxf' });
const MESH_KINDS = Object.freeze(['stl', 'glb', '3mf']);
/** The kinds `openLocalDocument` opens. */
export const LOCAL_DOCUMENT_KINDS = Object.freeze(['step', 'xbf', 'dxf', 'stl', 'glb', '3mf', 'urdf', 'srdf', 'kicad_pcb', 'kicad_sch']);

function abortError() {
  return new DOMException('The operation was aborted.', 'AbortError');
}

/** `value` (an ArrayBuffer, a typed array or a Blob) as a Uint8Array of its own, or null for none. */
export async function ownBytes(value) {
  if (value === undefined || value === null) return null;
  if (typeof Blob !== 'undefined' && value instanceof Blob) return new Uint8Array(await value.arrayBuffer());
  if (value instanceof ArrayBuffer) return new Uint8Array(value.slice(0));
  if (ArrayBuffer.isView(value)) return new Uint8Array(value.buffer, value.byteOffset, value.byteLength).slice();
  throw new TypeError('A file is its bytes: an ArrayBuffer, a typed array or a Blob.');
}

/** The document's kind: `kind` where one is given, else its name's suffix's. */
function kindOf(path, kind) {
  const found = kind || SUFFIXES[String(path).split('.').pop()?.toLowerCase() ?? ''];
  if (!LOCAL_DOCUMENT_KINDS.includes(found ?? '')) {
    throw new Error(`${posixName(path) || 'This file'} is no document this page opens by itself: a STEP, an .xbf, a DXF, an STL, a GLB, a 3MF, a URDF, an SRDF, a KiCad board or a KiCad schematic.`);
  }
  return found;
}

/** The external files a GLB names (its buffers' and images' URIs that are no `data:` URI), as it spells them. */
function glbDependencies(bytes) {
  if (bytes.byteLength < 20) return [];
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (view.getUint32(0, true) !== 0x46546C67 || view.getUint32(16, true) !== 0x4E4F534A) return [];
  const length = view.getUint32(12, true);
  let document;
  try { document = JSON.parse(new TextDecoder().decode(bytes.subarray(20, 20 + length))); } catch { return []; }
  return [...document.buffers || [], ...document.images || []]
    .map(item => (typeof item?.uri === 'string' ? item.uri : ''))
    .filter(uri => uri && !/^data:/i.test(uri));
}

const decodedUri = (uri) => { try { return decodeURIComponent(uri); } catch { return uri; } };

/** A bundle path's URL in a structure: each segment encoded, so a name with a space or a `#` reads back as itself. */
const bundleUrl = path => path.split('/').map(encodeURIComponent).join('/');

/**
 * Open ONE document from files held in the page (`path`, its path among them): the viewer's CAD service over it
 * (`CadViewBundleClient`), named `/<its name>`, with no manifest and no engine. A kernel document is read by the
 * view core `viewCore` gives (by default one of this page's origin's). `packages`: a ROS package's folder among the
 * files by its name, for a robot's `package://` meshes, where the folders do not say it (as `cad inspect --packages`
 * is told); `urdf`: an SRDF's URDF, where the files cannot be listed to find it beside it. `kicadPlotter`: the KiCad
 * reader a board or a schematic is plotted by, by default the page's (a test's stand-in).
 * @param {{ path: string, files?: Map<string, ArrayBuffer | ArrayBufferView | Blob> | Record<string, ArrayBuffer | ArrayBufferView | Blob>,
 *   read?: (path: string, options?: { signal?: AbortSignal }) => Promise<ArrayBuffer | ArrayBufferView | Blob | null>,
 *   list?: () => Iterable<string>, kind?: string, packages?: Record<string, string>, urdf?: string,
 *   viewCore?: (() => object) | null, kicadPlotter?: { plot: Function } | null, signal?: AbortSignal, DOMParser?: any }} options
 * @returns {Promise<import('./types.js').CadViewBundleClient>}
 */
export async function openLocalDocument({ path, files, read, list, kind, packages = null, urdf, viewCore = null, kicadPlotter = null, signal, DOMParser } = {}) {
  const documentPath = normalizePath(String(path || '').replace(/\\/g, '/'));
  const name = posixName(documentPath);
  if (!name) throw new TypeError('A document is opened by its path among the files.');
  const found = kindOf(documentPath, kind);
  const held = files instanceof Map ? files : files ? new Map(Object.entries(files)) : null;
  if (!held && typeof read !== 'function') throw new TypeError('A document is opened from its files: a map of paths to bytes, or a read(path) of them.');
  const readFile = async (file) => {
    if (signal?.aborted) throw signal.reason ?? abortError();
    return ownBytes(held ? held.get(file) : await read(file, { signal }));
  };
  const bundle = new Map();
  let manifestKind = found;
  if (KERNEL_FILES[found]) {
    const bytes = await readFile(documentPath);
    if (!bytes) throw new Error(`No file is at ${documentPath}.`);
    bundle.set(KERNEL_FILES[found], bytes);
  } else if (KICAD_KINDS.includes(found)) {
    const project = await kicadProjectFiles({ path: documentPath, kind: found, read: readFile,
      list: held ? () => held.keys() : typeof list === 'function' ? list : null });
    for (const [file, bytes] of project) bundle.set(`${KICAD_FILES}${file}`, bytes);
  } else if (MESH_KINDS.includes(found)) {
    const bytes = await readFile(documentPath);
    if (!bytes) throw new Error(`No file is at ${documentPath}.`);
    const source = `source.${found}`;
    bundle.set(source, bytes);
    if (found === 'glb') await addGlbDependencies(bundle, source, bytes, documentPath, readFile);
  } else {
    // Every file the resolver reads (the descriptions, a URDF it pairs an SRDF with, a `package.xml`) and every mesh
    // file its visuals name, by their paths in the set.
    const read = new Set();
    const reading = async (file) => {
      const bytes = held ? (held.has(file) ? held.get(file) : null) : await readFile(file);
      if (bytes !== null && bytes !== undefined) read.add(file);
      return bytes;
    };
    const set = robotFileSet({ read: reading, list: held ? () => held.keys() : list, packages, ...(DOMParser ? { DOMParser } : {}) });
    const { payload } = await resolveRobotDescription(set, documentPath, { urdf });
    for (const file of [...read].sort()) bundle.set(`${ROBOT_FILES}${file}`, await ownBytes(await set.bytes(file)));
    const meshes = new Set();
    for (const visual of payload.visuals) {
      const meshPath = visual.mesh.path;
      if (!meshPath || meshes.has(meshPath)) continue;
      meshes.add(meshPath);
      const bytes = bundle.get(`${ROBOT_FILES}${meshPath}`) || await ownBytes(await set.bytes(meshPath));
      if (!bytes) throw new Error(`No file is at ${meshPath}.`);
      bundle.set(`${ROBOT_FILES}${meshPath}`, bytes);
      if (visual.mesh.format === 'glb') await addGlbDependencies(bundle, `${ROBOT_FILES}${meshPath}`, bytes, meshPath, file => set.bytes(file));
    }
    manifestKind = payload.kind;
  }
  if (signal?.aborted) throw signal.reason ?? abortError();
  const listed = {};
  const lines = [];
  for (const [file, bytes] of [...bundle].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))) {
    const sha256 = await xbfDigest(bytes);
    listed[file] = { bytes: bytes.byteLength, sha256 };
    lines.push(`${file}\u0000${sha256}`);
  }
  // A kernel file's version is its bytes' digest (its own, as a share's is); any other's, the digest of all it read.
  const digest = KERNEL_FILES[found] ? listed[KERNEL_FILES[found]].sha256 : await xbfDigest(new TextEncoder().encode(lines.join('\n')));
  const id = `${digest.slice(0, 8)}-${digest.slice(8, 12)}-${digest.slice(12, 16)}-${digest.slice(16, 20)}-${digest.slice(20, 32)}`;
  const robot = !KERNEL_FILES[found] && !KICAD_KINDS.includes(found) && !MESH_KINDS.includes(found);
  const manifest = readViewBundleManifest({ format: VIEW_BUNDLE_FORMAT, document: { id, kind: manifestKind, name, version: digest,
    ...(KICAD_KINDS.includes(found) ? { file: `${KICAD_FILES}${documentPath}` } : {}),
    ...(robot ? { file: `${ROBOT_FILES}${documentPath}`, ...(urdf ? { urdf: `${ROBOT_FILES}${normalizePath(urdf)}` } : {}),
      ...(packages ? { packages } : {}) } : {}) }, files: listed });
  // A file is named by its own name, whatever its kind (a share names a model's `.xbf` by its id).
  const source = MESH_KINDS.includes(found) ? { url: `source.${found}`, bytes: listed[`source.${found}`].bytes } : {};
  const entry = { id, file: `/${name}`, name, kind: manifestKind, hash: digest,
    ...(KERNEL_FILES[found] ? { bytes: listed[KERNEL_FILES[found]].bytes } : source) };
  return createViewBundleClient(viewBundleMemorySource(bundle), manifest, { viewCore, entry, kicadPlotter, ...(DOMParser ? { DOMParser } : {}) });
}

/** The files beside a GLB that it names, put in the bundle where the bundle's resources resolve them from `at`
 * (the GLB's path in the bundle), each read from the file set beside `from` (the GLB's path in the set). */
async function addGlbDependencies(bundle, at, bytes, from, readFile) {
  for (const uri of glbDependencies(bytes)) {
    const resolved = new URL(uri, `${VIEW_BUNDLE_ORIGIN}/${bundleUrl(at)}`);
    if (resolved.origin !== VIEW_BUNDLE_ORIGIN) throw new Error(`${posixName(from)} names ${uri}: a mesh may load only a file beside it.`);
    const target = decodeURIComponent(resolved.pathname.slice(1));
    if (bundle.has(target)) continue;
    const file = joinPath(folderOf(from), decodedUri(uri));
    const found = await readFile(file);
    if (!found) throw new Error(`${posixName(from)} names ${uri}, and no file is at ${file}.`);
    bundle.set(target, found);
  }
}
