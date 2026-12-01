import { useI18n } from "@cad/ui/i18n";
import { useViewportTheme } from "../kit/look/useViewportTheme.js";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { cn } from "@cad/ui/utils";
import { drawAnnotationMarks } from "@cad/core/lib/drawing2d/marks.js";
import { planCamera } from "@cad/core/lib/drawing2d/planView.js";
import { appThemeColors } from "@cad/core/lib/appTheme.js";
import { screenToModel } from "@cad/core/lib/drawing2d/index.js";
import { boardPlanProjection, planToSheet } from "@cad/core/lib/plot2d/index.js";
import { drawSchematicOverlay } from "@cad/core/lib/schematic2d/schematicOverlay.js";
import { buildSchematicRefToken, canonicalSheetPath, parseSchematicRefSelector, splitSchematicRefSelectors } from "@cad/core/lib/schematicRefs.js";
import { useExportView } from "../../export/context.js";
import { useViewerHost } from "../../host/context.js";
import { useViewerMobile } from "../../file-viewer/responsive.js";
import { annotationAt, withGroups } from "../../annotation/geometry.js";
import { promptView } from "../../annotation/views.js";
import { backgroundGroup } from "../kit/shell/DisplaySettings.jsx";
import { useControlUsage } from "../../usage/controls.js";
import FlatViewFrame, { flatViewTools } from "../kit/shell/FlatViewFrame.jsx";
import { useFlatHandover, useFlatTools } from "../kit/shell/useFlatView.js";
import { readFileView, writeFileView } from "../kit/shell/fileView.js";
import { exitIsolateEntry, menuEntry, menuGroups, pickGroup, referenceGroup, zoomGroup } from "../kit/shell/viewMenu.js";
import AnnotationOverlay from "../kit/tools/annotate/AnnotationOverlay.jsx";
import { plotAnnotationDocument, plotAnnotationSurface } from "../kit/tools/annotate/plotAnnotation.js";
import { measureSelectHandlers } from "../kit/tools/measure/measureSelection.js";
import { filterBadge } from "../kit/tools/select/selectFilter.js";
import { useMeasureOverlay } from "../kit/tools/measure/useMeasureOverlay.js";
import { readIsolation, useIsolation } from "../kit/tools/select/useIsolation.js";
import { useSceneSelection } from "../kit/tools/select/useSceneSelection.js";
import { useFlatBoxSelect } from "../kit/tools/select/useBoxSelectGesture.js";
import { takeFlatBox } from "../kit/tools/select/boxTake.js";
import { groupChips } from "../kit/tools/select/groupChips.js";
import { TOUCH_HIT_PX } from "../kit/viewport/dom.js";
import { readFlatView } from "../kit/viewport/flatView.js";
import { usePlotView } from "../kit/viewport/usePlotView.js";
import { useWorkspaceDocument } from "../workspace/useWorkspaceDocument.js";
import { useDocument } from "../workspace/useDocument.js";
import { documentAlert } from "../kit/status/loadAlerts.js";
import SchematicSection, { useSchematicTrees } from "./SchematicSection.jsx";
import SchematicSelectFilter from "./SchematicSelectFilter.jsx";
import SheetsSection from "./SheetsSection.jsx";
import { useSchematicDescribe, useSchematicInspect, useSchematicReferences, useSchematicTip } from "./schematicReferences.jsx";
import { createSchematicScene } from "./schematicScene.js";
import { SCHEMATIC_NO_CAMERA, SCHEMATIC_NO_DISPLAY, SCHEMATIC_SELECT_KINDS, SCHEMATIC_TOOL, SCHEMATIC_TOOL_MODES, readSchematicFilter } from "./tools.js";
import { adoptSchematic, schematicReader, useSchematicSheet } from "./schematicReader.js";

/**
 * A KiCad schematic, a sheet at a time, as the picture drawn from its files, on a canvas, head on, as a
 * board is: the board's flat view (`kit/viewport/usePlotView.js`, `kit/shell/FlatViewFrame.jsx`), its
 * pan, zoom and fit, Select (a click the most specific thing under the pointer its filter ticks —
 * `SchematicSelectFilter.jsx` — a pin, a junction or a no-connect, a label, a wire, a symbol or a sheet
 * symbol; Shift adds, a finger's tap too; a plain drag the box between its ends, every viewer's, taking what it touches),
 * Annotate and Measure (to
 * pins' and wires' ends, junctions and labels, in millimetres), Quick Edit's references (`#R1`, `#R1.2`,
 * `#net:/MID`, `#wire:<uuid>`, `#sheet:/Load/`) and its document's Export (KiCad's PDF, SVGs, netlist and BOM). The
 * payload is the page's KiCad reader's, from the document's files, a sheet at a time (`schematicReader.js`, through
 * `useDocument`); nothing here parses KiCad's files.
 *
 * It follows the viewport's Background (not the app's theme), live: KiCad's light paper and dark ink on Light, a dark
 * sheet and light ink of the same hues on Dark (`plot2d/theme.js`'s `schematicColors`: a switch redraws, it reads nothing
 * again), on the canvas's neutral grey of the same scheme round the sheet. No drawing sheet (KiCad's frame and title block) is
 * drawn, as a board draws none. Its panel (`kit/shell/FlatPanel.jsx`) is the Parts and the Nets
 * (`SchematicSection.jsx`, a board's list rules, the picked part's or net's pins under them) and, for a
 * schematic of more than one sheet, the Hierarchy (`SheetsSection.jsx`, KiCad's Hierarchy
 * Navigator: a press shows that sheet, the way back up from one entered); a double-click on a sheet
 * symbol enters its sheet, and a right-click opens the view's menu (every view's, `kit/shell/viewMenu.js`:
 * the reference, Select, Isolate and a pin's net, Show sheet on a sheet symbol, Up one sheet over bare
 * paper, and the framing). Each sheet keeps its view with the file: going back to one, or reopening the file, finds it where it was left.
 * Ink and measurements are the sheet's they were made on: showing another sheet lets them go. A schematic's one view setting is its Background (its Display card's one row): it has no layers, and its colours are the Background's.
 * A selected net is lit across the sheet shown, the rest stepped back, as KiCad's net highlight.
 */

