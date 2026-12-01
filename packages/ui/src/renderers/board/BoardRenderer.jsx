import { useI18n } from "@cad/ui/i18n";
import { useControlUsage } from "../../usage/controls.js";
import { useViewportTheme } from "../kit/look/useViewportTheme.js";
import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BOARD_THICKNESS_MM } from "@cad/core/lib/board3d/boardFrame.js";
import { VIEWER_SCENE_SCALE } from "@cad/core/lib/viewer/sceneScale.js";
import { cn } from "@cad/ui/utils";
import { boardOverlayColors, drawBoardOverlay } from "@cad/core/lib/board2d/boardOverlay.js";
import { buildBoardRefToken, formatBoardRefSelector, parseBoardRefSelector, splitBoardRefSelectors } from "@cad/core/lib/boardRefs.js";
import { drawAnnotationMarks } from "@cad/core/lib/drawing2d/marks.js";
import { planCamera } from "@cad/core/lib/drawing2d/planView.js";
import { screenToModel } from "@cad/core/lib/drawing2d/index.js";
import {
  BOARD_DISPLAY_DEFAULTS, boardDisplayAirwires, boardDrawView, boardMirrorX, boardPalette, boardPlanProjection, marksInPlan, nextBoardOthers, planToSheet,
  selectBoardMode
} from "@cad/core/lib/plot2d/index.js";
import { useExportView } from "../../export/context.js";
import { useViewerHost } from "../../host/context.js";
import { useViewerMobile } from "../../file-viewer/responsive.js";
import { annotationAt, withGroups } from "../../annotation/geometry.js";
import { promptView } from "../../annotation/views.js";
import FlatViewFrame, { flatViewTools } from "../kit/shell/FlatViewFrame.jsx";
import { useFlatHandover, useFlatTools } from "../kit/shell/useFlatView.js";
import { useFlatPreview } from "../kit/shell/useFlatPreview.jsx";
import { readFileView, writeFileView } from "../kit/shell/fileView.js";
import { exitIsolateEntry, menuEntry, menuGroups, pickGroup, referenceGroup, zoomGroup } from "../kit/shell/viewMenu.js";
import AnnotationOverlay from "../kit/tools/annotate/AnnotationOverlay.jsx";
import { measureSelectHandlers } from "../kit/tools/measure/measureSelection.js";
import { filterBadge } from "../kit/tools/select/selectFilter.js";
import { BOARD_SELECT_KINDS } from "./boardPick.js";
import { useMeasureOverlay } from "../kit/tools/measure/useMeasureOverlay.js";
import { useSceneSelection } from "../kit/tools/select/useSceneSelection.js";
import { groupChips } from "../kit/tools/select/groupChips.js";
import { TOUCH_HIT_PX } from "../kit/viewport/dom.js";
import { readFlatView } from "../kit/viewport/flatView.js";
import { useWorkspaceDocument } from "../workspace/useWorkspaceDocument.js";
import { useDocument } from "../workspace/useDocument.js";
import { documentAlert } from "../kit/status/loadAlerts.js";
import { plotAnnotationDocument, plotAnnotationSurface } from "../kit/tools/annotate/plotAnnotation.js";
import { useBoardDescribe, useBoardInspect, useBoardReferences, useBoardTip } from "./boardReferences.jsx";
import { createBoardScene } from "./boardScene.js";
import { BOARD_FLIP_SHORTCUT, boardViewGroups, readBoardDisplay } from "./BoardDisplay.jsx";
import { shortcutOfEvent } from "../kit/tools/toolShortcuts.js";
import BoardSection, { useBoardTrees } from "./BoardSection.jsx";
import BoardSelectFilter from "./BoardSelectFilter.jsx";
import LayersSection from "./LayersSection.jsx";
import {
  BOARD_DEFAULT_FILTER, BOARD_NO_CAMERA, BOARD_NO_DISPLAY, BOARD_TOOL, BOARD_TOOL_MODES, boardPickKinds, boardWorkingLayer, readBoardFilter
} from "./tools.js";
import { boardReader } from "./boardReader.js";
import { readIsolation, useIsolation } from "../kit/tools/select/useIsolation.js";
import { useFlatBoxSelect } from "../kit/tools/select/useBoxSelectGesture.js";
import { takeFlatBox } from "../kit/tools/select/boxTake.js";
import { useBoardView } from "./useBoardView.js";

// The board's Preview, its own chunk, loaded as Preview is first entered (`BoardPreviewView.jsx`): a board never
// previewed loads no three.js.
const BoardPreviewView = lazy(() => import("./BoardPreviewView.jsx"));
const BoardPreview = props => <Suspense fallback={null}><BoardPreviewView {...props} /></Suspense>;

