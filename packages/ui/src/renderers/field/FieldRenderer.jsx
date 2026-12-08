import { useCallback, useMemo, useRef } from "react";
import { MousePointer2 } from "lucide-react";
import { viewFeaturesForKind } from "@cad/core/common/viewSettings.js";
import { useI18n } from "@cad/ui/i18n";
import RendererShell from "../kit/shell/RendererShell.jsx";
import { usePreviewState, useRendererShell } from "../kit/shell/useRendererShell.js";
import { failureAlert } from "../kit/status/loadAlerts.js";
import { useSceneToolState } from "../kit/tools/sceneTools.jsx";
import { TOOL_SHORTCUTS } from "../kit/tools/toolShortcuts.js";
import { useDeclinedSelectReference, useWorkspaceDocument, workspaceLoadAlert } from "../workspace/useWorkspaceDocument.js";
// The viewer's one Params tab, an engine document's, over a field's sliders (`useFieldParameters.js`).
import XbfParametersSection from "../xbf/XbfParametersSection.jsx";
import { FIELD_DECLINED_LIVE_COMMANDS, FIELD_TOOL, FIELD_TOOL_MODES } from "./tools.js";
import { useFieldParameters } from "./useFieldParameters.js";
import { useFieldScene } from "./useFieldScene.js";

const SELECT_ICON = <MousePointer2 className="size-3" strokeWidth={2} aria-hidden="true" />;
const NO_REFERENCES = Object.freeze([]);
const FEATURES = viewFeaturesForKind("gsl");

function FieldSurface({ view, data }) {
  const { t } = useI18n();
  const document = useWorkspaceDocument({ view, data });
  const loaded = useFieldScene({ client: document.client, file: view.file.path, revision: document.resource?.revision || "" });
  const scene = loaded.scene;
  // A model that does not compile says why in gsl's own words, which the server answers as they are.
  const loadAlert = useMemo(() => workspaceLoadAlert({
    catalogError: document.catalogError, error: null, modelKey: document.modelKey, hasScene: Boolean(scene), t
  }) || (loaded.error ? failureAlert(document.modelKey, loaded.error?.message || loaded.error, loaded.error?.failure) : null),
  [document.catalogError, loaded.error, document.modelKey, scene, t]);

  const shellRef = useRef(null);
  const preview = usePreviewState();
  const tools = useSceneToolState({ toolModes: FIELD_TOOL_MODES, previewing: preview.previewing, fileKey: document.modelKey,
    revision: loaded.revision, measurable: false, resource: document.resource });
  const live = useMemo(() => ({ declined: FIELD_DECLINED_LIVE_COMMANDS, commands: { clearSelection: () => {} }, state: () => ({ selectedObjects: [] }) }), []);
  const shell = useRendererShell({
    view, services: document.services, resource: document.resource, modelKey: document.modelKey, revisionKey: loaded.revision,
    features: FEATURES, toolModes: FIELD_TOOL_MODES, tool: tools.tool, previewable: false, preview, scene, sceneEffects: true,
    load: { busy: loaded.busy && !scene, updating: loaded.busy && Boolean(scene), progress: loaded.progress, alert: loadAlert },
    live
  });
  shellRef.current = shell;
  useDeclinedSelectReference(document);

  // The sliders the model declares (`@range`), its Params tab: a draft is drawn at once through the field's uniforms,
  // and Save writes the values into the file the field drawn was read from (`loaded.revision`).
  const requestFrame = useCallback(() => shellRef.current?.requestFrame?.(), []);
  const parameters = useFieldParameters({ client: document.client, file: view.file.path, scene, revision: loaded.revision, onChange: requestFrame });
  const fileSections = scene && parameters.parameters.length ? <XbfParametersSection parameters={parameters} /> : null;

  const strip = [shell.tools.own({ id: FIELD_TOOL.SELECT, label: t("tool.select"), shortcut: TOOL_SHORTCUTS.select, icon: SELECT_ICON })];
  return <RendererShell shell={shell} tools={strip} sidebar={null} fileSections={fileSections} promptNotes={parameters.notes}
    references={NO_REFERENCES} referenceChips={NO_REFERENCES} />;
}

export default function FieldRenderer(props) {
  const { data, ...view } = props;
  return <FieldSurface key={JSON.stringify([view.source.id, view.file.path])} view={view} data={data} />;
}
