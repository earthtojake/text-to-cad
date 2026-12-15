import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { MousePointer2 } from "lucide-react";
import { scenePartCount } from "@cad/core/common/viewSettings.js";
import { buildMeshScene } from "@cad/core/lib/render/meshScene.js";
import { loadStlBodies } from "@cad/core/lib/render/stlMeshWorkerClient.js";
import { useExportView } from "../../export/context.js";
import { useViewerMobile } from "../../file-viewer/responsive.js";
import { useViewerHost } from "../../host/context.js";
import { useControlUsage } from "../../usage/controls.js";
import RendererShell from "../kit/shell/RendererShell.jsx";
import { usePreviewState, useRendererShell } from "../kit/shell/useRendererShell.js";
import { usePreviewScene } from "../kit/shell/usePreviewScene.js";
import { documentAlert } from "../kit/status/loadAlerts.js";
import { useMotionExclusion } from "../kit/tools/model-effects/motionExclusion.js";
import { useSceneToolState, useSceneTools } from "../kit/tools/sceneTools.jsx";
import { PointerPick } from "../kit/tools/select/usePointerPick.js";
import { sceneCopyText, useSceneDescribe, useSceneInspect, useSceneReferences } from "../kit/tools/select/sceneReferences.jsx";
import { sceneMenuEntries } from "../kit/tools/select/sceneMenu.js";
import { useSceneSelection } from "../kit/tools/select/useSceneSelection.js";
import { useSceneVisibility } from "../kit/tools/select/useSceneVisibility.js";
import VisibilityRow from "../kit/tools/select/VisibilityRow.jsx";
import SceneTreeSection from "../kit/inspector/SceneTreeSection.jsx";
import { useDocument } from "../workspace/useDocument.js";
import { useDeclinedSelectReference, useDocumentResource, useViewServices } from "../workspace/viewServices.js";
import { GLB_DECLINED_LIVE_COMMANDS, MEASURED_TOOL_MODES, MESH_DECLINED_LIVE_COMMANDS, MESH_TOOL, STL_TOOL_MODES } from "./tools.js";
import { useGlbAnimation } from "./useGlbAnimation.js";
import { MESH_OPENING, heldMesh, meshReader, rememberMesh, releaseMesh } from "./meshReader.js";
import { meshMadeOf, meshView } from "./view.js";
import { TOOL_SHORTCUTS } from "../kit/tools/toolShortcuts.js";
import { useI18n } from "@cad/ui/i18n";

