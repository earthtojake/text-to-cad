import {
  PARAMETER_REASONS, formatParameterValue, parameterIsRanged, parameterStep
} from "@cad/core/lib/viewer/parameters.js";
import { Button } from "@cad/ui/primitives/button";
import { Spinner } from "@cad/ui/primitives/spinner";
import ToolPanel from "../tools/ToolPanel.jsx";
import { FileSheetNumberProperty, FileSheetSettingRow, parseFileSheetNumberInput } from "./FileSheet.js";
import { SliderField } from "./SliderField.jsx";
import { PANEL_ACTION_CLASS, PanelActions } from "./PanelActions.jsx";
import { TooltipHint } from "@cad/ui/primitives/tooltip";
import { TreeRowHeading } from "@cad/ui/primitives/tree-row";
import { cn } from "@cad/ui/utils";
import { useI18n } from "@cad/ui/i18n";
import { FlatPanelChanged } from "../shell/FlatPanel.jsx";

// The Parameters tab of the view's panel (`docs/viewer-ux.md`, "Parameters"): a model's declared numbers, each a
// control over the value the model holds -- the slider control where it declares both ends of a range, a number
// field otherwise -- edited as drafts until Save sends every changed value in one request, Reset letting them go.
// What the drafts do meanwhile, and what Save asks of whom, is the view's: it hands the tab its `parameters` (an
// engine document's `useXbfParameters`, whose script the engine rewrites and builds again; a field's
// `useFieldParameters`, drawn at once and written into its file). A parameter that cannot be written is its
// control, off, its hint saying why; Save off for a reason says why in its hint, but where nothing in the tab can
// work (a file's document, a script no worker holds, a script changed since it ran): the foot's status says that,
// once, in place of "Saved".

// A reason that is the whole document's, not one parameter's: said once, over the list, in this order
// (a file's before anything else; a script no worker holds before a view that could not save anyway).
const DOCUMENT_REASONS = ["file", "no_worker", "unavailable"];
// A parameter's row: its name takes the room, and its value a column at the right, ending on the panel's line.
const ROW_COLUMNS = "grid-cols-[minmax(0,1fr)_5.5rem]";
const FOOT_MARKS = Object.freeze({ "data-parameters-foot": "" });

/**
 * The parameters by the file that declares them, where they come from more than one: the model's own
 * first and unnamed (every parameter not set in another file), then each other file's (`shared`: declared
 * in an imported module) under its name, in the order they are first met. Parameters all from one file are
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
 * @typedef {object} ViewParameters  What a view hands the tab: its parameters, the drafts set, and what to do with them.
 * @property {readonly import("@cad/core/lib/viewer/parameters.js").Parameter[]} parameters
 * @property {Record<string, number>} drafts
 * @property {boolean} dirty  A draft differs from the value held.
 * @property {boolean} saving
 * @property {boolean} saved  The last save was answered.
 * @property {{ code?: string, during?: string } | null} error  The last refusal, until the next edit.
 * @property {{ code: string } | null} locked  A refusal that holds the tab off.
 * @property {boolean} ofModel  The parameters are a model's, not a file's that cannot be written.
 * @property {boolean} savable  This view can save.
 * @property {boolean} [saves]  False: the view's drafts are only drawn, never saved (a GSL model's): no Save, and Reset alone
 *   in the foot; its controls are on whatever `savable` says.
 * @property {(name: string, value: number) => void} setDraft
 * @property {(name: string, value: number) => void} commit  A value the person means (a slider let go, a value typed).
 * @property {() => void} reset
 * @property {() => void} save
 */

/**
 * @param {{ parameters: ViewParameters }} props  The view's parameters.
 */
