// ONE document read from a set of files, with no engine behind it, and the viewer's CAD service over it: the one reader
// path for files, wherever they came from -- held in the page (a file dropped or picked, a test's), or a share's, read
// from its packs (`share.js`). A set of files is a read of a path's bytes (`read`, or `files`, a map of paths to bytes)
// and, where it can say them, its paths (`list`). What a document of each kind reads of it (its suffix, or `kind`):
//
// - a kernel document (a STEP, an `.xbf`) and a DXF: its file alone, read by the view core in the page, a kernel
//   document's exports the page's, its parameters read only;
// - a mesh file (an STL, a GLB, a 3MF): its file, and the files beside it a GLB names (an external buffer or image, by
//   its URI relative to the GLB);
// - a robot description (a URDF, an SRDF): the description and the files it names (its paired URDF, its link meshes
//   and the files beside a GLB it names, a `package.xml`), which the page's resolver resolves (`lib/urdf/loadRobot.js`,
//   `lib/urdf/robotDescription.js`); they are found by resolving it here once. A description that does not resolve is
//   refused as it opens, unless the set lists its files: then they are its files, and its view says why (a share's
//   robot whose mesh `cad share` left out, which its manifest says: `leftOut`);
// - a KiCad board or schematic (a `.kicad_pcb`, a `.kicad_sch`): the files of its project the page's reader plots
//   (`kicadDocument.js`): the board and the `.kicad_pro` beside it; the schematic's project file and every sheet of its
//   hierarchy from the root, which is found as the reader finds it (`lib/kicad/projectFiles.js`).
//
// The document (`openFilesDocument`) is a `CadDocument` as every backend's is: those files, each by its path in the
// set with its size and its version (its SHA-256: given, as a share's manifest gives it, else made of its bytes), the
// document's own file first, and `read`, a file's bytes by its path, lent (the set's own, shared by every reader:
// never written or transferred), each read from the set once. Nothing changes after (no `watch`, no
// `build`): its version is its own file's of a kernel document, else a digest of its files' paths and versions. A
// kernel document's exports are made in the page by the view core (`viewcore.js`); its parameters are the file's own,
// read only, which its reader reads from it (no `parameters`: nothing here can build a preview). The viewer's CAD
// service over it (`openLocalDocument`) is that one document's `documents` and what the renderers not yet reading a
// `CadDocument` (a KiCad board's, a schematic's) ask of a CAD client, from those files alone.

import { createViewCoreAt } from '../lib/xbf/viewCore.js';
import { createViewCoreExports } from './viewcore.js';
import { xbfDigest, xbfStem } from '../lib/xbf/xbfDocument.js';
import { RobotReadError, resolveRobotDescription, robotFileSet } from '../lib/urdf/robotDescription.js';
import { folderOf, joinPath, normalizePath, posixName } from '../lib/urdf/meshReference.js';
import { kicadProjectFiles } from '../lib/kicad/projectFiles.js';
import { kicadDocument, KICAD_KINDS } from './kicadDocument.js';
import { missingDocument } from './engineDocuments.js';

// The kinds a page opens with no engine, by suffix.
const SUFFIXES = Object.freeze({ step: 'step', stp: 'step', xbf: 'xbf', dxf: 'dxf', stl: 'stl', glb: 'glb', '3mf': '3mf', urdf: 'urdf', srdf: 'srdf',
  kicad_pcb: 'kicad_pcb', kicad_sch: 'kicad_sch' });
// The documents read as their file alone by the view core: the kernel documents, whose exports the core writes too, and a
// DXF, which it draws.
const KERNEL_KINDS = Object.freeze(['xbf', 'step', 'dxf']);
const EXPORTED = Object.freeze(['xbf', 'step']);
const MESH_KINDS = Object.freeze(['stl', 'glb', '3mf']);
const ROBOT_KINDS = Object.freeze(['urdf', 'srdf']);
/** The kinds `openLocalDocument` opens. */
export const LOCAL_DOCUMENT_KINDS = Object.freeze(['step', 'xbf', 'dxf', 'stl', 'glb', '3mf', 'urdf', 'srdf', 'kicad_pcb', 'kicad_sch']);
/** The origin a GLB's files beside it are resolved under: a name no network has. */
const FILES_ORIGIN = 'http://files.invalid';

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
/** A path's URL among the files: each segment encoded, so a name with a space or a `#` reads back as itself. */
const fileUrl = path => path.split('/').map(encodeURIComponent).join('/');

