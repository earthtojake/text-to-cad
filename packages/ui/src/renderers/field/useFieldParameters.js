import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { changedParameters, draftedParametersNote, parameterValue, sameParameterValue, settledDrafts } from "@cad/core/lib/viewer/parameters.js";
import { useControlUsage } from "../../usage/controls.js";

// A GSL model's sliders as the Params tab edits them (the kit's, an engine document's too: `kit/inspector/ParametersSection.jsx`).
// Each `@range` slider the field reads is a parameter of the tab, its value the number in the file. What a person
// sets is a draft, drawn at once: the field's uniform is written (`scene.setParameter`), with no request, since the
// field is marched from them on every frame. Nothing is saved: a .gsl file is changed by the agent alone, which Quick
// Edit tells of the drafts (its Params chip, `prompt`, `draftedParametersNote`). Reset puts the file's values back on
// the controls and the field.

const NO_DRAFTS = Object.freeze({});
const NONE = Object.freeze([]);

/**
 * The field's sliders as the tab's parameters (`lib/viewer/parameters.js`'s `Parameter`), each with both ends of a
 * range and writable: a count where the payload says the file writes its range's ends and its value as whole numbers
 * (`integer`: `@range(6, 40)`, `teeth = 20;`), shown as one and stepped by 1, else a float.
 */
export function fieldParameters(sliders) {
  if (!sliders?.length) return NONE;
  return Object.freeze(sliders.map(slider => Object.freeze({
    name: slider.name, value: Number(slider.value), kind: slider.integer === true ? "int" : "float", min: Number(slider.min), max: Number(slider.max),
    step: null, unit: null, writable: true, reason: null, source: null
  })));
}

/**
 * A GSL model's sliders as the Params tab edits them (`ParametersSection`'s `parameters`), kept by the view for as
 * long as the file is on screen.
 *
 * `setDraft(name, value)` holds a value as the slider takes it (inside its range, six decimals) and draws the field at
 * it; `commit` is the same (nothing is built, so nothing waits). `reset()` puts the file's values back. A new version
 * of the file (the agent wrote it) settles each draft it now holds. `prompt` is what Quick Edit carries of them.
 *
 * The sliders are the payload's (`sliders`, read before the scene is built), so the tab is there while the field's
 * program compiles; drafts set before the scene is up are drawn as it arrives.
 *
 * @param {{ file: string, sliders: object[] | null, scene: object | null, onChange?: () => void }} options  `file`: the
 *   model's path, named to the agent; `sliders`: the payload's; `onChange`: the field's uniforms were written (the view
 *   draws a frame).
 */
export function useFieldParameters({ file, sliders, scene, onChange = null }) {
  const parameters = useMemo(() => fieldParameters(sliders), [sliders]);
  const [drafts, setDrafts] = useState(NO_DRAFTS);
  const live = useRef(null);
  live.current = { drafts, parameters, file, onChange };

  // The field drawn at the drafts, the file's values elsewhere: written into its uniforms, no request.
  useEffect(() => {
    if (!scene) return;
    for (const parameter of parameters) {
      scene.setParameter(parameter.name, Object.hasOwn(drafts, parameter.name) ? drafts[parameter.name] : parameter.value);
    }
    live.current.onChange?.();
  }, [scene, parameters, drafts]);

  // A new revision's field: each draft it now holds is no draft.
  const read = useRef(parameters);
  useEffect(() => {
    if (read.current === parameters) return;
    read.current = parameters;
    setDrafts(now => settledDrafts(parameters, now));
  }, [parameters]);

  const changed = useMemo(() => changedParameters(parameters, drafts), [parameters, drafts]);
  const setDraft = useCallback((name, next) => {
    const parameter = live.current.parameters.find(item => item.name === name);
    if (!parameter) return;
    const value = parameterValue(parameter, next);
    if (value === null) return;
    setDrafts(now => {
      const nextDrafts = { ...now };
      if (sameParameterValue(parameter, value, parameter.value)) delete nextDrafts[name]; else nextDrafts[name] = value;
      return nextDrafts;
    });
  }, []);
  const reset = useCallback(() => setDrafts(NO_DRAFTS), []);

  // What Quick Edit carries of the drafts (the shell's `promptParameters`): `present` while they differ from the file
  // and have not gone in a message yet (its Params chip, whose X is Reset); `take()`, at the press, their line of the
  // prompt, and `done(action)` once the message has gone: queued or sent, the chip goes until the drafts change again
  // (the field stays drawn at them); copied, it stays.
  const controls = useControlUsage();
  const changedKey = JSON.stringify(changed);
  const [gone, setGone] = useState("");
  const present = changedKey !== "{}" && changedKey !== gone;
  const prompt = useMemo(() => ({
    present, clear: reset,
    take() {
      const { drafts: now, parameters: declared, file: path } = live.current;
      const values = changedParameters(declared, now);
      const key = JSON.stringify(values);
      const text = key === gone ? "" : draftedParametersNote(declared, values, path);
      if (!text) return null;
      return { text, done: action => {
        controls.used("parameters_prompt");
        if (action !== "copy") setGone(key);
      } };
    }
  }), [present, reset, gone, controls]);

  return useMemo(() => ({ parameters, drafts, changed, dirty: changedKey !== "{}", error: null, editable: parameters.length > 0,
    setDraft, commit: setDraft, reset, prompt }),
  [parameters, drafts, changed, changedKey, setDraft, reset, prompt]);
}