export default function ParametersSection({ parameters: model }) {
  const { t } = useI18n();
  const { parameters, drafts, saving, savable } = model;
  // The panel's search covers its tree-like tabs alone, never Parameters: every parameter is shown.
  const shown = parameters;
  // Why a parameter is not set here: the engine's reason; a document that is no model's (a file,
  // whatever it says); or this view's own (a host that cannot save).
  const saves = model.saves !== false;
  const reasonOf = parameter => (!parameter.writable ? parameter.reason || "unknown" : !model.ofModel ? "file" : savable || !saves ? "" : "unavailable");
  const reasons = parameters.map(reasonOf);
  // A reason that is the document's own (a file, a model whose script no worker holds, a view that cannot
  // save), or a refusal that says the same (the script changed or ran out since it ran): every control is
  // off, and Save says why. A parameter's own (declared elsewhere, computed) is said on its control.
  const documentReason = DOCUMENT_REASONS.find(reason => reasons.includes(reason)) || "";
  const locked = model.locked;
  const why = (parameter, reason) => (reason === "shared" ? (parameter.source ? t("parameters.reason.sharedIn", { source: parameter.source }) : t("parameters.reason.shared"))
    : t(`parameters.reason.${[...PARAMETER_REASONS, "unavailable"].includes(reason) ? reason : "unknown"}`));
  const editable = reasons.some(reason => !reason);
  const error = model.error;
  // Why nothing in the tab can work, where that is so: a file's document, a script no worker holds (its reason,
  // or a refusal that found it), a script changed since it ran. Said once, as the foot's status, in place of
  // "Saved"; Save is simply off then, with no hint of its own.
  const blockedBy = saving ? ""
    : documentReason === "file" || documentReason === "no_worker" ? documentReason
    : locked?.code === "no_worker" || error?.code === "script_changed" ? (locked || error).code
    : "";
  const blocked = blockedBy ? t(blockedBy === "script_changed" ? "parameters.error.script_changed" : `parameters.reason.${blockedBy}`) : "";
  // No count of what is unsaved: Save on is the sign. "Saved" once a save is answered and nothing differs.
  const status = blocked || (!saving && !model.dirty && model.saved ? t("parameters.saved") : "");
  // Why Save is off, where it is for another reason: a view that cannot save, then the last refusal (until an
  // edit). One short line, the tab's own: the engine's message is never in it (a build's can run to many lines).
  // Nothing to save is no reason: Save is simply off.
  const failure = locked || error;
  const saveReason = saving || blocked ? ""
    : documentReason ? t(`parameters.reason.${documentReason}`)
    : failure ? t(failure.code
      ? (failure.during === "preview" && failure.code === "build_failed" ? "parameters.error.preview_build_failed" : `parameters.error.${failure.code}`)
      : failure.during === "preview" ? "parameters.error.preview_failed" : "parameters.error.failed")
    : "";
  const frozen = saving || Boolean(documentReason) || Boolean(locked);

  const row = (parameter) => {
    const reason = reasons[parameters.indexOf(parameter)];
    const name = parameter.name;
    // A parameter of its own reason (declared elsewhere, computed) is off, its hint saying why; one the
    // document's reason or a lock holds is off, Save saying why.
    const own = reason && !DOCUMENT_REASONS.includes(reason) ? why(parameter, reason) : "";
    const off = Boolean(reason) || frozen;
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

  // Save and Reset, the section's foot, under the list; what they say (the status: why they are off, or "Saved")
  // directly over them, right-aligned on their right edge, one line or two (a narrow panel), read whole, never cut
  // off — and the hint of a button it holds off. Save off for another reason says why in its own hint, on the wrapper
  // that takes the pointer for it.
  const actions = (editable || documentReason) && shown.length ? <PanelActions footProps={FOOT_MARKS} className="flex-col items-end gap-1" data-parameters-actions="">
    <span role="status" className={cn("max-w-full text-right leading-(--cad-leading-xs) text-muted-foreground empty:hidden", blocked ? "line-clamp-2" : "truncate")} data-parameters-status=""
      data-parameters-status-reason={blockedBy || undefined}>{status}</span>
    <div className="flex items-center justify-end gap-2" data-parameters-buttons="">
    <Explained reason={blocked && !(saving || !model.dirty) ? "" : blocked} className="shrink-0">
      <Button type="button" variant="ghost" size="xs" className={PANEL_ACTION_CLASS} disabled={saving || !model.dirty} onClick={model.reset}
        data-parameters-reset="">{t("parameters.reset")}</Button>
      {/* The tab's dot: on exactly while Reset is. */}
      <FlatPanelChanged on={!(saving || !model.dirty)} />
    </Explained>
    {saves ? <Explained reason={saveReason || blocked} className="shrink-0" data-parameters-save-reason={saveReason ? (documentReason || failure?.code || "unknown") : undefined}>
      {/* Save is the one filled button while it can save; off, it is drawn as Reset is off (the neutral button's
          disabled look), so it never reads as a button to press. */}
      <Button type="button" variant={saving || (model.dirty && !(saveReason || blocked)) ? "default" : "ghost"} size="xs" className={PANEL_ACTION_CLASS} disabled={saving || !model.dirty || Boolean(saveReason || blocked)}
        aria-busy={saving || undefined} onClick={model.save} data-parameters-save="">
        {saving ? <Spinner className="size-3" role="presentation" aria-hidden="true" aria-label={undefined} /> : null}
        {t(saving ? "parameters.saving" : "parameters.save")}
      </Button>
    </Explained> : null}
    </div>
  </PanelActions> : null;

  return <ToolPanel id="parameters" title={t("parameters.title")} label={t("parameters.controls")} fit="details">
    <div>
      {parameterGroups(shown).map(group => <div key={group.file ?? ""} className="contents" data-parameters-group={group.file ?? undefined}>
        {group.file ? <TreeRowHeading as="h4" data-parameters-file={group.file}>{group.file}</TreeRowHeading> : null}
        {group.parameters.map(row)}
      </div>)}
      {/* The tab's foot (`PanelActions`): kept in sight at the panel's bottom edge while a long list scrolls
          under it, so Save is never scrolled away from the values it saves; where the list is short it stands
          under the last row. */}
      {actions}
    </div>
  </ToolPanel>;
}
