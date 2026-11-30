// A view bundle as the viewer's CAD service: the answers a page reads of one document, written ahead
// of time as files in one folder (a share's view, which `cad share` has the server write; the engine's
// documentation, "View bundle", gives the layout and the manifest), answered here with no engine behind the page.
// A kernel document's bundle (a model's, an `.xbf`'s, a STEP's) is its file alone (`document.xbf`, `document.step`),
// which the page reads by the view core as the engine's page does, with no engine behind it; so is a DXF's
// (`document.dxf`), which the view core draws.
//
// The bundle is read through one small abstraction, its source: the bytes of a path of the bundle
// (`read(path)`). A share's is `share.js`'s; the files held in the page, by path (`viewBundleMemorySource`), are
// another, for a bundle that reached it some other way. Nothing here assumes one request per file, or any request
// at all. A source with something to let go of (`dispose`) is let go of with the service.
//
// The service answers what the viewer's renderers ask of a CAD client, from the bundle alone:
//
// - the catalog, which is the bundle's one document: a model by its id, a file by its own name (`/<name>`: the
//   bundle holds the file's name and no path of the computer it was made on);
// - a kernel document's file, or a DXF's (`engineDocument`: its bytes, `read`, and no `next`: it is read once), the
//   view core that reads it (`viewCore`), and a kernel document's exports made by it in the
//   page (`exports`: a STEP, an STL, a 3MF, a GLB and the file itself);
// - an earlier release's DXF bundle's drawing (`drawing`: `drawing.json`, the server's, which it no longer makes);
// - a mesh file's bytes, through the service's resources, which read bundle paths (`source.<ext>`);
// - a robot's files (`robotDocument`: its description, `document.file`, among `files/`, by their paths among the
//   robot's files, and what the manifest's document says beside them), which the page's resolver resolves
//   (`robotDocument.js`), its mesh files read through the service's resources by their paths in the bundle; a bundle
//   an earlier release made holds the robot the server resolved instead (`robot`: `structure.json`, its meshes at
//   `parts/<digest>.glb` and `meshes/<sha256>.<format>`);
// - a KiCad board's or schematic's project files (`kicadDocument`: its own file, `document.file`, among `files/`, by
//   their paths in the project), which the page's KiCad reader plots (`plotPayload`, `kicadDocument.js`); a bundle an
//   earlier release made holds a board's plot instead (`plot.json`), and a schematic's a sheet at a time
//   (`sheets/<path>.json`, the hierarchy's index, `schematic.json`, put back where the page asks for it).
//
// Whatever needs an engine is no method here, so the viewer leaves out what calls it: saving or previewing
// parameters (a kernel document's are read only), a version to wait on, another kind's exports, the library, the projects, the person's settings and everything under `/api/v1/local`. A board's 3D models
// table (`boardModels`) is no method either, so a board's view offers no 3D: a share shows a board in 2D, and its 3D
// is a GLB of its own, shared as a file of its own. A path the manifest does not list is answered 404, and a file
// whose size is not what the manifest says fails loudly.

import { retainGlbMeshWorker } from '../lib/render/glbMeshWorkerClient.js';
import { retainStlMeshWorker } from '../lib/render/stlMeshWorkerClient.js';
import { scopeCadResources } from './resources.js';
import { createViewCoreAt } from './client.js';
import { createViewCoreExports } from './viewcore.js';
import { xbfStem } from '../lib/xbf/xbfDocument.js';
import { bundledKicadProject, kicadDocument, KICAD_KINDS } from './kicadDocument.js';
import { bundledRobotFiles, robotDocument, ROBOT_KINDS } from './robotDocument.js';

/** The one layout this reader reads: a manifest of another `format` is refused whole. */
export const VIEW_BUNDLE_FORMAT = 'view-bundle/1';
export const VIEW_BUNDLE_MANIFEST = 'manifest.json';
/** The origin a bundle's files are named under (its resources' URLs): a name no network has. */
export const VIEW_BUNDLE_ORIGIN = 'http://view-bundle.invalid';

