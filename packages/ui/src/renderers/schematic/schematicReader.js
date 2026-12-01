/**
 * The schematic's reader (`DocumentReader`, `../workspace/document.ts`): a `.kicad_sch` (`CadDocument`, whatever its
 * backend: an engine's project listing, a share's files, the files in hand) plotted in the page by its KiCad reader
 * (`@cad/core`'s `lib/kicad/kicadDocument.js`: every sheet of the hierarchy and its `.kicad_pro`, in a Worker held to
 * a deadline) a sheet at a time. Nothing here parses KiCad's files.
 *
 * Its value is one version of the schematic: the hierarchy's index (every sheet, part, pin and net), read with the
 * sheet the view asks for then (`sheetOf`), and its pages, each laid out once and kept for that version, so going back
 * to one is instant. A sheet not yet read is read from the SAME document when it is shown (`readPage`, which
 * `useSchematicSheet` asks): showing a sheet never opens the document again. A new version of any of its files -- the
 * sheet's own, another sheet's, the project file's -- is a new value, read behind the one on screen: every page of a
 * hierarchy is drawn from all of its sheets (its instances' references, its nets), so a new version reads the index
 * and the sheet shown again, and each other sheet when it is shown; a file whose own version did not move is not read
 * again (its backend holds it).
 */
import { useEffect, useRef, useState } from "react";
import { DOCUMENT_MOVED } from "@cad/core/client";
import { plotKicadDocument } from "@cad/core/lib/kicad/kicadDocument.js";
import { layoutPlot } from "@cad/core/lib/plot2d/index.js";
import { createSchematicIndex, createSchematicPage } from "@cad/core/lib/schematic2d/schematicIndex.js";
import { canonicalSheetPath } from "@cad/core/lib/schematicRefs.js";

/**
 * @typedef {{ sheet: string, plot: { layout: object }, page: object | null }} SchematicPage  A sheet's page: its path,
 *   its plot laid out, and what its picks point at (null without the hierarchy's index).
 * @typedef {{ index: object | null, pages: Map<string, SchematicPage>,
 *   readPage(sheet: string, options?: { signal?: AbortSignal }): Promise<SchematicPage> }} SchematicValue
 */

/**
 * @param {{ plot(request: object, options?: { signal?: AbortSignal }): Promise<any> } | null} plotter  The page's KiCad
 *   reader, by default its one (a test's stand-in).
 * @param {() => string} sheetOf  The sheet the view asks for now (a sheet's path, `/` the root).
 * @returns {import("../workspace/document.js").DocumentReader<SchematicValue>}
 */
export function schematicReader(plotter = null, sheetOf = () => "/") {
  return async (document, { signal }) => {
    const wanted = canonicalSheetPath(sheetOf() || "/");
    const first = await plotKicadDocument(document, { plotter, signal, sheet: wanted });
    const index = first.schematic ? createSchematicIndex(first.schematic) : null;
    const pageOf = (sheet, payload) => {
      const layout = layoutPlot(payload);
      return Object.freeze({ sheet, plot: { layout }, page: index ? createSchematicPage(index, layout.sheets[0]) : null });
    };
    const pages = new Map();
    const readPage = async (sheet, { signal: stop } = {}) => {
      const held = pages.get(sheet);
      if (held) return held;
      const page = pageOf(sheet, await plotKicadDocument(document, { plotter, signal: stop, sheet, index: false }));
      if (!pages.has(sheet)) pages.set(sheet, page);
      return pages.get(sheet);
    };
    // A sheet the hierarchy does not hold (gone from it, a view's stale record) shows its root.
    const target = index && !index.sheets.has(wanted) ? index.root : wanted;
    if (target === wanted) pages.set(wanted, pageOf(wanted, first));
    else await readPage(target, { signal });
    return { index, pages, readPage };
  };
}

/**
 * The sheet on screen of a schematic's load (`useDocument`'s, with `schematicReader`): the sheet asked for
 * (`wanted`) once the index has it, else the root (`target`), its page once read -- the page shown before it meanwhile
 * (`pending`), and after it where it would not read (`failure`: said beside the sheet on screen). A sheet whose file
 * moved as it was read has the document read again (`load.retry`), at its version now.
 * @param {import("../workspace/document.js").DocumentLoad<SchematicValue>} load
 * @param {string} wanted
 * @returns {{ index: object | null, target: string, page: SchematicPage | null, pending: boolean, failure: unknown }}
 */
export function useSchematicSheet(load, wanted) {
  const value = load.value;
  const { retry } = load;
  const index = value?.index ?? null;
  const target = index && !index.sheets.has(wanted) ? index.root : wanted;
  const entry = value?.pages.get(target) ?? null;
  // The last page read, or the sheet that would not read: either draws again.
  const [read, setRead] = useState({ value: null, sheet: "", error: null });
  useEffect(() => {
    if (!value || value.pages.has(target)) return undefined;
    const controller = new AbortController();
    value.readPage(target, { signal: controller.signal })
      .then(() => { if (!controller.signal.aborted) setRead({ value, sheet: target, error: null }); })
      .catch((error) => {
        if (controller.signal.aborted || error?.name === "AbortError") return;
        if (error?.code === DOCUMENT_MOVED) { retry(); return; }
        setRead({ value, sheet: target, error });
      });
    return () => controller.abort();
  }, [value, target, retry]);
  const failure = read.value === value && read.sheet === target ? read.error : null;
  // Each page read is one object for as long as its version is kept: the view draws a new plot afresh.
  const shownBefore = useRef(null);
  if (entry) shownBefore.current = entry;
  return { index, target, page: entry || shownBefore.current, pending: Boolean(value) && !entry && !failure, failure };
}
