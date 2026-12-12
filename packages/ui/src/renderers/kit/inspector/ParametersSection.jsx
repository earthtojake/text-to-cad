import { useEffect } from "react";
import {
  PARAMETER_REASONS, formatParameterValue, parameterFileLabel, parameterIsRanged, parameterStep
} from "@cad/core/lib/viewer/parameters.js";
import { Button } from "@cad/ui/primitives/button";
import ToolPanel from "../tools/ToolPanel.jsx";
import { FileSheetNumberProperty, FileSheetSettingRow, parseFileSheetNumberInput } from "./FileSheet.js";
import { SliderField } from "./SliderField.jsx";
import { PANEL_ACTION_CLASS, PanelActions } from "./PanelActions.jsx";
import { TooltipHint } from "@cad/ui/primitives/tooltip";
import { TreeRowHeading } from "@cad/ui/primitives/tree-row";
import { cn } from "@cad/ui/utils";
import { useI18n } from "@cad/ui/i18n";
import { FlatPanelChanged, useFlatPanel } from "../shell/FlatPanel.jsx";
import { useControlUsage } from "../../../usage/controls.js";

// The Parameters tab of the view's panel (`docs/viewer-ux.md`, "Parameters"): a model's declared numbers, each a
// control over the value the model holds -- the slider control where it declares both ends of a range, a number
// field otherwise -- and what a person sets is a draft, the tab's own, Reset letting every draft go. What the drafts
// do meanwhile is the view's: it hands the tab its `parameters` (an engine document's `useXbfParameters`, whose model
// the engine builds at them for this page alone; a field's `useFieldParameters`, drawn at once in its uniforms), and
// Quick Edit carries them to the agent, which sets them in the code. A parameter that cannot be set here is its
// control, off, its hint saying why; what stops the drafts being shown (a script changed since it ran, a preview
// refused) is said once, in the foot's status.

// A parameter's row: its name takes the room, and its value a column at the right, ending on the panel's line.
const ROW_COLUMNS = "grid-cols-[minmax(0,1fr)_5.5rem]";
const FOOT_MARKS = Object.freeze({ "data-parameters-foot": "" });

/**
 * What a view hands the tab: its parameters (`lib/viewer/parameters.js`'s `Parameter`), the drafts by name, whether
 * any differs (`dirty`), why the drafts are not what is shown (`error`, a refusal's `code`), and the writes:
 * `setDraft` as a control moves, `commit` for a value the person means, `reset` for every draft.
 * @typedef {{ parameters: readonly import("@cad/core/lib/viewer/parameters.js").Parameter[], drafts: Record<string, number>,
 *   dirty: boolean, error: { code: string } | null, setDraft(name: string, value: unknown): void,
 *   commit(name: string, value: unknown): void, reset(): void }} ParametersModel
 */

/**
 * The parameters by the file that declares them, where they come from more than one: the model's own
 * first and unnamed (every parameter not set in another file), then each other file's (`shared`: declared
 * in an imported module) under its absolute path (shown short: `parameterFileLabel`), in the order they are first met. Parameters all from one file are
 * one unnamed group: no heading at all.
 * @param {readonly import("@cad/core/lib/viewer/parameters.js").Parameter[]} parameters
 * @returns {{ file: string | null, parameters: import("@cad/core/lib/viewer/parameters.js").Parameter[] }[]}
 */
export function parameterGroups(parameters) {
  const own = [], others = new Map();
  for (const parameter of parameters) {
    if (parameter.reason === "shared" && parameter.source) {
      if (!others.has(parameter.source)) others.set(parameter.source, []);
      others.get(parameter.source).push(parameter);
    } else own.push(parameter);
  }
  const groups = [...(own.length ? [{ file: null, parameters: own }] : []), ...[...others].map(([file, listed]) => ({ file, parameters: listed }))];
  return groups.length > 1 ? groups : [{ file: null, parameters: [...parameters] }];
}

/**
 * A control that is off for a reason the person can act on: its hint says why, on a wrapper that takes the
 * pointer and the keyboard for it (a disabled control takes neither).
 */
function Explained({ reason, description = "", children, className = "", ...props }) {
  if (!reason) return children;
  return <TooltipHint content={reason} explainsDisabled side="right">
    <div tabIndex={0} aria-description={description || (typeof reason === "string" ? reason : undefined)}
      className={cn("rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/45 [&_:disabled]:pointer-events-none", className)} {...props}>
      {children}
    </div>
  </TooltipHint>;
}

/**
 * @param {{ parameters: ParametersModel }} props  The view's parameters: an engine document's (`useXbfParameters`), a
 *   field's (`useFieldParameters`).
 */