// The documents a bundle holds as their file alone, which the page reads by the view core, and that file's path in it:
// the kernel documents, whose exports the core writes too, and a DXF, which it draws.
const KERNEL_FILES = Object.freeze({ xbf: 'document.xbf', step: 'document.step', dxf: 'document.dxf' });
const EXPORTED = Object.freeze(['xbf', 'step']);
// Every kind a manifest may name (the API's), and the renderer's.
const KINDS = new Set([...Object.keys(KERNEL_FILES), 'stl', 'glb', '3mf', 'dxf', 'urdf', 'srdf', 'kicad_pcb', 'kicad_sch']);
const decoder = new TextDecoder();

function abortError() {
  return new DOMException('The operation was aborted.', 'AbortError');
}

/** A missing file of a bundle, as an HTTP answer would say it: its `status` is 404. */
function missingFile(path, detail = '') {
  return Object.assign(new Error(`The view bundle holds no ${path}${detail}.`), { status: 404, code: 'view-bundle-missing' });
}

/**
 * A name (a part's key, a tessellation) as one segment of a bundle's path, as the layout spells it: ASCII
 * letters, digits, `.`, `_` and `-` as they are, every other byte `~` and its two hex digits (a STEP part's
 * key `step-0a1b-0:1:2` is `step-0a1b-0~3A1~3A2`).
 * @param {string} name
 */
export function viewBundleSegment(name) {
  let spelled = '';
  for (const char of String(name)) {
    if (/^[A-Za-z0-9._-]$/.test(char)) spelled += char;
    else for (const byte of new TextEncoder().encode(char)) spelled += `~${byte.toString(16).toUpperCase().padStart(2, '0')}`;
  }
  if (spelled === '' || spelled === '.' || spelled === '..') throw new Error(`${JSON.stringify(name)} names no file of a view bundle`);
  return spelled;
}

/**
 * A bundle held in the page: its files by their paths in the bundle (`manifest.json`, `structure.json`,
 * `parts/<key>/<tessellation>.xbm`…), each an ArrayBuffer, a typed array or a Blob. Every read is a copy of
 * its own, so a reader that hands the bytes on (to a worker, which may detach them) takes nothing from the
 * next.
 * @param {Map<string, ArrayBuffer | ArrayBufferView | Blob> | Record<string, ArrayBuffer | ArrayBufferView | Blob>} files
 * @returns {import('./types.js').ViewBundleSource}
 */
export function viewBundleMemorySource(files) {
  const held = new Map(files instanceof Map ? files : Object.entries(files || {}));
  return {
    async read(path, { signal } = {}) {
      if (signal?.aborted) throw abortError();
      const value = held.get(path);
      if (value === undefined) throw missingFile(path);
      if (typeof Blob !== 'undefined' && value instanceof Blob) return value.arrayBuffer();
      if (value instanceof ArrayBuffer) return value.slice(0);
      if (ArrayBuffer.isView(value)) return new Uint8Array(value.buffer, value.byteOffset, value.byteLength).slice().buffer;
      throw new TypeError(`The view bundle's ${path} is no bytes.`);
    },
  };
}

/**
 * The manifest a bundle's reader believes: its `format` this reader's, its document's `id`, `kind`, `name`
 * and `version`, and every other file by its path, each with its size. Anything else is refused, saying what.
 * @returns {import('./types.js').ViewBundleManifest}
 */
export function readViewBundleManifest(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('This is no view bundle: its manifest.json is not an object.');
  if (value.format !== VIEW_BUNDLE_FORMAT) {
    throw new Error(`This view bundle's format is ${JSON.stringify(value.format ?? null)}; this viewer reads ${VIEW_BUNDLE_FORMAT}.`);
  }
  const document = value.document;
  const named = key => typeof document?.[key] === 'string' && document[key] !== '';
  if (!named('id') || !named('kind') || !named('name') || !named('version')) {
    throw new Error("This view bundle's manifest names no document (its id, kind, name and version).");
  }
  if (!KINDS.has(document.kind)) throw new Error(`This viewer shows no view bundle of a ${document.kind}.`);
  const files = value.files;
  if (!files || typeof files !== 'object' || Array.isArray(files)
    || !Object.values(files).every(entry => entry && Number.isSafeInteger(entry.bytes) && entry.bytes >= 0)) {
    throw new Error("This view bundle's manifest lists no files, each with its size.");
  }
  return value;
}

