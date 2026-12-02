// A robot description (a URDF; an SRDF, on the URDF it plans for) read from the document it is (`CadDocument`, whatever
// its backend: a local engine's, a share's, files in hand): its descriptions by `document.read(name)`, resolved in the
// page (`robotDescription.js`: the articulation to play, the visuals to draw, the facts a person reads back), the names
// it holds resolved with what the document says beside its files (`facts`: an SRDF's `urdf`, each ROS package's folder
// in `packages`, the file each absolute reference names in `references`, each file there that no page reads in
// `unsent`, each file a share left out in `leftOut`), and every mesh its visuals name read by its name among the
// document's files (`meshDocument.js`), into the once-built part list its scene is made from (`robotParts.js`, then
// `robotScene.js`). No React and no DOM: the viewer's robot renderer and the parity page's headless stage both read a
// robot through this, so they draw the same robot and fail on the same missing mesh.
//
// A robot is ONE document whose version moves when any of its files does: read again with what it was before
// (`previous`), only what moved is read again -- its resolution where a description it read moved (or the files listed
// changed), and each mesh file whose own version moved -- and the rest is reused.

import { readMeshFile, readMeshPrimitive } from "../render/meshDocument.js";
import { locateRobotPayload, resolveRobotDescription, robotFileSet } from "./robotDescription.js";
import { buildRobotParts } from "./robotParts.js";

const DEFAULT_MESH_CONCURRENCY = 6;
/** The key a primitive the page meshed is named by in a robot it resolved: this and the sha256 of its GLB. */
export const ROBOT_PRIMITIVE = "robot-primitive:";

const isAbort = error => error?.name === "AbortError" || error?.code === 20;

/** Every distinct mesh the payload's visuals name, by its key (its file's name, or a primitive's), with its format. */
export function robotMeshKeys(robot) {
  const formats = new Map();
  for (const visual of Array.isArray(robot?.visuals) ? robot.visuals : []) {
    const key = String(visual?.mesh?.url || "").trim();
    if (key && !formats.has(key)) formats.set(key, String(visual?.mesh?.format || "glb").trim().toLowerCase());
  }
  return formats;
}

/** The first visual that names `key`, as its description wrote it: `Link “base” mesh “meshes/base.stl”`.
 * A link's facts list its drawn visuals in the payload's order, so the n-th visual of a link
 * has the n-th facts, and with them the filename as written. */
function meshNamedBy(robot, key) {
  const facts = new Map((Array.isArray(robot?.links) ? robot.links : []).map(link => [link?.name, Array.isArray(link?.visuals) ? link.visuals : []]));
  const seen = new Map();
  for (const visual of Array.isArray(robot?.visuals) ? robot.visuals : []) {
    const index = seen.get(visual?.link) ?? 0;
    seen.set(visual?.link, index + 1);
    if (String(visual?.mesh?.url || "").trim() === key) {
      return `Link “${visual.link}” mesh “${facts.get(visual.link)?.[index]?.filename || visual.label || key}”`;
    }
  }
  return `Mesh ${key}`;
}

/** A mesh's failure, saying which link's mesh it is. Cancellation and a file that moved (`code`) pass through as they came. */
function meshFailure(error, robot, key, signal) {
  if (signal?.aborted || isAbort(error)) return error;
  return Object.assign(new Error(`${meshNamedBy(robot, key)}: ${error?.message || error}`, { cause: error }),
    { status: error?.status, code: error?.code });
}

/**
 * Whether `resolution`, made of `previousDocument` (each description it read, `inputs`, among the files listed, `names`),
 * holds for `document`: the same files listed, and none it read at another version.
 */
function stillResolved(resolution, previousDocument, document) {
  if (!resolution || !previousDocument || resolution.names !== namesOf(document)) return false;
  const was = new Map(previousDocument.files.map(file => [file.name, file.version]));
  const now = new Map(document.files.map(file => [file.name, file.version]));
  return resolution.inputs.every(name => was.get(name) === now.get(name));
}
const namesOf = document => document.files.map(file => file.name).sort().join("\n");

/**
 * What `document` describes, resolved in the page: `{ robot, primitives, inputs, names }` -- the payload (each visual's
 * mesh named by its key: its file's name among the document's files, or `robot-primitive:<sha256>` for a primitive the
 * page meshed), the primitives' GLBs by their digests, and what it was resolved from (the name of each description it
 * read, and the names listed). `previous`, a resolution of `previousDocument` (the document as it was read before), is
 * answered as it is where nothing it was resolved from moved. A description the resolver refuses is refused with its
 * `RobotReadError`, its `version` the document's.
 * @param {import("../../client/types.js").CadDocument} document
 * @param {{ previous?: object | null, previousDocument?: import("../../client/types.js").CadDocument | null, signal?: AbortSignal,
 *   DOMParser?: any }} [options]
 */