const SAVE_DELAY_MS = 180;
const SCHEMATIC_SURFACE = Object.freeze({ "data-schematic-surface": "" });
// The file's slices: the sheet shown and what is isolated, kept across rebuilds.
const SLICES = Object.freeze({ schematic: "1", isolated: "1" });
const SCHEMATIC_LIVE = Object.freeze({ commands: Object.freeze(["select", "clearSelection"]), declined: Object.freeze({}) });
const NO_SELECTION = Object.freeze({ hovered: [], selected: [] });
// Round the sheet, the canvas: the content area every view draws on (`--canvas`, `lib/appTheme.js`).
const surroundOf = scheme => appThemeColors(scheme).canvas;
const PICK_PX = 6;
const pickPx = pointerType => (pointerType === "touch" ? TOUCH_HIT_PX : PICK_PX);
/** Each sheet's view as the file kept it (`kit/viewport/flatView.js`'s record): a sheet's path to its view; a sheet at the fit is not kept. */
function readSheetViews(raw) {
  const views = raw?.views;
  if (!views || typeof views !== "object" || Array.isArray(views)) return [];
  return Object.entries(views).map(([path, view]) => [canonicalSheetPath(path), readFlatView(view)]).filter(([, view]) => view);
}
const sheetViewsRecord = views => Object.fromEntries([...views].filter(([, view]) => view).map(([path, view]) => [path, { ...view }]));
const readSheet = raw => (typeof raw?.sheet === "string" && raw.sheet ? canonicalSheetPath(raw.sheet) : "/");