/**
 * Open the bundle `source` holds: its manifest read and checked, then the service that answers the viewer
 * from it (`createViewBundleClient`, which takes `viewCore`).
 * @param {import('./types.js').ViewBundleSource} source
 * @param {{ signal?: AbortSignal, viewCore?: (() => object) | null }} [options]
 */
export async function openViewBundle(source, { signal, viewCore = null } = {}) {
  let text;
  try {
    text = decoder.decode(await source.read(VIEW_BUNDLE_MANIFEST, { signal }));
  } catch (error) {
    if (error?.status === 404) throw Object.assign(new Error('This is no view bundle: it has no manifest.json.'), { status: 404, cause: error });
    throw error;
  }
  let parsed;
  try { parsed = JSON.parse(text); } catch { throw new Error('This is no view bundle: its manifest.json is not JSON.'); }
  return createViewBundleClient(source, readViewBundleManifest(parsed), { viewCore });
}

/** The catalog's row of a bundle's document, as an envelope's `entry` gives it to a page. */
function entryOf(manifest) {
  const { id, kind, name, version } = manifest.document;
  // A model has no file: it is named by its id, as a page names it. A file is named by its own name, which
  // is what the bundle keeps of where it was.
  if (kind === 'xbf') return { id, file: id, name, sourcePath: null, kind: 'xbf', sourceFormat: 'model', url: '', hash: `model:${version}`, bytes: 0 };
  const source = Object.keys(manifest.files).find(path => /^source\.[^/]+$/.test(path));
  return { id, file: `/${name}`, name, kind, hash: version,
    ...(source ? { url: source, bytes: manifest.files[source].bytes } : {}) };
}

/**
 * The viewer's CAD service over one view bundle (`manifest`, already read: `openViewBundle` reads it). Disposing
 * it disposes `source` too, where the source has something to let go of. A kernel document's is read by the view
 * core `viewCore` gives, by default one of this page's origin's (`createViewCoreAt`).
 * `entry`: the catalog's row of the document, where it is not the one a share's manifest gives (`entryOf`: a file
 * opened in the page, `kernelFile.js`, is named by its own name whatever its kind). `kicadPlotter`: the KiCad reader
 * a board's or a schematic's files are plotted by, by default the page's (a test's stand-in); `DOMParser`: the XML
 * reader a robot's descriptions are read by, by default the page's.
 * @param {import('./types.js').ViewBundleSource} source
 * @param {import('./types.js').ViewBundleManifest} manifest
 * @param {{ viewCore?: (() => object) | null, entry?: import('./types.js').CadEntry | null, kicadPlotter?: { plot: Function } | null,
 *   DOMParser?: any }} [options]
 * @returns {import('./types.js').CadViewBundleClient}
 */