export async function resolveRobotDocument(document, { previous = null, previousDocument = null, signal, DOMParser } = {}) {
  if (stillResolved(previous, previousDocument, document)) return previous;
  const listed = new Map(document.files.map(file => [file.name, file.version]));
  const own = document.files[0]?.name || document.name;
  const facts = document.facts && typeof document.facts === "object" ? document.facts : {};
  const inputs = new Set();
  // A file there that no page reads (an engine's `unsent`: an .obj) is there all the same, so the resolver says why it
  // draws none rather than that it is missing.
  const unsent = Array.isArray(facts.unsent) ? facts.unsent.filter(name => typeof name === "string") : [];
  const set = robotFileSet({
    read: (name) => {
      if (!listed.has(name)) return null;
      inputs.add(name);
      return document.read(name, { signal });
    },
    names: [...listed.keys(), ...unsent],
    packages: facts.packages && typeof facts.packages === "object" ? facts.packages : null,
    references: facts.references && typeof facts.references === "object" ? facts.references : null,
    leftOut: Array.isArray(facts.leftOut) ? facts.leftOut : null,
    ...(DOMParser ? { DOMParser } : {}),
  });
  let resolved;
  try {
    resolved = await resolveRobotDescription(set, own, typeof facts.urdf === "string" && facts.urdf ? { urdf: facts.urdf } : {});
  } catch (error) {
    // A refusal names the version it is of: a view waits past it, for the next.
    if (error && typeof error === "object" && !("version" in error)) error.version = document.version;
    throw error;
  }
  signal?.throwIfAborted();
  const robot = locateRobotPayload(resolved.payload, { fileUrl: name => name, objectUrl: digest => `${ROBOT_PRIMITIVE}${digest}` });
  return { robot, primitives: resolved.primitives, inputs: [...inputs], names: namesOf(document) };
}

/**
 * The robot `document` describes, resolved (`resolveRobotDocument`) and its meshes read: `{ robot, parts, components,
 * resolution, meshes }` -- the payload, its part list, what it was resolved from and each mesh's decode. A later read of
 * the document is handed it back as `previous`, with the document it was read from (`previousDocument`), and reuses
 * what no change touched: its resolution where no description it read moved (nor the files listed), and each mesh
 * whose file (and the files beside a GLB) did not. The reads stop between files when `signal` does. A mesh that
 * cannot be read fails the robot, its error naming the link and the mesh as the description wrote it (a robot drawn
 * without one of its links is a plausible wrong picture). `onMeshes(done, total)` counts the meshes as they are read.
 * @param {import("../../client/types.js").CadDocument} document
 * @param {{ previous?: object | null, previousDocument?: import("../../client/types.js").CadDocument | null, signal?: AbortSignal,
 *   concurrency?: number, onMeshes?: (done: number, total: number) => void, DOMParser?: any }} [options]
 */
export async function loadRobotDocument(document, { previous = null, previousDocument = null, signal, concurrency = DEFAULT_MESH_CONCURRENCY,
  onMeshes, DOMParser } = {}) {
  const resolution = await resolveRobotDocument(document, { previous: previous?.resolution || null, previousDocument, signal, DOMParser });
  const { robot } = resolution;
  const keys = [...robotMeshKeys(robot)];
  const meshes = new Map();
  let next = 0;
  let done = 0;
  onMeshes?.(0, keys.length);
  await Promise.all(Array.from({ length: Math.min(Math.max(1, concurrency), keys.length) }, async () => {
    while (next < keys.length) {
      const [key, format] = keys[next];
      next += 1;
      signal?.throwIfAborted();
      try {
        const primitive = key.startsWith(ROBOT_PRIMITIVE) ? key.slice(ROBOT_PRIMITIVE.length) : null;
        if (primitive !== null) {
          const bytes = resolution.primitives.get(primitive);
          if (!bytes) throw new Error(`This robot holds no primitive ${primitive}: open it again.`);
          meshes.set(key, await readMeshPrimitive(primitive, bytes));
        } else {
          meshes.set(key, await readMeshFile(document, key, format, { signal, previous: previous?.meshes?.get(key) || null, previousDocument }));
        }
      } catch (error) {
        throw meshFailure(error, robot, key, signal);
      }
      done += 1;
      onMeshes?.(done, keys.length);
    }
  }));
  signal?.throwIfAborted();
  const { parts, components } = buildRobotParts(robot, new Map([...meshes].map(([key, decode]) => [key, decode.meshData])));
  return { robot, parts, components, resolution, meshes };
}