/** The files a GLB at `from` (its path in the set) names beside it, by their paths in the set: each must lie beside it. */
async function glbFiles(from, bytes, take) {
  const found = [];
  for (const uri of glbDependencies(bytes)) {
    const resolved = new URL(uri, `${FILES_ORIGIN}/${fileUrl(from)}`);
    if (resolved.origin !== FILES_ORIGIN) throw new Error(`${posixName(from)} names ${uri}: a mesh may load only a file beside it.`);
    const file = joinPath(folderOf(from), decodedUri(uri));
    if (!await take(file)) throw new Error(`${posixName(from)} names ${uri}, and no file is at ${file}.`);
    found.push(file);
  }
  return found;
}

/**
 * The document at `path` among a set of files (`files`: their paths to their bytes, a Map or a record of ArrayBuffers,
 * typed arrays or Blobs; or `read(path)`, a path's bytes or null where there is no such file, with `list()`, the paths,
 * where the set can say them), with no engine: its kind (`kind`, else its suffix's), name and id (`id`, else one made of
 * its version), its files with their sizes and versions (`versions`: each path's SHA-256 where the set knows it, as a
 * share's manifest does; else made of the bytes), and `read`. Of a robot, what its resolver needs beside its files
 * (`facts`): an SRDF's URDF (`urdf`, which an SRDF needs where the set cannot be listed), each ROS package's folder by
 * its name (`packages`, as `cad inspect --packages` is told), the file each reference by an absolute path names
 * (`references`) and each file left out of the set (`leftOut`). `dispose`: what lets the set go (a share's packs).
 * `viewCore`: the view core a kernel document's exports are written by (by default one of this page's origin's).
 * @param {{ path: string, files?: Map<string, ArrayBuffer | ArrayBufferView | Blob> | Record<string, ArrayBuffer | ArrayBufferView | Blob>,
 *   read?: (path: string, options?: { signal?: AbortSignal }) => Promise<ArrayBuffer | ArrayBufferView | Blob | null>,
 *   list?: () => Iterable<string>, kind?: string, id?: string, versions?: Map<string, { bytes: number, sha256: string }> | null,
 *   packages?: Record<string, string> | null, urdf?: string, references?: Record<string, string> | null,
 *   leftOut?: { name: string, reason: string, said?: string }[] | null, dispose?: () => void, signal?: AbortSignal, DOMParser?: any,
 *   viewCore?: (() => object) | null }} options
 * @returns {Promise<import('./types.js').CadFilesDocument>}
 */