export default function ParametersSection({ parameters: model }) {
  const { t } = useI18n();
  const controls = useControlUsage();
  const { parameters, drafts } = model;
  // The tab on screen is counted as a control that stays on (`parameters_tab`): how often, and for how long.
  const shownTab = useFlatPanel()?.shown !== false;
  useEffect(() => {
    if (!shownTab) return undefined;
    controls.active("parameters_tab", true);
    return () => controls.active("parameters_tab", false);
  }, [shownTab, controls]);
  // The panel's search covers its tree-like tabs alone, never Parameters: every parameter is shown.
  const shown = parameters;
  // Why a parameter is not set here: the engine's reason (declared elsewhere, computed), said on its control.
  const reasonOf = parameter => (parameter.writable ? "" : parameter.reason || "unknown");
  const reasons = parameters.map(reasonOf);
  const why = (parameter, reason) => (reason === "shared" ? (parameter.source ? t("parameters.reason.sharedIn", { source: parameterFileLabel(parameter.source, parameters) }) : t("parameters.reason.shared"))
    : t(`parameters.reason.${PARAMETER_REASONS.includes(reason) ? reason : "unknown"}`));
  const editableRows = reasons.some(reason => !reason);
  const error = model.error;
  // What the foot says, one short line, the tab's own (the engine's message is never in it: a build's can run to
  // many lines): that nothing can be previewed until the script runs again, where it changed since it ran; else why
  // the preview on screen is not the drafts (they do not build, the preview failed).
  const blockedBy = error?.code === "script_changed" ? "script_changed" : "";
  const status = blockedBy ? t("parameters.error.script_changed")
    : error ? t(error.code === "build_failed" ? "parameters.error.build_failed" : error.code ? `parameters.error.${error.code}` : "parameters.error.preview_failed")
    : "";

  const row = (parameter) => {
    const reason = reasons[parameters.indexOf(parameter)];
    const name = parameter.name;
    // A parameter of its own reason (declared elsewhere, computed) is off, its hint saying why.
    const own = reason ? why(parameter, reason) : "";
    const off = Boolean(reason);
    const value = !reason && Object.hasOwn(drafts, name) ? drafts[name] : parameter.value;
    const text = formatParameterValue(parameter, value);
    const typed = draft => {
      // A value left as it shows writes nothing: its text may round the value it shows.
      if (String(draft ?? "").trim() === text.trim()) return;
      model.commit(name, parseFileSheetNumberInput(draft, { fallback: value, min: parameter.min ?? -Infinity, max: parameter.max ?? Infinity, integer: parameter.kind === "int" }));
    };
    const ranged = parameterIsRanged(parameter);
    const marks = { "data-parameter": name, "data-parameter-control": ranged ? "slider" : "number", "data-parameter-reason": reason || undefined };
    if (ranged) {
      const control = <SliderField key={name} label={name} labelTitle={name} name={name} disabled={off} text={text} onTextCommit={typed}
        textLabel={t("field.value", { name })} value={value} min={parameter.min} max={parameter.max} step={parameterStep(parameter) ?? 1}
        onValueChange={next => model.setDraft(name, next ?? value)} onValueCommit={next => model.commit(name, next ?? value)}
        {...(own ? {} : marks)} />;
      return own ? <Explained key={name} reason={own} {...marks}>{control}</Explained> : control;
    }
    const control = <FileSheetSettingRow label={name} disabled={off} className={`h-control ${ROW_COLUMNS}`}>
      <FileSheetNumberProperty label={name} value={text} disabled={off} onValueCommit={typed} className="w-full" />
    </FileSheetSettingRow>;
    // 8px under it, as under a slider, before the next control or the foot.
    return own ? <Explained key={name} reason={own} className="pb-2" {...marks}>{control}</Explained> : <div key={name} className="pb-2" {...marks}>{control}</div>;
  };

  // Reset, the section's foot, under the list; what the tab says (why it is off, why the preview is not the drafts)
  // directly over it, right-aligned on its right edge, one line or two (a narrow panel), read whole, never cut off.
  const actions = editableRows && shown.length ? <PanelActions footProps={FOOT_MARKS} className="flex-col items-end gap-1" data-parameters-actions="">
    <span role="status" className="line-clamp-2 max-w-full text-right leading-(--cad-leading-xs) text-muted-foreground empty:hidden" data-parameters-status=""
      data-parameters-status-reason={blockedBy || error?.code || undefined}>{status}</span>
    <div className="flex items-center justify-end gap-2" data-parameters-buttons="">
      <Button type="button" variant="ghost" size="xs" className={PANEL_ACTION_CLASS} disabled={!model.dirty} onClick={model.reset}
        data-parameters-reset="">{t("parameters.reset")}</Button>
      {/* The tab's dot: on exactly while Reset is. */}
      <FlatPanelChanged on={model.dirty} />
    </div>
  </PanelActions> : null;

  return <ToolPanel id="parameters" title={t("parameters.title")} label={t("parameters.controls")} fit="details">
    <div>
      {parameterGroups(shown).map(group => <div key={group.file ?? ""} className="contents" data-parameters-group={group.file ?? undefined}>
        {group.file ? <TreeRowHeading as="h4" data-parameters-file={group.file} title={group.file}>{parameterFileLabel(group.file, shown)}</TreeRowHeading> : null}
        {group.parameters.map(row)}
      </div>)}
      {/* The tab's foot (`PanelActions`): kept in sight at the panel's bottom edge while a long list scrolls
          under it, so Reset is never scrolled away from the values it resets; where the list is short it stands
          under the last row. */}
      {actions}
    </div>
  </ToolPanel>;
}
