import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { EyeOff, Focus } from "lucide-react";
import { viewFeaturesForKind } from "@cad/core/common/viewSettings.js";
import { sceneFramingBounds } from "@cad/core/lib/viewer/sceneContract.js";
import { boundsInUnits } from "@cad/core/lib/viewer/sceneUnits.js";
import { clipAxisPosition, normalizeStepClipSettings } from "@cad/core/lib/viewer/clipPlane.js";
import { fetchXbfPartGroups } from "@cad/core/lib/xbf/xbfDocument.js";
import { XBF_PICK_PIXELS, parseXbfElementId } from "@cad/core/lib/xbf/xbfScene.js";
import { isDocumentId } from "@cad/core/lib/cadRefs.js";
import { useExportView } from "../../export/context.js";
import { useViewerMobile } from "../../file-viewer/responsive.js";
import { useViewerHost } from "../../host/context.js";
import { useViewerMobile } from "../../file-viewer/responsive.js";
import { interactiveCameraFrameForBounds } from "../kit/camera/viewportCameraFit.js";
import { readFileView } from "../kit/shell/fileView.js";
import RendererShell from "../kit/shell/RendererShell.jsx";
import { usePreviewState, useRendererShell } from "../kit/shell/useRendererShell.js";
import { usePreviewScene } from "../kit/shell/usePreviewScene.js";
import { useViewportLoadStatus } from "../kit/shell/useViewportLoadStatus.js";
import { buildFailedAlert, noGeometryAlert } from "../kit/status/loadAlerts.js";
import { useModelTools } from "../kit/tools/model-effects/ModelTools.jsx";
import { useMotionExclusion } from "../kit/tools/model-effects/motionExclusion.js";
import { useMeasureSession } from "../kit/tools/measure/useMeasureSession.js";
import { MeasurementsBar } from "../kit/tools/measure/measurementChips.jsx";
import { measureSelectHandlers } from "../kit/tools/measure/measureSelection.js";
import MeasureFilterMenu, { measureBadge } from "../kit/tools/measure/MeasureFilterMenu.jsx";
import { MEASURE_FILTER_DEFAULT } from "../kit/tools/measure/measureFilter.js";
import JointHandleOverlay from "../kit/tools/pose/JointHandleOverlay.jsx";
import { selects } from "../kit/tools/select/selectFilter.js";
import SelectionActionBar from "../kit/tools/select/SelectionActionBar.jsx";
import VisibilityRow from "../kit/tools/select/VisibilityRow.jsx";
import { TOOL_SHORTCUTS } from "../kit/tools/toolShortcuts.js";
import { usePointerPick } from "../kit/tools/select/usePointerPick.js";
import { prefersCoarsePointer } from "../kit/viewport/dom.js";
import { DOUBLE_TAP_MS, DOUBLE_TAP_SLOP_PX } from "../kit/viewport/touchGestures.js";
import { useDeclinedSelectReference, useWorkspaceDocument, workspaceLoadAlert } from "../workspace/useWorkspaceDocument.js";
import { createClickActivation } from "./clickActivation.js";
import XbfMeasureOverlay from "./XbfMeasure.jsx";
import XbfModelTree from "./XbfModelTree.jsx";
import XbfPositionSection, { useXbfPose, writeXbfPosition, xbfPoseGiven, xbfPositionRows } from "./XbfPositionSection.jsx";
import XbfParametersSection, { useXbfParameters } from "./XbfParametersSection.jsx";
import { MeasureIcon, SelectIcon, SelectMenu, XBF_SELECT_DEFAULT, xbfSelectBadge } from "./XbfSelectionModes.jsx";
import { useXbfElementFacts, useXbfSelectionChips, xbfCopyText, xbfDescriber, xbfNodeRefs, xbfTipper } from "./xbfChips.jsx";
import { xbfJointHandles } from "./xbfJointHandles.js";
import { pmiMenuEntries, viewportMenuEntries } from "./xbfMenuItems.js";
import { xbfModelMenu, xbfPartMenu, xbfTangentSources, xbfTopologyMenu } from "./xbfMenus.js";
import { nextSelectionIds, tangentChain, withTangentChains, xbfGeometryPicks } from "./xbfSelectionFilter.js";
import { isXbfAssemblyId, presentXbfTree, xbfAssemblyIds, xbfCoveringIds, xbfPickFrontier } from "./xbfTree.js";
import { XBF_DECLINED_LIVE_COMMANDS, XBF_TOOL, XBF_TOOL_MODES } from "./tools.js";
import { xbfLookSubject } from "./xbfLookAt.js";
import { readXbfView, xbfViewSignatures, xbfViewSlices } from "./xbfViewSlices.js";
import { NO_EXPANSION, openAllRows, openRows, personsExpansion, personsRows, shutOpenedBy, shutRows, toggleRow } from "./xbfExpansion.js";
import { goneFromEngine, useXbfScene } from "./useXbfScene.js";
import { useXbfMotion } from "./useXbfMotion.js";
import PmiOverlay from "./pmi/PmiOverlay.jsx";
import PmiSection from "./pmi/PmiSection.jsx";
import { useXbfPmi } from "./pmi/useXbfPmi.jsx";
import { usePmiViewApplied } from "./pmi/usePmiView.js";
import { pmiCreateOptions } from "./pmi/pmiCreate.js";
import { createHiddenTest } from "./pmi/pmiHidden.js";
import { useControlUsage } from "../../usage/controls.js";
import { useI18n } from "@cad/ui/i18n";

// A part menu's item as telemetry names it (`usage/controls.js`), by the action it runs.
const MENU_CONTROLS = Object.freeze({
  onCopyReference: "menu_copy_reference", onSelect: "menu_select", onIsolate: "menu_isolate", onExitAllIsolate: "menu_exit_all_isolates",
  onHideOther: "menu_hide_others", onHideAll: "menu_show_all", onHide: "menu_hide", onReveal: "menu_reveal",
  onExpandSelected: "menu_expand", onCollapseSelected: "menu_collapse", onExpandAll: "menu_expand_all", onCollapseAll: "menu_collapse_all",
  onZoomFit: "menu_zoom_fit", onZoomSelection: "menu_zoom_selection",
  onSelectTangentFaces: "menu_select_tangent_faces", onSelectTangentEdges: "menu_select_tangent_edges",
});

// An engine document in the viewer, exactly as a STEP is: the same tools in the same order
// (Select with its filter, Draw, Measure, Explode, Clip), the same selection (Parts, Faces and
// Edges as the filter ticks them, a collapsed assembly picked as a unit, a part's faces and edges
// once it is open, a face's or an edge's tangent chain from the view's menu), the same view's panel (Model tree, Joints), the
// same menus, the same Quick Edit chips; and, for a document with motions, the shell's routine transport playing
// them (`useXbfMotion.js`) at the top of its Joints tab (its own Motion tab where it has no Joints; Preview's
// playbar in Preview). What differs is
// underneath: the document is read from the engine that serves it, and every face and edge is to
// hand from the start, so nothing waits on topology. One tab a STEP never had: a model's Parameters
// (`XbfParametersSection.jsx`), the named numbers its script declares, saved back into the script.

const NO_REFERENCES = Object.freeze([]);
const EMPTY = Object.freeze([]);
const NO_HOVER = Object.freeze({ parts: EMPTY, element: null });
const EXPLODE_OFF = Object.freeze({ exploded: { enabled: false, amount: 0 } });
const isElementId = id => String(id).includes("/");
// How far off z=0 a point may be, in the document's millimetres, for its DXF: the writer's own test.
const PLANAR = 1e-6;
// A document made from code, whose PMI changes are asked for in it: an .xbf, or a model held by its id.
// A STEP is named by the engine's refs too (`isEngineRefFile`), but its PMI is another system's, read alone.
const madeFromCode = path => isDocumentId(String(path || "")) || /\.xbf$/i.test(String(path || ""));

/**
 * The selection after a pick of a part or subassembly, as a STEP's: a plain pick drops the faces and edges.
 * `id` may be several (a folded row's parts, picked as the one row they are).
 */
function pickNode(current, id, multiSelect) {
  const ids = [id].flat();
  const nodes = current.filter(item => !isElementId(item)), elements = current.filter(isElementId);
  if (!multiSelect && elements.length) return ids;
  const next = nextSelectionIds(nodes, ids, multiSelect);
  return multiSelect ? [...next, ...elements] : next;
}

/** The selection after a pick of faces or edges (one, or a grown group): a plain pick drops the parts. */
function pickElements(current, ids, multiSelect) {
  const nodes = current.filter(item => !isElementId(item)), elements = current.filter(isElementId);
  if (!multiSelect && nodes.length) return [...ids];
  const next = nextSelectionIds(elements, ids, multiSelect);
  return multiSelect ? [...nodes, ...next] : next;
}

/**
 * The view's panel's tabs, in their order: the Model tree for any document with a part (a part file's
 * is its one row, an assembly's every part), Params (`parameters`) for a document that records any, Joints
 * (`position`) for a mechanism. None: no panel.
 * @param {{ parts: number, posable: boolean, parameters: number }} document  `parts`: the tree's rows.
 * @returns {("model" | "parameters" | "position")[]}
 */
export function xbfPanelSections({ parts, posable, parameters }) {
  return [parts > 0 && "model", parameters > 0 && "parameters", posable && "position"].filter(Boolean);
}

/** Every selection id at and under `ids` in the tree: what an isolation keeps in reach. */
function subtreeIds(tree, ids) {
  const found = new Set();
  const visit = node => { if (node.selectionId) found.add(node.selectionId); (node.children || EMPTY).forEach(visit); };
  for (const id of ids) { const node = tree.nodes.get(id); if (node) visit(node); }
  return found;
}