export async function openFilesDocument({ path, files, read, list, kind, id, versions = null, packages = null, urdf, references = null,
  leftOut = null, dispose, signal, DOMParser, viewCore = null } = {}) {
  const documentPath = normalizePath(String(path || '').replace(/\\/g, '/'));
  const name = posixName(documentPath);
  if (!name) throw new TypeError('A document is opened by its path among the files.');
  const found = kindOf(documentPath, kind);
  const held = files instanceof Map ? files : files ? new Map(Object.entries(files)) : null;
  if (!held && typeof read !== 'function') throw new TypeError('A document is opened from its files: a map of paths to bytes, or a read(path) of them.');
  const listing = held ? () => held.keys() : typeof list === 'function' ? list : null;
  const lifetime = new AbortController();
  // Each file the set gave, read once: its bytes, or null where there is none.
  const reads = new Map();
  const take = (file, options = {}) => {
    if (!reads.has(file)) {
      const signals = [lifetime.signal, options.signal].filter(Boolean);
      const reading = (async () => {
        if (lifetime.signal.aborted) throw abortError();
        return ownBytes(held ? held.get(file) : await read(file, { signal: AbortSignal.any(signals) }));
      })();
      reads.set(file, reading);
      reading.catch(() => { if (reads.get(file) === reading) reads.delete(file); });
    }
    return reads.get(file);
  };
  const opening = path => {
    if (signal?.aborted) throw signal.reason ?? abortError();
    return take(path, { signal });
  };

  let paths = [documentPath];
  if (KERNEL_KINDS.includes(found) || MESH_KINDS.includes(found)) {
    const bytes = versions?.has(documentPath) && found !== 'glb' ? true : await opening(documentPath);
    if (!bytes) throw new Error(`No file is at ${documentPath}.`);
    if (found === 'glb') paths.push(...await glbFiles(documentPath, bytes, opening));
  } else if (KICAD_KINDS.includes(found)) {
    const project = await kicadProjectFiles({ path: documentPath, kind: found, read: opening, list: listing });
    paths = [documentPath, ...[...project.keys()].filter(file => file !== documentPath)];
  } else {
    // Every file the resolver reads (the descriptions, a URDF it pairs an SRDF with, a `package.xml`) and every mesh
    // file its visuals name, with the files beside a GLB among them.
    const taken = new Set();
    const reading = async (file) => {
      const bytes = held && !held.has(file) ? null : await opening(file);
      if (bytes) taken.add(file);
      return bytes;
    };
    const set = robotFileSet({ read: reading, list: listing, packages, references, leftOut, ...(DOMParser ? { DOMParser } : {}) });
    try {
      const { payload } = await resolveRobotDescription(set, documentPath, { urdf });
      const meshes = new Map(payload.visuals.filter(visual => visual.mesh.path).map(visual => [visual.mesh.path, visual.mesh.format]));
      for (const [meshPath, format] of meshes) {
        const bytes = await reading(meshPath);
        if (!bytes) throw new Error(`No file is at ${meshPath}.`);
        if (format === 'glb') for (const file of await glbFiles(meshPath, bytes, reading)) taken.add(file);
      }
      paths = [documentPath, ...[...taken].filter(file => file !== documentPath).sort()];
    } catch (error) {
      // A robot that does not resolve, of a set that lists its files: those are its files, and its view says why.
      if (!(error instanceof RobotReadError) || !listing) throw error;
      paths = [documentPath, ...[...listing()].map(file => normalizePath(String(file))).filter(file => file !== documentPath).sort()];
    }
  }
  if (signal?.aborted) throw signal.reason ?? abortError();
  const listed = [];
  for (const file of paths) {
    const known = versions?.get(file);
    if (known) { listed.push({ name: file, size: known.bytes, version: known.sha256 }); continue; }
    const bytes = await opening(file);
    if (!bytes) throw new Error(`No file is at ${file}.`);
    listed.push({ name: file, size: bytes.byteLength, version: await xbfDigest(bytes) });
  }
  // A kernel file's version is its bytes' digest (its own, as a share's is); any other's, the digest of all it reads.
  const version = KERNEL_KINDS.includes(found) ? listed[0].version
    : await xbfDigest(new TextEncoder().encode(listed.map(file => `${file.name}\u0000${file.version}`).sort().join('\n')));
  const sizes = new Map(listed.map(file => [file.name, file.size]));
  const robot = ROBOT_KINDS.includes(found);
  const facts = robot ? { ...(urdf ? { urdf: normalizePath(urdf) } : {}), ...(packages ? { packages } : {}),
    ...(references ? { references } : {}), ...(leftOut?.length ? { leftOut } : {}) } : null;
  const readFile = async (file, { signal: asked } = {}) => {
    if (asked?.aborted || lifetime.signal.aborted) throw abortError();
    if (!sizes.has(file)) throw Object.assign(new Error(`This document holds no ${file}.`), { status: 404, code: 'cad-file-missing' });
    const bytes = await take(file, { signal: asked });
    if (asked?.aborted || lifetime.signal.aborted) throw abortError();
    if (!bytes) throw Object.assign(new Error(`No file is at ${file}.`), { status: 404, code: 'cad-file-missing' });
    if (bytes.byteLength !== sizes.get(file)) throw new Error(`${file} is ${bytes.byteLength} bytes; its listing says ${sizes.get(file)}.`);
    // Lent: the set's own bytes, shared by every reader of them.
    return bytes;
  };
  // A kernel document's exports, written in the page by the view core from its file, read under its stem (`xbfStem`,
  // the name every reader of it reads it under).
  let ownCore = null;
  const coreOf = viewCore || (() => ownCore || (ownCore = createViewCoreAt()));
  const exports = EXPORTED.includes(found) ? createViewCoreExports({ viewCore: coreOf,
    read: ({ signal: asked } = {}) => readFile(documentPath, { signal: asked }).then(bytes => ({ bytes })), stem: xbfStem(name), format: found }) : null;
  return {
    id: id || `${version.slice(0, 8)}-${version.slice(8, 12)}-${version.slice(12, 16)}-${version.slice(16, 20)}-${version.slice(20, 32)}`,
    kind: found, name, file: documentPath, version, files: listed,
    ...(facts ? { facts } : {}),
    ...(exports ? { exports } : {}),
    read: readFile,
    dispose() {
      if (lifetime.signal.aborted) return;
      lifetime.abort();
      reads.clear();
      exports?.dispose();
      ownCore?.dispose();
      dispose?.();
    },
  };
}

