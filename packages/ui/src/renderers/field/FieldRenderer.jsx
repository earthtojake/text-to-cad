import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { MousePointer2 } from "lucide-react";
import { viewFeaturesForKind } from "@cad/core/common/viewSettings.js";
import { FIELD_DETAIL_DEFAULT, FIELD_DETAILS } from "@cad/core/lib/render/fieldScene.js";
import { useI18n } from "@cad/ui/i18n";
import { useViewerHost } from "../../host/context.js";
import { useViewerMobile } from "../../file-viewer/responsive.js";
import { useControlUsage } from "../../usage/controls.js";
import { readFileView } from "../kit/shell/fileView.js";
import RendererShell from "../kit/shell/RendererShell.jsx";
import { usePreviewState, useRendererShell } from "../kit/shell/useRendererShell.js";
import { usePreviewScene } from "../kit/shell/usePreviewScene.js";
import { failureAlert } from "../kit/status/loadAlerts.js";
import { useSceneToolState, useSceneTools } from "../kit/tools/sceneTools.jsx";
import { PointerPick } from "../kit/tools/select/usePointerPick.js";
import { sceneCopyText, useSceneDescribe, useSceneInspect, useSceneReferences } from "../kit/tools/select/sceneReferences.jsx";
import { sceneMenuEntries } from "../kit/tools/select/sceneMenu.js";
import { useSceneSelection } from "../kit/tools/select/useSceneSelection.js";
import { useSceneVisibility } from "../kit/tools/select/useSceneVisibility.js";
import VisibilityRow from "../kit/tools/select/VisibilityRow.jsx";
import SceneTreeSection from "../kit/inspector/SceneTreeSection.jsx";
import { TOOL_SHORTCUTS } from "../kit/tools/toolShortcuts.js";
import { useDeclinedSelectReference, useWorkspaceDocument, workspaceLoadAlert } from "../workspace/useWorkspaceDocument.js";
import ParametersSection from "../kit/inspector/ParametersSection.jsx";
import { FIELD_DECLINED_LIVE_COMMANDS, FIELD_TOOL, FIELD_TOOL_MODES } from "./tools.js";
import FieldQuality from "./FieldQuality.jsx";
import { useFieldClock } from "./useFieldClock.js";
import { useFieldParameters } from "./useFieldParameters.js";
import { useFieldScene } from "./useFieldScene.js";

const SELECT_ICON = <MousePointer2 className="size-3" strokeWidth={2} aria-hidden="true" />;
const NO_REFERENCES = Object.freeze([]);
// What a kept Detail is written against: its words (`FIELD_DETAILS`).
const DETAIL_SIGNATURE = "full,balanced,fast";