export function createViewBundleClient(source, manifest, { viewCore = null, entry: row = null, kicadPlotter = null, DOMParser = null } = {}) {
  const document = manifest.document;
  const entry = row || entryOf(manifest);
  const files = manifest.files;
  const lifetime = new AbortController();
  const sessions = new Set();
  let disposed = false;

  /** The bytes of `path`, as the manifest lists it: a path it does not list is a 404, a size it does not say a failure. */
  async function read(path, { signal } = {}) {
    if (disposed) throw abortError();
    const listed = Object.hasOwn(files, path) ? files[path] : null;
    if (!listed) throw missingFile(path);
    const combined = signal ? AbortSignal.any([signal, lifetime.signal]) : lifetime.signal;
    const bytes = await source.read(path, { signal: combined });
    if (combined.aborted) throw abortError();
    if (bytes.byteLength !== listed.bytes) {
      throw new Error(`The view bundle's ${path} is ${bytes.byteLength} bytes; its manifest says ${listed.bytes}. It may be being written: open it again.`);
    }
    return bytes;
  }
  const readJson = async (path, options) => JSON.parse(decoder.decode(await read(path, options)));

  // ---- a kernel document: its file, read by the view core in the page ------------------------------------------
  // (A DXF's bundle an earlier release made holds no file of it, and holds the server's drawing instead,
  // `drawing.json`, which `drawing` below answers. This release writes none, and a share lives 7 days: that reading
  // goes in the first release made 7 days or more after this one's, when no share holds one.)
  const earlierDrawing = document.kind === 'dxf' && !Object.hasOwn(files, KERNEL_FILES.dxf) && Object.hasOwn(files, 'drawing.json');
  const kernelFile = earlierDrawing ? null : KERNEL_FILES[document.kind] || null;
  let core = null;
  const coreOf = () => core || (core = viewCore ? viewCore() : createViewCoreAt());
  let fileBytes = null;
  const readFile = ({ signal } = {}) => fileBytes || (fileBytes = read(kernelFile, { signal }).then(bytes => ({ bytes: new Uint8Array(bytes), version: document.version }),
    (error) => { fileBytes = null; throw error; }));
  // The name the document is read under, by the engine's rule, once (its exports and its view read it under the one
  // name, so they share one reading): its file's stem. A manifest names a file by its file's name (`plate.xbf`,
  // `pair.step`) and a model by its own (`gear v1.5`, which may hold dots): only a kernel file's suffix is its file's.
  const stem = /\.(xbf|step|stp)$/i.test(document.name) ? xbfStem(document.name) : document.name;
  const exports = EXPORTED.includes(document.kind) ? createViewCoreExports({ viewCore: coreOf, read: readFile, stem, format: document.kind }) : undefined;

  // ---- a KiCad board or schematic: its project's files, plotted in the page ------------------------------------
  // (A bundle an earlier release made names no file of it, and holds its plot: `plot.json`, `sheets/`. 0.12 writes
  // none, and a share lives 7 days: that reading, in `plotPayload` below, goes in the first release made 7 days or
  // more after 0.12's, when no share holds one.)
  const kicad = KICAD_KINDS.includes(document.kind) && typeof document.file === 'string'
    ? kicadDocument({ doc: document.id, kind: document.kind, name: document.name, plotter: kicadPlotter,
      read: bundledKicadProject(manifest, read) })
    : null;

  // ---- a robot: its files, resolved in the page ------------------------------------------------------------------
  // (A bundle an earlier release made names no file of it, and holds the robot the server resolved: `structure.json`,
  // which `robot` below answers. This release writes none, and a share lives 7 days: that reading goes in the first
  // release made 7 days or more after this one's, when no share holds one.)
  const robot = ROBOT_KINDS.includes(document.kind) && typeof document.file === 'string'
    ? robotDocument({ doc: document.id, kind: document.kind, name: document.name, ...(DOMParser ? { DOMParser } : {}),
      read: bundledRobotFiles(manifest, read, path => path.split('/').map(encodeURIComponent).join('/')) })
    : null;

  // ---- resources: what a renderer's loaders read (a mesh file, a robot's meshes) -------------------------
  /** The bundle's path a resource URL names: a path in the bundle, or one under the bundle's origin. */
  function pathOf(url) {
    const text = String(url);
    const resolved = new URL(text.startsWith(VIEW_BUNDLE_ORIGIN) ? text : `${VIEW_BUNDLE_ORIGIN}/${text.replace(/^\.?\//, '')}`);
    if (resolved.origin !== VIEW_BUNDLE_ORIGIN) throw missingFile(text);
    return decodeURIComponent(resolved.pathname.slice(1));
  }
  const provider = {
    cacheKey: url => `view-bundle:${document.id}:${document.version}:${pathOf(url)}`,
    readBytes: (url, options = {}) => read(pathOf(url), options).then(bytes => {
      if (options.maxBytes && bytes.byteLength > options.maxBytes) throw new Error('CAD resource exceeds its byte limit');
      return bytes;
    }),
    readJson: (url, options) => readJson(pathOf(url), options),
    async byteLength(url) { const listed = files[pathOf(url)]; return listed ? listed.bytes : null; },
    // A file a mesh names beside it (a GLB's external buffer) is the bundle's own, never another host's.
    resolveDependency(from, reference) {
      const base = new URL(`${VIEW_BUNDLE_ORIGIN}/${pathOf(from)}`);
      const resolved = new URL(String(reference), base);
      if (resolved.origin !== VIEW_BUNDLE_ORIGIN) throw new Error(`a model may load only a file beside it, not ${reference}`);
      return decodeURIComponent(resolved.pathname.slice(1));
    },
    // A worker is handed the bytes, its own copy: the bundle is no URL a worker could fetch.
    async workerTicket(url, options = {}) { return { kind: 'bytes', bytes: await provider.readBytes(url, options) }; },
  };
  const resources = scopeCadResources(provider, lifetime.signal);

  const catalog = Object.freeze({ entries: [entry], revision: document.version });
  const snapshot = Object.freeze({ entries: Object.freeze([entry]), revision: 1, hydrated: true, refreshing: false, error: '',
    engineGone: false, engineRefused: false, catalogRevision: document.version });
  const names = path => path === entry.file || path === document.id;
  const notHere = path => Object.assign(new Error(`File does not exist: ${path}`), { code: 'cad-file-missing' });
  const own = async (file, what) => {
    if (!names(file)) throw notHere(file);
    if (disposed) throw abortError();
    return what;
  };

  return {
    manifest,
    file: entry.file,
    resources,
    getSnapshot: () => snapshot,
    // The bundle is one document as it stood: nothing it holds changes, so there is nothing to hear.
    subscribe: () => () => {},
    refresh: async () => catalog,
    async resolveEntry(path) { return own(path, entry); },
    entryOf: path => (names(path) ? entry : null),
    ...(exports ? { exports } : {}),
    ...(kernelFile ? {
      async engineDocument(file) {
        await own(file, null);
        // The document as it was shared: read once (no `next`: nothing it holds changes).
        return { doc: document.id, kind: document.kind, name: stem, core: coreOf(), read: readFile };
      },
    } : {}),
    ...(earlierDrawing ? {
      async drawing(file, { signal } = {}) {
        await own(file, null);
        return readJson('drawing.json', { signal });
      },
    } : {}),
    ...(robot ? {
      async robotDocument(file) {
        await own(file, null);
        // The robot as it was shared or handed to the page: read once (no `next`: nothing it holds changes).
        return robot;
      },
    } : ROBOT_KINDS.includes(document.kind) ? {
      async robot(file, { signal } = {}) {
        await own(file, null);
        return readJson('structure.json', { signal });
      },
    } : {}),
    ...(kicad ? {
      async kicadDocument(file) {
        await own(file, null);
        // The document as it was shared or handed to the page: read once (no `next`: nothing it holds changes).
        return kicad;
      },
    } : {}),
    async plotPayload(file, { signal, sheet, index } = {}) {
      await own(file, null);
      if (kicad) return (await kicad.plot({ signal, sheet, index })).payload;
      if (document.kind === 'kicad_pcb') return readJson('plot.json', { signal });
      if (document.kind !== 'kicad_sch') throw new Error(`A view bundle of a ${document.kind} holds no plot.`);
      // A schematic a sheet at a time, as its page reads one: the hierarchy's index, held once, put back unless the
      // page leaves it out.
      if (typeof sheet !== 'string' || !sheet) throw new Error('A view bundle holds a schematic a sheet at a time: name the sheet.');
      const page = `sheets/${viewBundleSegment(sheet)}.json`;
      if (!Object.hasOwn(files, page)) throw Object.assign(new Error(`This schematic has no sheet ${sheet}.`), { status: 400 });
      const plot = await readJson(page, { signal });
      return index === false ? plot : { ...plot, schematic: await readJson('schematic.json', { signal }) };
    },
    createRenderSession() {
      if (disposed) throw new Error('This view bundle has been closed.');
      const controller = new AbortController();
      const releases = [retainGlbMeshWorker(), retainStlMeshWorker()];
      let done = false;
      const session = { resources, signal: controller.signal, dispose() {
        if (done) return;
        done = true;
        controller.abort();
        for (const release of releases) release();
        sessions.delete(session);
      } };
      sessions.add(session);
      return session;
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      lifetime.abort();
      for (const session of [...sessions]) session.dispose();
      exports?.dispose();
      core?.dispose();
      source.dispose?.();
    },
  };
}
