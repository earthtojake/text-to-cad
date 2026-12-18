import { useCallback, useMemo, useRef, useState } from "react";
import { MousePointer2 } from "lucide-react";
import { scenePartCount, viewFeaturesForKind } from "@cad/core/common/viewSettings.js";
import { useExportView } from "../../export/context.js";
import { useViewerHost } from "../../host/context.js";
import { useViewerMobile } from "../../file-viewer/responsive.js";
import { useControlUsage } from "../../usage/controls.js";
import RendererShell from "../kit/shell/RendererShell.jsx";
import { usePreviewState, useRendererShell } from "../kit/shell/useRendererShell.js";
import { usePreviewScene } from "../kit/shell/usePreviewScene.js";
import { useMotionExclusion } from "../kit/tools/model-effects/motionExclusion.js";
import { useSceneToolState, useSceneTools } from "../kit/tools/sceneTools.jsx";
import { PointerPick } from "../kit/tools/select/usePointerPick.js";
import { sceneCopyText, useSceneDescribe, useSceneInspect, useSceneReferences } from "../kit/tools/select/sceneReferences.jsx";
import { sceneMenuEntries } from "../kit/tools/select/sceneMenu.js";
import { useSceneSelection } from "../kit/tools/select/useSceneSelection.js";
import { useSceneVisibility } from "../kit/tools/select/useSceneVisibility.js";
import VisibilityRow from "../kit/tools/select/VisibilityRow.jsx";
import SceneTreeSection from "../kit/inspector/SceneTreeSection.jsx";
import { useDeclinedSelectReference, useWorkspaceDocument, workspaceLoadAlert } from "../workspace/useWorkspaceDocument.js";
import { GLB_DECLINED_LIVE_COMMANDS, GLB_TOOL, GLB_TOOL_MODES } from "./tools.js";
import { useGlbAnimation } from "./useGlbAnimation.js";
import { useGlbScene } from "./useGlbScene.js";
import { TOOL_SHORTCUTS } from "../kit/tools/toolShortcuts.js";
import { useI18n } from "@cad/ui/i18n";

const SELECT_ICON = <MousePointer2 className="size-3" strokeWidth={2} aria-hidden="true" />;
const NO_REFERENCES = Object.freeze([]);
const EXPLODE_OFF = Object.freeze({ exploded: { enabled: false, amount: 0 } });
const CLIP_OFF = Object.freeze({ clip: { enabled: false, axis: "x", invert: false } });

const NAMES_SAID = 3;

/**
 * What a `.blend` holds that only Blender draws (`useGlbScene`'s `left`): the objects drawn without their modifiers, and
 * those not drawn. A warning the person can put away and work on under; null where the whole file is drawn.
 */
function blendLeftAlert(left, t, locale) {
  if (!left) return null;
  const said = names => names.length > NAMES_SAID
    ? t("alert.blend.more", { names: names.slice(0, NAMES_SAID).join(", "), count: names.length - NAMES_SAID })
    : new Intl.ListFormat(locale).format(names);
  const missing = [...left.shapes, ...left.linked];
  const sentences = [
    left.modifiers.length ? t("alert.blend.modifiers", { names: said(left.modifiers) }) : "",
    missing.length ? t("alert.blend.shapes", { names: said(missing) }) : "",
    left.images ? t("alert.blend.images") : ""
  ].filter(Boolean);
  return sentences.length ? { severity: "warning", blocking: false, reportable: false, summary: t("alert.blend.summary"),
    title: t("alert.blend.title"), message: sentences.join(" "), recovery: t("alert.blend.recovery") } : null;
}