function FieldSurface({ view, data }) {
  const { t } = useI18n();
  const document = useWorkspaceDocument({ view, data });
  const loaded = useFieldScene({ client: document.client, file: view.file.path, revision: document.resource?.revision || "" });
  const scene = loaded.scene;
  // Its Display's styles: Solid with the edges the march finds, Shaded, X-ray, and Parts where it returns several
  // bodies, read from the payload so the menu holds still while the program compiles (`viewFeaturesForKind`).
  const bodyCount = loaded.payload?.bodies?.length || 0;
  const features = useMemo(() => viewFeaturesForKind("gsl", { parts: bodyCount }), [bodyCount]);
  // A model that does not compile says why in gsl's own words, which the server answers as they are.
  const loadAlert = useMemo(() => workspaceLoadAlert({
    catalogError: document.catalogError, error: null, modelKey: document.modelKey, hasScene: Boolean(scene), t
  }) || (loaded.error ? failureAlert(document.modelKey, loaded.error?.message || loaded.error, loaded.error?.failure) : null),
  [document.catalogError, loaded.error, document.modelKey, scene, t]);

  const shellRef = useRef(null);
  const requestFrame = useCallback(() => shellRef.current?.requestFrame?.(), []);
  // A model that reads its clock plays in the panel's Motion tab, its time drawn as it runs (`useFieldClock.js`).
  const animation = useFieldClock(scene, t("animation.time"), requestFrame, t("animation.motionTab"));
  const preview = usePreviewState();
  const previewing = preview.previewing;
  // Select (the bodies the model returns), Draw, Measure (two points on the surface, `fieldScene.js`'s `pick`) and Clip.
  const tools = useSceneToolState({ toolModes: FIELD_TOOL_MODES, previewing, fileKey: document.modelKey,
    revision: loaded.revision, measurable: true, resource: document.resource });
  const { measure } = tools;
  const measureRef = useRef(measure);
  measureRef.current = measure;
  const sceneRef = useRef(scene);
  sceneRef.current = scene;
  // What is picked and lit (`useSceneSelection.js`), and what is hidden and isolated (`useSceneVisibility.js`): a body
  // is left out of the field the march draws (`fieldScene.js`), the frame drawn and the file's view saved.
  const selection = useSceneSelection({ scene, requestRender: requestFrame });
  const selectionRef = useRef(selection);
  selectionRef.current = selection;
  const [stored] = useState(() => view.state);
  const requestVisibilityRender = useCallback(() => { shellRef.current?.requestRender(); shellRef.current?.scheduleStateSave(); }, []);
  const visibility = useSceneVisibility({ scene, selection, stored, revision: loaded.revision, requestRender: requestVisibilityRender });
  const visibilityRef = useRef(visibility);
  visibilityRef.current = visibility;
  // Its Detail, a group of Display's card and of Preview's Settings (`fieldScene.js`'s `FIELD_DETAILS`): Full, every
  // ray asking for the whole model, until the person lets go what a pixel cannot show. Kept with the file's view.
  const [detail, setDetail] = useState(() => {
    const kept = readFileView(stored, { detail: DETAIL_SIGNATURE }).renderer.detail;
    return Object.hasOwn(FIELD_DETAILS, kept) ? kept : FIELD_DETAIL_DEFAULT;
  });
  const rendererState = useMemo(() => (visibility.rendererState ? {
    signatures: { ...visibility.rendererState.signatures, detail: DETAIL_SIGNATURE },
    read: () => ({ ...visibility.rendererState.read(), detail })
  } : null), [visibility.rendererState, detail]);
  const live = useMemo(() => ({
    declined: FIELD_DECLINED_LIVE_COMMANDS,
    commands: { clearSelection: () => selectionRef.current.clear() },
    state: () => ({ selectedObjects: [...selectionRef.current.selected] })
  }), []);
  const escape = useMemo(() => ({
    active: selection.active || measure.drafting || measure.selected.length > 0 || visibility.isolated.length > 0,
    // Escape cancels a measurement in progress, then puts the tool in hand down, then lets go of the measurements
    // picked, then of the bodies, then of an isolation.
    handle: ({ toolInHand = false } = {}) => {
      const now = measureRef.current;
      if (now.drafting) { now.cancelDraft(); return true; }
      if (toolInHand) return false;
      if (now.selected.length) { now.select([]); return true; }
      if (selectionRef.current.active) { selectionRef.current.clear(); return true; }
      if (visibilityRef.current.isolated.length) { visibilityRef.current.exitIsolate(); return true; }
      return false;
    }
  }), [selection.active, measure.drafting, measure.selected.length, visibility.isolated.length]);
  const shell = useRendererShell({
    view, services: document.services, resource: document.resource, modelKey: document.modelKey, revisionKey: loaded.revision,
    features, toolModes: FIELD_TOOL_MODES, tool: tools.tool, previewable: true, preview, scene, sceneEffects: true,
    load: { busy: loaded.busy && !scene, updating: loaded.busy && Boolean(scene), progress: loaded.progress, alert: loadAlert },
    animation, live, escape, deleteSelection: measure.removeSelected, rendererState
  });
  shellRef.current = shell;
  useDeclinedSelectReference(document);
  // Preview's own scene: the editor's sibling, at the values on screen, lit by Render's studio as a mesh is; its frames
  // a draft while its camera moves (`FieldQuality`), as the editor's are.
  const previewScene = usePreviewScene(scene, previewing);
  const previewView = useMemo(() => ({ scene: previewScene,
    overlay: viewport => <FieldQuality viewport={viewport} scene={previewScene} /> }), [previewScene]);
  // The edges the display mode draws, as the view resolved them (`fieldScene.js`'s `setEdgeLook`); Preview's scene
  // draws none.
  const edges = shell.frame.resolvedScene?.view?.edges || null;
  const edgesKey = JSON.stringify(edges);
  useEffect(() => {
    if (!edges || !scene) return;
    scene.setEdgeLook(edges);
    shell.requestRender();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scene, edgesKey]);

  useEffect(() => {
    for (const each of [scene, previewScene]) each?.setDetail?.(detail);
    shell.requestRender();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scene, previewScene, detail]);
  const displayGroups = useMemo(() => [{ id: "detail", label: t("gsl.detail"), value: detail, data: "data-display-detail", reset: FIELD_DETAIL_DEFAULT,
    options: Object.keys(FIELD_DETAILS).map(value => ({ value, label: t(`gsl.detail.${value}`) })),
    onChange: next => { setDetail(next); shellRef.current?.scheduleStateSave(); } }], [detail, t]);

  // The sliders the model declares (`@range`), its Params tab: a draft is drawn at once through the field's uniforms,
  // never saved; Quick Edit tells the agent of each (`promptNotes`). Read from the payload, the tab is there before the
  // field's program has compiled.
  const parameters = useFieldParameters({ file: view.file.path, sliders: loaded.payload?.sliders || null, scene, onChange: requestFrame });
  const fileSections = parameters.parameters.length ? <ParametersSection parameters={parameters} /> : null;

  const sceneTools = useSceneTools({ shell, scene, features, state: tools, measurable: true, clearParts: selection.clear });
  const selectActive = !previewing && Boolean(scene) && shell.toolMode === FIELD_TOOL.SELECT;
  const strip = [shell.tools.own({ id: FIELD_TOOL.SELECT, label: t("tool.select"), shortcut: TOOL_SHORTCUTS.select, icon: SELECT_ICON }), ...sceneTools.tools];
  // The picked bodies, as references (`model.gsl#gear1`, a body whose name a reference cannot carry by its index: `#b2`).
  const { references, chips } = useSceneReferences({ scene, selection, resource: shell.frame.resource });
  const resourcePath = shell.frame.resource?.path;
  const nameBody = useCallback(reference => {
    const id = reference?.resource?.path === resourcePath && reference.target?.kind === "cad-selector" ? reference.target.selectors[0] : "";
    const body = id ? sceneRef.current?.describePart?.(id) : null;
    return body ? { name: body.name, kind: "solid" } : "";
  }, [resourcePath]);
  const handlePick = useCallback((hit, modifiers) => {
    selection.pick(hit, modifiers);
    if (hit && !modifiers?.multiSelect) measureRef.current.select([]);
  }, [selection.pick]);

  // The view's menu, under Select (`kit/tools/select/sceneMenu.js`): the reference, Select and Isolate, what is shown,
  // the framing.
  const host = useViewerHost();
  const viewportRef = useRef(null);
  const contextMenuItems = scene && !previewing && shell.toolMode === FIELD_TOOL.SELECT ? press => sceneMenuEntries({
    press, viewport: viewportRef.current, scene, selected: selectionRef.current.selected, t,
    copyText: hit => sceneCopyText(shell.frame.resource, [...new Set([...selectionRef.current.selected, hit.id])]),
    onCopy: text => { void Promise.resolve(host.clipboard.writeText(text)).catch(() => {}); },
    onSelect: (hit, selected) => selection.select(hit.id, { multiSelect: selected }),
    viewer: () => shellRef.current?.frame.viewerRef.current || null, visibility
  }) : null;
  const described = useSceneDescribe(scene);
  const inspect = useSceneInspect({ scene: previewing ? null : scene, selection, describe: described });

  // The view's panel, from the first frame: its Model tab the bodies the model returns (`SceneTreeSection.jsx`), a
  // row each, as a mesh file's are, empty while the field loads; then Params and Animation where the model has them.
  const sidebar = <SceneTreeSection tree={scene ? scene.nodeTree : null} selection={selection} active={!previewing} visibility={visibility}
    onPick={() => { if (shellRef.current?.toolMode !== FIELD_TOOL.SELECT) shellRef.current?.selectTool(FIELD_TOOL.SELECT); }} />;
  // Under Select on a phone, what is hidden or isolated and its way back, under the strip (`VisibilityRow.jsx`).
  const usage = useControlUsage();
  const mobile = useViewerMobile();
  const visibilityRow = selectActive && mobile ? <VisibilityRow hiddenCount={visibility.hidden.length} disabled={shell.idle}
    onShowAll={() => { usage.used("hidden_show_all"); visibility.showAll(); }}
    onUndo={visibility.undoable ? () => { usage.used("hidden_undo"); visibility.undoHide(); } : null}
    isolatedCount={visibility.isolated.length} onExitIsolate={() => { usage.used("hidden_exit_isolate"); visibility.exitIsolate(); }} /> : null;
  return <RendererShell shell={shell} tools={strip} sidebar={sidebar} fileSections={fileSections} promptNotes={parameters.notes} previewView={previewView}
    displayGroups={displayGroups}
    contextMenuItems={contextMenuItems} inspect={inspect} subToolbar={sceneTools.subToolbar ?? visibilityRow}
    references={previewing ? NO_REFERENCES : references} referenceChips={previewing ? NO_REFERENCES : chips} nameReference={nameBody}
    onClearReferences={() => { selection.clear(); measure.select([]); }}
    onSelectPress={sceneTools.onSelectPress} onSelectHover={sceneTools.onSelectHover}
    viewportOverlay={viewport => { viewportRef.current = viewport; return <>
      {sceneTools.overlay(viewport)}
      <PointerPick viewport={viewport} scene={scene} enabled={selectActive} onPick={handlePick} onHover={selection.hoverHit} takesAway={selection.takesAway} touchAdds />
      <FieldQuality viewport={viewport} scene={scene} />
    </>; }} />;
}

export default function FieldRenderer(props) {
  const { data, ...view } = props;
  return <FieldSurface key={JSON.stringify([view.source.id, view.file.path])} view={view} data={data} />;
}
