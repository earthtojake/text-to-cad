import * as THREE from "three";
import { isDocumentId } from "@cad/core/lib/cadRefs.js";
import { perfEnabled } from "@cad/core/lib/viewer/perfMarks.js";
import { loadXbfDocument } from "@cad/core/lib/xbf/xbfDocument.js";
import { createXbfScene } from "@cad/core/lib/xbf/xbfScene.js";
import { OPENING } from "../workspace/useDocument.js";

/**
 * What the page says of a kernel document before its reader has said anything: a STEP's is its import's first stage,
 * the read (`kit/status/progressEvent.js`'s import frame); any other document's is a read.
 */
export const openingProgress = file => {
  const path = String(file || "").split(/[?#]/)[0];
  if (!/\.(step|stp)$/i.test(path)) return OPENING;
  return { kind: "import", stage: "read", job: path.split(/[\\/]/).pop(), outputs: [], detail: "", done: 0, total: null, elapsedMs: 0 };
};

/**
 * The kernel document's reader (`DocumentReader`, `../workspace/document.ts`): a `CadDocument` -- a model's `.xbf`,
 * an `.xbf`, a STEP, whatever its backend -- read in the page by the view core `core` (`loadXbfDocument`) and drawn as
 * one scene (`createXbfScene`, the builder a snapshot calls too). A new version is read with the one on screen as
 * `previous`, so only the parts the edit changed are meshed and every other keeps its buffer and the geometry built
 * over it. A preview is read with the document's parts and the preview's before it, and with the document's word on
 * its parameters (it has none of its own). Its value is `{ document, scene }`, released by `releaseXbf`.
 * @param {import("@cad/core/lib/xbf/viewCore.js").ViewCore} core
 * @returns {import("../workspace/document.js").DocumentReader<{ document: object, scene: object }>}
 */
export function xbfReader(core) {
  return async (document, { previous, signal, onProgress, nearMemory, preview = false }) => {
    const base = previous[0]?.document || null;
    let prior = base;
    let live;
    if (preview && base) {
      // Every part the document or the preview on screen holds is kept: a value moved back finds its parts.
      const parts = new Map(base.parts);
      for (const { document: held } of previous.slice(1)) for (const [key, part] of held.parts) if (!parts.has(key)) parts.set(key, part);
      prior = { structure: base.structure, parts };
      live = { parameters: base.structure.parameters || null };
    }
    const read = await loadXbfDocument(document, { core, previous: prior, signal, ...(live ? { live } : {}),
      onRead: ({ bytes }) => nearMemory(Boolean(core.nearBudget?.(bytes, document.kind === "step" ? "step" : "xbf"))),
      onProgress: ({ phase, done, total }) => {
        if (!prior && phase === "geometry") onProgress({ phase: "geometry", label: "Loading parts", done, total, determinate: true });
      },
    });
    if (signal.aborted) { read.release(); throw signal.reason; }
    return { document: read, scene: createXbfScene(THREE, read) };
  };
}

/** A kernel document's value let go: its scene first, then its document (parts a newer version kept stay held by it). */
export const releaseXbf = ({ scene, document }) => { scene.dispose(); document.release(); };

/**
 * What the page does as a kernel document goes on screen (`useDocument`'s `adopt`): a file's Recents row says how many
 * part occurrences it holds, of the bytes the page read (their version: the engine reads no file to count it; a
 * model's row is its run's); and the reader of the document failing later (a pick it trapped on) is said (`fail`),
 * until a Retry.
 * @param {{ client: object, file: string }} options
 */
export function adoptXbf({ client, file }) {
  return ({ document }, _cad, { fail }) => {
    if (!isDocumentId(file) && typeof client?.changeRecents === "function") {
      void client.changeRecents({ action: "count", path: file, parts: document.structure.instances.length, version: document.source.fileVersion })
        .catch(() => {});
    }
    return document.onCoreFailure?.(fail);
  };
}

/**
 * What the page did to show the document drawn now (a preview's while one is drawn), for a harness that asks
 * (`__cadgenPerf`, as it asks for the performance measures: the browser suite, a measurement), never otherwise: what it
 * read, meshed and took from the browser's cache, its tree's name, and the core that did it (its Workers, `memory()`).
 */
export function publishXbfLoad(drawn, { core, preview }) {
  if (!drawn || !perfEnabled()) return;
  const { document } = drawn;
  globalThis.__cadXbfLoad = preview ? { version: document.version, preview: true, ...document.load, core }
    : { version: document.version, name: document.structure.tree?.name ?? document.structure.name ?? "", ...document.load, core, ready: document.ready };
}