function XbfSurface({ view, data }) {
  const { t } = useI18n();
  const host = useViewerHost();
  const document = useWorkspaceDocument({ view, data });
  // A preview of other values of the model's parameters, drawn in the document's place while the
  // Parameters tab holds drafts (`useXbfParameters`'s `onPreview`): its URL, else null.
  const [parameterPreview, setParameterPreview] = useState(null);
  const loaded = useXbfScene({ client: document.client, file: view.file.path, preview: parameterPreview });
  // A document the engine no longer holds is opened again, once, the catalog asked again first (it
  // still has the row it had): the file viewer then says what became of it, in the document's words.
  const reopened = useRef(false);
  useEffect(() => {
    if (!goneFromEngine(loaded.error) || reopened.current) return;
    reopened.current = true;
    void Promise.resolve(document.client?.refresh?.({ file: view.file.path })).catch(() => {}).finally(() => view.reload());
  }, [loaded.error, view, document.client]);
  const scene = loaded.scene;
  const source = loaded.document?.source?.url || "";
  // What every later read of the document's engine is made with: the fetch it was read with.
  const engineFetch = loaded.document?.fetch;
  // A failed build of the file is said over the version on screen, the last that built; the view
  // updates by itself when one succeeds. The view shows the engine's last build and says nothing of
  // the code it came from: a script edited since is the engine's business, not the page's.
  const loadAlert = useMemo(() => workspaceLoadAlert({
    // One the engine no longer holds is opened again (above), never said as a load that failed.
    catalogError: document.catalogError, error: goneFromEngine(loaded.error) ? null : loaded.error, modelKey: document.modelKey, hasScene: Boolean(scene), t
  }) || (loaded.failed ? buildFailedAlert(document.modelKey, loaded.failed, Boolean(scene), t) : null)
    || (loaded.empty ? noGeometryAlert(document.modelKey, t) : null),
  [document.catalogError, loaded.error, loaded.failed, loaded.empty, document.modelKey, scene, t]);
  const tree = useMemo(() => presentXbfTree(scene?.structure || null), [scene?.structure]);
  // The model's two readiness moments, as a STEP's are published (`window.__cadViewerLoad`): its
  // first scene, and the whole of it -- one moment here, every part is in the first scene.
  useViewportLoadStatus({ modelKey: `${document.modelKey}:${loaded.revision}`, hasGeometry: Boolean(scene),
    modelComplete: Boolean(scene) && !loaded.busy });
  // An assembly's view is a STEP assembly's: the Model tree, Parts in the filter, Explode.
  const assembly = (scene?.partCount || 0) > 1;
  const features = useMemo(() => viewFeaturesForKind("xbf", { parts: scene?.partCount || 0 }), [scene]);

  const shellRef = useRef(null);
  const usage = useControlUsage();
  const preview = usePreviewState();
  const previewing = preview.previewing;
  const mobile = useViewerMobile();
  const [toolMode, setToolMode] = useState(XBF_TOOL_MODES.defaultMode);
  const tool = useMemo(() => ({ mode: toolMode, set: setToolMode }), [toolMode]);
  const measuring = !previewing && toolMode === XBF_TOOL.MEASURE;
  // What is measured is what is drawn: a preview's geometry is its own revision.
  const measure = useMeasureSession({ fileKey: document.modelKey, revision: loaded.sceneRevision || loaded.revision, picking: measuring });
  const requestFrame = useCallback(() => shellRef.current?.requestFrame?.(), []);
  const requestRender = useCallback(() => shellRef.current?.requestRender?.(), []);

  // ---- Select's Filter: every box ticked as the file opens, or any of them ----------------------
  const [selectFilter, setSelectFilter] = useState(XBF_SELECT_DEFAULT);
  // Select's two tools (`SELECT_TOOLS`): a click picks under either; under Box select a drag from empty space draws a box.
  const [selectTool, setSelectTool] = useState("select");
  // Measure's Filter, a STEP's (`kit/tools/measure/measureFilter.js`): Vertices, Edges and Faces, all ticked as
  // the file opens, any of them, or none (the free point): what a press takes whole (`XbfMeasure.jsx`).
  const [measureFilter, setMeasureFilter] = useState(MEASURE_FILTER_DEFAULT);
  // What the filter's geometry picks (`xbfGeometryPicks`): the mode, the tree's shape and a pick's booleans.
  const geometry = useMemo(() => xbfGeometryPicks(selectFilter, { assembly }), [selectFilter, assembly]);
  const { mode, shape } = geometry;

  // ---- the model tree's state, the host's: what is open, hidden, isolated, selected ------------
  // What is open, and who opened what the person did not (`xbfExpansion.js`): a pick's reveal, an isolation.
  const [expansion, setExpansion] = useState(NO_EXPANSION);
  const expandedIds = expansion.open;
  const [hiddenIds, setHiddenIds] = useState(EMPTY);
  const hiddenIdsRef = useRef(hiddenIds);
  hiddenIdsRef.current = hiddenIds;
  // The last hide, so it can be undone from the row under the strip: the parts it hid, and the selection it let go of.
  const [lastHide, setLastHide] = useState(/** @type {{ leaves: string[], chosen: string[] } | null} */ (null));
  const [isolatedIds, setIsolatedIds] = useState(EMPTY);
  const isolatedIdsRef = useRef(isolatedIds);
  isolatedIdsRef.current = isolatedIds;
  const [chosen, setChosen] = useState(EMPTY);
  const [hover, setHover] = useState(NO_HOVER);
  // The PMI picked (its label, or its row), by its key: its features lit, its values read in the PMI tab.
  const [pmiPicked, setPmiPicked] = useState("");
  const selected = useMemo(() => (scene ? chosen.filter(id => (isElementId(id) ? scene.describeElement(id) : tree.nodes.has(id))) : EMPTY),
    [scene, tree, chosen]);
  const selectedNodeIds = useMemo(() => selected.filter(id => !isElementId(id)), [selected]);
  const selectedElementIds = useMemo(() => selected.filter(isElementId), [selected]);
  const leavesOf = useCallback(ids => [...new Set(ids.flatMap(id => tree.nodes.get(id)?.leafPartIds || []))], [tree]);
  // What is open: the person's own under "all"; every assembly under the filter's other shapes, and
  // under Faces and Edges every part's faces and edges with them.
  const assemblyIds = useMemo(() => xbfAssemblyIds(tree), [tree]);
  const openIds = useMemo(() => {
    if (shape === "all") return new Set(expandedIds);
    const open = new Set(assemblyIds);
    if (shape !== "parts") for (const id of tree.nodes.keys()) if (!isXbfAssemblyId(id)) open.add(id);
    return open;
  }, [shape, expandedIds, assemblyIds, tree]);
  const selectableIds = useMemo(() => (isolatedIds.length ? subtreeIds(tree, isolatedIds) : null), [tree, isolatedIds]);

  // The scene follows: hidden parts, the isolation.
  useEffect(() => { scene?.setHiddenParts(hiddenIds); requestRender(); }, [scene, hiddenIds, requestRender]);
  useEffect(() => { scene?.setFocusedParts(leavesOf(isolatedIds)); requestRender(); }, [scene, isolatedIds, leavesOf, requestRender]);

  // ---- Position: the mechanism's pose ---------------------------------------------------------
  const kinematics = scene?.kinematics || null;
  const positionRows = useMemo(() => (kinematics ? xbfPositionRows(kinematics) : EMPTY), [kinematics]);
  const posable = positionRows.length > 0;
  const pose = useXbfPose(kinematics);
  const { values: poseValues, applied: poseApplied, preset: posePreset, couplings: poseCouplings,
    setValues: setPoseValues, choosePreset, reset: resetPose } = pose;
  // ---- Motion: the document's motions played (`useXbfMotion.js`) ------------------------------
  // While a motion owns the pose (playing, or paused off its start, until it is scrubbed back to its start or
  // something else takes over) its frames pose the scene and Position shows them, editable: a Position edit lets
  // the motion go and takes over from the frame. It is a motion as Explode and the pose are (below): playing it puts
  // both at rest, and Explode or Position used puts it at rest.
  const sceneRef = useRef(scene);
  sceneRef.current = scene;
  const positionRef = useRef(null);
  positionRef.current = { values: poseValues, applied: poseApplied };
  const poseFrame = useCallback((values) => {
    const now = sceneRef.current;
    if (!now) return;
    const position = positionRef.current;
    now.setPose(values || (position.applied ? position.values : null));
    if (!values) shellRef.current?.syncSceneBounds?.();
    shellRef.current?.requestRender?.();
  }, []);
  const motion = useXbfMotion(kinematics, poseFrame);
  // ---- Parameters: the named numbers the model's script declares (`XbfParametersSection.jsx`) ---
  // Kept here, for as long as the file is on screen: the drafts, the preview of them the scene draws, and
  // what was saved, which the next Quick Edit tells the agent (`promptNotes`).
  const motionRef = useRef(motion);
  motionRef.current = motion;
  // A parameter edited lets go of a motion holding the model, explicitly: a preview the engine refuses must not
  // leave the clip in charge (and Joints showing its frame). Joints and Explode never reset the parameters.
  const releaseMotion = useCallback(() => { if (motionRef.current?.enabled) motionRef.current.onRelease(); }, []);
  const parameters = useXbfParameters({ client: document.client, document: loaded.document, onPreview: setParameterPreview, onEdit: releaseMotion });
  const motionOwns = Boolean(motion?.enabled);
  useEffect(() => {
    if (!scene || !poseValues || motionRef.current?.enabled) return;
    scene.setPose(poseApplied ? poseValues : null);
    shellRef.current?.syncSceneBounds?.();
    requestRender();
  }, [scene, poseValues, poseApplied, requestRender]);
  // The PMI's slice of the file's view, its own hook's (below): what it restores and what it writes.
  const pmiViewRef = useRef({ restore: () => {}, slice: null });
  // A prompt's view, as a STEP's carried its pose and what it hid: the pose Position holds off as
  // built, as `cad <type> snapshot --pose` takes it (`jointValues`), and the parts hidden and isolated as
  // its `--display` takes them (`hidden`, `isolated`), each node as Copy Prompt copies it and the
  // hidden parts by the fewest nodes that name them, and the PMI where it is off (`pmi`) -- so the
  // view ink was drawn in is drawn as it was. While a motion owns the pose, the pose on screen is its frame.
  const positionGiven = useMemo(() => (poseApplied && kinematics && poseValues ? xbfPoseGiven(kinematics, poseValues, poseCouplings) : null),
    [poseApplied, kinematics, poseValues, poseCouplings]);
  const motionGiven = useCallback((at) => {
    const values = motionRef.current?.valuesAt(at);
    return values && kinematics ? xbfPoseGiven(kinematics, values) : null;
  }, [kinematics]);
  const poseGiven = useMemo(() => (motionOwns ? motionGiven(motion.elapsedSec) : positionGiven),
    [motionOwns, motion?.elapsedSec, motion?.activeClipId, motionGiven, positionGiven]);
  const viewState = useCallback(() => {
    const refs = ids => xbfNodeRefs({ scene, tree, resource: shellRef.current?.frame.resource, ids });
    const playing = motionRef.current?.enabled && motionRef.current.playing;
    return { jointValues: playing ? motionGiven(motionRef.current.clock.getAnimationClock()) : poseGiven,
      hidden: refs(xbfCoveringIds(tree, hiddenIds)), isolated: refs(isolatedIds), pmi: !pmiViewRef.current.slice?.off };
  }, [poseGiven, motionGiven, scene, tree, hiddenIds, isolatedIds]);

  // ---- this document's own slices of the file's view: the tree and the pose --------------------
  // As a STEP's were (`xbfViewSlices.js`): what is open, hidden and isolated in the Model tree, and
  // Position's pose, come back when the file is opened again (a reload, the tab reopened), each only
  // while the document is the one it was written against. Read once, as the first scene arrives (an
  // engine document's slices are signed by its structure, which only the scene knows), and written
  // soon after any of them changes. Until then the shell keeps what was stored as it is.
  const [stored] = useState(() => view.state);
  const viewSignatures = useMemo(() => xbfViewSignatures(scene?.structure || null, kinematics), [scene?.structure, kinematics]);
  const [viewRestored, setViewRestored] = useState(false);
  const restorePose = pose.restore;
  useLayoutEffect(() => {
    if (viewRestored || !viewSignatures) return;
    const kept = readXbfView(readFileView(stored, viewSignatures).renderer);
    // The person's rows, then what an isolation kept opens again, as isolating opened it (the tree's reveal
    // opens the rows above it), so leaving it shuts what it opened as before the reload.
    if (kept.tree.expanded.length || kept.tree.isolated.length) {
      setExpansion(openRows(personsExpansion(kept.tree.expanded), kept.tree.isolated.filter(id => tree.nodes.has(id)), "isolation"));
    }
    if (kept.tree.hidden.length) setHiddenIds(kept.tree.hidden);
    if (kept.tree.isolated.length) setIsolatedIds(kept.tree.isolated);
    if (kept.pose && kinematics) restorePose(kept.pose);
    if (kept.pmi) pmiViewRef.current.restore(kept.pmi);
    setViewRestored(true);
  }, [viewRestored, viewSignatures, stored, kinematics, restorePose, tree]);
  const viewInputs = useRef(null);
  // The file's view keeps the rows the person opened, never a reveal's or an isolation's.
  viewInputs.current = { tree: { expanded: personsRows(expansion), hidden: hiddenIds, isolated: isolatedIds }, pose: kinematics ? pose.saved : null };
  const rendererState = useMemo(() => (viewRestored && viewSignatures
    ? { signatures: viewSignatures, read: () => xbfViewSlices({ ...viewInputs.current, pmi: viewSignatures.pmi ? pmiViewRef.current.slice : null }) } : null),
  [viewRestored, viewSignatures]);
  useEffect(() => { if (viewRestored) shellRef.current?.scheduleStateSave(); },
    [viewRestored, viewSignatures, expansion, hiddenIds, isolatedIds, pose.saved]);

  // ---- the shell ------------------------------------------------------------------------------
  const clearSelection = useCallback(() => setChosen(now => (now.length ? EMPTY : now)), []);
  const measureRef = useRef(measure);
  measureRef.current = measure;
  const selectedRef = useRef(selected);
  selectedRef.current = selected;
  const live = useMemo(() => ({
    declined: XBF_DECLINED_LIVE_COMMANDS,
    commands: { clearSelection: () => setChosen(EMPTY) },
    state: () => ({ selected: [...selectedRef.current] })
  }), []);
  // The selection in the prompt grammar, as Quick Edit's chips reference it (set below, once they
  // are made): what a capture sent to the chat names, and what `cad_view` says is selected.
  const promptReferencesRef = useRef(NO_REFERENCES);
  const promptReferences = useCallback(() => promptReferencesRef.current, []);
  // Escape, as a STEP's: a measurement in progress, then the tool in hand (Select taken up), then
  // the measurements picked, then the parts, faces and edges, then the isolation -- one layer a press.
  const escapeRef = useRef(() => false);
  const escape = useMemo(() => ({
    active: selected.length > 0 || isolatedIds.length > 0 || toolMode !== XBF_TOOL.SELECT || measure.selected.length > 0 || Boolean(pmiPicked),
    handle: () => escapeRef.current()
  }), [selected.length, isolatedIds.length, toolMode, measure.selected.length, pmiPicked]);
  // An xbf's CAD edges are hairlines (`xbfScene.js`): while the view draws them the viewport keeps
  // its pixel ratio through a camera gesture, as a STEP's does for its edges, so a press or a
  // drag never softens and shifts the model (the edges the view draws are only known after the
  // shell resolves them; until then a view draws them, as every display mode but Shaded does).
  const [edgesDrawn, setEdgesDrawn] = useState(true);
  const shell = useRendererShell({
    view, services: document.services, resource: document.resource, modelKey: document.modelKey, revisionKey: loaded.revision,
    features, toolModes: XBF_TOOL_MODES, tool, previewable: true, preview, scene, sceneEffects: true, animation: motion,
    // A build writing the file is the model on screen updating, its stage the progress
    // (`progress.py`'s frame), until it lands or fails.
    load: { busy: loaded.busy && !scene, updating: loaded.busy && Boolean(scene), editPending: Boolean(loaded.building),
      progress: loaded.progress || loaded.building, alert: loadAlert },
    live, promptReferences, escape, deleteSelection: measure.removeSelected, preserveInteractionPixelRatio: edgesDrawn, viewState, rendererState,
    // A prompt's annotation is in the scene's coordinates: the document's millimetres.
    annotationUnits: scene?.units?.unit || "mm"
  });
  // A measurement taken, deleted or cleared is a step of the view's one history, with the ink's.
  measure.history.current = shell.frame.history;
  shellRef.current = shell;
  // Ink stays across a new version of the model, as in every view: its marks are in the scene's own coordinates, so they
  // stand where they were drawn whatever the rebuild moved, and the person's unsent marks are never thrown away.
  useDeclinedSelectReference(document);
  const ensureSelect = useCallback(() => { if (shellRef.current?.toolMode !== XBF_TOOL.SELECT) shellRef.current?.selectTool(XBF_TOOL.SELECT); }, []);

  // ---- one motion at a time: Explode, the pose and a motion, nothing set aside -----------------
  const { view: viewSettings, store } = shell.viewSettings;
  const explodeApplied = Boolean(viewSettings.exploded?.enabled && viewSettings.exploded.amount > 0);
  useMotionExclusion(document.modelKey, {
    explode: { applied: explodeApplied, reset: () => store.patch(EXPLODE_OFF) },
    position: { applied: poseApplied, reset: resetPose },
    motion: { applied: motionOwns, reset: () => motionRef.current?.onRelease() }
  });

  // ---- PMI: the document's manufacturing annotations ------------------------------------------
  // Drawn on the model as built: while Explode, a pose or a motion moves the parts, not at all; and
  // each at the first occurrence of its part the hidden parts and the isolation leave shown. Asked
  // for in code, so only a document made from code (an .xbf) takes changes; a STEP's are read alone.
  const moving = explodeApplied || poseApplied || motionOwns;
  // The model's box with its parts as built.
  const restBounds = scene?.restBounds;
  const isolatedParts = useMemo(() => leavesOf(isolatedIds), [leavesOf, isolatedIds]);
  // PMI's "View from here": the viewport's camera now, and the Clip's plane where it stands (its
  // `at` in the file's unit, else the middle of the model at rest, as the Clip cuts), none while it is off.
  const pmiHere = useCallback(() => {
    const clip = normalizeStepClipSettings(store.getSnapshot().display.clip);
    const box = scene ? boundsInUnits(sceneFramingBounds(scene), scene.units) : null;
    return { camera: shellRef.current?.frame.viewerRef.current?.getPerspective?.() || null,
      clip: clip.enabled ? { axis: clip.axis, at: clipAxisPosition(box, clip), invert: clip.invert } : null };
  }, [store, scene]);
  const pmi = useXbfPmi({ scene, tree, bounds: restBounds || null, moving, editable: madeFromCode(view.file.path),
    hiddenParts: hiddenIds, isolatedParts, selectedKey: pmiPicked, onSelect: setPmiPicked, here: pmiHere });
  const pmiRef = useRef(pmi);
  pmiRef.current = pmi;
  pmiViewRef.current = { restore: pmi.restore, slice: pmi.slice };
  useEffect(() => { if (viewRestored) shellRef.current?.scheduleStateSave(); }, [viewRestored, pmi.slice]);

  // Export writes the document as its code built it: the displayed document and revision alone,
  // never the selection, the pose or Preview (`docs/viewer-host.md`, Export destinations and jobs).
  // A document the scene draws flat on z=0 at rest holds no solid, so it writes a DXF too. And what
  // a STEP of it carries of its PMI, as the engine writes one: its GD&T, written and checked in the
  // file; its notes and named views, which stay in the XBF.
  const planar = Boolean(restBounds && Math.abs(restBounds.min[2]) <= PLANAR && Math.abs(restBounds.max[2]) <= PLANAR);
  const pmiGdt = pmi.entries.some(entry => entry.kind !== "note");
  const pmiNotes = pmi.entries.some(entry => entry.kind === "note");
  const pmiViews = pmi.views.length > 0;
  const exportView = useMemo(() => loaded.document && !host.environment.compact ? {
    doc: loaded.document.source.doc, revision: loaded.revision, file: view.file.path, name: view.file.name, planar,
    ...(pmiGdt || pmiNotes || pmiViews ? { pmi: { gdt: pmiGdt, kept: [...(pmiNotes ? ["notes"] : []), ...(pmiViews ? ["views"] : [])] } } : {})
  } : null, [loaded.document, loaded.revision, host.environment.compact, view.file.path, view.file.name, planar, pmiGdt, pmiNotes, pmiViews]);
  useExportView(exportView);

  // What is lit: the parts and the faces and edges picked and under the pointer, and a PMI picked's
  // features with them (the one under the pointer, its first).
  const pmiLit = pmi.highlight;
  useEffect(() => {
    if (!scene) return;
    scene.setHighlight({ hovered: hover.parts, selected: leavesOf(selectedNodeIds) });
    scene.setElementHighlight({ hovered: hover.element || pmiLit.hovered,
      selected: pmiLit.selected.length ? [...new Set([...selectedElementIds, ...pmiLit.selected])] : selectedElementIds });
    requestFrame();
  }, [scene, hover, selectedNodeIds, selectedElementIds, leavesOf, requestFrame, pmiLit]);

  // The edges the display mode draws, as the view resolved them; Preview's scene draws none.
  const edges = shell.frame.resolvedScene?.view?.edges || null;
  const edgesKey = JSON.stringify(edges);
  useEffect(() => {
    if (!edges) return;
    setEdgesDrawn(edges.enabled !== false);
    if (!scene) return;
    scene.setEdgeLook(edges);
    shell.requestRender();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scene, edgesKey]);
  // The scene's screen-space lines (its highlights) are registered with the viewport showing it,
  // as a STEP's are: the viewport keeps their resolution at its drawing buffer's and counts them.
  // The viewport's runtime is made after the first render and again after a lost context, so
  // every render hands the scene the one there is (the scene ignores the same one twice).
  useEffect(() => { scene?.setLineRegistry(viewportRef.current?.runtimeRef.current || null); });
  const previewScene = usePreviewScene(scene, previewing);
  useEffect(() => { previewScene?.setEdgeLook({ enabled: false }); }, [previewScene]);
  // Preview's own motion, on its own scene: at rest as Preview opens, let go as it closes.
  const previewSceneRef = useRef(previewScene);
  previewSceneRef.current = previewScene;
  const previewFrame = useCallback((values) => {
    previewSceneRef.current?.setPose(values);
    shellRef.current?.frame.previewViewRef.current?.requestRender?.();
  }, []);
  const previewMotion = useXbfMotion(previewScene?.kinematics || null, previewFrame);
  const previewView = useMemo(() => ({ scene: previewScene, animation: previewMotion }), [previewScene, previewMotion]);

  // ---- the tree's actions --------------------------------------------------------------------
  // The person's: a chevron, a key, the menu's Expand or Collapse. A reveal's: the tree opening what a pick or an isolation needs.
  const toggleExpanded = useCallback(id => setExpansion(now => toggleRow(now, id)), []);
  const revealExpanded = useCallback((ids, reason) => setExpansion(now => openRows(now, ids, reason === "isolation" ? "isolation" : "reveal")), []);
  const collapseSubtree = useCallback(id => {
    const under = subtreeIds(tree, [id]);
    setExpansion(now => shutRows(now, [...under]));
  }, [tree]);
  const selectTreeNode = useCallback((id, { multiSelect = false } = {}) => {
    ensureSelect();
    setChosen(now => pickNode(now, id, multiSelect));
  }, [ensureSelect]);
  // Isolate: what it names alone in reach, everything else dimmed; its parts shown, opened.
  // `keepSelection`: a double-click's isolate, which leaves the selection as the gesture's first click left it.
  const isolate = useCallback((ids, { keepSelection = false } = {}) => {
    if (!assembly) return;
    const targets = [ids].flat().filter(id => tree.nodes.has(id));
    if (!targets.length) { setIsolatedIds(EMPTY); return; }
    const leaves = new Set(leavesOf(targets));
    if (!keepSelection) setChosen(EMPTY);
    setIsolatedIds(targets);
    setExpansion(now => openRows(now, targets, "isolation"));
    setHiddenIds(now => (now.some(id => leaves.has(id)) ? now.filter(id => !leaves.has(id)) : now));
  }, [assembly, tree, leavesOf]);
  // Leaving isolation puts the tree back as it was: what isolating opened (and its reveal, the rows above
  // what it isolated) shuts again; what was open before, or the person opened or shut meanwhile, stays.
  const exitIsolate = useCallback(() => {
    setExpansion(now => shutOpenedBy(now, "isolation"));
    setIsolatedIds(EMPTY);
  }, []);
  escapeRef.current = () => {
    const now = measureRef.current;
    if (!previewing && toolMode === XBF_TOOL.MEASURE && now.drafting) { now.cancelDraft(); return true; }
    if (!previewing && toolMode !== XBF_TOOL.SELECT) { shellRef.current?.selectTool(XBF_TOOL.SELECT); return true; }
    if (now.selected.length) { now.select([]); return true; }
    if (pmiPicked) { setPmiPicked(""); return true; }
    if (selectedRef.current.length) { setChosen(EMPTY); return true; }
    if (isolatedIds.length) { exitIsolate(); return true; }
    return false;
  };
  const exitSingleIsolate = useCallback((id) => {
    const left = isolatedIdsRef.current.filter(item => item !== id);
    // One isolation of several: what it opened under it; the last: everything isolating opened.
    setExpansion(now => shutOpenedBy(now, "isolation", left.length ? subtreeIds(tree, [id]) : null));
    setIsolatedIds(left);
  }, [tree]);
  const hideNodes = useCallback((ids) => {
    const leaves = new Set(leavesOf(ids));
    const before = new Set(hiddenIdsRef.current);
    const newly = [...leaves].filter(id => !before.has(id));
    setLastHide(newly.length ? { leaves: newly, chosen: selectedRef.current } : null);
    for (const id of ids) collapseSubtree(id);
    // What is hidden is let go of: a face or edge of a hidden part, a node all of whose parts are.
    const gone = item => (isElementId(item) ? leaves.has(item.split("/")[0])
      : (tree.nodes.get(item)?.leafPartIds || EMPTY).every(leaf => leaves.has(leaf)));
    setChosen(now => now.filter(item => !gone(item)));
    setIsolatedIds(now => now.filter(item => !ids.some(id => subtreeIds(tree, [id]).has(item))));
    setHiddenIds(now => [...new Set([...now, ...leaves])]);
  }, [leavesOf, collapseSubtree, tree]);
  const revealNodes = useCallback((ids) => {
    const leaves = new Set(leavesOf(ids));
    setHiddenIds(now => now.filter(id => !leaves.has(id)));
  }, [leavesOf]);
  const toggleVisibility = useCallback((id) => {
    const leaves = tree.nodes.get(id)?.leafPartIds || EMPTY;
    if (leaves.length && leaves.every(leaf => hiddenIds.includes(leaf))) revealNodes([id]); else hideNodes([id]);
  }, [tree, hiddenIds, hideNodes, revealNodes]);
  const showAll = useCallback(() => setHiddenIds(EMPTY), []);
  // Undo the last hide while what it hid is still hidden: those parts come back, and the selection it let go of.
  const undoable = Boolean(lastHide?.leaves.every(id => hiddenIds.includes(id)));
  const undoHide = useCallback(() => {
    if (!lastHide) return;
    const back = new Set(lastHide.leaves);
    setHiddenIds(now => now.filter(id => !back.has(id)));
    setChosen(lastHide.chosen);
    setLastHide(null);
  }, [lastHide]);
  const hideOthers = useCallback((ids) => {
    const keep = new Set(leavesOf(ids));
    setIsolatedIds(EMPTY);
    setHiddenIds([...tree.nodes.values()].filter(node => node.kind === "part" && !isXbfAssemblyId(node.selectionId))
      .map(node => node.selectionId).filter(id => !keep.has(id)));
    setChosen(now => now.filter(item => (isElementId(item) ? keep.has(item.split("/")[0])
      : (tree.nodes.get(item)?.leafPartIds || EMPTY).some(leaf => keep.has(leaf)))));
  }, [leavesOf, tree]);

  // ---- picking --------------------------------------------------------------------------------
  // The instances whose faces and edges a press can take under "all": each part the host has open
  // whose owners are open too (a press elsewhere takes the part, or the collapsed assembly it is in).
  const frontier = useCallback(id => xbfPickFrontier(tree, id, openIds), [tree, openIds]);
  const openElements = useMemo(() => {
    if (shape !== "all") return null;
    const open = new Set();
    // The instances the person opened; an assembly, and a folded group's row (which the tree keeps
    // open by its own id), are none.
    for (const id of openIds) {
      const element = parseXbfElementId(id);
      if (element && frontier(id) === id) open.add(element.instance);
    }
    return open;
  }, [shape, openIds, frontier]);
  const pickOptions = useMemo(() => ({ ...geometry.options, elements: openElements }), [geometry, openElements]);
  const viewportRef = useRef(null);
  // What the last press was made with (`XbfPick`): a finger's press reaches an edge from further off, as a STEP's.
  const pointerTypeRef = useRef("");
  // A press's pick and a resting pointer's (an edge is taken from further away on a press), as one hit.
  // With no geometry ticked (Position alone, or no box at all) the model offers nothing: the pointer
  // lights nothing and the tip names nothing, and a click lets the selection go, as one on empty space does.
  const picker = useMemo(() => (scene ? {
    pick(ray) {
      const camera = viewportRef.current?.runtimeRef.current?.camera;
      const rect = viewportRef.current?.hostRef.current?.getBoundingClientRect?.();
      if (!camera || !rect?.width || mode === "none") return null;
      const view = { camera, width: rect.width, height: rect.height };
      const press = scene.pickElement(ray, view, { ...pickOptions, touch: pointerTypeRef.current === "touch" });
      const rest = scene.pickElement(ray, view, { ...pickOptions, hover: true });
      return press || rest ? { id: rest?.id || "", press, rest } : null;
    }
  } : null), [scene, pickOptions, mode]);
  const pickAtClient = useCallback((clientX, clientY) => {
    const viewport = viewportRef.current;
    const runtime = viewport?.runtimeRef.current;
    const rect = viewport?.hostRef.current?.getBoundingClientRect?.();
    if (!runtime?.camera || !rect?.width || !picker) return null;
    const raycaster = new runtime.THREE.Raycaster();
    raycaster.setFromCamera(new runtime.THREE.Vector2(((clientX - rect.left) / rect.width) * 2 - 1, 1 - ((clientY - rect.top) / rect.height) * 2), runtime.camera);
    return picker.pick(raycaster.ray)?.press || null;
  }, [picker]);
  // What a hit reaches: a face or an edge, or the node a press on its part takes.
  const nodeOf = useCallback(hit => (hit && !hit.kind ? frontier(hit.id) : ""), [frontier]);
  // What Annotate's ink touches at a point of the view, as a STEP's said it (`RendererShell`'s
  // `inkTouches`): the part under it, with the face or the edge there as its reference, as copying
  // that face or edge writes it -- whatever Select's filter picks, and whichever parts are open.
  // The model's visible geometry under a point of the view, whatever Select's filter picks: a face, an
  // edge, else the part (hidden, dimmed and clipped geometry is not there). `pixels`: how near an edge
  // is taken, in place of a press's reach.
  const modelAt = useCallback((clientX, clientY, pixels = null) => {
    const viewport = viewportRef.current;
    const runtime = viewport?.runtimeRef.current;
    const rect = viewport?.hostRef.current?.getBoundingClientRect?.();
    if (!scene || !runtime?.camera || !rect?.width) return null;
    const raycaster = new runtime.THREE.Raycaster();
    raycaster.setFromCamera(new runtime.THREE.Vector2(((clientX - rect.left) / rect.width) * 2 - 1, 1 - ((clientY - rect.top) / rect.height) * 2), runtime.camera);
    return scene.pickElement(raycaster.ray, { camera: runtime.camera, width: rect.width, height: rect.height },
      { faces: true, edges: true, parts: true, elements: null, pixels });
  }, [scene]);
  const inkTouches = useCallback((clientX, clientY) => {
    const hit = modelAt(clientX, clientY);
    const instance = parseXbfElementId(hit?.id)?.instance;
    if (instance == null) return [];
    const part = `i${instance}`;
    const ref = hit.kind ? xbfCopyText({ scene, tree, resource: shellRef.current?.frame.resource, ids: [hit.id] }).split("\n")[0] : "";
    return [ref ? { part, ref } : { part }];
  }, [scene, tree, modelAt]);

  // Select tangent faces and Select tangent edges (the view's menu): the engine's groups of a part, asked for once per part.
  const groupsRef = useRef(new Map());
  const groupsOf = useCallback((key) => {
    if (!source) return Promise.resolve(null);
    const known = groupsRef.current.get(key);
    if (known) return known;
    const asked = fetchXbfPartGroups(source, key, { fetch: engineFetch }).catch(() => null);
    groupsRef.current.set(key, asked);
    return asked;
  }, [source, engineFetch]);
  // Select tangent faces or edges: the tangent chains (`tangentChain`) of the faces or edges `ids` names (the
  // one pressed, and those selected) added to the selection, an action of the view's menu; a click or a box
  // never grows on its own.
  const selectTangent = useCallback(async (kind, ids) => {
    const elements = ids.map(id => scene?.describeElement(id)).filter(element => element?.kind === kind);
    const chains = await Promise.all(elements.map(async element => tangentChain(element, await groupsOf(element.key))));
    if (chains.length) setChosen(now => withTangentChains(now, chains));
  }, [scene, groupsOf]);

  const handlePick = useCallback((found, modifiers) => {
    const hit = found?.press || null;
    const multiSelect = Boolean(modifiers?.multiSelect);
    if (shellRef.current?.toolMode !== XBF_TOOL.SELECT) ensureSelect();
    if (!multiSelect) setPmiPicked("");
    if (!hit) { if (!multiSelect) { setChosen(EMPTY); measureRef.current.select([]); } return; }
    if (!multiSelect) measureRef.current.select([]);
    if (hit.kind) { setChosen(now => pickElements(now, [hit.id], multiSelect)); return; }
    const node = nodeOf(hit);
    if (node && (!selectableIds || selectableIds.has(node))) setChosen(now => pickNode(now, node, multiSelect));
  }, [ensureSelect, nodeOf, selectableIds]);
  // Whether a pick would let go of what was pressed: the thing selected pressed again. Such a pick waits the
  // double-click window (`clickActivation.js`), so a double-click on a selected part never shows it going before it
  // acts. A press on empty space clears at once: what a double-click there does (fit, leave isolation) needs no
  // selection, so nothing is lost by not waiting.
  const pickTakesAway = useCallback((found, modifiers) => {
    const hit = found?.press || null;
    const multiSelect = Boolean(modifiers?.multiSelect);
    const now = selectedRef.current;
    if (!hit) return false;
    const pressed = hit.kind ? [hit.id] : [nodeOf(hit)].flat().filter(Boolean);
    if (!pressed.length) return false;
    const next = hit.kind ? pickElements(now, pressed, multiSelect) : pickNode(now, pressed, multiSelect);
    return !pressed.every(id => next.includes(id));
  }, [nodeOf]);
  // Box select: what the box takes of the model, by a click's rules (`pickBox`, `pickOptions`): what
  // shows in it, touching it even in part. Under
  // All the faces and edges of the parts that are open and every other part as the node a click
  // takes. With them the measurements whose dimension it
  // touches, while Select picks measurements (`measureSelectHandlers`' `box`); the shell has taken
  // the annotation's ink (`RendererShell`'s `boxSelect`). Shift adds; otherwise it replaces each.
  const measureSelectRef = useRef(null);
  const handleBoxSelect = useCallback((box) => {
    measureSelectRef.current?.box(box);
    const camera = viewportRef.current?.runtimeRef.current?.camera;
    const rect = viewportRef.current?.hostRef.current?.getBoundingClientRect?.();
    const found = scene && camera && rect?.width && mode !== "none" ? scene.pickBox(box, { camera, width: rect.width, height: rect.height }, pickOptions) : [];
    const nodes = new Set();
    for (const hit of found) {
      const node = hit.kind ? "" : nodeOf(hit);
      if (node && (!selectableIds || selectableIds.has(node))) nodes.add(node);
    }
    const taken = [...nodes, ...found.filter(hit => hit.kind).map(hit => hit.id)];
    setChosen(now => (box.additive ? (taken.length ? [...new Set([...now, ...taken])] : now) : taken.length ? [...new Set(taken)] : EMPTY));
  }, [scene, mode, pickOptions, nodeOf, selectableIds]);
  // What a press would pick, which the frame names in its hover tip: the face or edge, else the node a press reaches.
  const [pointed, setPointed] = useState("");
  const handleHover = useCallback((found) => {
    const hit = found?.rest || null;
    if (!hit) { setHover(now => (now === NO_HOVER ? now : NO_HOVER)); setPointed(""); return; }
    if (hit.kind) { setHover({ parts: EMPTY, element: hit.id }); setPointed(hit.id); return; }
    const node = nodeOf(hit);
    setHover({ parts: node ? tree.nodes.get(node)?.leafPartIds || EMPTY : EMPTY, element: null });
    setPointed(node || "");
  }, [nodeOf, tree]);
  const selectActive = !previewing && Boolean(scene) && toolMode === XBF_TOOL.SELECT;
  // A pick under Explode or Clip takes Select up, as a STEP's does.
  const picking = !previewing && Boolean(scene) && toolMode === XBF_TOOL.SELECT;
  useEffect(() => { if (!picking) { setHover(NO_HOVER); setPointed(""); } }, [picking]);

  // ---- references and copies -------------------------------------------------------------------
  const facts = useXbfElementFacts({ source, fetch: engineFetch, version: loaded.revision, scene, elementIds: selectedElementIds });
  const removeFromSelection = useCallback(ids => setChosen(now => now.filter(id => !ids.includes(id))), []);
  const hoverChip = useCallback(ids => {
    if (!ids) { setHover(NO_HOVER); return; }
    const elements = ids.filter(isElementId);
    setHover(elements.length ? { parts: EMPTY, element: elements[0] } : { parts: ids, element: null });
  }, []);
  const resource = shell.frame.resource;
  // What a pick is, as its chip's card and the hover tip read it (`xbfDescriber`).
  const describe = useMemo(() => xbfDescriber({ scene, tree, facts, t }), [scene, tree, facts, t]);
  const { references, chips } = useXbfSelectionChips({ scene, tree, resource, selectedIds: selected, facts,
    onRemove: removeFromSelection, onHover: hoverChip, describe });
  promptReferencesRef.current = previewing ? NO_REFERENCES : references;
  // What a node or an element copies: its reference, the file's path with it.
  const singleChip = useCallback(ids => xbfCopyText({ scene, tree, resource, ids }), [scene, tree, resource]);
  const copy = useCallback(text => { if (text) void host.clipboard.writeText(text).catch(() => {}); }, [host.clipboard]);
  const copySelection = selected.length && !previewing ? () => copy(chips.map(chip => chip.copy).filter(Boolean).join("\n")) : null;
  const nameReference = useCallback((reference) => {
    const selector = reference?.target?.kind === "cad-selector" ? reference.target.selectors?.[0] : "";
    const chip = selector ? chips.find(item => item.selectors?.includes(selector)) : null;
    if (!chip) return "";
    return chip.compact || { name: chip.label, kind: chip.glyph };
  }, [chips]);

  // ---- double-click: a face or edge looked at, a part isolated, empty space leaves isolation or fits ----
  // A face or an edge: the view turns square to it (CAD's Normal To, `kit/camera/lookAt.js`) and
  // the gesture changes no selection itself (its first click's pick stands, below).
  const lookAt = useCallback((id) => {
    const subject = xbfLookSubject(scene, id);
    if (subject) shellRef.current?.frame.viewerRef.current?.lookAt?.(subject);
  }, [scene]);
  // The gesture's first click stands: what it selected stays selected, and a click that would have taken the
  // selection away waited and was dropped (`pickTakesAway`), so nothing is put back and nothing flickers. Under
  // Select, Explode or Clip alike: Explode and Clip stand over Select, whose mode stays underneath them, so a pick
  // under either is Select's and the tool stays in hand.
  const handleDoublePick = useCallback((clientX, clientY) => {
    const hit = pickAtClient(clientX, clientY);
    // Empty space: out of isolation, or, with nothing isolated, the model fitted (as F, and every view's double-click).
    if (!hit) { if (isolatedIdsRef.current.length) exitIsolate(); else shellRef.current?.frame.viewerRef.current?.resetZoom?.(); return; }
    if (hit.kind) { usage.used("look_at"); lookAt(hit.id); return; }
    const node = nodeOf(hit);
    if (node && assembly) { usage.used("isolate"); isolate([node], { keepSelection: true }); }
  }, [pickAtClient, exitIsolate, lookAt, nodeOf, assembly, isolate, usage]);
  // Under Measure, as a STEP's: the face or edge Measure takes there is looked at, empty space
  // leaves isolation (the presses of the gesture were Measure's own).
  const handleMeasureDoublePick = useCallback((id) => { if (id) { usage.used("look_at"); lookAt(id); } else exitIsolate(); }, [lookAt, exitIsolate, usage]);
  // Whether a pick waits the double-click window because the tool mode is not Select's. The picker runs only under
  // Select (`picking`), and Explode and Clip keep Select's mode underneath them, so no pick waits for this now: only
  // one that would take the selection away does (`pickTakesAway`).
  const deferPickRef = useRef(false);
  deferPickRef.current = toolMode !== XBF_TOOL.SELECT;
  // What Measure lights under the resting pointer: the face or edge it would take.
  const hoverElement = useCallback(id => setHover(now => (id
    ? (now.element === id && !now.parts.length ? now : { parts: EMPTY, element: id })
    : (now === NO_HOVER ? now : NO_HOVER))), []);

  // ---- the menus --------------------------------------------------------------------------------
  const zoomSelectionAvailable = selected.length > 0;
  const zoomToSelection = useCallback(() => {
    const ids = [...leavesOf(selectedRef.current.filter(id => !isElementId(id))), ...selectedRef.current.filter(isElementId)];
    const bounds = scene?.selectionBounds(ids);
    if (bounds) shellRef.current?.frame.viewerRef.current?.zoomToBounds?.(bounds);
  }, [scene, leavesOf]);
  const menuForNode = useCallback(id => xbfPartMenu({ tree, nodeId: id, assembly, hiddenIds, isolatedIds,
    selectedNodeIds, expandedIds, copyText: singleChip([...new Set([...selectedNodeIds, id])]), zoomSelectionAvailable, shape }),
  [tree, assembly, hiddenIds, isolatedIds, selectedNodeIds, expandedIds, singleChip, zoomSelectionAvailable, shape]);
  const partMenuActions = useMemo(() => Object.fromEntries(Object.entries({
    onCopyReference: menu => copy(menu.copyText),
    onSelect: (menu) => {
      if (menu.referenceId) {
        if (menu.selected && menu.referenceIds.length > 1) { setChosen(now => now.filter(id => !isElementId(id))); return; }
        setChosen(now => pickElements(now, [menu.referenceId], false));
        return;
      }
      if (menu.selected) {
        if (menu.actionNodeIds.length > 1) setChosen(EMPTY); else setChosen(now => now.filter(id => id !== menu.nodeId));
        return;
      }
      setChosen(now => pickNode(now, menu.nodeId, false));
    },
    onIsolate: menu => (menu.focused ? exitSingleIsolate(menu.nodeId) : isolate(menu.actionNodeIds)),
    onExitAllIsolate: exitIsolate,
    onHideOther: menu => hideOthers(menu.actionNodeIds),
    onHideAll: () => showAll(),
    onHide: menu => hideNodes(menu.selected && menu.actionNodeIds.length > 1 ? selectedNodeIds : menu.actionNodeIds),
    onReveal: menu => revealNodes(menu.actionNodeIds),
    onExpandSelected: menu => menu.collapsedActionNodeIds.forEach(toggleExpanded),
    onCollapseSelected: menu => menu.expandedActionNodeIds.forEach(toggleExpanded),
    onExpandAll: menu => setExpansion(now => openAllRows(now, menu.collapsedExpandableTreeNodeIds)),
    onCollapseAll: menu => setExpansion(now => shutRows(now, menu.expandedExpandableTreeNodeIds)),
    onZoomFit: () => shellRef.current?.frame.viewerRef.current?.resetZoom?.(),
    onZoomSelection: zoomToSelection,
    onSelectTangentFaces: menu => selectTangent("face", menu.tangentFaceIds),
    onSelectTangentEdges: menu => selectTangent("edge", menu.tangentEdgeIds)
  }).map(([name, action]) => [name, (menu) => { usage.used(MENU_CONTROLS[name]); ensureSelect(); return action(menu); }])),
  [copy, exitSingleIsolate, isolate, exitIsolate, hideOthers, showAll, hideNodes, selectedNodeIds, revealNodes, toggleExpanded,
    zoomToSelection, selectTangent, ensureSelect, usage]);
  // A pick as PMI's New reads it: each face with its part (the structure's prototype), its canonical
  // ref and its surface; anything else picked (a part, an edge) makes nothing.
  const pmiFaceOf = useCallback((id) => {
    const element = scene && isElementId(id) ? scene.describeElement(id) : null;
    if (!element || element.kind !== "face") return { id, part: null, ref: "", surface: null };
    return { id, part: scene.structure.instances[element.instance]?.prototype ?? null,
      ref: tree.elementRefOf(`i${element.instance}`, "face", element.ordinal, element.name), surface: scene.elementGeometry(id)?.surface || null };
  }, [scene, tree]);
  // A face's PMI menu (`pmiMenuEntries`), where the document is made from code: each kind picks the
  // faces and opens the PMI tab on its form.
  const mobile = useViewerMobile();
  const [pmiRequest, setPmiRequest] = useState(null);
  const addPmiOn = (faceIds, kind) => { ensureSelect(); setChosen(now => pickElements(now, faceIds, false)); setPmiRequest({ kind, key: Date.now() }); };
  const contextMenuItems = selectActive ? (press) => {
    const hit = pickAtClient(press.clientX, press.clientY);
    let menu = null;
    if (hit?.kind) {
      menu = xbfTopologyMenu({ elementId: hit.id, label: hit.name || hit.id, selectedElementIds,
        copyText: singleChip([...new Set([...selectedElementIds, hit.id])]), zoomSelectionAvailable });
    } else if (hit && assembly) {
      menu = menuForNode(nodeOf(hit));
    }
    menu ||= xbfModelMenu({ tree, assembly, expandedIds, hiddenCount: hiddenIds.length, zoomSelectionAvailable, shape,
      copyText: assembly ? "" : singleChip([tree.roots[0]?.selectionId].filter(Boolean)) });
    // Select tangent faces or edges where it applies: the face or edge pressed, and those of its kind selected.
    const entries = viewportMenuEntries({ ...menu, ...xbfTangentSources({ pressed: hit?.kind ? hit.id : "", selectedElementIds }) },
      { actions: partMenuActions, t });
    // A phone's view has no panel to open the form in.
    if (hit?.kind !== "face" || !pmiRef.current.editable || mobile) return entries;
    const options = pmiCreateOptions({ picked: menu.referenceIds.map(pmiFaceOf), entries: pmiRef.current.entries, pending: pmiRef.current.pending, t });
    return [...entries, ...pmiMenuEntries(options, { actions: { onAdd: option => addPmiOn(menu.referenceIds, option.kind) }, t })];
  } : null;

  // ---- the strip --------------------------------------------------------------------------------
  const bounds = scene ? boundsInUnits(sceneFramingBounds(scene), scene.units) : null;
  const effects = useModelTools({ view: viewSettings, features, store, mesh: bounds ? { bounds } : null, disabled: shell.idle });
  const selectModeMenu = useMemo(() => <SelectMenu value={selectFilter} assembly={assembly} posable={posable} disabled={shell.idle}
    onChange={value => { setSelectFilter(value); shellRef.current?.selectTool(XBF_TOOL.SELECT); }}
    tool={selectTool} onToolChange={value => { setSelectTool(value); shellRef.current?.selectTool(XBF_TOOL.SELECT); }} />,
  [selectFilter, selectTool, assembly, posable, shell.idle]);
  // Measure's chevron, a STEP's: a choice takes Measure up, as Select's takes Select up.
  const measureFilterMenu = useMemo(() => <MeasureFilterMenu value={measureFilter} disabled={shell.idle}
    onChange={value => { setMeasureFilter(value); shellRef.current?.selectTool(XBF_TOOL.MEASURE); }} />,
  [measureFilter, shell.idle]);
  const strip = [
    // Each button badged with what its tool's Filter ticks (its chevron's menu): none for All, one kind's glyph, else a funnel.
    shell.tools.own({ id: XBF_TOOL.SELECT, label: t(selectTool === "box" ? "select.boxSelect" : "tool.select"), shortcut: TOOL_SHORTCUTS.select, menu: selectModeMenu,
      icon: <SelectIcon tool={selectTool} mode={xbfSelectBadge(selectFilter, { assembly, posable })} className="size-3.5" aria-hidden="true" /> }),
    ...shell.tools.drawing.map(tool => ({ ...tool, disabled: shell.idle })),
    shell.tools.own({ id: XBF_TOOL.MEASURE, label: t("tool.measure"), shortcut: TOOL_SHORTCUTS.measure, menu: measureFilterMenu,
      icon: <MeasureIcon mode={measureBadge(measureFilter)} className="size-3.5" aria-hidden="true" />,
      onSelect: () => { if (shell.toolMode !== XBF_TOOL.MEASURE) shell.selectTool(XBF_TOOL.MEASURE); } }),
    // Clip and Explode: the shell stands them in the display column, under Style and Projection.
    ...effects
  ];
  // Under Select a press on a measurement picks it before any part under it, while Select picks measurements.
  const runtimeOf = () => viewportRef.current?.runtimeRef.current;
  const measureSelect = measureSelectHandlers(measure, runtimeOf, clearSelection, { picks: selects(selectFilter, "measurement") });
  measureSelectRef.current = measureSelect;

  // Position's knobs: Select's, while its filter ticks Position, with nothing exploded. A motion paused holds the
  // model at its frame: the knobs stand there, and a drag lets the motion go and takes over from that frame. While it
  // plays the knobs step aside (they would stand where the model was): pausing brings them back.
  const motionPlaying = motionOwns && motion?.playing === true;
  const knobsShown = selectActive && posable && selects(selectFilter, "position") && !explodeApplied && !motionPlaying;
  const knobValues = useMemo(() => (motionOwns && motion ? motion.valuesAt(motion.elapsedSec) : poseValues),
    [motionOwns, motion?.elapsedSec, motion?.activeClipId, poseValues]);
  const handles = useMemo(() => (knobsShown && knobValues ? xbfJointHandles({ kinematics, rows: positionRows, values: knobValues, scene,
    onChange: (row, value) => {
      const written = writeXbfPosition(knobValues, row, value);
      if (!written) return;
      if (motionRef.current?.enabled) motionRef.current.onRelease();
      setPoseValues(written);
    } }) : null),
  [knobsShown, kinematics, positionRows, knobValues, scene, setPoseValues]);
  const handleLayoutRef = useRef(null);

  // ---- the view's panel: the Model tree (a part file's one row too), then Parameters, then Position
  const partControls = useMemo(() => ({
    isAssemblyView: assembly, hiddenPartIds: hiddenIds, focusedNodeIds: isolatedIds, selectableNodeIds: selectableIds ? [...selectableIds] : null,
    expandedTreeNodeIds: expandedIds, onToggleTreeNode: toggleExpanded, onRevealTreeNodes: revealExpanded, onSelectTreeNode: selectTreeNode,
    onFocusTreeNode: ids => { ensureSelect(); isolate(ids); }, onUnfocusTreeNode: exitSingleIsolate, onExitAllIsolate: exitIsolate,
    onTogglePartVisibility: toggleVisibility, showAllHiddenParts: showAll,
    onHoverTreeNode: id => setHover(id ? { parts: tree.nodes.get(id)?.leafPartIds || EMPTY, element: null } : NO_HOVER),
    menuForNode, partMenuActions
  }), [assembly, hiddenIds, isolatedIds, selectableIds, expandedIds, toggleExpanded, revealExpanded, selectTreeNode, ensureSelect, isolate, exitSingleIsolate,
    exitIsolate, toggleVisibility, showAll, tree, menuForNode, partMenuActions]);
  // PMI's tab: a document's that carries PMI, or one PMI is being made for (a face's "Add datum", a
  // new one waiting in Quick Edit). A file with none has no tab for it.
  const pmiShown = Boolean(pmi.entries.length || (pmi.editable && (pmiRequest || pmi.changes.length)));
  const pmiPickedFaces = useMemo(() => (scene ? selected.map(pmiFaceOf) : EMPTY), [scene, selected, pmiFaceOf]);

  const sections = xbfPanelSections({ parts: tree.roots.length, posable: Boolean(kinematics), parameters: parameters.parameters.length });
  // The panel's tabs: the structure (the Model tree, there from the first frame, its rows arriving with the model), then
  // Parameters and Joints once the model says it has them.
  const sidebar = !scene || sections.includes("model") ? <XbfModelTree key={document.modelKey} tree={tree} active={!previewing} disabled={shell.idle} mode={shape}
    selectedIds={selected} onClearSelection={clearSelection} partControls={partControls} /> : null;
  const fileSections = scene && (pmiShown || sections.includes("parameters") || sections.includes("position")) ? <>
    {sections.includes("parameters") ? <XbfParametersSection parameters={parameters} /> : null}
    {sections.includes("position") ? <XbfPositionSection kinematics={kinematics} motion={motionOwns ? motion : null} values={poseValues || {}} couplings={poseCouplings} preset={posePreset}
      onValues={setPoseValues} onPreset={choosePreset} onReset={resetPose} /> : null}
    {pmiShown ? <PmiSection pmi={pmi} picked={pmiPickedFaces} selectedFeatureIds={selectedElementIds} moving={moving}
      request={pmiRequest} onRequestDone={() => setPmiRequest(null)} /> : null}
  </> : null;
  // Whether the model hides a point of a callout from the camera now (its leader's start, an
  // extension line's): drawn faint. Within a thousandth of the model's size, a point is on the
  // surface the ray meets, not behind it.
  const hiddenTestRef = useRef(null);
  const pmiHiddenAt = useCallback((point) => {
    const runtime = viewportRef.current?.runtimeRef.current;
    if (!scene || !runtime?.camera || !runtime.THREE) return false;
    hiddenTestRef.current ??= createHiddenTest(runtime.THREE);
    const size = restBounds ? Math.hypot(...restBounds.max.map((value, axis) => value - restBounds.min[axis])) : 0;
    return hiddenTestRef.current({ camera: runtime.camera, pick: ray => scene.pick(ray), point, tolerance: Math.max(0.05, size * 1e-3) });
  }, [scene, restBounds]);
  // A PMI's label double-clicked: its feature looked at where it is drawn, as a face is.
  const lookAtPmi = useCallback((key) => {
    const [feature] = pmiRef.current.drawnFeatureIds(key);
    if (feature) lookAt(feature);
  }, [lookAt]);
  // A part's named view picked in the PMI tab: seen down its camera, its part's box framed from
  // its direction as the viewport frames a model (`interactiveCameraFrameForBounds`), the camera
  // handed the viewer (`setPerspective`) and its section the Clip's (`usePmiViewApplied`); its PMI
  // alone drawn (`useXbfPmi`). The projection stays the person's (the Projection menu).
  const fitPmiView = useCallback(({ direction, up, bounds }) => {
    const runtime = viewportRef.current?.runtimeRef.current;
    const rect = viewportRef.current?.hostRef.current?.getBoundingClientRect?.();
    if (!runtime?.THREE || !runtime.camera || !runtime.controls || !bounds) return null;
    const frame = interactiveCameraFrameForBounds(runtime.THREE, { camera: runtime.camera, controls: runtime.controls, bounds,
      frameAspect: rect?.width && rect?.height ? rect.width / rect.height : runtime.camera.aspect, viewDirection: direction, viewUp: up });
    return frame ? { position: frame.position.toArray(), target: frame.target.toArray(), up: frame.up.toArray(), zoom: 1,
      orthographicHalfHeight: frame.halfHeight } : null;
  }, []);
  usePmiViewApplied({ applied: pmi.view, viewer: () => shellRef.current?.frame.viewerRef.current, store, fit: fitPmiView });

  // What is picked, as the frame reads it: a chip's card and the hover tip.
  // The hover tip's own short path: names from the tree, nothing measured (`xbfTipper`).
  const tip = useMemo(() => xbfTipper({ scene, tree }), [scene, tree]);
  const inspect = useMemo(() => (scene && !previewing ? { describe, tip, hovered: pointed, data: "model" } : null), [scene, previewing, describe, tip, pointed]);

  // Under Select on a phone, what is hidden or isolated and its way back, under the strip (`VisibilityRow.jsx`): there
  // the panel is a sheet over the model, so the row brings parts back without it. A desktop's panel says it over the model's left edge.
  const visibilityRow = selectActive && mobile ? <VisibilityRow hiddenCount={hiddenIds.length} disabled={shell.idle}
    onShowAll={() => { usage.used("hidden_show_all"); showAll(); }} onUndo={undoable ? () => { usage.used("hidden_undo"); undoHide(); } : null}
    isolatedCount={assembly ? isolatedIds.length : 0} onExitIsolate={() => { usage.used("hidden_exit_isolate"); exitIsolate(); }} /> : null;
  // The bar over the parts Select has picked in an assembly (`SelectionActionBar.jsx`): Isolate and Hide; the rest is
  // the view's menu.
  const barShown = selectActive && assembly && selectedNodeIds.length > 0 && !shell.idle;
  const barIsolated = barShown && selectedNodeIds.every(id => isolatedIds.includes(id));
  const barActions = barShown ? [
    { id: "isolate", label: t(barIsolated ? "tree.exitIsolate" : "tree.isolate"), active: barIsolated, icon: <Focus className="size-3" strokeWidth={2} aria-hidden="true" />,
      onSelect: () => {
        usage.used("selection_bar_isolate");
        if (barIsolated) { if (selectedNodeIds.length >= isolatedIds.length) exitIsolate(); else selectedNodeIds.forEach(exitSingleIsolate); return; }
        isolate(selectedNodeIds, { keepSelection: true });
      } },
    { id: "hide", label: t("tree.hide"), icon: <EyeOff className="size-3" strokeWidth={2} aria-hidden="true" />,
      onSelect: () => { usage.used("selection_bar_hide"); hideNodes(selectedNodeIds); } }
  ] : null;
  const barBounds = () => scene?.selectionBounds(leavesOf(selectedNodeIds)) || null;

  return <RendererShell shell={shell} tools={strip} subToolbar={measuring ? <MeasurementsBar measure={measure} /> : visibilityRow} sidebar={sidebar} previewView={previewView}
    fileSections={fileSections} jointsHoldMotion={Boolean(fileSections) && sections.includes("position")}
    inspect={inspect} promptNotes={parameters.notes}
    references={previewing ? NO_REFERENCES : references} referenceChips={previewing ? NO_REFERENCES : chips} nameReference={nameReference}
    requests={previewing ? NO_REFERENCES : pmi.changeChips} onClearRequests={pmi.clearChanges}
    onClearReferences={() => { setChosen(EMPTY); measure.select([]); }} copySelection={copySelection}
    onSelectPress={measureSelect.press} onSelectHover={measureSelect.hover} selectsAnnotations={selects(selectFilter, "annotation")}
    boxSelect={{ enabled: picking && selectTool === "box", onBox: handleBoxSelect,
      // Off the model as it is drawn -- not on a surface, nor on an edge's line (`XBF_PICK_PIXELS.edgeDrawn`,
      // not a click's reach) -- nor on a measurement: a press just beside a part, where a box round it starts, draws the box.
      mayStart: event => !modelAt(event.clientX, event.clientY, XBF_PICK_PIXELS.edgeDrawn) && !measureSelect.under(event) }}
    inkTouches={inkTouches} contextMenuItems={contextMenuItems} doubleClickFits={false}
    zoomToSelection={{ run: zoomToSelection, available: zoomSelectionAvailable }}
    viewportOverlay={viewport => {
      viewportRef.current = viewport;
      return <>
        <XbfMeasureOverlay viewport={viewport} scene={scene} measure={measure} picking={measuring} preview={shell.previewing}
          filter={measureFilter} source={source} fetch={engineFetch} onHoverElement={hoverElement} onDoublePick={handleMeasureDoublePick} />
        {handles ? <JointHandleOverlay handles={handles} layoutSeamRef={handleLayoutRef} {...viewport} /> : null}
        {!previewing && pmi.items.length ? <PmiOverlay viewport={viewport} items={pmi.items} interactive={selectActive}
          onSelect={key => { ensureSelect(); setPmiPicked(key); }} onHover={pmi.hover} onMove={pmi.move} onLookAt={lookAtPmi} hiddenAt={pmiHiddenAt} /> : null}
        <XbfPick viewport={viewport} scene={picker} enabled={picking} onPick={handlePick} onHover={handleHover} onDoublePick={handleDoublePick}
        {barActions ? <SelectionActionBar runtimeRef={viewport.runtimeRef} viewerReadyTick={viewport.viewerReadyTick} bounds={barBounds}
          boundsKey={`${selectedNodeIds.join(",")}:${loaded.revision}`} label={t("selection.actions")}
          actions={barActions} /> : null}
        <XbfPick viewport={viewport} scene={picker} enabled={picking} onPick={handlePick} takesAway={pickTakesAway} onHover={handleHover} onDoublePick={handleDoublePick}
          deferRef={deferPickRef} pointerTypeRef={pointerTypeRef} />
      </>;
    }} />;
}