/**
 * Open ONE document from a set of files (`openFilesDocument`'s options): the viewer's CAD service over it
 * (`CadFilesClient`), named `/<its name>`, with no engine: its `documents` open that one document (by its id, its
 * name `/<name>` or its path among the files), read by the page's view core (`viewCore()`: the one `viewCore` gives,
 * by default one of this page's origin's, which writes a kernel document's exports too). `kicadPlotter`: the KiCad
 * reader a board or a schematic is plotted by, by default the page's (a test's stand-in); `DOMParser`: the XML reader
 * a robot's descriptions are found by as it opens, by default the page's. Disposing the service disposes the document.
 * @param {Parameters<typeof openFilesDocument>[0] & { viewCore?: (() => object) | null, kicadPlotter?: { plot: Function } | null }} options
 * @returns {Promise<import('./types.js').CadFilesClient>}
 */
export async function openLocalDocument({ viewCore = null, kicadPlotter = null, ...options } = {}) {
  let core = null;
  const coreOf = () => core || (core = viewCore ? viewCore() : createViewCoreAt());
  const document = await openFilesDocument({ ...options, viewCore: coreOf });
  try {
    return filesClient(document, { coreOf, dispose: () => core?.dispose(), kicadPlotter });
  } catch (error) {
    document.dispose();
    throw error;
  }
}

/** The viewer's CAD service over one document read from files (`openLocalDocument`'s). */
function filesClient(document, { coreOf, dispose: disposeCore, kicadPlotter }) {
  const { id, kind, name, version } = document;
  const own = document.files[0];
  const lifetime = new AbortController();
  let disposed = false;
  // What the readers not yet taking a `CadDocument` read: a copy of their own, as they may hand it to a Worker.
  const read = (file, { signal } = {}) => {
    if (disposed) throw abortError();
    return document.read(file, { signal: signal ? AbortSignal.any([signal, lifetime.signal]) : lifetime.signal }).then(bytes => bytes.slice());
  };
  // A file is named by its own name, whatever its kind.
  const entry = { id, file: `/${name}`, name, kind, hash: version, ...(KERNEL_KINDS.includes(kind) || MESH_KINDS.includes(kind) ? { bytes: own.size } : {}) };
  // The one document, by any name the page has for it: its id, `/<its name>`, its path among the files.
  const names = path => path === entry.file || path === id || normalizePath(String(path || '').replace(/^\/+/, '')) === document.file;
  const documents = {
    async open(ref, { signal } = {}) {
      if (signal?.aborted || disposed) throw abortError();
      if (!names(ref)) throw missingDocument(`File does not exist: ${ref}`);
      return document;
    },
  };

  // ---- a KiCad board or schematic: its project's files, plotted in the page ---------------------------------------
  let project = null;
  const kicad = KICAD_KINDS.includes(kind)
    ? kicadDocument({ doc: id, kind, name, plotter: kicadPlotter, read: ({ signal } = {}) => project || (project = (async () => {
      const files = new Map();
      for (const file of document.files) files.set(file.name, await read(file.name, { signal }));
      return { path: own.name, files, version };
    })().catch((error) => { project = null; throw error; })) })
    : null;

  const catalog = Object.freeze({ entries: [entry], revision: version });
  const snapshot = Object.freeze({ entries: Object.freeze([entry]), revision: 1, hydrated: true, refreshing: false, error: '',
    engineGone: false, engineRefused: false, catalogRevision: version });
  const notHere = path => Object.assign(new Error(`File does not exist: ${path}`), { code: 'cad-file-missing' });
  const ours = async (file) => {
    if (!names(file)) throw notHere(file);
    if (disposed) throw abortError();
  };

  return {
    document,
    documents,
    viewCore: coreOf,
    file: entry.file,
    getSnapshot: () => snapshot,
    // The document is as it was read: nothing it holds changes, so there is nothing to hear.
    subscribe: () => () => {},
    refresh: async () => catalog,
    async resolveEntry(path) { await ours(path); return entry; },
    entryOf: path => (names(path) ? entry : null),
    ...(kicad ? {
      async kicadDocument(file) { await ours(file); return kicad; },
      async plotPayload(file, { signal, sheet, index } = {}) {
        await ours(file);
        return (await kicad.plot({ signal, sheet, index })).payload;
      },
    } : {}),
    // The one document is on screen while the service is: nothing to read again.
    createRenderSession: () => ({ dispose() {} }),
    dispose() {
      if (disposed) return;
      disposed = true;
      lifetime.abort();
      document.dispose();
      disposeCore();
    },
  };
}