/**
 * A KiCad board as the picture drawn from its file, on a canvas, head on, as a drawing is: in
 * KiCad's colours, layer by layer, on the app's canvas, in the view's theme — KiCad's own on the
 * dark canvas, the same hues darkened to read on the light one (`plot2d/theme.js`), the overlay's
 * highlight and dim too (`board2d/boardOverlay.js`); a switch of theme draws it again here, from
 * the payload it holds (the payload is the page's KiCad reader's, `@cad/core`'s `lib/kicad`, run in its Worker on the
 * files the host hands it: geometry alone; nothing here parses KiCad's files).
 *
 * It is a flat view, composed exactly as a drawing's (`../dxf/DxfRenderer.jsx`), from the same
 * kit (`kit/shell/FlatViewFrame.jsx`, `useFlatView.js`): Select, as KiCad's — a click picks the most
 * specific thing under the pointer that its filter (KiCad's Selection Filter, `BoardSelectFilter.jsx`)
 * ticks, on a layer the Display draws (a pad, a via, a track, a text, a dimension, a graphic, a pour
 * or a rule area by its outline, then a part), Shift adds (a finger's tap too), and a click on nothing clears; a plain
 * drag draws a box (every viewer's, `kit/tools/select/useBoxSelectGesture.js`'s `useFlatBoxSelect`):
 * it takes what it touches, as the filter does, or naming its area on the view's working layer when it takes
 * nothing (`tools.js`); the rest are the 3D
 * views' drags (a right or middle drag, or a drag with Ctrl, Cmd or Shift, pans, as a trackpad's
 * two-finger scroll does; a mouse's wheel or a pinch zooms), a double-click fits, a right-click opens
 * the view's menu (every view's, `kit/shell/viewMenu.js`: the reference, Select, Isolate and the
 * copper's net, and the framing) — Annotate, which
 * draws on the board, and Measure, between points snapped to pad, via and hole centres, track ends
 * and outline corners, in millimetres. What is picked, drawn and measured is Quick Edit's, in board
 * references (`#R1`, `#R1.2`, `#net:VBUS`, `#track:<uuid>`, `#F.Cu@x10y5..x20y15`), with no snapshot packet: cad
 * draws no still of a board. Its panel
 * (`kit/shell/FlatPanel.jsx`) is a search over three tabs, the Parts (in their schematic blocks), the
 * Nets and the Layers (each layer's eye, a row's press for the active layer), and under them the
 * picked part's or net's pads (`BoardSection.jsx`'s detail); its view
 * settings are Display's card's (`BoardDisplay.jsx`'s `boardViewGroups`): Side (top or bottom; ⇧F), then Style (the
 * preset) and Background, and its Reset; the corner holds the zoom pill alone; the Layers tab has the
 * layers, the other layers, the pours and the opacities: one contract, the board's Display. A payload without its
 * index (an older server's) is the picture alone: no tools, no Parts or Nets, no Quick Edit. Everything it draws is
 * read from the board's project files: it asks a backend for nothing else.
 *
 * **Preview**, as every 3D file's (`kit/shell/useFlatPreview.jsx`, the frame's `usePreviewFrame.jsx`): its button
 * after Display, and while it is up the whole page Preview's — the board as it is made, lit, in a view of its own
 * (`BoardPreviewView.jsx`, a lazy chunk), under Preview's bar, with its settings (Orbit, Render's lighting, background
 * and floor; no Part colours: a board's colours are its picture's). It is an addition: the working view
 * stays mounted under it exactly as it was (its window, its Display, the tool in hand, what is picked,
 * isolated, measured and drawn), and comes back as Preview closes. Preview's settings and Orbit's speed are the
 * file's (`preview`, `playback` of its view).
 */

const SAVE_DELAY_MS = 180;
// What the frame says it draws: a board, on its theme's canvas.
const BOARD_SURFACE = Object.freeze({ "data-board-surface": "" });
// The file's slices: the board's Display and what is isolated, kept across rebuilds.
const SLICES = Object.freeze({ board: "1", isolated: "1" });
// What a board opened for the first time gets of what Display's card sets, its Reset's: the side and the preset of a
// Display with no record. Never the Background: the person's.
const BOARD_VIEW_DEFAULTS = Object.freeze({ side: BOARD_DISPLAY_DEFAULTS.side, style: BOARD_DISPLAY_DEFAULTS.mode });

const BOARD_LIVE = Object.freeze({ commands: Object.freeze(["select", "clearSelection"]), declined: Object.freeze({}) });
const NO_SELECTION = Object.freeze({ hovered: [], selected: [] });
// How near a pick must be, in CSS pixels: a cursor's, or a fingertip's (`TOUCH_HIT_PX`).
const PICK_PX = 6;
const pickPx = pointerType => (pointerType === "touch" ? TOUCH_HIT_PX : PICK_PX);
/** The board's Display as a view carries it, and a snapshot job reads it. */
const viewDisplay = display => ({ mode: display.mode, side: display.side, poured: display.poured, ...(display.layers ? { layers: [...display.layers] } : {}),
  ...(display.active ? { active: display.active } : {}), others: display.others, zones: display.zones, tracks: display.tracks });

