import { loadRobotDocument } from "@cad/core/lib/urdf/loadRobot.js";
import { english } from "../../i18n/core.js";

// Link meshes are read and decoded off the main thread where a worker exists, so the cap only bounds the reads and the
// worker's queue; it is tied to cores because the worker still decodes serially.
const MESH_LOAD_CONCURRENCY = 8;

function meshConcurrency() {
  const cores = typeof navigator !== "undefined" ? Number(navigator.hardwareConcurrency) : 0;
  return Number.isFinite(cores) && cores > 0 ? Math.max(2, Math.min(MESH_LOAD_CONCURRENCY, cores)) : MESH_LOAD_CONCURRENCY;
}

/** What the page says of a robot description before its reader has said anything: its read (`Loading URDF`, `Loading SRDF`). */
export const robotOpening = file => Object.freeze({ phase: "read", label: `Loading ${String(file || "").split(".").pop().toUpperCase()}`,
  determinate: false });

// An SRDF holds planning semantics only; what is drawn is the URDF it is about, which the resolver pairs with it: the
// ONE `.urdf` in the same folder whose `<robot name>` matches. The resolver's refusal says what it looked for; this is
// the alert a person reads around it, in `t`'s language. The resolver's own sentence ends it as it said it.
const UNPAIRED_SRDF = /has no paired URDF|is ambiguous: \d+ \.urdf files|has no readable <robot name>/;
function unpairedSrdfAlertIn(file, error, t) {
  const detail = String(error?.message || "");
  const message = file.includes("/")
    ? t("alert.srdf.message", { folder: file.slice(0, file.lastIndexOf("/")), detail })
    : t("alert.srdf.messageHere", { detail });
  return { summary: t("alert.srdf.summary"), title: t("alert.srdf.title"), message: message.trim(), recovery: t("alert.srdf.recovery") };
}
/** The resolver's refusal of an SRDF it could not pair, which says itself (`alertIn`, `documentAlert`'s) around its sentence. */
function unpairedSrdf(file, error) {
  return Object.assign(new Error(`No URDF is paired with ${file || "this SRDF"}: ${String(error?.message || "")}`.trim(), { cause: error }),
    { version: error?.version, alert: unpairedSrdfAlertIn(file, error, english), alertIn: t => unpairedSrdfAlertIn(file, error, t) });
}

/**
 * The robot family's reader (`DocumentReader`, `../workspace/document.ts`): a URDF, or an SRDF on the URDF it plans for
 * (`CadDocument`, whatever its backend), resolved in the page from its files and every mesh its visuals name read by
 * its name among them (core's `loadRobotDocument`), into the once-built part list its scene is made from. A URDF and an
 * SRDF are one value: nothing after this asks which it was. With what was on screen (`previous`, and the document it was
 * read of, `previousDocuments`), only what moved is read again. Its progress is the meshes counted ("Loading meshes 3/13"), then "Building robot". `file`: the file as
 * the view names it, which an unpaired SRDF's alert says the folder of.
 * @param {{ file: string }} options
 * @returns {import("../workspace/document.js").DocumentReader<Awaited<ReturnType<typeof loadRobotDocument>>>}
 */
export function robotReader({ file }) {
  return async (document, { previous, previousDocuments, signal, onProgress }) => {
    let robot;
    try {
      // What was on screen, and the document it was read of: what no change touched is reused.
      robot = await loadRobotDocument(document, { previous: previous[0] || null, previousDocument: previousDocuments?.[0] || null, signal,
        concurrency: meshConcurrency(),
        onMeshes: (done, total) => { if (total) onProgress({ phase: "meshes", label: "Loading meshes", done, total, determinate: true }); } });
    } catch (error) {
      if (String(document.kind).toLowerCase() === "srdf" && UNPAIRED_SRDF.test(String(error?.message || ""))) throw unpairedSrdf(file, error);
      throw error;
    }
    onProgress({ phase: "view", label: "Building robot", determinate: false });
    return robot;
  };
}

// The robot each description was last drawn as, by the backend that reads it (a host's `documents`) and the file as the
// view names it, with the document it was read of: what a robot opened again is drawn of on its first render. The last
// `HELD` of a backend are kept (a robot holds its meshes' decodes).
const HELD = 4;
const drawnOf = new WeakMap();

/** `value`, read of `document`, is on screen for `file` (`useDocument`'s `adopt`): remembered for the file's next open. */
export function rememberRobot(documents, file, document, value) {
  if (!documents || typeof documents !== "object") return;
  let files = drawnOf.get(documents);
  if (!files) drawnOf.set(documents, files = new Map());
  files.delete(file);
  files.set(file, { document, value });
  while (files.size > HELD) files.delete(files.keys().next().value);
}

/**
 * What a robot opened again is drawn of at once (`useDocument`'s `initial`): the robot it was last drawn as and its
 * document, else null. The hook opens the document all the same, and reads it only where its version has moved, with
 * this robot as what it reuses.
 */
export function heldRobot(documents, file) {
  return (documents && typeof documents === "object" ? drawnOf.get(documents)?.get(file) : null) || null;
}
