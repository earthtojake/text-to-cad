import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { changedParameters, draftedParametersNote, parameterValue, sameParameterValue, settledDrafts } from "@cad/core/lib/viewer/parameters.js";

// A GSL model's sliders as the Params tab edits them (the kit's, an engine document's too: `kit/inspector/ParametersSection.jsx`).
// Each `@range` slider the field reads is a parameter of the tab, its value the number in the file. What a person
// sets is a draft, drawn at once: the field's uniform is written (`scene.setParameter`), with no request, since the
// field is marched from them on every frame. Nothing is saved: the tab has no Save (`saves: false`), and a .gsl file is
// changed by the agent alone, which every Quick Edit message sent while drafts differ tells of each (`notes`,
// `draftedParametersNote`). Reset puts the file's values back on the controls and the field.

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
 * it; `commit` is the same (nothing is built, so nothing waits). `reset()` puts the file's values back. A new revision
 * of the file (the agent wrote it) settles each draft it now holds.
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
  const save = useCallback(() => {}, []);

  // What a message on its way carries (the shell's `promptNotes`): the drafts, with every message sent while they differ.
  const notes = useMemo(() => ({
    take() {
      const { drafts: now, parameters: declared, file: path } = live.current;
      const text = draftedParametersNote(declared, changedParameters(declared, now), path);
      return text ? { text, done: () => {}, cancel: () => {} } : null;
    }
  }), []);

  return useMemo(() => ({ parameters, drafts, changed, dirty: Object.keys(changed).length > 0, saving: false, saved: false, error: null,
    locked: null, ofModel: true, savable: false, saves: false, setDraft, commit: setDraft, reset, save, notes }),
  [parameters, drafts, changed, setDraft, reset, save, notes]);
}