function BoardSurface({ view, data }) {
  const { t } = useI18n();
  const host = useViewerHost();
  const mobile = useViewerMobile();
  const workspace = useWorkspaceDocument({ view, data });
  const controls = useControlUsage();
  const file = workspace.entry?.file || view.file.path;
  // The board on screen, plotted in the page from its project's files (`boardReader.js`) and followed as they change
  // (`useDocument`): a later version -- its own file's, its `.kicad_pro`'s -- is plotted behind it, and one no longer
  // there has the host reopen it, once.
  const kicadPlotter = data.services.kicadPlotter ?? null;
  const read = useMemo(() => boardReader(kicadPlotter), [kicadPlotter]);
  const load = useDocument({ documents: workspace.client.documents, file, read, opening: null, onGone: workspace.reopen });
  const plot = load.value;
  const index = plot?.index ?? null;
  const sheet = plot?.sheet ?? null;
  // A board drawn layer by layer can be seen from either side, with any of its layers: its Display.
  const layered = Array.isArray(sheet?.layers) && sheet.layers.length > 0;
  // With a board on screen, a failure to read its files again leaves that board to use.
  const shown = Boolean(plot);
  const loading = load.busy && !shown;
  // The board's own words for an opening that failed and for a failure said over the board on screen.
  const words = useMemo(() => ({ opening: t("board.text.couldn_t_open_the_board"),
    kept: message => t("board.text.message_the_existing_board_remains_visible", { message }) }), [t]);
  const alert = useMemo(() => documentAlert(load, { name: workspace.modelKey || file, t, catalogError: workspace.catalogError, words }),
    [load, workspace.catalogError, workspace.modelKey, file, t, words]);
  // Export writes the board as its files are at the version on screen, the document's own jobs (KiCad's files of it);
  // a document with none (a share's, the files in hand) offers none.
  const exportView = useMemo(() => shown && load.document?.exports && !host.environment.compact ? {
    doc: load.document.id, revision: load.version, file: view.file.path, name: view.file.name, exports: load.document.exports
  } : null, [shown, load.document, load.version, host.environment.compact, view.file.path, view.file.name]);
  useExportView(exportView);
  // The viewport's theme (`kit/look/useViewportTheme.js`): the person's Background, whatever the app's light or dark.
  // The picture — its paper, its strokes, the marks over it — is drawn in its scheme; the chrome keeps the app's.
  const viewport = useViewportTheme(workspace.services.preferences, workspace.services.onPreferenceChange);
  const colorScheme = viewport.scheme;
  // How thick the board is (its file's stack-up; KiCad's default where it names none): Preview's slab.
  const thickness = plot?.board?.thickness > 0 ? plot.board.thickness : BOARD_THICKNESS_MM;

  // ---- the file's view: the transform, the board's Display, what is isolated ----
  const [stored] = useState(() => readFileView(view.state, SLICES));
  // The flat canvas's view as it was left, with the pane it was framed in (`kit/viewport/flatView.js`).
  const [restored] = useState(() => readFlatView(stored.camera));
  const [display, setDisplay] = useState(() => readBoardDisplay(stored.renderer.board));
  const canonicalPick = useCallback(id => index?.resolve(id)?.selector, [index]);
  const [restoredIsolation] = useState(() => readIsolation(stored.renderer.isolated?.selectors));
  const isolation = useIsolation({ index, restored: restoredIsolation, canonical: canonicalPick });
  const saved = useRef({ camera: restored, display, isolated: restoredIsolation, preview: stored.preview, playback: stored.playback });
  const storedRef = useRef("");
  const saveTimer = useRef(0);
  const stateChangeRef = useRef(view.onStateChange);
  stateChangeRef.current = view.onStateChange;
  const recordOf = ({ camera, display: board, isolated, preview, playback }) => writeFileView({ camera, preview, playback,
    renderer: { board, isolated: { selectors: [...isolated] } }, signatures: SLICES });
  const save = useCallback(change => {
    saved.current = { ...saved.current, ...change };
    const record = recordOf(saved.current);
    const serialized = JSON.stringify(record);
    if (serialized === storedRef.current) return;
    storedRef.current = serialized;
    window.clearTimeout(saveTimer.current);
    saveTimer.current = window.setTimeout(() => { saveTimer.current = 0; stateChangeRef.current?.(record); }, SAVE_DELAY_MS);
  }, []);
  // A view that is still the fit stores no camera: `null` is "fit me".
  const rememberView = useCallback(moved => save({ camera: readFlatView(moved) }), [save]);
  useEffect(() => { storedRef.current = JSON.stringify(recordOf(saved.current)); }, []);
  useEffect(() => { save({ display, isolated: isolation.isolated }); }, [display, isolation.isolated, save]);
  // Gone with a write still pending (a file left at once, a view its boundary took down): written now, not dropped,
  // so the file opens again as it was last left.
  useEffect(() => () => {
    if (!saveTimer.current) return;
    window.clearTimeout(saveTimer.current);
    stateChangeRef.current?.(recordOf(saved.current));
  }, []);

  // ---- Preview: the board as it is made, lit, in a view of its own ---------------
  // Offered for a board read with its layers; its view is built as it opens, from the plot (`BoardPreviewView.jsx`).
  const previewable = Boolean(layered && plot);
  const previewLayout = plot?.layout, previewOutline = plot?.board?.outline ?? null;
  const previewView = useMemo(() => (previewable ? { layout: previewLayout, outline: previewOutline, thickness, colorScheme } : null),
    [previewable, previewLayout, previewOutline, thickness, colorScheme]);
  const preview = useFlatPreview({ fileView: view, modelKey: file, viewport, restored: stored, View: BoardPreview, view: previewView,
    stageColor: boardPalette(colorScheme).background, sceneScaleMode: VIEWER_SCENE_SCALE.CAD, offered: previewable, available: previewable && shown, mobile,
    partColours: false, onRecordChange: save });
  const previewing = preview.previewing;

  // ---- tools ----------------------------------------------------------------
  const tools = useFlatTools({ toolModes: BOARD_TOOL_MODES, file, revision: workspace.resource.revision, ready: Boolean(index) });
  const { toolMode, selectTool, annotating, measuring, annotation, measure } = tools;
  // Select's filter: every kind ticked and no locked items as a board opens (KiCad's), and held while it
  // is open, across its rebuilds; a filter of another shape (the earlier Nets or Point or area) drops what it named.
  const [filter, setFilter] = useState(BOARD_DEFAULT_FILTER);
  const changeFilter = useCallback(next => { setFilter(readBoardFilter(next)); selectTool(BOARD_TOOL.SELECT); }, [selectTool]);
  const drawView = useMemo(() => (sheet ? boardDrawView(display, sheet) : null), [display, sheet]);
  const mirrorX = boardMirrorX(sheet, display.side);

  // The live values the pointer's handlers read: they are bound once, to the canvas.
  const indexRef = useRef(index);
  indexRef.current = index;
  const mirrorRef = useRef(mirrorX);
  mirrorRef.current = mirrorX;
  const filterRef = useRef(filter);
  filterRef.current = filter;
  const sideRef = useRef(display.side);
  sideRef.current = display.side;
  // What a press or a box may take is on a layer the Display draws; an empty box's area is on its working layer.
  const drawnLayers = useMemo(() => new Set(drawView?.layers || []), [drawView]);
  const drawnRef = useRef(drawnLayers);
  drawnRef.current = drawnLayers;
  const workingRef = useRef(null);
  workingRef.current = drawView ? boardWorkingLayer(sheet, drawView.layers, display.side) : null;
  const placementRef = useRef(false);
  placementRef.current = boardDisplayAirwires(display);
  const isolationRef = useRef(isolation);
  isolationRef.current = isolation;
  const annotationRef = useRef(annotation);
  annotationRef.current = annotation;
  const toolRef = useRef(toolMode);
  toolRef.current = toolMode;
  const measureRef = useRef(measure);
  measureRef.current = measure;
  const viewRef = useRef(null);

  // What is lit (resolved references) and the ink under the pointer: painted over the board, never React state.
  const highlightRef = useRef(NO_SELECTION);
  const hoveredInkRef = useRef([]);
  const paintRef = useRef(() => {});
  const requestPaint = useCallback(() => paintRef.current(), []);
  const scene = useMemo(() => (index ? createBoardScene(index, { t, onHighlight: ink => { highlightRef.current = ink; } }) : null), [index, t]);
  const selection = useSceneSelection({ scene, requestRender: requestPaint });
  const selectionRef = useRef(selection);
  selectionRef.current = selection;
  const describe = useBoardDescribe(index);
  const { references, chips: pickChips } = useBoardReferences({ scene, selection, resource: workspace.resource, describe });
  // A block picked whole (its row menu's Select all parts) is one chip, not a chip a part.
  const trees = useBoardTrees(index);
  const chips = useMemo(() => groupChips({ selected: selection.selected, chips: pickChips, resource: workspace.resource, select: selection.select,
    groups: [...(trees?.parts.nodesById.values() || [])].filter(node => node.picks?.length > 1).sort((a, b) => b.picks.length - a.picks.length)
      .map(node => ({ id: node.id, label: node.label, picks: node.picks })),
    label: group => t("chip.blockParts", { name: group.label, count: group.picks.length }) }), [selection.selected, selection.select, pickChips, workspace.resource, trees, t]);
  // The overlay's colours are the theme's (`board2d/boardOverlay.js`): a highlight that reads on the canvas under it.
  const schemeRef = useRef(colorScheme);
  schemeRef.current = colorScheme;
  const overlay = useCallback((ctx, { transform, pixelRatio, width, height }) => {
    const board = indexRef.current;
    const session = annotationRef.current;
    const isolated = isolationRef.current.resolved;
    const { hovered, selected } = highlightRef.current;
    if (!board) return;
    const mirrorX = mirrorRef.current;
    const colors = boardOverlayColors(schemeRef.current);
    const base = { transform, pixelRatio, width, height, mirrorX, colors };
    // What is isolated first, everything else stepped back, far (`isolatedDim`); then the hover and the
    // selection (a net in focus steps the rest back, lightly: the board still reads round it).
    if (isolated.length) {
      drawBoardOverlay(ctx, board, { ...base, dim: true, selection: isolated, colors: { ...colors, selection: colors.hover, dim: colors.isolatedDim } });
    }
    const net = selected.some(item => item.kind === "net");
    drawBoardOverlay(ctx, board, { ...base, hover: hovered[0] || null, selection: selected, dim: net && !isolated.length, placement: placementRef.current });
    // The ink over the board: edged, so red ink reads on red copper.
    drawAnnotationMarks(ctx, marksInPlan(session.items, mirrorX), { transform, pixelRatio, selected: session.selected, hovered: hoveredInkRef.current,
      keyline: colors.inkKeyline });
  }, []);

  // Annotate's layer: ink on the board, under the view (and its side) as it stands, in sheet millimetres.
  const annotationSurface = useMemo(() => plotAnnotationSurface({
    transform: () => viewRef.current?.transformRef.current || null,
    mirrorX: () => mirrorRef.current,
    canvas: () => viewRef.current?.canvasRef.current || null
  }), []);
  // The view as Measure's and Select's kit code reads a scene's: its camera (the sheet to the screen
  // as matrices, through the mirror from below) and the element its pointer events arrive on.
  const measureRuntimeRef = useRef(null);
  if (!measureRuntimeRef.current) {
    measureRuntimeRef.current = {
      get camera() {
        const current = viewRef.current, size = current?.sizeRef.current;
        return current && size ? boardPlanProjection(current.transformRef.current, size.width, size.height, mirrorRef.current) : null;
      },
      renderer: { get domElement() { return viewRef.current?.canvasRef.current || null; } }
    };
  }

  // What a press under Select would pick, which the frame names in its hover tip (`describeBoardPick`'s
  // name, and a pad's net or a part's value).
  const [hovered, setHovered] = useState("");
  // ---- pointer: what a tap and a resting pointer do under each tool -----------
  const [overPick, setOverPick] = useState(false);
  const measureHoverRef = useRef(null);
  const measureAnchorRef = useRef(null);
  useEffect(() => { if (!measuring) { measureHoverRef.current = null; measureAnchorRef.current = null; } }, [measuring]);
  useEffect(() => { if (!measure.state?.draft?.anchor) measureAnchorRef.current = null; }, [measure.state]);
  const handlers = useMemo(() => {
    // The sheet point under a pane point, and how far a pick there reaches, in millimetres.
    const atPoint = (point, pointerType) => {
      const transform = viewRef.current?.transformRef.current;
      return transform ? { page: planToSheet(screenToModel(transform, point.x, point.y), mirrorRef.current), reach: pickPx(pointerType) / transform.scale,
        side: sideRef.current, layers: drawnRef.current } : null;
    };
    // Measure's end: a pad, via or hole centre, a track end or an outline corner near the pointer, else the point itself.
    const snapPick = (point, pointerType) => {
      const at = atPoint(point, pointerType), board = indexRef.current;
      if (!at || !board) return null;
      const snap = board.snap(at.page, { tolerance: at.reach });
      const [x, y] = snap ? snap.point : at.page;
      return { point: [x, y, 0], snapKind: snap ? snap.kind : "free", units: { unit: "mm", perWorld: 1 } };
    };
    const pickAt = (point, pointerType) => {
      const at = atPoint(point, pointerType), board = indexRef.current, kinds = boardPickKinds(filterRef.current);
      return at && board && kinds ? board.pick(at.page, { kinds, view: at.side, tolerance: at.reach, layers: at.layers }) : null;
    };
    const inkUnder = (point, pointerType) => (annotationRef.current.items.length
      ? annotationAt(point, annotationSurface.onScreen(annotationRef.current.items), pickPx(pointerType))[0]?.id || null : null);
    const measured = clear => measureSelectHandlers(measureRef.current, () => measureRuntimeRef.current, clear);
    const pointer = event => ({ clientX: event.clientX, clientY: event.clientY, pointerType: event.pointerType, shiftKey: event.shiftKey });
    // What a press under Select lands on, front to back as every view picks: a measurement, then the ink, then the
    // board's own. `adds`: the press adds it, or takes it out where it is picked: with Shift, or a finger's on something
    // (a finger has no Shift; its tap on nothing is a plain one, and clears).
    const pressed = (point, event) => {
      const measurement = measured(() => {}).under(pointer(event));
      const ink = measurement ? null : inkUnder(point, event.pointerType);
      const hit = measurement || ink ? null : pickAt(point, event.pointerType);
      return { measurement, ink, hit, adds: event.shiftKey || (event.pointerType === "touch" && Boolean(measurement || ink || hit)) };
    };
    const tap = (point, event) => {
      if (!indexRef.current) return;
      const tool = toolRef.current;
      if (tool === BOARD_TOOL.MEASURE) {
        const pick = snapPick(point, event.pointerType);
        if (!pick) return;
        // A second tap on the end already taken (a double-click, to fit) measures nothing.
        const anchor = measureAnchorRef.current;
        if (anchor && anchor.point[0] === pick.point[0] && anchor.point[1] === pick.point[1]) return;
        if (!anchor) { measureAnchorRef.current = pick; measureHoverRef.current = pick; } else measureAnchorRef.current = null;
        measureRef.current.onPick(pick);
        return;
      }
      if (tool !== BOARD_TOOL.SELECT) return;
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
      if (toolRef.current !== BOARD_TOOL.SELECT || !indexRef.current) return null;
      const { measurement, ink, hit, adds } = pressed(point, event);
      if (measurement) return adds && measureRef.current.selected.includes(measurement) ? `measurement:${measurement}` : null;
      if (ink) return adds && annotationRef.current.selected.includes(ink) ? `ink:${ink}` : null;
      return hit && selectionRef.current.takesAway({ id: hit.selector }, { multiSelect: adds }) ? `pick:${hit.selector}` : null;
    };
    const hover = (point, event) => {
      const tool = toolRef.current;
      if (tool === BOARD_TOOL.MEASURE) {
        const pick = point && indexRef.current ? snapPick(point, event?.pointerType) : null;
        measureHoverRef.current = pick || measureAnchorRef.current;
        measureRef.current.onHoverPoint(pick);
        return;
      }
      let over = false, inkIds = [], hit = null;
      if (tool === BOARD_TOOL.SELECT && point && indexRef.current) {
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
    // Select's box (every view's, `useFlatBoxSelect`): on a layer the Display draws, as the filter takes it,
    // what it touches, even in part, with the ink and the measurements it takes (`takeFlatBox`); a box
    // that takes nothing names its area on the working layer (Shift at its release adds it).
    const box = (drawn) => {
      const board = indexRef.current;
      if (toolRef.current !== BOARD_TOOL.SELECT || !board) return;
      const a = atPoint({ x: drawn.local.left, y: drawn.local.top }, "mouse")?.page, b = atPoint({ x: drawn.local.right, y: drawn.local.bottom }, "mouse")?.page;
      if (!a || !b) return;
      const bounds = [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
      const kinds = boardPickKinds(filterRef.current);
      const picked = kinds ? board.pickBox(bounds, { kinds, layers: drawnRef.current }).map(hit => hit.selector) : [];
      const session = annotationRef.current;
      const taken = takeFlatBox(drawn, { annotation: session, inks: session.items.length ? annotationSurface.onScreen(session.items) : [],
        measure: measured(() => {}), selection: selectionRef.current, picked });
      if (!taken) selectionRef.current.take([board.areaSelector([bounds[0], bounds[1]], [bounds[2], bounds[3]], workingRef.current)], { additive: drawn.additive });
    };
    return { tap, takesAway, hover, box, pickAt };
  }, [requestPaint, annotationSurface]);

  const boardView = useBoardView({
    plot, restored, colorScheme, onViewMoved: rememberView, drawView, overlay, onTap: handlers.tap, takesAway: handlers.takesAway,
    onHover: handlers.hover,
    // Under Preview the flat canvas is left exactly as it is: the page's chrome goes and comes back round it.
    suspended: previewing
  });
  viewRef.current = boardView;
  useFlatBoxSelect(boardView, { enabled: toolMode === BOARD_TOOL.SELECT && Boolean(index), onBox: handlers.box });
  paintRef.current = boardView.requestPaint;
  const { canvasRef, containerRef, dragging, thumbnail } = boardView;
  const fit = useCallback(() => viewRef.current?.fit(), []);
  const capture = useCallback(() => viewRef.current.capture(), []);
  // A row of the Parts, the Nets or the detail double-clicked: what it picked, framed, from the side looked at (a page box to the
  // plan's model space).
  const frameSelectors = useCallback(selectors => {
    const board = indexRef.current;
    if (!board) return;
    const boxes = selectors.map(id => board.extent(board.resolve(id))).filter(Boolean);
    if (!boxes.length) return;
    let [x0, y0, x1, y1] = [Math.min(...boxes.map(b => b[0])), Math.min(...boxes.map(b => b[1])), Math.max(...boxes.map(b => b[2])), Math.max(...boxes.map(b => b[3]))];
    const mirror = mirrorRef.current;
    if (mirror != null) [x0, x1] = [2 * mirror - x1, 2 * mirror - x0];
    viewRef.current?.frame([x0, -y1, x1, -y0]);
  }, []);

  // Flip: the Display's side.
  const chooseSide = useCallback(side => setDisplay(current => ({ ...current, side })), []);
  // Ink put down, picked or let go, a side or an isolation changed: the same view, painted again.
  useEffect(() => { requestPaint(); }, [annotation.items, annotation.selected, display, isolation.resolved, requestPaint]);
  // A tool put down lets go of what it lit under the pointer.
  useEffect(() => { handlers.hover(null, null); }, [toolMode, handlers]);

  // The view on screen as its ink is kept with: the plan view's camera, the pane's shape, and the board's Display
  // (the layers, the pours and the side the person saw).
  const displayRef = useRef(display);
  displayRef.current = display;
  const currentView = useCallback(() => {
    const current = viewRef.current, size = current?.sizeRef.current;
    const transform = current?.transformRef.current;
    const camera = transform && size ? planCamera(transform, size.width, size.height) : null;
    const seen = camera ? promptView({ camera, width: size.width, height: size.height }) : null;
    // The view as it was seen: its Display, never its theme.
    return seen ? { ...seen, display: viewDisplay(displayRef.current) } : null;
  }, []);

  // Measure's layer: the measurements, the one being drawn, and the snap under the pointer.
  const measureCanvasRef = useRef(null);
  useMeasureOverlay({
    measureCanvasRef, measureState: measure.state, activeMeasurementId: measure.activeId,
    selectedMeasurementIds: measure.selected, hoveredMeasurementId: measure.hovered, measureHoverRef,
    measureModeActive: measuring, runtimeRef: measureRuntimeRef, mountRef: containerRef, preview: previewing, viewerReadyTick: 0
  });

  // Settled is this revision's board painted: a capture waits out an update.
  const ready = shown && !loading && !load.updating && !alert;

  // A host asking to select a reference selects it, once the board's index is in.
  const selectRequest = workspace.commands.selectReference ?? null;
  const selectKey = selectRequest?.key ?? null;
  const handledSelect = useRef(null);
  const { acknowledgeCommand } = workspace;
  useEffect(() => {
    if (selectKey === null || handledSelect.current === selectKey) return;
    const named = splitBoardRefSelectors(selectRequest?.selector).map(selector => parseBoardRefSelector(selector)?.canonical).filter(Boolean);
    if (index && named.length) {
      selectionRef.current.clear();
      for (const selector of named) if (index.resolve(selector)) selectionRef.current.select(selector, { multiSelect: true });
    } else if (loading) return;
    handledSelect.current = selectKey;
    acknowledgeCommand?.("selectReference", selectKey);
  }, [selectKey, selectRequest, index, loading, acknowledgeCommand]);

  // ---- Quick Edit, the keys and the live command surface ------------------------
  const nameReference = useCallback(reference => {
    const id = reference?.resource?.path === workspace.resource?.path && reference.target?.kind === "cad-selector" ? reference.target.selectors[0] : "";
    const described = id ? scene?.describePart(id) : null;
    return described ? { name: described.name, kind: described.glyph } : "";
  }, [workspace.resource?.path, scene]);
  // The copy key, while Annotate is not up: the selection's references, comma-joined after the file.
  const path = workspace.resource?.kind === "workspace-file" ? workspace.resource.path : "";
  const copySelection = () => {
    const selected = selectionRef.current.selected;
    if (!selected.length || !path) return false;
    void Promise.resolve(host.clipboard.writeText(buildBoardRefToken({ path, selectors: selected })))
      .catch(error => handover.reportActionError(error instanceof Error ? error.message : String(error)));
    return true;
  };
  const selectList = request => {
    const raw = Array.isArray(request) ? request : Array.isArray(request?.selectors) ? request.selectors : [request?.selector ?? request];
    const list = raw.flatMap(selector => splitBoardRefSelectors(selector));
    const unknown = list.filter(selector => !parseBoardRefSelector(selector) || !index?.resolve(selector));
    if (!index || unknown.length) {
      throw new Error(`Not on this board: ${unknown.join(", ") || list.join(", ")}. Select board references such as #U3, #U3.9, #net:VIN, `
        + "#track:<uuid> (#via:, #zone:, #text:, #dimension:, #shape:), #F.Cu@x10y5 or #F.Cu@x10y5..x20y15.");
    }
    selectionRef.current.clear();
    for (const selector of list) selectionRef.current.select(parseBoardRefSelector(selector).canonical, { multiSelect: true });
  };
  const runtime = {
    readState: () => ({
      resource: { ...workspace.resource }, revision: String(workspace.resource.revision || ""),
      loading: loading || load.updating, selection: references, camera: null, display: {},
      boardDisplay: viewDisplay(displayRef.current)
    }),
    // Drawn flat, a board has no camera to pose.
    setCamera() { throw new Error(BOARD_NO_CAMERA); },
    // Framed again, and captured: the view on screen, which is Preview's while it is up.
    resetCamera() { if (previewing) preview.viewRef.current?.resetZoom?.(); else fit(); },
    setDisplaySettings() { throw new Error(BOARD_NO_DISPLAY); },
    select: selectList,
    clearSelection() { selectionRef.current.clear(); },
    capture: () => (previewing && preview.viewRef.current?.captureScreenshotBlob ? preview.viewRef.current.captureScreenshotBlob() : capture()),
    thumbnail
  };
  // Ctrl+H (⌘H), as KiCad's: the other layers shown, dimmed, hidden, and round again.
  const cycleOthers = useCallback(event => {
    if (event.key.toLowerCase() !== "h" || event.shiftKey || !layered) return false;
    setDisplay(current => ({ ...current, others: nextBoardOthers(current.others) }));
    return true;
  }, [layered, setDisplay]);
  const handover = useFlatHandover({
    view, data, workspace, file, shown, ready, alert, tools, selection, references, chips, nameReference,
    capture, currentView, annotationDocument: plotAnnotationDocument, runtime, live: BOARD_LIVE, onChord: cycleOthers,
    // A Quick Edit of a board carries no snapshot packet (`quickEditPrompt.js`): cad draws no still of a board; its
    // note, file and references say what the person picked.
    copySelection: index ? copySelection : null, fit, captureFailed: t("alert.captureDrawingFailed"),
    // ⇧F, Flip's: the board seen from its other side, as Display's Side does, counted as Display's is.
    onViewKey: event => {
      if (!layered) return false;
      if (shortcutOfEvent(event) !== BOARD_FLIP_SHORTCUT) return false;
      controls.used("board_side");
      chooseSide(displayRef.current.side === "bottom" ? "top" : "bottom");
      return true;
    },
    // In Preview the keys are Preview's: Escape leaves it, and the tools', the view's and the zoom's do nothing.
    previewing, leavePreview: preview.leave
  });

  // ---- the menu: a secondary tap on the board, under Select (`kit/shell/viewMenu.js`'s groups) ----
  // Over something Select would pick: its reference (with what is picked already), Select or
  // Deselect, Isolate for a part or a net and its net for copper, then the framing. Over bare board:
  // Exit isolate and the framing (the side is Display's View from).
  const contextMenuItems = index && toolMode === BOARD_TOOL.SELECT ? press => {
    const canvas = viewRef.current?.canvasRef.current;
    if (!canvas) return null;
    const rect = canvas.getBoundingClientRect();
    const hit = handlers.pickAt({ x: press.clientX - rect.left, y: press.clientY - rect.top }, "mouse");
    const now = selectionRef.current, isolated = isolation.isolated;
    const zoom = zoomGroup({ t, onZoomFit: fit, onZoomSelection: () => frameSelectors(selectionRef.current.selected), selectionAvailable: now.selected.length > 0 });
    if (!hit) {
      return menuGroups([exitIsolateEntry({ isolatedCount: isolated.length, onExitIsolates: isolation.clear, t })], zoom);
    }
    const id = hit.selector, selected = now.selected.includes(id);
    const copyText = path ? buildBoardRefToken({ path, selectors: [...new Set([...now.selected, id])] }) : "";
    const ownNet = hit.kind === "net" ? "" : String(hit.pad?.net || hit.item?.net || hit.net?.name || "");
    const netId = ownNet ? formatBoardRefSelector({ kind: "net", net: ownNet }) : "";
    const isolatable = hit.kind === "part" || hit.kind === "net";
    return menuGroups(
      referenceGroup({ copyText, onCopy: () => { void Promise.resolve(host.clipboard.writeText(copyText)).catch(() => {}); }, t }),
      pickGroup({ selected, onSelect: () => now.select(id, { multiSelect: selected }), t,
        isolated: isolatable ? isolated.includes(id) : null, onIsolate: () => isolation.toggle(id), isolatedCount: isolated.length, onExitIsolates: isolation.clear }),
      netId ? [menuEntry("isolate-net", isolated.includes(netId) ? t("tree.exitIsolateNamed", { name: ownNet }) : t("tree.isolateNamed", { name: ownNet }),
        { onSelect: () => isolation.toggle(netId) })] : [],
      zoom);
  } : null;

  // ---- the frame ---------------------------------------------------------------
  // While the board loads, or once it has failed to, none of the viewer's own chrome. A compact host
  // gets the board alone; a payload without its index, the picture and its Display alone.
  const failed = Boolean(alert) && !shown;
  const compact = Boolean(view.appearance?.compact);
  const chromeHidden = loading || failed;
  const selectMenu = <BoardSelectFilter value={filter} onChange={changeFilter} disabled={!shown} />;
  const { strip, row } = flatViewTools(tools, { colorScheme, shown, selectMenu, selectBadge: filterBadge(filter, BOARD_SELECT_KINDS), t });
  // The panel (`kit/shell/FlatPanel.jsx`): the Parts, the Nets, then the Layers with the board's view
  // settings; under them, what is picked in detail.
  // A list row's Copy Reference: what it names, with what is selected, as one reference into the file.
  const copyReferences = ids => { void Promise.resolve(host.clipboard.writeText(buildBoardRefToken({ path, selectors: ids }))).catch(() => {}); };
  const takeSelect = useCallback(() => selectTool(BOARD_TOOL.SELECT), [selectTool]);
  const list = id => <BoardSection index={index} trees={trees} list={id} selection={selection} isolated={isolation.isolated}
    onIsolate={isolation.toggle} onCopyReference={path ? copyReferences : null} onFrame={frameSelectors} onSelect={takeSelect} />;
  const tip = useBoardTip(index);
  const inspect = useBoardInspect({ index, describe, tip, hovered });
  // Parts from the first frame, the board still loading (its rows arrive with it); Nets and Layers after it once known.
  const panelTabs = [
    ...(index || loading ? [{ id: "parts", label: t("board.text.parts"), searchLast: true, content: index ? list("parts") : null }] : []),
    ...(index ? [{ id: "nets", label: t("board.text.nets"), searchLast: true, content: list("nets") }] : []),
    ...(layered ? [{ id: "layers", label: t("layers.title"), content: <LayersSection sheet={sheet} display={display} onDisplayChange={setDisplay} colorScheme={colorScheme} /> }] : [])
  ];
  const panel = panelTabs.length ? { kind: "board", label: t("board.text.board_panel"), searchLabel: t("board.text.search_board"),
    tabs: panelTabs } : null;

  // The views' cursors under Select: the arrow, pressed or dragging too, and the pointing hand
  // over what a press would pick. Measure keeps a crosshair (Annotate's layer has its own).
  const cursor = measuring ? "cursor-crosshair"
    : overPick && !dragging ? "cursor-pointer" : "cursor-default";

  // The corner's pill, and the zoom's keys (`useFlatHandover`'s `zoomKeys`): the flat canvas's.
  const zoom = { ...boardView.zoom, zoomToSelection: () => frameSelectors(selectionRef.current.selected),
    selectionAvailable: selection.selected.length > 0 };
  handover.zoomKeys.current = zoom;
  // The board's settings as Display's card draws them (`kit/shell/DisplaySettings.jsx`): Side, then Style and
  // Background. Its Reset puts the side and the preset back to what a board opened for the first time gets
  // (`BOARD_VIEW_DEFAULTS`), leaving its Background, the person's.
  const viewGroups = layered ? boardViewGroups({ t, used: controls.used, display, sheet, onChange: setDisplay,
    background: { value: viewport.background, onChange: viewport.setBackground }, defaults: BOARD_VIEW_DEFAULTS }) : null;
  const resetView = () => {
    setDisplay(current => ({ ...selectBoardMode(current, BOARD_VIEW_DEFAULTS.style), side: BOARD_VIEW_DEFAULTS.side }));
  };
  return (
    <FlatViewFrame surface={BOARD_SURFACE} viewport={viewport} containerRef={containerRef} busy={loading || load.updating}
      file={file} mobile={mobile} compact={compact} chromeHidden={chromeHidden} failed={failed} loading={loading} loadingLabel={t("board.text.reading_board")}
      loadingProgress={load.progress} updating={load.updating} updateStatus={{ pending: true, label: t("board.text.updating_board") }} tools={index ? strip : []} toolRow={index ? row : null} viewGroups={viewGroups} onResetDisplay={resetView}
      panel={panel} panelControl={handover.panelControl} toolStack={handover.toolStack} onToolStackChange={handover.changeToolStack} notice={view.notice}
      quickEdit={index ? handover.quickEdit : null} alert={alert} cardAlert={handover.cardAlert} alertDismissal={handover.alertDismissal}
      shown={shown} onReload={view.reload} canvasRef={canvasRef} contextMenuItems={contextMenuItems}
      zoom={zoom} inspect={inspect} preview={preview}>
      {/* Under Preview the working view is out of sight, kept as it is: Preview's own Background may be see-through. */}
      <canvas ref={canvasRef} aria-label={t("board.text.board_file", { file: view.file.name })} role="img" data-board-tool={toolMode}
        className={cn("absolute inset-0 block touch-none select-none", cursor, previewing && "invisible")} />
      {/* Measure's layer, over the board and under the tools: the pointer stays the board's. */}
      <canvas ref={measureCanvasRef} className={cn("pointer-events-none absolute inset-0 z-[1] h-full w-full", previewing && "invisible")} aria-hidden="true" data-scene-measure="" />
      {annotating && shown && index && !previewing ? <AnnotationOverlay annotation={annotation} surface={annotationSurface} viewOf={currentView} /> : null}
    </FlatViewFrame>
  );
}

export default function BoardRenderer(props) {
  const { data, ...view } = props;
  return <BoardSurface key={JSON.stringify([view.source.id, view.file.path])} view={view} data={data} />;
}