const SELECT_ICON = <MousePointer2 className="size-3" strokeWidth={2} aria-hidden="true" />;
const NO_REFERENCES = Object.freeze([]);
const EXPLODE_OFF = Object.freeze({ exploded: { enabled: false, amount: 0 } });
const CLIP_OFF = Object.freeze({ clip: { enabled: false, axis: "x", invert: false } });
const suffixKind = path => String(path || "").split(/[?#]/)[0].split(".").pop().toLowerCase();

/**
 * An STL that holds fewer whole triangles than its header counts (`meshReader.js`'s `readShort`: `held` of `stated`):
 * those it holds are drawn, and the card says part of the model may be missing. A warning the person can put away and
 * work on under; nothing to retry or report, since reading the same bytes again reads the same triangles.
 */
function readShortAlert(fileRef, { held, stated }, t, locale) {
  const number = value => new Intl.NumberFormat(locale).format(value);
  return { severity: "warning", blocking: false, reportable: false, summary: t("alert.readShort.summary"),
    title: t("alert.readShort.title"), message: t("alert.readShort.message", { file: fileRef, held: number(held), stated: number(stated) }),
    recovery: t("alert.readShort.recovery") };
}

/**
 * An STL's bodies (`stlBodies.js`, split in the STL worker), once its first scene -- one body, the whole file -- is on
 * screen: a scene of a body a part in its place where there are several, owned here, else null.
 */
function useStlBodies(value, name) {
  const [parted, setParted] = useState(null);
  useEffect(() => {
    const meshData = value?.meshData;
    if (!value?.scene || !meshData || meshData.parts?.length) return undefined;
    const controller = new AbortController();
    let made = null;
    // A split that fails keeps the scene shown.
    loadStlBodies(meshData, { signal: controller.signal }).then((bodies) => {
      if (controller.signal.aborted || !(bodies.parts?.length > 1)) return;
      made = buildMeshScene(THREE, bodies, { name });
      setParted({ of: value, scene: made });
    }, () => {});
    return () => { controller.abort(); made?.dispose(); };
  }, [value, name]);
  return parted?.of === value ? parted.scene : null;
}

/**
 * ONE renderer for the mesh files -- an STL, a 3MF, a GLB -- over one reader (`meshReader.js`) and one set of tools:
 * what differs by format is the reader's value's (`kind`, its scene, an STL's decode, its unit) and the scene's (a GLB's
 * clips and rigid nodes, a 3MF's or an STL's objects), never a second file.
 */
function MeshSurface({ view, data }) {
  const { t, locale } = useI18n();
  const host = useViewerHost();
  const workspace = useViewServices({ view, data });
  const { client } = workspace;
  // The file on screen, read from its document and followed as it changes (`useDocument`): a GLB changes when any of
  // its files does, its own or one it names beside it. One no longer there has the host reopen it, once.
  // An STL or a 3MF opened again is drawn at once of the decode the page still holds, and read only where it moved.
  const read = useMemo(() => meshReader({ name: view.file.name }), [view.file.name]);
  const adopt = useCallback((_value, document) => { rememberMesh(client.documents, view.file.path, document); }, [client, view.file.path]);
  const loaded = useDocument({ documents: client.documents, file: view.file.path, read, release: releaseMesh, adopt, opening: MESH_OPENING,
    onGone: view.reload, initial: () => heldMesh(client.documents, view.file.path, view.file.name) });
  const resource = useDocumentResource(view.file, loaded.version);
  const value = loaded.value;
  // What its type says a file of it is made of (`view.js`), known before the file is read.
  const made = meshMadeOf(value?.kind || loaded.document?.kind || suffixKind(view.file.path));
  const glb = made.of === "nodes";
  // An STL draws its bodies once they are split; anything else its value's scene.
  const bodies = useStlBodies(value, view.file.name);
  const scene = bodies || value?.scene || null;
  // An STL cut short draws the triangles it holds, under a warning that counts them (`readShort`), when nothing else is said.
  const loadAlert = useMemo(() => documentAlert(loaded, { name: workspace.modelKey, t, empty: Boolean(value?.empty), sliced: Boolean(value?.sliced) })
    || (value?.readShort ? readShortAlert(workspace.modelKey, value.readShort, t, locale) : null), [loaded, value, workspace.modelKey, t, locale]);
  // A GLB and a 3MF have a unit; an STL has bodies (`stlBodies.js`) and no unit, so nothing to measure in.
  const measurable = made.unit;
  const toolModes = measurable ? MEASURED_TOOL_MODES : STL_TOOL_MODES;

  const shellRef = useRef(null);
  const sceneRef = useRef(scene);
  sceneRef.current = scene;
  // A GLB's clips: a routine let go puts its nodes back at rest, under Explode's -- Explode puts them back out.
  const animation = useGlbAnimation(scene?.document || null, () => { sceneRef.current?.syncExplode?.(); shellRef.current?.requestRender(); });
  const preview = usePreviewState();
  const previewing = preview.previewing;
  // A routine takes the nodes where they were authored: Explode lets go of them before it plays,
  // so the routine starts from (and goes back to) rest, never from where Explode put them.
  const explodeAppliedRef = useRef(false);
  const routine = useMemo(() => {
    if (!animation) return null;
    const settle = run => (...args) => {
      if (explodeAppliedRef.current) {
        sceneRef.current?.setExplode?.(0);
        shellRef.current?.viewSettings.store.patch(EXPLODE_OFF);
      }
      return run(...args);
    };
    return { ...animation, onPlayToggle: settle(animation.onPlayToggle), onScrub: settle(animation.onScrub),
      onClipSelect: settle(animation.onClipSelect), onRestart: settle(animation.onRestart) };
  }, [animation]);

  // ---- tools: Select (its parts), Draw, Measure where the file has a unit, Explode where it moves apart, Clip ------
  const tools = useSceneToolState({ toolModes, previewing, fileKey: workspace.modelKey, revision: loaded.version,
    measurable, resource: resource });
  const { measure } = tools;
  const requestHighlightFrame = useCallback(() => shellRef.current?.requestFrame?.(), []);
  const selection = useSceneSelection({ scene, requestRender: requestHighlightFrame });
  const selectionRef = useRef(selection);
  selectionRef.current = selection;
  // An STL's bodies arrive after its first scene (one body, the whole file): what was picked in it goes, since its
  // `b1` now names the largest body.
  useEffect(() => { if (bodies) selectionRef.current.clear(); }, [bodies]);
  // What is hidden and isolated (`useSceneVisibility.js`), a row's parts or a whole file's: the scene told, the frame
  // drawn and the file's view saved, so they come back with the file.
  const [stored] = useState(() => view.state);
  const requestVisibilityRender = useCallback(() => { shellRef.current?.requestRender(); shellRef.current?.scheduleStateSave(); }, []);
  const visibility = useSceneVisibility({ scene, selection, stored, revision: loaded.version, requestRender: requestVisibilityRender });
  const visibilityRef = useRef(visibility);
  visibilityRef.current = visibility;
  // Parts where the file has several objects, bodies or meshes to colour; Explode where it has several rigid nodes that
  // draw (`glbScene.js`).
  const features = useMemo(() => meshView.features({ parts: scenePartCount(scene), explodeParts: scene?.explodeParts || 0 }), [scene]);
  const live = useMemo(() => ({
    declined: glb ? GLB_DECLINED_LIVE_COMMANDS : MESH_DECLINED_LIVE_COMMANDS,
    commands: { clearSelection: () => selectionRef.current.clear() },
    state: () => ({ [glb ? "selectedNodes" : "selectedObjects"]: [...selectionRef.current.selected] })
  }), [glb]);
  const measureRef = useRef(measure);
  measureRef.current = measure;
  const escape = useMemo(() => ({
    active: selection.active || measure.drafting || measure.selected.length > 0 || visibility.isolated.length > 0,
    // Escape cancels a measurement in progress, then lets go of what is picked, then of the isolation.
    handle: ({ toolInHand = false } = {}) => {
      const now = measureRef.current;
      if (now.drafting) { now.cancelDraft(); return true; }
      // The tool in hand goes down first (the shell's), keeping what is picked, as a STEP's Escape does.
      if (toolInHand) return false;
      if (now.selected.length) { now.select([]); return true; }
      if (selectionRef.current.active) { selectionRef.current.clear(); return true; }
      if (visibilityRef.current.isolated.length) { visibilityRef.current.exitIsolate(); return true; }
      return false;
    }
  }), [selection.active, measure.drafting, measure.selected.length, visibility.isolated.length]);

  const shell = useRendererShell({
    view, services: workspace.services, resource: resource, modelKey: workspace.modelKey, revisionKey: loaded.version,
    features, toolModes, tool: tools.tool, previewable: true, preview, scene, sceneEffects: true,
    load: { busy: loaded.busy && !scene, updating: loaded.updating, progress: loaded.progress, alert: loadAlert },
    animation: routine, live, escape, deleteSelection: measure.removeSelected, rendererState: visibility.rendererState,
    // A prompt's annotation is in the scene's coordinates: the file's own unit, a GLB's millimetres.
    annotationUnits: value?.annotationUnits ?? ""
  });
  shellRef.current = shell;
  useDeclinedSelectReference(workspace);

  // ---- one motion at a time: Explode, the routine and Clip --------------------------------
  const { view: viewSettings, store } = shell.viewSettings;
  const explodeApplied = Boolean(viewSettings.exploded?.enabled && viewSettings.exploded.amount > 0);
  const clipApplied = Boolean(viewSettings.clip?.enabled);
  explodeAppliedRef.current = explodeApplied;
  useMotionExclusion(workspace.modelKey, {
    explode: { applied: explodeApplied, reset: () => store.patch(EXPLODE_OFF) },
    clip: { applied: clipApplied, reset: () => store.patch(CLIP_OFF) },
    animation: { applied: Boolean(animation?.enabled), reset: () => animation?.onRelease() }
  });

  // ---- Preview: its own scene, the editor's sibling over its geometry, and a GLB's own routine ---
  const previewScene = usePreviewScene(scene, previewing);
  const previewAnimation = useGlbAnimation(previewScene?.document || null, () => shell.frame.previewViewRef.current?.requestRender?.());
  const previewView = useMemo(() => ({ scene: previewScene, animation: previewAnimation }), [previewScene, previewAnimation]);

  // Export converts the file shown to the other mesh kinds: the document's own exports, written in the page by the view
  // core from its file. A document with none offers none.
  const exportView = useMemo(() => scene && loaded.document?.exports && !host.environment.compact ? {
    doc: loaded.document.id, revision: loaded.version, file: view.file.path, name: view.file.name, exports: loaded.document.exports
  } : null, [scene, loaded.document, loaded.version, host.environment.compact, view.file.path, view.file.name]);
  useExportView(exportView);
  const sceneTools = useSceneTools({ shell, scene, features, state: tools, measurable, clearParts: selection.clear });
  const selectActive = !previewing && Boolean(scene) && shell.toolMode === MESH_TOOL.SELECT;
  // Select picks a GLB's nodes, a 3MF's objects and an STL's bodies.
  const strip = [shell.tools.own({ id: MESH_TOOL.SELECT, label: t("tool.select"), shortcut: TOOL_SHORTCUTS.select, icon: SELECT_ICON }), ...sceneTools.tools];
  // The picked parts, as references (`model.glb#n12`, `model.3mf#o2.1`, `model.stl#b2`).
  const { references, chips } = useSceneReferences({ scene, selection, resource: shell.frame.resource, subject: host.promptSubject });
  const resourcePath = shell.frame.resource?.path;
  const namePart = useCallback(reference => {
    const id = reference?.resource?.path === resourcePath && reference.target?.kind === "cad-selector" ? reference.target.selectors[0] : "";
    const part = id ? sceneRef.current?.describePart?.(id) : null;
    return part ? { name: part.name, kind: "solid" } : "";
  }, [resourcePath]);
  const handlePick = useCallback((hit, modifiers) => {
    selection.pick(hit, modifiers);
    if (hit && !modifiers?.multiSelect) measureRef.current.select([]);
  }, [selection.pick]);

  // The view's menu, under Select (`kit/tools/select/sceneMenu.js`): the reference, Select and Isolate, what is shown,
  // the framing.
  const viewportRef = useRef(null);
  const contextMenuItems = scene && !previewing && shell.toolMode === MESH_TOOL.SELECT ? press => sceneMenuEntries({
    press, viewport: viewportRef.current, scene, selected: selectionRef.current.selected, t,
    copyText: hit => sceneCopyText(shell.frame.resource, [...new Set([...selectionRef.current.selected, hit.id])], host.promptSubject),
    onCopy: text => { void Promise.resolve(host.clipboard.writeText(text)).catch(() => {}); },
    onSelect: (hit, selected) => selection.select(hit.id, { multiSelect: selected }),
    viewer: () => shellRef.current?.frame.viewerRef.current || null, visibility
  }) : null;

  const zoomToSelection = {
    available: selection.selected.length > 0 && Boolean(scene?.selectionBounds),
    run: () => { const box = scene?.selectionBounds?.(selectionRef.current.selected); if (box) shellRef.current?.frame.viewerRef.current?.zoomToBounds?.(box); }
  };

  // The view's panel, from the first frame: the Model tab, the file's nodes, objects or bodies (`SceneTreeSection.jsx`),
  // a row each, a pick in it taking Select up and picking the part as a press on the model does; empty while the file
  // loads. A file of one part has its one row; a GLB with no node, its one row too, the file's, which picks nothing.
  const tree = useMemo(() => (scene ? glb && !scene.nodeTree?.length ? [{ id: "file", label: view.file.name, part: null, children: [] }] : scene.nodeTree : null),
    [scene, glb, view.file.name]);
  const sidebar = <SceneTreeSection tree={tree} selection={selection} active={!previewing} visibility={visibility}
    onPick={() => { if (shellRef.current?.toolMode !== MESH_TOOL.SELECT) shellRef.current?.selectTool(MESH_TOOL.SELECT); }} />;
  // What is picked, as the frame reads it: the hover tip, and the chips' cards' rows.
  const described = useSceneDescribe(scene);
  const inspect = useSceneInspect({ scene: previewing ? null : scene, selection, describe: described });

  // Under Select on a phone, what is hidden or isolated and its way back, under the strip (`VisibilityRow.jsx`): there
  // the panel is a sheet over the model. A desktop's panel says it over the model's left edge.
  const usage = useControlUsage();
  const mobile = useViewerMobile();
  const visibilityRow = selectActive && mobile ? <VisibilityRow hiddenCount={visibility.hidden.length} disabled={shell.idle}
    onShowAll={() => { usage.used("hidden_show_all"); visibility.showAll(); }}
    onUndo={visibility.undoable ? () => { usage.used("hidden_undo"); visibility.undoHide(); } : null}
    isolatedCount={visibility.isolated.length} onExitIsolate={() => { usage.used("hidden_exit_isolate"); visibility.exitIsolate(); }} /> : null;
  return <RendererShell shell={shell} tools={strip} contextMenuItems={contextMenuItems} zoomToSelection={zoomToSelection} subToolbar={sceneTools.subToolbar ?? visibilityRow} previewView={previewView}
    inspect={inspect} sidebar={sidebar}
    references={previewing ? NO_REFERENCES : references} referenceChips={previewing ? NO_REFERENCES : chips} nameReference={namePart}
    onClearReferences={() => { selection.clear(); measure.select([]); }}
    onSelectPress={sceneTools.onSelectPress} onSelectHover={sceneTools.onSelectHover}
    viewportOverlay={viewport => { viewportRef.current = viewport; return <>
      {sceneTools.overlay(viewport)}
      <PointerPick viewport={viewport} scene={scene} enabled={selectActive} onPick={handlePick} onHover={selection.hoverHit} takesAway={selection.takesAway} touchAdds />
    </>; }} />;
}

export default function MeshRenderer(props) {
  const { data, ...view } = props;
  return <MeshSurface key={JSON.stringify([view.source.id, view.file.path])} view={view} data={data} />;
}