// A press that moves further than this, in CSS pixels, is a drag of the camera, not a click (`usePointerPick`'s).
const FINE_TAP_SLOP_PX = 4;
const COARSE_TAP_SLOP_PX = 12;

/**
 * Select's pointer: taps and the resting pointer through the picker (`usePointerPick`), and what
 * each press is made with (`pointerTypeRef`), heard before the pick's own listener hears it. A tap
 * activates as a STEP's did (`clickActivation.js`): at once, but for the second click of a
 * double-click, which the `dblclick` owns (`onDoublePick`, told whether the first click picked),
 * and a tap that would take the selection away (`takesAway`), which waits the double-click window
 * (`deferRef` would hold one under a tool mode other than Select's, but the picker runs only under
 * Select). A finger double-clicks too: its double tap arrives as a `dblclick`
 * (`kit/viewport/touchGestures.js`), and as a finger's press carries no count from the browser, the
 * second tap of one is counted here by the same window.
 */
function XbfPick({ viewport, scene, enabled, onPick, takesAway, onHover, onDoublePick, deferRef, pointerTypeRef }) {
  const { hostRef, runtimeRef, viewerReadyTick } = viewport;
  const callbacks = useRef(null);
  callbacks.current = { onPick, onDoublePick, takesAway };
  // The browser's count of the press just released in its click sequence (`detail`: 2 for a double-click's second).
  const countRef = useRef(0);
  const activation = useMemo(() => createClickActivation({ commit: (found, options) => callbacks.current.onPick(found, options) }), []);
  useEffect(() => {
    const host = hostRef.current;
    if (!enabled || !host) return undefined;
    const coarseDefault = prefersCoarsePointer();
    const slop = pointerType => (pointerType === "touch" || pointerType === "pen" || coarseDefault ? COARSE_TAP_SLOP_PX : FINE_TAP_SLOP_PX);
    const onCanvas = event => event.target === runtimeRef.current?.renderer?.domElement;
    const touches = new Set();
    let press = null;
    // The last finger's tap, by which the next is counted as a double tap's second.
    let lastTap = null;
    // Heard before the pick's own listeners: the press's count is known when it is taken.
    const down = (event) => {
      pointerTypeRef.current = event.pointerType || "";
      if (event.pointerType === "touch") {
        touches.add(event.pointerId);
        // A second finger is a camera gesture: no click waits through it.
        if (touches.size > 1) { press = null; activation.cancel(); return; }
      }
      // A right press is the viewport's menu: no click waits through it either.
      if (event.button !== 0) { if (event.button === 2) activation.cancel(); return; }
      const second = event.pointerType === "touch" && lastTap && event.timeStamp - lastTap.at <= DOUBLE_TAP_MS
        && Math.hypot(event.clientX - lastTap.x, event.clientY - lastTap.y) <= DOUBLE_TAP_SLOP_PX;
      press = onCanvas(event) ? { x: event.clientX, y: event.clientY, pointerId: event.pointerId, pointerType: event.pointerType || "",
        count: event.pointerType === "touch" ? (second ? 2 : 1) : Number(event.detail) || 0, moved: false } : null;
    };
    // The mouse event behind the press carries the browser's count.
    const mouseDown = (event) => { if (press && event.button === 0) press.count = Math.max(press.count, Number(event.detail) || 0); };
    const move = (event) => {
      if (press?.pointerId === event.pointerId && Math.hypot(event.clientX - press.x, event.clientY - press.y) > slop(press.pointerType)) press.moved = true;
    };
    const up = (event) => {
      touches.delete(event.pointerId);
      const started = press;
      press = null;
      if (!started || event.button !== 0 || event.pointerId !== started.pointerId) return;
      countRef.current = started.count;
      // A press that was no tap (a drag of the camera): a fresh gesture's forgets an earlier click.
      const missed = started.moved || Math.hypot(event.clientX - started.x, event.clientY - started.y) > slop(started.pointerType);
      if (missed) activation.miss(started.count);
      if (started.pointerType === "touch") lastTap = missed || started.count >= 2 ? null : { x: event.clientX, y: event.clientY, at: event.timeStamp };
    };
    const cancel = (event) => {
      touches.delete(event.pointerId);
      if (press?.pointerId === event.pointerId) activation.miss(press.count);
      press = null;
    };
    const dblclick = (event) => {
      if (!onCanvas(event)) return;
      // A click still waiting (the gesture's second, or one that would take the selection away) is dropped.
      activation.double();
      callbacks.current.onDoublePick?.(event.clientX, event.clientY);
    };
    host.addEventListener("pointerdown", down, true);
    host.addEventListener("mousedown", mouseDown, true);
    host.addEventListener("pointermove", move, true);
    host.addEventListener("pointerup", up, true);
    host.addEventListener("pointercancel", cancel, true);
    host.addEventListener("dblclick", dblclick);
    return () => {
      host.removeEventListener("pointerdown", down, true);
      host.removeEventListener("mousedown", mouseDown, true);
      host.removeEventListener("pointermove", move, true);
      host.removeEventListener("pointerup", up, true);
      host.removeEventListener("pointercancel", cancel, true);
      host.removeEventListener("dblclick", dblclick);
      // A click still waiting belongs to the tool it was made under.
      activation.cancel();
    };
  }, [enabled, hostRef, runtimeRef, viewerReadyTick, pointerTypeRef, activation]);
  usePointerPick({
    viewport, scene, enabled, onHover, touchAdds: true,
    onPick: (found, modifiers) => activation.tap(countRef.current, found, modifiers, {
      wait: Boolean(deferRef.current) || Boolean(callbacks.current.takesAway?.(found, modifiers)),
      // A finger's double-click window is its double tap's.
      waitMs: pointerTypeRef.current === "touch" ? DOUBLE_TAP_MS : undefined }),
    sameHit: (left, right) => (left?.rest?.id || "") === (right?.rest?.id || "")
  });
  return null;
}

export default function XbfRenderer(props) {
  const { data, ...view } = props;
  return <XbfSurface key={JSON.stringify([view.source.id, view.file.path])} view={view} data={data} />;
}
