import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  PARAMETER_REFUSALS, changedParameters, parameterValue, sameParameterValue, savedParametersNote, settledDrafts, unsavedParametersNote
} from "@cad/core/lib/viewer/parameters.js";

// A GSL model's sliders as the Params tab edits them (the kit's, an engine document's too: `kit/inspector/ParametersSection.jsx`).
// Each `@range` slider the field reads is a parameter of the tab, its value the number in the file. What a person
// sets is a draft, drawn at once: the field's uniform is written (`scene.setParameter`), with no request, since the
// field is marched from them on every frame. Save sends the changed values in one request
// (`client.setFieldParameters`, with the revision of the file whose field is drawn): the server writes them into
// the file, the catalog reads its new bytes, and the field of the new revision is read and drawn as any new version
// is. Reset puts the file's values back on the controls and the field.

const NO_DRAFTS = Object.freeze({});
const IDLE = Object.freeze({ drafts: NO_DRAFTS, sent: null, saving: false, saved: false, error: null });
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

const failureOf = error => ({ code: typeof error?.code === "string" && PARAMETER_REFUSALS.includes(error.code) ? error.code : "" });

/**
 * A GSL model's sliders as the Params tab edits them (`ParametersSection`'s `parameters`), kept by the view for as
 * long as the file is on screen.
 *
 * `setDraft(name, value)` holds a value as the slider takes it (inside its range, six decimals) and draws the field at
 * it; `commit` is the same (nothing is built, so nothing waits). `save()` sends the changed values with `revision`,
 * the revision of the file the field drawn was read from: a save answered keeps them on their controls until the
 * field of the file's new revision holds them, and is said "Saved"; one refused keeps them, and says why (a file
 * changed since it was read: until its next revision is drawn). `reset()` puts the file's values back.
 *
 * What was saved is told to the agent once by the next Quick Edit (`notes`), and values on screen and not saved
 * with every message, as the engine document's tab does.
 *
 * The sliders are the payload's (`sliders`, read before the scene is built), so the tab is there while the field's
 * program compiles; drafts set before the scene is up are drawn as it arrives.
 *
 * @param {{ client: { setFieldParameters?: Function } | null, file: string, sliders: object[] | null, scene: object | null,
 *   revision: string, onChange?: () => void }} options  `sliders`: the payload's; `onChange`: the field's uniforms were
 *   written (the view draws a frame).
 */