function SchematicSurface({ view, data }) {
  const { t } = useI18n();
  const host = useViewerHost();
  const mobile = useViewerMobile();
  const workspace = useWorkspaceDocument({ view, data });
  // The viewport's theme (`kit/look/useViewportTheme.js`): the person's Background, whatever the app's light or dark.
  // The picture — its paper, its strokes, the marks over it — is drawn in its scheme; the chrome keeps the app's.
  const viewport = useViewportTheme(workspace.services.preferences, workspace.services.onPreferenceChange);
  // Its view settings, Display's card (`kit/shell/DisplaySettings.jsx`): a drawing's one, the viewport's Background.
  const usage = useControlUsage();
  const viewGroups = [backgroundGroup({ value: viewport.background, onChange: viewport.setBackground }, t, usage.used)];
  const colorScheme = viewport.scheme;

  // ---- the file's view: the sheet shown, its transform, what is isolated ----
  const [stored] = useState(() => readFileView(view.state, SLICES));
  const [restored] = useState(() => readFlatView(stored.camera));
  const [sheet, setSheet] = useState(() => readSheet(stored.renderer.schematic));
  const file = workspace.entry?.file || view.file.path;
  // The schematic on screen, plotted in the page from its document's files (`schematicReader.js`) and followed as they
  // change (`useDocument`): a later version is read behind the sheet shown, with the sheet shown then, and one no longer
  // there has the host reopen it, once. Each other sheet is read from the same document as it is shown; one whose file
  // moved since has the document opened and read again (`adoptSchematic`).
  const wantedRef = useRef(sheet);
  wantedRef.current = sheet;
  const kicadPlotter = data.services.kicadPlotter ?? null;
  const read = useMemo(() => schematicReader(kicadPlotter, () => wantedRef.current), [kicadPlotter]);
  const load = useDocument({ documents: workspace.client.documents, file, read, adopt: adoptSchematic, opening: null, onGone: workspace.reopen });
  const shownRead = useSchematicSheet(load, canonicalSheetPath(sheet || "/"));
  const { index } = shownRead;
  const plot = shownRead.page?.plot ?? null;
  const page = shownRead.page?.page ?? null;
  const shownSheet = shownRead.page?.sheet ?? null;
  // With a sheet on screen, a failure to read the files again, or another sheet, leaves that sheet to use.
  const shown = Boolean(plot);
  const loading = !shown && (load.busy || shownRead.pending);
  const updating = shown && (load.updating || shownRead.pending);
  // A sheet that would not plot is the schematic on screen lacking a part: said beside the sheet shown (`partial`).
  const unread = shownRead.failure ? { sheet: shownRead.target, name: index?.sheetName(shownRead.target) || shownRead.target,
    reason: String(shownRead.failure?.message || shownRead.failure) } : null;
  // The schematic's own words for an opening that failed and for a failure said over the sheet on screen.
  const words = useMemo(() => ({ opening: t("schematic.text.couldn_t_open_the_schematic"),
    kept: message => t("schematic.text.message_the_existing_schematic_remains_visible", { message }) }), [t]);
  const alert = useMemo(() => documentAlert(load, { name: workspace.modelKey || file, t, catalogError: workspace.catalogError, words,
    partial: unread ? { title: t("schematic.text.couldn_t_read_the_sheet"),
      message: words.kept(t("schematic.text.sheet_could_not_be_read", { sheet: unread.name, reason: unread.reason })),
      details: `File: ${workspace.modelKey || file}\nSheet: ${unread.sheet}\nOperation: plotting\n${unread.reason}` } : null }),
  [load, unread?.sheet, unread?.name, unread?.reason, workspace.catalogError, workspace.modelKey, file, t, words]);
  // Export writes the schematic as its files are at the version on screen, the document's own jobs (KiCad's files of
  // it); a document with none (a share's, the files in hand) offers none.
  const exportView = useMemo(() => shown && load.document?.exports && !host.environment.compact ? {
    doc: load.document.id, revision: load.version, file: view.file.path, name: view.file.name, exports: load.document.exports
  } : null, [shown, load.document, load.version, host.environment.compact, view.file.path, view.file.name]);
  useExportView(exportView);
  const canonicalPick = useCallback(id => index?.resolve(id)?.selector, [index]);
  const [restoredIsolation] = useState(() => readIsolation(stored.renderer.isolated?.selectors));
  const isolation = useIsolation({ index, restored: restoredIsolation, canonical: canonicalPick });
  const saved = useRef({ camera: restored, sheet, isolated: restoredIsolation });
  // Each sheet's view, kept with the file: going back to a sheet, or reopening the file, finds it
  // where it was left (null: the fit). The file's camera is the one on screen, on the sheet it reopens on.
  const sheetViews = useRef(null);
  if (!sheetViews.current) sheetViews.current = new Map([...readSheetViews(stored.renderer.schematic), [sheet, restored]]);
  const storedRef = useRef("");
  const saveTimer = useRef(0);
  const stateChangeRef = useRef(view.onStateChange);
  stateChangeRef.current = view.onStateChange;
  const save = useCallback(change => {
    saved.current = { ...saved.current, ...change };
    const { camera, sheet: path, isolated } = saved.current;
    const record = writeFileView({ camera, renderer: { schematic: { sheet: path, views: sheetViewsRecord(sheetViews.current) }, isolated: { selectors: [...isolated] } }, signatures: SLICES });
    const serialized = JSON.stringify(record);
    if (serialized === storedRef.current) return;
    storedRef.current = serialized;
    window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(() => stateChangeRef.current?.(record), SAVE_DELAY_MS);
  }, []);
  const lastSheet = useRef(null);
  const rememberView = useCallback(moved => {
    const camera = readFlatView(moved);
    sheetViews.current.set(lastSheet.current ?? sheet, camera);
    save({ camera });
  }, [save, sheet]);
  useEffect(() => { storedRef.current = JSON.stringify(writeFileView({ camera: restored, renderer: { schematic: { sheet, views: sheetViewsRecord(sheetViews.current) }, isolated: { selectors: [...restoredIsolation] } }, signatures: SLICES })); }, []);
  useEffect(() => { if (shownSheet) save({ sheet: shownSheet }); }, [shownSheet, save]);
  useEffect(() => { save({ isolated: isolation.isolated }); }, [isolation.isolated, save]);
  useEffect(() => () => window.clearTimeout(saveTimer.current), []);

  // ---- tools: measurements are the sheet's (`file` keys Measure's session) ----
  const tools = useFlatTools({ toolModes: SCHEMATIC_TOOL_MODES, file: `${file}#sheet:${shownSheet || ""}`, revision: workspace.resource.revision, ready: Boolean(page) });
  const { toolMode, selectTool, annotating, measuring, annotation, measure } = tools;
  const [filter, setFilter] = useState(SCHEMATIC_SELECT_KINDS);
  const changeFilter = useCallback(next => { setFilter(readSchematicFilter(next)); selectTool(SCHEMATIC_TOOL.SELECT); }, [selectTool]);
  // The sheet as KiCad draws it: no page edge, in the theme (`usePlotView`'s `colorScheme`).
  const drawView = null;

  const indexRef = useRef(index);
  indexRef.current = index;
  const pageRef = useRef(page);
  pageRef.current = page;
  const sheetRef = useRef(null);
  sheetRef.current = plot?.layout.sheets[0] ?? null;
  const filterRef = useRef(filter);
  filterRef.current = filter;
  const schemeRef = useRef(colorScheme);
  schemeRef.current = colorScheme;
  const isolationRef = useRef(isolation);
  isolationRef.current = isolation;
  const annotationRef = useRef(annotation);
  annotationRef.current = annotation;
  const toolRef = useRef(toolMode);
  toolRef.current = toolMode;
  const measureRef = useRef(measure);
  measureRef.current = measure;
  const viewRef = useRef(null);

  const highlightRef = useRef(NO_SELECTION);
  const hoveredInkRef = useRef([]);
  const paintRef = useRef(() => {});
  const requestPaint = useCallback(() => paintRef.current(), []);
  const scene = useMemo(() => (index ? createSchematicScene(index, { t, onHighlight: ink => { highlightRef.current = ink; } }) : null), [index, t]);
  const selection = useSceneSelection({ scene, requestRender: requestPaint });
  const selectionRef = useRef(selection);
  selectionRef.current = selection;
  const describe = useSchematicDescribe(index);
  const { references, chips: pickChips } = useSchematicReferences({ scene, selection, resource: workspace.resource, describe });
  // A block picked whole (its row menu's Select all parts) is one chip, not a chip a part.
  const trees = useSchematicTrees(index);
  const chips = useMemo(() => groupChips({ selected: selection.selected, chips: pickChips, resource: workspace.resource, select: selection.select,
    groups: [...(trees?.parts.nodesById.values() || [])].filter(node => node.picks?.length > 1).sort((a, b) => b.picks.length - a.picks.length)
      .map(node => ({ id: node.id, label: node.label, picks: node.picks })),
    label: group => t("chip.blockParts", { name: group.label, count: group.picks.length }) }), [selection.selected, selection.select, pickChips, workspace.resource, trees, t]);
  const overlay = useCallback((ctx, { transform, pixelRatio, width, height }) => {
    const drawn = pageRef.current, sheetLayout = sheetRef.current;
    if (!drawn || !sheetLayout) return;
    const entries = list => list.flatMap(resolved => drawn.itemsOf(resolved));
    const { hovered, selected } = highlightRef.current;
    // A net in focus, or what is isolated, steps the rest of the sheet back.
    drawSchematicOverlay(ctx, sheetLayout, { transform, pixelRatio, width, height, appearance: schemeRef.current,
      isolated: entries(isolationRef.current.resolved), hovered: entries(hovered.slice(0, 1)), selected: entries(selected),
      dim: selected.some(item => item.kind === "net") });
    const session = annotationRef.current;
    drawAnnotationMarks(ctx, session.items, { transform, pixelRatio, selected: session.selected, hovered: hoveredInkRef.current });
  }, []);

  const annotationSurface = useMemo(() => plotAnnotationSurface({
    transform: () => viewRef.current?.transformRef.current || null,
    mirrorX: () => null,
    canvas: () => viewRef.current?.canvasRef.current || null
  }), []);
  const measureRuntimeRef = useRef(null);
  if (!measureRuntimeRef.current) {
    measureRuntimeRef.current = {
      get camera() {
        const current = viewRef.current, size = current?.sizeRef.current;
        return current && size ? boardPlanProjection(current.transformRef.current, size.width, size.height, null) : null;
      },
      renderer: { get domElement() { return viewRef.current?.canvasRef.current || null; } }
    };
  }

  // ---- showing a sheet: from the Hierarchy, a double-click, a pick on another sheet ----
  // What a press asked to see on a sheet not yet shown: framed once that sheet is drawn.
  const pendingFrame = useRef(null);
  const showSheet = useCallback((path, frameSelectors = null) => {
    pendingFrame.current = frameSelectors;
    setSheet(canonicalSheetPath(path));
  }, []);
  useEffect(() => {
    if (!shownSheet || !page) return;
    const previous = lastSheet.current;
    lastSheet.current = shownSheet;
    if (previous === null) return;
    if (previous !== shownSheet) {
      // Ink is the sheet's it was drawn on.
      if (annotationRef.current.hasAnnotation) annotationRef.current.forget();
      selectionRef.current.hover("");
    }
    const wanted = pendingFrame.current;
    pendingFrame.current = null;
    if (wanted && frameOnPage(wanted)) return;
    if (previous === shownSheet) return;
    const left = sheetViews.current.get(shownSheet);
    if (left) viewRef.current?.setView(left);
    else viewRef.current?.fit();
  }, [shownSheet, page]);
  /** Frame what `selectors` name on the sheet shown; false when none of it is drawn here. */
  function frameOnPage(selectors) {
    const drawn = pageRef.current, schematic = indexRef.current;
    if (!drawn || !schematic) return false;
    const boxes = selectors.map(id => drawn.extent(schematic.resolve(id))).filter(Boolean);
    if (!boxes.length) return false;
    const [x0, y0, x1, y1] = [Math.min(...boxes.map(b => b[0])), Math.min(...boxes.map(b => b[1])), Math.max(...boxes.map(b => b[2])), Math.max(...boxes.map(b => b[3]))];
    viewRef.current?.frame([x0, -y1, x1, -y0]);
    return true;
  }
  /** What a press in a list picked, shown: the sheet shown if it is there, else the first sheet it is on, at that sheet's view. */
  const showSelectors = useCallback(selectors => {
    const drawn = pageRef.current, schematic = indexRef.current;
    if (!schematic) return;
    if (drawn && selectors.some(id => drawn.extent(schematic.resolve(id)))) return;
    const onSheet = selectors.map(id => schematic.resolve(id)?.sheets?.[0]).find(Boolean);
    if (onSheet && onSheet !== drawn?.path) showSheet(onSheet);
  }, [showSheet]);
  /** What a double-click in a list picked, framed: here, or on the first sheet it is on. */
  const frameSelectors = useCallback(selectors => {
    if (frameOnPage(selectors)) return;
    const schematic = indexRef.current;
    const onSheet = selectors.map(id => schematic?.resolve(id)?.sheets?.[0]).find(Boolean);
    if (onSheet && onSheet !== pageRef.current?.path) showSheet(onSheet, selectors);
  }, [showSheet]);

  // What a press under Select would pick, which the frame names in its hover tip (`describeSchematicPick`'s
  // name, and a pin's net or a part's value).
  const [hovered, setHovered] = useState("");
  // ---- pointer -------------------------------------------------------------
  const [overPick, setOverPick] = useState(false);
  const measureHoverRef = useRef(null);
  const measureAnchorRef = useRef(null);
  useEffect(() => { if (!measuring) { measureHoverRef.current = null; measureAnchorRef.current = null; } }, [measuring]);
  useEffect(() => { if (!measure.state?.draft?.anchor) measureAnchorRef.current = null; }, [measure.state]);
  const handlers = useMemo(() => {
    const atPoint = (point, pointerType) => {
      const transform = viewRef.current?.transformRef.current;
      return transform ? { page: planToSheet(screenToModel(transform, point.x, point.y), null), reach: pickPx(pointerType) / transform.scale } : null;
    };
    const snapPick = (point, pointerType) => {
      const at = atPoint(point, pointerType), drawn = pageRef.current;
      if (!at || !drawn) return null;
      const snap = drawn.snap(at.page, { tolerance: at.reach });
      const [x, y] = snap ? snap.point : at.page;
      return { point: [x, y, 0], snapKind: snap ? snap.kind : "free", units: { unit: "mm", perWorld: 1 } };
    };
    const pickAt = (point, pointerType) => {
      const at = atPoint(point, pointerType), drawn = pageRef.current, kinds = filterRef.current;
      return at && drawn && kinds.length ? drawn.pick(at.page, { kinds, tolerance: at.reach }) : null;
    };
    const inkUnder = (point, pointerType) => (annotationRef.current.items.length
      ? annotationAt(point, annotationSurface.onScreen(annotationRef.current.items), pickPx(pointerType))[0]?.id || null : null);
    const measured = clear => measureSelectHandlers(measureRef.current, () => measureRuntimeRef.current, clear);
    const pointer = event => ({ clientX: event.clientX, clientY: event.clientY, pointerType: event.pointerType, shiftKey: event.shiftKey });
    // What a press under Select lands on, front to back as every view picks: a measurement, then the ink, then the
    // sheet's own. `adds`: the press adds it, or takes it out where it is picked: with Shift, or a finger's on something
    // (a finger has no Shift; its tap on nothing is a plain one, and clears).
    const pressed = (point, event) => {
      const measurement = measured(() => {}).under(pointer(event));
      const ink = measurement ? null : inkUnder(point, event.pointerType);
      const hit = measurement || ink ? null : pickAt(point, event.pointerType);
      return { measurement, ink, hit, adds: event.shiftKey || (event.pointerType === "touch" && Boolean(measurement || ink || hit)) };
    };
    const tap = (point, event) => {
      if (!pageRef.current) return;
      const tool = toolRef.current;
      if (tool === SCHEMATIC_TOOL.MEASURE) {
        const pick = snapPick(point, event.pointerType);
        if (!pick) return;
        const anchor = measureAnchorRef.current;
        if (anchor && anchor.point[0] === pick.point[0] && anchor.point[1] === pick.point[1]) return;
        if (!anchor) { measureAnchorRef.current = pick; measureHoverRef.current = pick; } else measureAnchorRef.current = null;
        measureRef.current.onPick(pick);
        return;
      }
      if (tool !== SCHEMATIC_TOOL.SELECT) return;
      const { ink, hit, adds } = pressed(point, event);
      const session = annotationRef.current;
      if (measured(() => selectionRef.current.clear()).press({ ...pointer(event), shiftKey: adds })) {
        if (!adds && session.selected.length) session.select([]);
        return;
      }
      if (ink) {
        const picked = adds ? (session.selected.includes(ink) ? session.selected.filter(id => id !== ink) : [...session.selected, ink]) : [ink];
        if (!adds) selectionRef.current.clear();
        session.select(withGroups(picked, session.items));
        return;
      }
      if (!adds && session.selected.length) session.select([]);
      selectionRef.current.pick(hit ? { id: hit.selector } : null, { multiSelect: adds });
      if (hit && !adds) measureRef.current.select([]);
    };
    // What a tap under Select would take out of the selection, by name (null: nothing): what it lands on, where the
    // press lets it go (the one thing picked pressed again, or a picked one with Shift or a finger). The flat canvas
    // holds such a tap for the double-click window (`useFlatCanvasView`'s `takesAway`).
    const takesAway = (point, event) => {
      if (toolRef.current !== SCHEMATIC_TOOL.SELECT || !pageRef.current) return null;
      const { measurement, ink, hit, adds } = pressed(point, event);
      if (measurement) return adds && measureRef.current.selected.includes(measurement) ? `measurement:${measurement}` : null;
      if (ink) return adds && annotationRef.current.selected.includes(ink) ? `ink:${ink}` : null;
      return hit && selectionRef.current.takesAway({ id: hit.selector }, { multiSelect: adds }) ? `pick:${hit.selector}` : null;
    };
    // A double-click on a sheet symbol, under Select, enters its sheet; anywhere else it fits.
    const doubleTap = (point, event) => {
      if (toolRef.current !== SCHEMATIC_TOOL.SELECT) return false;
      const at = atPoint(point, event?.pointerType), child = at ? pageRef.current?.sheetAt(at.page, at.reach) : null;
      if (!child) return false;
      selectionRef.current.clear();
      showSheet(child);
      return true;
    };
    const hover = (point, event) => {
      const tool = toolRef.current;
      if (tool === SCHEMATIC_TOOL.MEASURE) {
        const pick = point && pageRef.current ? snapPick(point, event?.pointerType) : null;
        measureHoverRef.current = pick || measureAnchorRef.current;
        measureRef.current.onHoverPoint(pick);
        return;
      }
      let over = false, inkIds = [], hit = null;
      if (tool === SCHEMATIC_TOOL.SELECT && point && pageRef.current) {
        const onMeasurement = measured(() => {}).hover(pointer(event));
        const ink = onMeasurement ? null : inkUnder(point, event.pointerType);
        inkIds = ink ? withGroups([ink], annotationRef.current.items) : [];
        hit = onMeasurement || ink ? null : pickAt(point, event.pointerType);
        over = onMeasurement || Boolean(ink) || Boolean(hit);
      } else if (measureRef.current.hovered) measureRef.current.hover("");
      if (inkIds.join() !== hoveredInkRef.current.join()) { hoveredInkRef.current = inkIds; requestPaint(); }
      selectionRef.current.hover(hit ? hit.selector : "");
      setHovered(hit && point ? hit.selector : "");
      setOverPick(current => (current === over ? current : over));
    };
    // Select's box (every view's, `useFlatBoxSelect`), as the filter takes it: what it touches, even in
    // part, KiCad's crossing selection; with the ink and the measurements it takes (`takeFlatBox`; Shift
    // at its release adds).
    const box = (drawnBox) => {
      const drawn = pageRef.current;
      if (toolRef.current !== SCHEMATIC_TOOL.SELECT || !drawn) return;
      const a = atPoint({ x: drawnBox.local.left, y: drawnBox.local.top }, "mouse")?.page, b = atPoint({ x: drawnBox.local.right, y: drawnBox.local.bottom }, "mouse")?.page;
      if (!a || !b) return;
      const bounds = [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
      const session = annotationRef.current;
      takeFlatBox(drawnBox, { annotation: session, inks: session.items.length ? annotationSurface.onScreen(session.items) : [],
        measure: measured(() => {}), selection: selectionRef.current, picked: filterRef.current.length ? drawn.pickBox(bounds, { kinds: filterRef.current }) : [] });
    };
    // The sheet symbol under a pane point, for the menu's Show sheet.
    const sheetUnder = (point, pointerType) => {
      const at = atPoint(point, pointerType);
      return at ? pageRef.current?.sheetAt(at.page, at.reach) || null : null;
    };
    return { tap, takesAway, hover, box, doubleTap, pickAt, sheetUnder };
  }, [annotationSurface, requestPaint, showSheet]);

  const plotView = usePlotView({
    plot, restored, colorScheme, surround: surroundOf, noun: "schematic", onViewMoved: rememberView, drawView, overlay,
    onTap: handlers.tap, takesAway: handlers.takesAway, onHover: handlers.hover, onDoubleTap: handlers.doubleTap
  });
  viewRef.current = plotView;
  useFlatBoxSelect(plotView, { enabled: toolMode === SCHEMATIC_TOOL.SELECT && Boolean(page), onBox: handlers.box });
  paintRef.current = plotView.requestPaint;
  const { canvasRef, capture, containerRef, dragging, fit, thumbnail } = plotView;
  useEffect(() => { requestPaint(); }, [annotation.items, annotation.selected, isolation.resolved, colorScheme, page, requestPaint]);
  useEffect(() => { handlers.hover(null, null); }, [toolMode, handlers]);

  // The view on screen as its ink is kept with: the plan view's camera, the pane's shape, and the sheet shown, on the
  // whole drawing sheet the viewer shows (`border`: its frame and zone labels with the title block).
  const currentView = useCallback(() => {
    const current = viewRef.current, size = current?.sizeRef.current;
    const camera = current && size ? planCamera(current.transformRef.current, size.width, size.height) : null;
    const seen = camera ? promptView({ camera, width: size.width, height: size.height }) : null;
    return seen ? { ...seen, display: { sheet: pageRef.current?.path || "/", border: true } } : null;
  }, []);

  const measureCanvasRef = useRef(null);
  useMeasureOverlay({
    measureCanvasRef, measureState: measure.state, activeMeasurementId: measure.activeId,
    selectedMeasurementIds: measure.selected, hoveredMeasurementId: measure.hovered, measureHoverRef,
    measureModeActive: measuring, runtimeRef: measureRuntimeRef, mountRef: containerRef, preview: false, viewerReadyTick: 0
  });

  const ready = shown && !loading && !updating && !alert;

  // A selection that names something on another sheet shows the first sheet it is on.
  const showSelected = useCallback(named => {
    const schematic = indexRef.current;
    const first = named.map(selector => schematic?.resolve(selector)).find(Boolean);
    if (!first || first.sheets.includes(pageRef.current?.path)) { frameOnPage(named); return; }
    if (first.sheets[0]) showSheet(first.sheets[0], named);
  }, [showSheet]);

  const selectRequest = workspace.commands.selectReference ?? null;
  const selectKey = selectRequest?.key ?? null;
  const handledSelect = useRef(null);
  const { acknowledgeCommand } = workspace;
  useEffect(() => {
    if (selectKey === null || handledSelect.current === selectKey) return;
    const named = splitSchematicRefSelectors(selectRequest?.selector).map(selector => parseSchematicRefSelector(selector)?.canonical).filter(Boolean);
    if (index && named.length) {
      selectionRef.current.clear();
      const found = named.filter(selector => index.resolve(selector));
      for (const selector of found) selectionRef.current.select(selector, { multiSelect: true });
      if (found.length) showSelected(found);
    } else if (loading) return;
    handledSelect.current = selectKey;
    acknowledgeCommand?.("selectReference", selectKey);
  }, [selectKey, selectRequest, index, loading, acknowledgeCommand, showSelected]);

  // ---- Quick Edit, the keys and the live command surface ------------------------
  const nameReference = useCallback(reference => {
    const id = reference?.resource?.path === workspace.resource?.path && reference.target?.kind === "cad-selector" ? reference.target.selectors[0] : "";
    const described = id ? scene?.describePart(id) : null;
    return described ? { name: described.name, kind: described.glyph } : "";
  }, [workspace.resource?.path, scene]);
  const path = workspace.resource?.kind === "workspace-file" ? workspace.resource.path : "";
  const copySelection = () => {
    const selected = selectionRef.current.selected;
    if (!selected.length || !path) return false;
    void Promise.resolve(host.clipboard.writeText(buildSchematicRefToken({ path, selectors: selected })))
      .catch(error => handover.reportActionError(error instanceof Error ? error.message : String(error)));
    return true;
  };
  const selectList = request => {
    const raw = Array.isArray(request) ? request : Array.isArray(request?.selectors) ? request.selectors : [request?.selector ?? request];
    const list = raw.flatMap(selector => splitSchematicRefSelectors(selector));
    const unknown = list.filter(selector => !parseSchematicRefSelector(selector) || !index?.resolve(selector));
    if (!index || unknown.length) {
      throw new Error(`Not in this schematic: ${unknown.join(", ") || list.join(", ")}. Select schematic references such as #U3, #U3.7, #net:VBUS, `
        + "#sheet:/Power/ or #wire:<uuid> (#bus:, #label:, #junction:, #no_connect:, #bus_entry:, #symbol:).");
    }
    selectionRef.current.clear();
    const canonical = list.map(selector => parseSchematicRefSelector(selector).canonical);
    for (const selector of canonical) selectionRef.current.select(selector, { multiSelect: true });
    showSelected(canonical);
  };
  const runtime = {
    readState: () => ({
      resource: { ...workspace.resource }, revision: String(workspace.resource.revision || ""),
      loading: loading || updating, selection: references, camera: null, display: {},
      schematicDisplay: { sheet: pageRef.current?.path || "/", border: true }
    }),
    setCamera() { throw new Error(SCHEMATIC_NO_CAMERA); },
    resetCamera() { fit(); },
    setDisplaySettings() { throw new Error(SCHEMATIC_NO_DISPLAY); },
    select: selectList,
    clearSelection() { selectionRef.current.clear(); },
    capture,
    thumbnail
  };
  // A Quick Edit of a schematic carries no snapshot packet (`quickEditPrompt.js`): cad draws no still of a schematic;
  // its note, file and references say what the person picked.
  const handover = useFlatHandover({
    view, data, workspace, file, shown, ready, alert, tools, selection, references, chips, nameReference,
    capture, currentView, annotationDocument: plotAnnotationDocument, runtime, live: SCHEMATIC_LIVE,
    copySelection: index ? copySelection : null, fit, captureFailed: t("alert.captureDrawingFailed")
  });

  // ---- the menu: a secondary tap on the sheet, under Select (`kit/shell/viewMenu.js`'s groups) ----
  // Over something Select would pick: its reference (with what is picked already), Select or
  // Deselect, Isolate for a part or a net and its net for a pin or a wire, Show sheet on a sheet
  // symbol, then the framing. Over bare paper: Exit isolate, Up one sheet in a sheet entered, the framing.
  const contextMenuItems = index && toolMode === SCHEMATIC_TOOL.SELECT ? press => {
    const canvas = canvasRef.current;
    if (!canvas) return null;
    const rect = canvas.getBoundingClientRect();
    const point = { x: press.clientX - rect.left, y: press.clientY - rect.top };
    const hit = handlers.pickAt(point, "mouse"), child = handlers.sheetUnder(point, "mouse");
    const now = selectionRef.current, isolated = isolation.isolated;
    const zoom = zoomGroup({ t, onZoomFit: fit, onZoomSelection: () => frameSelectors(selectionRef.current.selected), selectionAvailable: now.selected.length > 0 });
    const enter = child ? [menuEntry("show-sheet", t("schematic.text.show_sheet", { name: index.sheetName(child) }),
      { onSelect: () => { selectionRef.current.clear(); showSheet(child); } })] : [];
    if (!hit) {
      const parts = String(shownSheet || "/").split("/").filter(Boolean);
      const parent = parts.length ? canonicalSheetPath(parts.slice(0, -1).join("/")) : "";
      return menuGroups([exitIsolateEntry({ isolatedCount: isolated.length, onExitIsolates: isolation.clear, t })], enter,
        parent ? [menuEntry("parent-sheet", t("menu.parentSheet"), { onSelect: () => showSheet(parent) })] : [], zoom);
    }
    const id = hit.selector, selected = now.selected.includes(id), resolved = index.resolve(id);
    const copyText = path ? buildSchematicRefToken({ path, selectors: [...new Set([...now.selected, id])] }) : "";
    const ownNet = resolved && resolved.kind !== "net" ? String(resolved.net || "") : "";
    const netId = ownNet ? index.resolve(`#net:${ownNet}`)?.selector || "" : "";
    const isolatable = resolved?.kind === "part" || resolved?.kind === "net";
    return menuGroups(
      referenceGroup({ copyText, onCopy: () => { void Promise.resolve(host.clipboard.writeText(copyText)).catch(() => {}); }, t }),
      pickGroup({ selected, onSelect: () => now.select(id, { multiSelect: selected }), t,
        isolated: isolatable ? isolated.includes(id) : null, onIsolate: () => isolation.toggle(id), isolatedCount: isolated.length, onExitIsolates: isolation.clear }),
      [...(netId ? [menuEntry("isolate-net", isolated.includes(netId) ? t("tree.exitIsolateNamed", { name: ownNet }) : t("tree.isolateNamed", { name: ownNet }),
        { onSelect: () => isolation.toggle(netId) })] : []), ...enter],
      zoom);
  } : null;

  // ---- the frame ---------------------------------------------------------------
  const failed = Boolean(alert) && !shown;
  const compact = Boolean(view.appearance?.compact);
  const chromeHidden = loading || failed;
  const selectMenu = <SchematicSelectFilter value={filter} onChange={changeFilter} disabled={!shown} />;
  const { strip, row } = flatViewTools(tools, { colorScheme, shown, selectMenu, selectBadge: filterBadge(filter, SCHEMATIC_SELECT_KINDS), t });
  const toolRow = row;
  // The panel (`kit/shell/FlatPanel.jsx`): the Parts, the Nets, then, for more than one sheet, the
  // Hierarchy; under them, what is picked in detail.
  // A list row's Copy Reference: what it names, with what is selected, as one reference into the file.
  const copyReferences = ids => { void Promise.resolve(host.clipboard.writeText(buildSchematicRefToken({ path, selectors: ids }))).catch(() => {}); };
  const takeSelect = useCallback(() => selectTool(SCHEMATIC_TOOL.SELECT), [selectTool]);
  const list = id => <SchematicSection index={index} trees={trees} list={id} selection={selection} isolated={isolation.isolated}
    onIsolate={isolation.toggle} onCopyReference={path ? copyReferences : null} onShow={showSelectors} onFrame={frameSelectors} onSelect={takeSelect} />;
  const tip = useSchematicTip(index);
  const inspect = useSchematicInspect({ index, describe, tip, hovered });
  // Parts from the first frame, the schematic still loading (its rows arrive with it); Nets and Hierarchy after it.
  const panel = index || loading ? { kind: "schematic", label: t("schematic.text.schematic_panel"), searchLabel: t("schematic.text.search_schematic"),
    tabs: !index ? [{ id: "parts", label: t("board.text.parts"), searchLast: true, content: null }] : [
      { id: "parts", label: t("board.text.parts"), searchLast: true, content: list("parts") },
      { id: "nets", label: t("board.text.nets"), searchLast: true, content: list("nets") },
      ...(index.order.length > 1 ? [{ id: "hierarchy", label: t("schematic.text.hierarchy"), content: <SheetsSection index={index} shown={shownSheet}
        onShow={showSheet} onHover={selector => selection.hover(selector)} /> }] : [])
    ] } : null;
  const cursor = measuring ? "cursor-crosshair" : overPick && !dragging ? "cursor-pointer" : "cursor-default";

  // The strip's zoom, and the zoom's keys (`useFlatHandover`'s `zoomKeys`).
  const zoom = { ...plotView.zoom, zoomToSelection: () => frameSelectors(selectionRef.current.selected), selectionAvailable: selection.selected.length > 0 };
  handover.zoomKeys.current = zoom;
  return (
    <FlatViewFrame surface={SCHEMATIC_SURFACE} viewport={viewport} containerRef={containerRef} busy={loading || updating}
      file={file} mobile={mobile} compact={compact} chromeHidden={chromeHidden} failed={failed} loading={loading} loadingLabel={t("schematic.text.reading_schematic")}
      loadingProgress={load.progress} updating={updating} updateStatus={{ pending: true, label: t("schematic.text.updating_schematic") }} tools={index ? strip : []}
      toolRow={index ? toolRow : null} viewGroups={viewGroups} panel={panel} panelControl={handover.panelControl} toolStack={handover.toolStack} onToolStackChange={handover.changeToolStack} notice={view.notice}
      quickEdit={index ? handover.quickEdit : null} alert={alert} cardAlert={handover.cardAlert} alertDismissal={handover.alertDismissal}
      shown={shown} onReload={view.reload} canvasRef={canvasRef} contextMenuItems={contextMenuItems}
      zoom={zoom} inspect={inspect}>
      <canvas ref={canvasRef} aria-label={t("schematic.text.schematic_file", { file: view.file.name, sheet: shownSheet && index ? index.sheetName(shownSheet) : "" })}
        role="img" data-schematic-tool={toolMode} data-schematic-sheet={shownSheet || ""}
        className={cn("absolute inset-0 block touch-none select-none", cursor)} />
      <canvas ref={measureCanvasRef} className="pointer-events-none absolute inset-0 z-[1] h-full w-full" aria-hidden="true" data-scene-measure="" />
      {annotating && shown && index ? <AnnotationOverlay annotation={annotation} surface={annotationSurface} viewOf={currentView} /> : null}
    </FlatViewFrame>
  );
}

// How many a collection holds, a Map's or an array's.

export default function SchematicRenderer(props) {
  const { data, ...view } = props;
  return <SchematicSurface key={JSON.stringify([view.source.id, view.file.path])} view={view} data={data} />;
}

