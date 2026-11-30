import { useEffect, useRef, useState } from "react";
import { english } from "../../i18n/core.js";
import { entryUrdfAssetHash } from "@cad/core/lib/entryAssets.js";
import { isAbortError, loadRenderRobot, peekRenderRobot } from "@cad/core/lib/renderAssetClient.js";
import { loadRobotMeshes, peekRobotMeshes, robotMeshUrls, robotModel, robotResources } from "@cad/core/lib/urdf/loadRobot.js";
import { useNextVersion } from "../kit/status/useNextVersion.js";

// Link meshes are fetched and parsed off the main thread where a worker exists, so the
// cap only bounds sockets and the worker's queue; it is tied to cores because the
// worker still parses serially.
const MESH_LOAD_CONCURRENCY = 8;
const KINDS = new Set(["urdf", "srdf"]);
const kindOf = entry => String(entry?.kind || "").trim().toLowerCase();

function meshConcurrency() {
  const cores = typeof navigator !== "undefined" ? Number(navigator.hardwareConcurrency) : 0;
  return Number.isFinite(cores) && cores > 0 ? Math.max(2, Math.min(MESH_LOAD_CONCURRENCY, cores)) : MESH_LOAD_CONCURRENCY;
}

// An SRDF holds planning semantics only; what is drawn is the URDF it is about, which
// the resolver pairs with it: the ONE `.urdf` in the same folder whose `<robot name>` matches.
// The resolver's refusal says what it looked for; this is the alert a person reads around it, in `t`'s
// language (`alertIn`; `alert` is English). The resolver's own sentence ends it as it said it.
function unpairedSrdfAlertIn(entry, error, t) {
  const file = String(entry?.file || "");
  const detail = String(error?.message || "");
  const message = file.includes("/")
    ? t("alert.srdf.message", { folder: file.slice(0, file.lastIndexOf("/")), detail })
    : t("alert.srdf.messageHere", { detail });
  return {
    summary: t("alert.srdf.summary"),
    title: t("alert.srdf.title"),
    message: message.trim(),
    recovery: t("alert.srdf.recovery")
  };
}
function unpairedSrdfAlert(entry, error) {
  const file = String(entry?.file || "");
  return Object.assign(new Error(`No URDF is paired with ${file || "this SRDF"}: ${String(error?.message || "")}`.trim(), { cause: error }),
    { alert: unpairedSrdfAlertIn(entry, error, english), alertIn: t => unpairedSrdfAlertIn(entry, error, t) });
}

const UNPAIRED_SRDF = /has no paired URDF|is ambiguous: \d+ \.urdf files|has no readable <robot name>/;

function robotOf(entry, robot, urls, meshes, version = "") {
  const revision = entryUrdfAssetHash(entry);
  return { file: String(entry?.file || ""), kind: kindOf(entry), revision: version ? `${revision}:${version}` : revision,
    ...robotModel(robot, urls, meshes) };
}

// The robots resolved in the page (`client.robotDocument`'s `resolve`), by file and catalog revision: the payload, the
// primitives it meshed and the version of the files it read, so a warm reopen is whole on the first render.
const RESOLVED_HELD = 16;
const resolved = new Map();
const resolvedKey = (entry) => `${String(entry?.file || "")}::${entryUrdfAssetHash(entry)}`;
function holdResolved(entry, found) {
  const key = resolvedKey(entry);
  resolved.delete(key);
  resolved.set(key, found);
  while (resolved.size > RESOLVED_HELD) resolved.delete(resolved.keys().next().value);
}

// A warm file (its robot and every mesh still decoded) is whole at once: one the page resolved, or the payload a
// host that resolves none answered (an earlier release's share).
function peekRobot(entry, resources) {
  if (!KINDS.has(kindOf(entry))) return null;
  const held = resolved.get(resolvedKey(entry));
  const robot = held?.robot || peekRenderRobot(String(entry?.file || ""), { revision: entryUrdfAssetHash(entry) });
  if (!robot) return null;
  const urls = robotMeshUrls(robot);
  const meshes = peekRobotMeshes(urls, { resources: held ? robotResources(resources, held.primitives) : resources });
  return meshes ? { robot: robotOf(entry, robot, urls, meshes, held?.version || ""), version: held?.version || "" } : null;
}

/**
 * A robot resolved in the page from its files (`client.robotDocument`: its description, an SRDF's URDF and every
 * mesh file it names, which the page's resolver makes the articulation to play, the visuals to draw and the facts a
 * person reads back of, `@cad/core`'s `robotDocument.js`), and every mesh its visuals name, as the once-built part
 * list a scene is made from. A host that resolves no robot (an earlier release's share) answers its payload
 * (`client.robot`). A URDF and an SRDF (its paired URDF, with the SRDF's semantics on it) are one payload: nothing
 * here asks which it was. The robot is published ONCE, complete: a half-drawn robot with the loading card gone
 * reads as a broken model, so the counted stage is the progress signal instead. A missing mesh fails the load. A
 * warm file is there on the first render; a new revision loads behind the robot on screen. Where the files can
 * change (an engine's), their next version is waited on (`useNextVersion`), so a mesh file's change, or the URDF
 * an SRDF draws, is the robot's too.
 *
 * @returns {{ robot: { file: string, kind: string, revision: string, robot: object, parts: object[],
 *   components: object[] } | null, busy: boolean, progress: object | null, error: unknown }}
 */