export function useFieldParameters({ client, file, sliders, scene, revision, onChange = null }) {
  const parameters = useMemo(() => fieldParameters(sliders), [sliders]);
  const savable = Boolean(file) && typeof client?.setFieldParameters === "function";
  const [state, setState] = useState(IDLE);
  const live = useRef(null);
  live.current = { state, parameters, client, file, revision, savable, onChange };
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);

  // The field drawn at the drafts, the file's values elsewhere: written into its uniforms, no request.
  useEffect(() => {
    if (!scene) return;
    for (const parameter of parameters) {
      scene.setParameter(parameter.name, Object.hasOwn(state.drafts, parameter.name) ? state.drafts[parameter.name] : parameter.value);
    }
    live.current.onChange?.();
  }, [scene, parameters, state.drafts]);

  // A new revision's field: each draft it now holds is no draft, what was sent is answered, and a refusal of a file
  // changed since it was read is over.
  const read = useRef(parameters);
  useEffect(() => {
    if (read.current === parameters) return;
    read.current = parameters;
    setState(now => {
      const drafts = settledDrafts(parameters, now.drafts);
      const error = now.error?.code === "file_changed" ? null : now.error;
      return drafts === now.drafts && !now.sent && error === now.error ? now : { ...now, drafts, sent: null, error };
    });
  }, [parameters]);

  const changed = useMemo(() => changedParameters(parameters, state.drafts, state.sent), [parameters, state.drafts, state.sent]);
  const setDraft = useCallback((name, next) => {
    const parameter = live.current.parameters.find(item => item.name === name);
    if (!parameter || live.current.state.saving) return;
    const value = parameterValue(parameter, next);
    if (value === null) return;
    setState(now => {
      const drafts = { ...now.drafts };
      if (sameParameterValue(parameter, value, parameter.value)) delete drafts[name]; else drafts[name] = value;
      // A file changed since it was read stays said until its next revision is drawn.
      return { ...now, drafts, saved: false, error: now.error?.code === "file_changed" ? now.error : null };
    });
  }, []);
  const reset = useCallback(() => {
    if (live.current.state.saving) return;
    setState(now => (now.saving ? now : {
      ...now, saved: false, error: now.error?.code === "file_changed" ? now.error : null,
      // What was sent stays on its controls until the new revision holds it.
      drafts: Object.fromEntries(Object.entries(now.drafts).filter(([name, value]) => now.sent && Object.hasOwn(now.sent, name) && now.sent[name] === value))
    }));
  }, []);

  const saved = useRef([]);
  const inFlight = useRef(false);
  const save = useCallback(async () => {
    const { state: now, parameters: declared, client: service, file: path, revision: read, savable: able } = live.current;
    const values = changedParameters(declared, now.drafts, now.sent);
    if (!able || now.saving || now.error || inFlight.current || !Object.keys(values).length) return;
    inFlight.current = true;
    setState(current => ({ ...current, saving: true, saved: false, error: null }));
    try {
      const answer = await service.setFieldParameters(path, values, { expected: read });
      const written = Array.isArray(answer?.written) ? answer.written.filter(entry => typeof entry?.name === "string" && entry.name) : [];
      for (const entry of written) saved.current = [...saved.current, { name: entry.name, from: entry.from, to: entry.to, file: entry.file }];
      if (!mounted.current) return;
      setState(current => {
        // A value the file already held brings no new revision: its draft goes, and the control shows the file's value.
        const wrote = new Set(written.map(entry => entry.name));
        const drafts = Object.fromEntries(Object.entries(current.drafts)
          .filter(([name, value]) => wrote.has(name) || !Object.hasOwn(values, name) || values[name] !== value));
        const sent = Object.fromEntries(Object.entries(values).filter(([name, value]) => drafts[name] === value));
        return { ...current, drafts, saving: false, saved: true, error: null, sent: Object.keys(sent).length ? { ...current.sent, ...sent } : current.sent };
      });
    } catch (error) {
      if (mounted.current) setState(current => ({ ...current, saving: false, saved: false, error: { ...failureOf(error), during: "save" } }));
    } finally {
      inFlight.current = false;
    }
  }, []);

  // What a message on its way carries, handed out once (the shell's `promptNotes`, the file's words).
  const handed = useRef(new Set());
  const notes = useMemo(() => ({
    take() {
      const taken = saved.current.filter(entry => !handed.current.has(entry));
      const { state: now, parameters: declared } = live.current;
      const unsaved = now.sent ? "" : unsavedParametersNote(declared, changedParameters(declared, now.drafts), { file: true });
      const text = [savedParametersNote(taken, { file: true }), unsaved].filter(Boolean).join("\n");
      if (!text) return null;
      for (const entry of taken) handed.current.add(entry);
      const release = () => { for (const entry of taken) handed.current.delete(entry); };
      return { text, done: () => { saved.current = saved.current.filter(entry => !taken.includes(entry)); release(); }, cancel: release };
    }
  }), []);

  return useMemo(() => ({ parameters, drafts: state.drafts, changed, dirty: Object.keys(changed).length > 0, saving: state.saving,
    saved: state.saved, error: state.error, locked: null, ofModel: true, savable, setDraft, commit: setDraft, reset, save, notes }),
  [parameters, state.drafts, state.saving, state.saved, state.error, changed, savable, setDraft, reset, save, notes]);
}
