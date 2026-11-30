// A robot as the page resolved it (`lib/urdf/robotDescription.js`, through a host's `robotDocument`: the articulation
// to play and the visuals to draw) and every mesh those visuals name, loaded into the once-built part list its scene
// is made from (`robotParts.js`, then `robotScene.js`). No React and no DOM beyond fetch: the viewer's robot renderer
// (`useRobotDocument`, which adds its progress, its warm reopen and its abort) and the parity page's headless stage
// both load a robot through these, so they draw the same payload, fetch the same meshes and fail on the same missing
// one. A mesh file is read by the URL its host names it by, a primitive the page meshed from its memory
// (`robotResources`).

import { isAbortError } from "../renderAssetClient.js";
import { loadRenderMeshByUrl, peekRenderMeshByUrl } from "../render/meshLoaders.js";
import { buildRobotParts } from "./robotParts.js";

const DEFAULT_MESH_CONCURRENCY = 6;
/** The URL a primitive the page meshed is named by in a robot it resolved: this and the sha256 of its GLB. */
export const ROBOT_PRIMITIVE = 'robot-primitive:';

/** Every distinct mesh URL the payload's visuals name, with the decoder the payload says each takes. */
export function robotMeshUrls(robot) {
  const formats = new Map();
  for (const visual of Array.isArray(robot?.visuals) ? robot.visuals : []) {
    const url = String(visual?.mesh?.url || "").trim();
    if (url && !formats.has(url)) formats.set(url, String(visual?.mesh?.format || "glb").trim().toLowerCase());
  }
  return formats;
}

/** Every mesh already decoded, in `urls` order, or null when any one is not. */
export function peekRobotMeshes(urls, { resources } = {}) {
  const meshes = [...urls].map(([url, format]) => peekRenderMeshByUrl(url, { resources, fallback: format }));
  return meshes.every(Boolean) ? meshes : null;
}

/** The first visual that names `url`, as its description wrote it: `Link “base” mesh “meshes/base.stl”`.
 * A link's facts list its drawn visuals in the payload's order, so the n-th visual of a link
 * has the n-th facts, and with them the filename as written. */
function meshNamedBy(robot, url) {
  const facts = new Map((Array.isArray(robot?.links) ? robot.links : []).map(link => [link?.name, Array.isArray(link?.visuals) ? link.visuals : []]));
  const seen = new Map();
  for (const visual of Array.isArray(robot?.visuals) ? robot.visuals : []) {
    const index = seen.get(visual?.link) ?? 0;
    seen.set(visual?.link, index + 1);
    if (String(visual?.mesh?.url || "").trim() === url) {
      return `Link “${visual.link}” mesh “${facts.get(visual.link)?.[index]?.filename || visual.label || url}”`;
    }
  }
  return `Mesh ${url}`;
}

/** A mesh's failure, saying which link's mesh it is: the server's reason alone ("No file at …")
 * did not say which `<mesh>` to fix. Cancellation passes through as it came. */
function meshFailure(error, robot, url, signal) {
  if (signal?.aborted || isAbortError(error)) return error;
  return Object.assign(new Error(`${meshNamedBy(robot, url)}: ${error?.message || error}`, { cause: error }),
    { status: error?.status, url: error?.url || url, alert: error?.alert });
}

/**
 * Every mesh, in `urls` order. A mesh that fails to load fails the robot: a robot drawn
 * without one of its links is a plausible wrong picture, in the viewer and in a snapshot alike.
 * Its error names the link and the mesh as the description wrote it.
 *
 * @param {Map<string, string>} urls  `robotMeshUrls(robot)`.
 * @param {{ robot?: object, resources?: object, signal?: AbortSignal, concurrency?: number, onMeshLoaded?: (done: number) => void }} [options]
 */
export async function loadRobotMeshes(urls, { robot, resources, signal, concurrency = DEFAULT_MESH_CONCURRENCY, onMeshLoaded } = {}) {
  const entries = [...urls];
  const meshes = new Array(entries.length);
  let next = 0;
  let done = 0;
  await Promise.all(Array.from({ length: Math.min(Math.max(1, concurrency), entries.length) }, async () => {
    while (next < entries.length) {
      const index = next;
      next += 1;
      signal?.throwIfAborted();
      const [url, format] = entries[index];
      try {
        meshes[index] = await loadRenderMeshByUrl(url, { signal, resources, fallback: format });
      } catch (error) {
        throw meshFailure(error, robot, url, signal);
      }
      done += 1;
      onMeshLoaded?.(done);
    }
  }));
  return meshes;
}

/**
 * The robot a scene is built from: the payload and its part list (`buildRobotParts`).
 *
 * @param {object} robot  The payload.
 * @param {Map<string, string>} urls  `robotMeshUrls(robot)`.
 * @param {object[]} meshes  `loadRobotMeshes(urls)` or `peekRobotMeshes(urls)`.
 * @returns {{ robot: object, parts: object[], components: object[] }}
 */
export function robotModel(robot, urls, meshes) {
  return { robot, ...buildRobotParts(robot, new Map([...urls.keys()].map((url, index) => [url, meshes[index]]))) };
}

/**
 * Load a robot whole from the payload a host handed over: every mesh its visuals name.
 *
 * @param {{ robot: object, resources?: object, signal?: AbortSignal, concurrency?: number }} source
 */
export async function loadRobot({ robot, resources, signal, concurrency } = {}) {
  if (!robot || typeof robot !== "object" || !robot.articulation) {
    throw new Error("a robot is drawn from the payload cadgen resolved (resolved.robot): none was given");
  }
  const urls = robotMeshUrls(robot);
  return robotModel(robot, urls, await loadRobotMeshes(urls, { robot, resources, signal, concurrency }));
}

/**
 * `resources` answering a resolved robot's primitives too (`robot-primitive:<sha256>`, `primitives` their GLBs by
 * sha256) from the page's memory: every other URL is `resources`'s. A primitive is named by its bytes, so its
 * decoded mesh is one for every robot and every host.
 * @param {import('../../client/types.js').CadResourceProvider} resources
 * @param {Map<string, Uint8Array>} [primitives]
 * @returns {import('../../client/types.js').CadResourceProvider}
 */
export function robotResources(resources, primitives = new Map()) {
  const digestOf = url => (String(url).startsWith(ROBOT_PRIMITIVE) ? String(url).slice(ROBOT_PRIMITIVE.length) : null);
  const bytesOf = (url) => {
    const found = primitives.get(digestOf(url));
    if (!found) throw Object.assign(new Error(`This robot holds no primitive ${digestOf(url)}: open it again.`), { status: 404 });
    return found.slice().buffer;
  };
  const wrapped = Object.create(resources);
  return Object.assign(wrapped, {
    cacheKey: url => (digestOf(url) !== null ? String(url) : resources.cacheKey ? resources.cacheKey(url) : String(url)),
    async readBytes(url, options) { return digestOf(url) !== null ? bytesOf(url) : resources.readBytes(url, options); },
    async readJson(url, options) {
      return digestOf(url) !== null ? JSON.parse(new TextDecoder().decode(bytesOf(url))) : resources.readJson(url, options);
    },
    async byteLength(url, options) { return digestOf(url) !== null ? bytesOf(url).byteLength : resources.byteLength(url, options); },
    resolveDependency(source, reference) {
      if (digestOf(source) !== null) throw new Error(`a primitive names no file beside it, not ${reference}`);
      return resources.resolveDependency(source, reference);
    },
    async workerTicket(url, options) {
      return digestOf(url) !== null ? { kind: 'bytes', bytes: bytesOf(url) } : resources.workerTicket(url, options);
    },
  });
}
