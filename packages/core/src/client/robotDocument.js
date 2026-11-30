// A robot description as every host serves it (`CadRobotDocument`): the files the page reads (`read`: the description,
// an SRDF's URDF and every mesh file a visual names, each by its path among the robot's files, with what the page
// needs beside them to find each one its description names, and the version they are together), and, where the files
// can change (an engine's), the wait for the next (`next`). The page resolves the robot from those files itself:
// `resolve` hands them to the page's resolver (`lib/urdf/robotDescription.js`), which makes the payload the robot's
// view plays and draws, each mesh file named by the URL its host answers for it and each primitive the resolver meshed
// by `robot-primitive:<sha256>`, which `robotResources` answers from the page's memory. No host is asked for a robot.
//
// The hosts give the files two ways, each its own module's: an engine by its routes (`client.js`: the robot's listing,
// `<api>/project`, and each file, `<api>/source?name=`), a view bundle by its `files/` (`bundle.js`: a share's, or one
// made in the page from files in hand, `localFiles.js`). A mesh file is read when its view draws it, by its URL, not
// when the robot is resolved: the resolver reads the descriptions, and knows the meshes are there by the listing.

import { locateRobotPayload, resolveRobotDescription, robotFileSet } from '../lib/urdf/robotDescription.js';
import { ROBOT_PRIMITIVE } from '../lib/urdf/loadRobot.js';

/** The kinds a page resolves from their files: a URDF, an SRDF. */
export const ROBOT_KINDS = Object.freeze(['urdf', 'srdf']);
/** A bundle's folder of a robot's files, by their paths among them. */
export const ROBOT_FILES = 'files/';

/**
 * The files of a robot, as a host reads them (`read`'s answer).
 * @typedef {{ path: string, version: string, names: string[], unsent?: string[], urdf?: string | null, packages?: Record<string, string>,
 *   references?: Record<string, string>, leftOut?: { name: string, reason: string, said?: string }[],
 *   bytes(name: string, options?: { signal?: AbortSignal }): Promise<Uint8Array | ArrayBuffer | null>,
 *   url(name: string): string }} RobotFiles
 */

/**
 * A robot document over `read` (its files and their version, `RobotFiles`) and, where they can change, `next` (the
 * engine's version wait). `DOMParser`: the XML reader, by default the page's.
 * @param {{ doc: string, kind: string, name?: string, read: (options?: { signal?: AbortSignal }) => Promise<RobotFiles>,
 *   next?: import('./types.js').CadEngineDocument['next'], DOMParser?: any }} options
 * @returns {import('./types.js').CadRobotDocument}
 */
export function robotDocument({ doc, kind, name = '', read, next, DOMParser }) {
  if (!ROBOT_KINDS.includes(kind)) throw new TypeError(`A robot document is a URDF or an SRDF, not a ${kind}.`);
  return {
    doc, kind, name, read,
    ...(typeof next === 'function' ? { next } : {}),
    async resolve({ signal } = {}) {
      const files = await read({ signal });
      const names = new Set(files.names);
      // A file there that its host sends none of (an engine's `unsent`: an .obj) is there all the same, so the
      // resolver says why it draws none rather than that it is missing.
      const set = robotFileSet({
        read: file => (names.has(file) ? files.bytes(file, { signal }) : null), names: [...files.names, ...(files.unsent || [])],
        packages: files.packages || null, references: files.references || null, leftOut: files.leftOut || null,
        ...(DOMParser ? { DOMParser } : {}),
      });
      let resolved;
      try {
        resolved = await resolveRobotDescription(set, files.path, files.urdf ? { urdf: files.urdf } : {});
      } catch (error) {
        // A refusal names the version it is of: a view waits past it, for the next.
        if (error && typeof error === 'object' && !('version' in error)) error.version = files.version;
        throw error;
      }
      const robot = locateRobotPayload(resolved.payload, { fileUrl: file => files.url(file), objectUrl: digest => `${ROBOT_PRIMITIVE}${digest}` });
      return { robot, primitives: resolved.primitives, version: files.version };
    },
  };
}

/**
 * The files a view bundle holds of its robot (`manifest.document.file`, the description among them, and every file
 * under `files/`), each read through `read(path)` when it is asked for, by its path among the robot's files; the
 * manifest's document says the rest (`urdf`, `packages`, `references`, `leftOut`). `url`: a file's URL in the bundle.
 * @param {import('./types.js').ViewBundleManifest} manifest
 * @param {(path: string, options?: { signal?: AbortSignal }) => Promise<ArrayBuffer | Uint8Array>} read
 * @param {(path: string) => string} url
 * @returns {(options?: { signal?: AbortSignal }) => Promise<RobotFiles>}
 */
export function bundledRobotFiles(manifest, read, url) {
  const document = manifest.document;
  const file = document.file;
  if (typeof file !== 'string' || !file.startsWith(ROBOT_FILES) || !Object.hasOwn(manifest.files, file)) {
    throw new Error("This view bundle names no file of its robot's description.");
  }
  const inside = path => (typeof path === 'string' && path.startsWith(ROBOT_FILES) ? path.slice(ROBOT_FILES.length) : null);
  const files = {
    path: inside(file),
    version: document.version,
    names: Object.keys(manifest.files).map(inside).filter(Boolean).sort(),
    urdf: inside(document.urdf),
    packages: plain(document.packages),
    references: plain(document.references),
    leftOut: Array.isArray(document.leftOut) ? document.leftOut : [],
    bytes: (name, options) => read(`${ROBOT_FILES}${name}`, options),
    url: name => url(`${ROBOT_FILES}${name}`),
  };
  return async () => files;
}

/** A record of strings, or null for anything else. */
function plain(value) {
  return value && typeof value === 'object' && !Array.isArray(value)
    && Object.values(value).every(each => typeof each === 'string') ? value : null;
}