function GlbSurface({ view, data }) {
  const { t, locale } = useI18n();
  const document = useWorkspaceDocument({ view, data });
  const loaded = useGlbScene({ entry: document.entry, resources: document.client.resources });
  const scene = loaded.scene;
  const loadAlert = useMemo(() => workspaceLoadAlert({
    catalogError: document.catalogError, error: loaded.error, modelKey: document.modelKey, hasScene: Boolean(scene), t
  }) || blendLeftAlert(loaded.left, t, locale), [document.catalogError, loaded.error, loaded.left, document.modelKey, scene, t, locale]);

  const shellRef = useRef(null);
  const sceneRef = useRef(scene);
  sceneRef.current = scene;
  // A routine let go puts its nodes back at rest, under Explode's: Explode puts them back out.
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

  // ---- tools: Select (its nodes), Annotate, Measure, Explode, Clip --------------------------
  const tools = useSceneToolState({ toolModes: GLB_TOOL_MODES, previewing, fileKey: document.modelKey, revision: loaded.revision,
    measurable: true, resource: document.resource });
  const { measure } = tools;
  const requestHighlightFrame = useCallback(() => shellRef.current?.requestFrame?.(), []);
  const selection = useSceneSelection({ scene, requestRender: requestHighlightFrame });
  const selectionRef = useRef(selection);
  selectionRef.current = selection;
  // What is hidden and isolated (`useSceneVisibility.js`): the scene told, the frame drawn and the file's view saved.
  const [stored] = useState(() => view.state);
  const requestVisibilityRender = useCallback(() => { shellRef.current?.requestRender(); shellRef.current?.scheduleStateSave(); }, []);
  const visibility = useSceneVisibility({ scene, selection, stored, revision: loaded.revision, requestRender: requestVisibilityRender });
  const visibilityRef = useRef(visibility);
  visibilityRef.current = visibility;
  // Parts where the file has several meshes to colour, Explode where it has several rigid nodes that draw (`glbScene.js`).
  const features = useMemo(() => viewFeaturesForKind("glb", { parts: scenePartCount(scene), explodeParts: scene?.explodeParts || 0 }), [scene]);
  const live = useMemo(() => ({
    declined: GLB_DECLINED_LIVE_COMMANDS,
    commands: { clearSelection: () => selectionRef.current.clear() },
    state: () => ({ selectedNodes: [...selectionRef.current.selected] })
  }), []);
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
    view, services: document.services, resource: document.resource, modelKey: document.modelKey, revisionKey: loaded.revision,
    features, toolModes: GLB_TOOL_MODES, tool: tools.tool, previewable: true, preview, scene, sceneEffects: true,
    load: { busy: loaded.busy && !scene, updating: loaded.busy && Boolean(scene), progress: loaded.progress, alert: loadAlert,
      // No snapshot command draws a `.blend`, so its prompt goes without the view.
      replayUnavailable: loaded.left ? t("alert.blend.promptView") : "" },
    animation: routine, live, escape, deleteSelection: measure.removeSelected, rendererState: visibility.rendererState
  });
  shellRef.current = shell;
  useDeclinedSelectReference(document);

  // ---- one motion at a time: Explode, the routine and Clip --------------------------------
  const { view: viewSettings, store } = shell.viewSettings;
  const explodeApplied = Boolean(viewSettings.exploded?.enabled && viewSettings.exploded.amount > 0);
  const clipApplied = Boolean(viewSettings.clip?.enabled);
  explodeAppliedRef.current = explodeApplied;
  useMotionExclusion(document.modelKey, {
    explode: { applied: explodeApplied, reset: () => store.patch(EXPLODE_OFF) },
    clip: { applied: clipApplied, reset: () => store.patch(CLIP_OFF) },
    animation: { applied: Boolean(animation?.enabled), reset: () => animation?.onRelease() }
  });

  // ---- Preview: its own scene, the editor's sibling over its geometry, and its own routine ---
  const previewScene = usePreviewScene(scene, previewing);
  const previewAnimation = useGlbAnimation(previewScene?.document || null, () => shell.frame.previewViewRef.current?.requestRender?.());
  const previewView = useMemo(() => ({ scene: previewScene, animation: previewAnimation }), [previewScene, previewAnimation]);

  // Export converts the file shown to the other two mesh kinds: its path names it and the bytes on
  // screen (their catalog hash) are its revision; the server refuses a file that has changed since.
  const host = useViewerHost();
  const exportView = useMemo(() => scene && loaded.revision && document.modelKey && !host.environment.compact ? {
    doc: document.modelKey, revision: loaded.revision, file: view.file.path, name: view.file.name
  } : null, [scene, loaded.revision, document.modelKey, host.environment.compact, view.file.path, view.file.name]);
  useExportView(exportView);
  const sceneTools = useSceneTools({ shell, scene, features, state: tools, measurable: true, clearParts: selection.clear });
  const selectActive = !previewing && Boolean(scene) && shell.toolMode === GLB_TOOL.SELECT;
  const strip = [shell.tools.own({ id: GLB_TOOL.SELECT, label: t("tool.select"), shortcut: TOOL_SHORTCUTS.select, icon: SELECT_ICON }), ...sceneTools.tools];
  const { references, chips } = useSceneReferences({ scene, selection, resource: shell.frame.resource });
  const resourcePath = shell.frame.resource?.path;
  const nameNode = useCallback(reference => {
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
  const contextMenuItems = scene && !previewing && shell.toolMode === GLB_TOOL.SELECT ? press => sceneMenuEntries({
    press, viewport: viewportRef.current, scene, selected: selectionRef.current.selected, t,
    copyText: hit => sceneCopyText(shell.frame.resource, [...new Set([...selectionRef.current.selected, hit.id])]),
    onCopy: text => { void Promise.resolve(host.clipboard.writeText(text)).catch(() => {}); },
    onSelect: (hit, selected) => selection.select(hit.id, { multiSelect: selected }),
    viewer: () => shellRef.current?.frame.viewerRef.current || null, visibility
  }) : null;

  const zoomToSelection = {
    available: selection.selected.length > 0 && Boolean(scene?.selectionBounds),
    run: () => { const box = scene?.selectionBounds?.(selectionRef.current.selected); if (box) shellRef.current?.frame.viewerRef.current?.zoomToBounds?.(box); }
  };

  // The view's panel, from the first frame: the Model tab, the file's node tree (`SceneTreeSection.jsx`), a row a node,
  // a pick in it taking Select up and picking the node as a press on the model does; empty while the file loads. A GLB
  // of one node has its one row, and one with no node its one row too, the file's, which picks nothing.
  const tree = useMemo(() => (scene ? scene.nodeTree?.length ? scene.nodeTree : [{ id: "file", label: view.file.name, part: null, children: [] }] : null),
    [scene, view.file.name]);
  const sidebar = <SceneTreeSection tree={tree} selection={selection} active={!previewing} visibility={visibility}
    onPick={() => { if (shellRef.current?.toolMode !== GLB_TOOL.SELECT) shellRef.current?.selectTool(GLB_TOOL.SELECT); }} />;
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
    references={previewing ? NO_REFERENCES : references} referenceChips={previewing ? NO_REFERENCES : chips} nameReference={nameNode}
    onClearReferences={() => { selection.clear(); measure.select([]); }}
    onSelectPress={sceneTools.onSelectPress} onSelectHover={sceneTools.onSelectHover}
    viewportOverlay={viewport => { viewportRef.current = viewport; return <>
      {sceneTools.overlay(viewport)}
      <PointerPick viewport={viewport} scene={scene} enabled={selectActive} onPick={handlePick} onHover={selection.hoverHit} takesAway={selection.takesAway} touchAdds />
    </>; }} />;
}

export default function GlbRenderer(props) {
  const { data, ...view } = props;
  return <GlbSurface key={JSON.stringify([view.source.id, view.file.path])} view={view} data={data} />;
}