export function useRobotDocument({ entry, client, resources }) {
  const kind = kindOf(entry);
  const file = String(entry?.file || "");
  const revision = entryUrdfAssetHash(entry);
  const label = `Loading ${kind.toUpperCase()}`;
  const [state, setState] = useState(() => {
    const warm = peekRobot(entry, resources);
    return { robot: warm?.robot || null, busy: !warm, progress: warm ? null : { phase: "read", label, determinate: false }, error: null,
      file, source: null, version: warm?.version || "" };
  });
  // The robot's files' next version, where they can change: heard, the robot is resolved again.
  const heard = useNextVersion(state.file === file ? state.source : null, state.file === file ? state.version : "");
  const resourcesRef = useRef(resources);
  resourcesRef.current = resources;
  const clientRef = useRef(client);
  clientRef.current = client;
  const entryRef = useRef(entry);
  entryRef.current = entry;
  const loaded = `${revision}\u0000${heard}`;
  const loadedRef = useRef(state.robot ? `${revision}\u0000` : null);
  const sourceKnown = Boolean(state.source);

  useEffect(() => {
    // A warm robot is on screen: its source is read (no file of it), so its next version is waited on.
    if (loadedRef.current === loaded && (sourceKnown || typeof clientRef.current?.robotDocument !== "function")) return undefined;
    const warmOnly = loadedRef.current === loaded;
    const current = entryRef.current;
    const controller = new AbortController();
    const { signal } = controller;
    const publish = (next) => { if (!signal.aborted) setState(previous => ({ ...previous, ...next })); };
    let source = null;
    let tried = "";
    const fail = (error) => {
      if (signal.aborted || isAbortError(error)) return;
      loadedRef.current = null;
      // The version that would not resolve (the resolver's refusal names it), or whose meshes would not load, is
      // waited past: the next is read once it comes.
      publish({ busy: false, progress: null, error, file, source, version: error?.version || tried || heard || "" });
    };
    if (warmOnly) {
      Promise.resolve(clientRef.current.robotDocument(file, { signal }))
        .then((found) => { if (!signal.aborted) setState(previous => ({ ...previous, file, source: found })); }, () => {});
      return () => controller.abort();
    }
    publish({ busy: true, progress: { phase: "read", label, determinate: false }, error: null });
    (async () => {
      const warm = heard ? null : peekRobot(current, resourcesRef.current);
      if (warm && typeof clientRef.current?.robotDocument !== "function") return { ...warm, source: null };
      if (!KINDS.has(kind) || !file) throw new Error(`${kind.toUpperCase() || "robot"} entry has no file to resolve: ${current?.file || "(unknown)"}`);
      let robot, primitives = new Map(), version = "";
      try {
        if (typeof clientRef.current?.robotDocument === "function") {
          source = await clientRef.current.robotDocument(file, { signal });
          if (warm) return { ...warm, source };
          ({ robot, primitives, version } = await source.resolve({ signal }));
          tried = version;
          holdResolved(current, { robot, primitives, version });
        } else {
          robot = await loadRenderRobot(file, { client: clientRef.current, revision, signal });
        }
      } catch (error) {
        if (kind === "srdf" && UNPAIRED_SRDF.test(String(error?.message || ""))) throw Object.assign(unpairedSrdfAlert(current, error), { version: error?.version });
        // A description refused at the door with a sentence about the FILE (a validator's finding, a mesh the page
        // cannot draw, an earlier release's server's 400): that sentence is the diagnosis a person reads, as a mesh
        // that would not load is, not a request that failed.
        if (error?.failure?.kind === "http" && error.failure.status === 400) throw Object.assign(new Error(String(error.message || "")), { cause: error });
        throw error;
      }
      const meshResources = robotResources(resourcesRef.current, primitives);
      const urls = robotMeshUrls(robot);
      const counted = done => ({ progress: { phase: "meshes", label: "Loading meshes", done, total: urls.size, determinate: true } });
      if (urls.size) publish(counted(0));
      const meshes = await loadRobotMeshes(urls, { robot, resources: meshResources, signal, concurrency: meshConcurrency(),
        onMeshLoaded: done => publish(counted(done)) });
      signal.throwIfAborted();
      publish({ progress: { phase: "view", label: "Building robot", determinate: false } });
      return { robot: robotOf(current, robot, urls, meshes, version), version, source };
    })().then((found) => {
      if (signal.aborted) return;
      loadedRef.current = loaded;
      setState({ robot: found.robot, busy: false, progress: null, error: null, file, source: found.source, version: found.version });
    }, fail);
    return () => controller.abort();
  }, [kind, file, loaded, label, sourceKnown]);
  return state.file === file ? { robot: state.robot, busy: state.busy, progress: state.progress, error: state.error }
    : { robot: null, busy: true, progress: { phase: "read", label, determinate: false }, error: null };
}
