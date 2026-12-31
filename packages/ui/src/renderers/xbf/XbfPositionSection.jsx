import { useCallback, useContext, useMemo, useState, useSyncExternalStore } from "react";
import {
  xbfCoupledPairs, xbfCouplingControls, xbfCouplingValues, xbfCouplingWrite, xbfCouplings, xbfPoseControls,
  xbfPoseValues, xbfSamePose, xbfUnposable, xbfOtherWarnings
} from "@cad/core/lib/xbf/xbfKinematics.js";
import ToolPanel from "../kit/tools/ToolPanel.jsx";
import { AnimationControls, JointsMotionContext, routineAway } from "../kit/tools/playbar/AnimationSection.jsx";
import { FileSheetStatusText, parseFileSheetNumberInput } from "../kit/inspector/FileSheet.js";
import { SliderField } from "../kit/inspector/SliderField.jsx";
import { DEFAULT_POSE_VALUE, KinematicsPoseRow, KinematicsResetRow, NO_PRESET_VALUE } from "../kit/inspector/kinematicsControls.jsx";
import { useControlUsage } from "../../usage/controls.js";
import { useI18n } from "@cad/ui/i18n";
import XbfMachineRow from "./XbfMachineRow.jsx";

// An engine document's Position: the view's panel's tab exactly as a STEP's is (the STEP
// renderer's `PoseControlsSection.js` and `MotionControlsSection.js`, copied: one again at the
// renderers' migration) -- headed "Joints", the Pose row with its Reset (Default, the
// document as built, then its configurations), then a slider per coupling (a constraint moving
// several joints by ratio, 0 as built, over the range its joints' limits leave it), then a slider
// per value of every other pair: an angle for a revolute pair, a distance for a prismatic one,
// both for a cylindrical one, three angles for a spherical one. A coupling's joints have no slider:
// they move only through it. Writes pose the scene at once (the page's forward kinematics,
// `xbfKinematics.js`).

const NO_COUPLINGS = Object.freeze({});
const NO_CLOCK = Object.freeze({ subscribe: () => () => {}, getAnimationClock: () => 0 });

/**
 * The pose a motion that owns it shows (`useXbfMotion.js`): its values at the clock's time while it
 * plays, at its paused time otherwise; null while no motion owns the pose.
 */
function useMotionFrame(kinematics, motion) {
  const clock = motion?.clock || NO_CLOCK;
  const live = useSyncExternalStore(clock.subscribe, clock.getAnimationClock, clock.getAnimationClock);
  if (!motion || !kinematics) return null;
  return motion.valuesAt(motion.playing ? live : motion.elapsedSec);
}

// A value as its compact field shows it, as a STEP's row does.
function formatControlNumber(value) {
  const numericValue = Number(value);
  if (!Number.isFinite(numericValue)) return "0";
  if (Math.abs(numericValue) >= 100) return numericValue.toFixed(0);
  if (Math.abs(numericValue) >= 10) return numericValue.toFixed(1);
  return numericValue.toFixed(2);
}

// A value's unit as its compact field shows it: degrees as the sign ("90.0°"), others after a space.
function unitSuffix(unit) {
  const text = String(unit || "").trim();
  return !text ? "" : /^(deg|degrees?|°)$/i.test(text) ? "°" : ` ${text}`;
}

// A slider's step from its range: about a thousand steps across it, never coarser than a
// hundredth (a STEP's `resolveParameterNumberControlStep`).
function controlStep(control) {
  const range = Math.abs(Number(control.max) - Number(control.min));
  if (!(range > 0)) return 0.01;
  return Number(Math.max(10 ** Math.floor(Math.log10(range / 1000)), 0.000001).toPrecision(12));
}

/** Every pair row of the section, in the pairs' order: each posable pair's values no coupling drives. */
export function xbfPositionRows(kinematics) {
  return xbfPoseControls(kinematics);
}

/**
 * Every pair's values once `control` is set to `next` (within its limits), or null for no number.
 * The section's sliders and fields and Position's knobs all write through here.
 */
export function writeXbfPosition(values, control, next) {
  const value = Math.min(Math.max(Number(next), control.min), control.max);
  if (!Number.isFinite(value)) return null;
  const current = [...(values[control.pair] || [])];
  current[control.index] = value;
  return { ...values, [control.pair]: current };
}

/**
 * A pose as `cad <type> snapshot --pose` takes it (`{"<joint or coupling>": value}`): each pair a person
 * can set, its value (a number, or a pair's several values), and each coupling's value, which moves
 * its joints. A prompt's view carries it as its `jointValues`, so the view the ink was drawn in is
 * posed again as it was.
 * @param {object} kinematics @param {Record<string, number[]>} values @param {Record<string, number> | null} [couplings]
 * @returns {Record<string, number | number[]>}
 */
export function xbfPoseGiven(kinematics, values, couplings = null) {
  const coupled = xbfCoupledPairs(kinematics);
  const unposable = xbfUnposable(kinematics);
  const given = {};
  for (const pair of kinematics?.pairs || []) {
    if (coupled.has(pair.label) || unposable.has(pair.label)) continue;
    const value = values?.[pair.label];
    if (!Array.isArray(value) || !value.length) continue;
    given[pair.label] = value.length === 1 ? value[0] : [...value];
  }
  const shown = couplings || xbfCouplingValues(kinematics, values);
  for (const name of Object.keys(xbfCouplings(kinematics))) given[name] = Number(shown?.[name]) || 0;
  return given;
}

/**
 * Position's pose of a document's mechanism: the configuration chosen (`preset`), or values set by
 * hand; every pair's values at it (`values`), and whether that is not as built (`applied`); and
 * each coupling's slider (`couplings`), where the pose stands on it until a slider moves, then
 * where it was last set: moving a joint after leaves a coupling's slider where it was, as the Pose
 * row keeps what it chose. `setValues(values, couplings?)` takes every pair's values (a coupling's
 * joints' are its value's), `choosePreset(name)` a configuration, `reset()` as built.
 */
export function useXbfPose(kinematics) {
  const key = kinematics ? JSON.stringify([kinematics.pairs, kinematics.configurations, kinematics.asBuilt, kinematics.couplings || null]) : "";
  const [pose, setPose] = useState({ key: "", preset: DEFAULT_POSE_VALUE, given: null, couplings: null });
  const current = pose.key === key ? pose : { key, preset: DEFAULT_POSE_VALUE, given: null, couplings: null };
  const values = useMemo(() => {
    if (!kinematics) return null;
    // A coupling's joints are its value's: the rest is what was set by hand.
    const coupled = Object.fromEntries(Object.keys(xbfCouplings(kinematics))
      .map(name => [name, Number(current.couplings?.[name]) || 0]));
    const preset = current.preset !== DEFAULT_POSE_VALUE && current.preset !== NO_PRESET_VALUE ? current.preset : null;
    try {
      return xbfPoseValues(kinematics, current.given ? { ...current.given, ...coupled } : preset);
    } catch {
      return xbfPoseValues(kinematics);
    }
  }, [kinematics, current.given, current.preset, current.couplings]);
  const asBuilt = useMemo(() => (kinematics ? xbfPoseValues(kinematics) : null), [kinematics]);
  const applied = Boolean(values && asBuilt && !xbfSamePose(values, asBuilt));
  const preset = !applied ? DEFAULT_POSE_VALUE
    : current.preset !== NO_PRESET_VALUE && current.preset !== DEFAULT_POSE_VALUE && !current.given ? current.preset : NO_PRESET_VALUE;
  const couplings = useMemo(() => current.couplings || (kinematics && values ? xbfCouplingValues(kinematics, values) : NO_COUPLINGS),
    [kinematics, values, current.couplings]);
  const setValues = useCallback((next, nextCouplings = null) => {
    // What is set by hand: neither a coupling's joint (its value's) nor a pair that cannot be posed.
    const coupled = xbfCoupledPairs(kinematics);
    const unposable = xbfUnposable(kinematics);
    setPose({ key, preset: NO_PRESET_VALUE, couplings: nextCouplings || couplings,
      given: Object.fromEntries(Object.entries(next).filter(([label]) => !coupled.has(label) && !unposable.has(label))) });
  }, [kinematics, key, couplings]);
  const choosePreset = useCallback(name => setPose({ key, preset: name, given: null, couplings: null }), [key]);
  const reset = useCallback(() => setPose({ key, preset: DEFAULT_POSE_VALUE, given: null, couplings: null }), [key]);
  // What the pose was made of, as the file's view keeps it (`xbfViewSlices.js`): the Pose row's choice,
  // the values set by hand and the couplings' sliders; and the same handed back, for this mechanism.
  const saved = useMemo(() => ({ preset: current.preset, given: current.given, couplings: current.couplings }),
    [current.preset, current.given, current.couplings]);
  const restore = useCallback(stored => setPose({ key, preset: stored?.preset || DEFAULT_POSE_VALUE,
    given: stored?.given || null, couplings: stored?.couplings || null }), [key]);
  return { values, asBuilt, applied, preset, couplings, setValues, choosePreset, reset, saved, restore };
}

/**
 * @param {{ kinematics: object, values: Record<string, number[]>, couplings?: Record<string, number>, preset: string,
 *   onValues: (values: Record<string, number[]>, couplings?: Record<string, number>) => void,
 *   onPreset: (name: string) => void, onReset: () => void }} props
 *   `values`: every pair's values now. `couplings`: each coupling's slider (where `values` stand on
 *   it when not given). `preset`: the configuration chosen, `DEFAULT_POSE_VALUE` as built,
 *   `NO_PRESET_VALUE` set by hand. `onValues` takes every pair's values, and every coupling's when a
 *   coupling's slider moved. `motion`: the motion that owns the pose while it does (`useXbfMotion.js`):
 *   the section shows its frame, each coupling where the frame stands on it, and stays as editable as
 *   ever — nothing that moves the model disables another (one motion at a time): an edit here first lets
 *   the motion go (`onRelease`, explicitly, so an edit that lands on the pose as built still frees it),
 *   then sets the pose, a slider from the frame it showed (nothing jumps), a named position or Reset outright.
 *   While watching a machine, its readings own the pose and the joints are read-only.
 */
export default function XbfPositionSection({ kinematics, motion = null, machine = null, ...own }) {
  const frame = useMotionFrame(kinematics, motion);
  // While a machine is watched it owns the pose: the joints show where it is, and take no edit.
  const watched = Boolean(machine && machine.phase !== "idle");
  if (!frame) return <PositionBody kinematics={kinematics} machine={machine} readOnly={watched} {...own} />;
  const atRest = xbfSamePose(frame, xbfPoseValues(kinematics));
  const takeOver = act => (...args) => { motion.onRelease?.(); return act?.(...args); };
  return <PositionBody kinematics={kinematics} machine={machine} readOnly={watched} values={frame} couplings={xbfCouplingValues(kinematics, frame)}
    preset={atRest ? DEFAULT_POSE_VALUE : NO_PRESET_VALUE} onValues={takeOver(own.onValues)} onPreset={takeOver(own.onPreset)} onReset={takeOver(own.onReset)} />;
}

function PositionBody({ kinematics, values, couplings = null, preset, onValues, onPreset, onReset, readOnly = false, machine = null }) {
  const routine = useContext(JointsMotionContext);
  const usage = useControlUsage();
  const { t } = useI18n();
  const controls = xbfPositionRows(kinematics);
  const coupled = xbfCouplingControls(kinematics);
  const shown = couplings || xbfCouplingValues(kinematics, values);
  const poseNames = Object.keys(kinematics?.configurations || {}).filter(name => String(name || "").trim());
  const unposable = xbfUnposable(kinematics);
  const others = xbfOtherWarnings(kinematics);
  const posable = Boolean(poseNames.length || controls.length || coupled.length);
  // Each slider fills from where its joint is as built (a coupling's 0).
  const asBuilt = useMemo(() => (kinematics ? xbfPoseValues(kinematics) : null), [kinematics]);
  const change = (control, next) => {
    const written = writeXbfPosition(values, control, next);
    if (written) onValues(written);
  };
  const couple = (control, next) => {
    const written = xbfCouplingWrite(kinematics, values, shown, control.coupling, next);
    if (written) onValues(written.values, written.couplings);
  };
  // A joint a person moves, counted once a drag (`usage/controls.js`).
  const slider = (control, currentValue, writeValue, title, rest = 0) => {
    const write = (...args) => { usage.changed("position_joint"); return writeValue(...args); };
    return <SliderField disabled={readOnly} key={control.id} label={control.label} labelTitle={title} name={control.label}
      text={`${formatControlNumber(currentValue)}${unitSuffix(control.unit)}`}
      onTextCommit={text => write(control, parseFileSheetNumberInput(text, { fallback: currentValue, min: control.min, max: control.max }))}
      textLabel={t("position.sliderValue", { name: control.label })}
      value={currentValue} min={control.min} max={control.max} step={controlStep(control)}
      origin={Math.min(Math.max(Number(rest) || 0, control.min), control.max)}
      onValueChange={next => write(control, next ?? currentValue)} />;
  };
  // Its mechanism's motion, where the shell hands it here (`JointsMotionContext`): the tab's top section, then one
  // hairline and the joints, as Preview's Settings card's sections are (the tab is "Joints": no heading repeats it); one
  // Reset for both.
  const held = routine && !routine.disabled ? routine : null;
  return <ToolPanel id="position" title={t("position.title")} label={t("position.controls")} fit="details">
    <div>
      {routine ? <>
        <div className="flex flex-col gap-1 pb-3" data-joints-motion="">
          <AnimationControls runtime={routine.runtime} kind="motion" disabled={readOnly || routine.disabled} />
        </div>
        <div className="border-t border-border pt-3" data-joints-rule="" />
      </> : null}
      {posable && !readOnly ? <KinematicsPoseRow poses={poseNames.map(name => ({ value: name, label: name }))}
        activeValue={preset} onSelect={onPreset} onReset={onReset} /> : null}
      {coupled.map(control => slider(control, Number(shown[control.coupling]) || 0, couple,
        t("position.couples", { name: control.label, pairs: control.pairs.join(", ") })))}
      {controls.map((control) => {
        const currentValue = values[control.pair]?.[control.index] ?? 0;
        return slider(control, currentValue, change, control.label, asBuilt?.[control.pair]?.[control.index] ?? 0);
      })}
      {!controls.length && !coupled.length && !poseNames.length ? <FileSheetStatusText>{t("position.noControls")}</FileSheetStatusText> : null}
      {/* What the document's mechanism cannot pose, and why. */}
      {[...unposable].map(([label, why]) => <FileSheetStatusText key={label}>{t("position.cannotPose", { name: label, reason: why })}</FileSheetStatusText>)}
      {others.map(text => <FileSheetStatusText key={text}>{text}</FileSheetStatusText>)}
      {/* A machine's twin: its joints follow the machine a controller reports (`useMachineMirror.js`). */}
      {machine?.available && !held?.runtime?.enabled ? <XbfMachineRow mirror={machine} /> : null}
      {posable && !readOnly ? <KinematicsResetRow activeValue={preset} onReset={onReset}
        routine={routine ? { away: Boolean(held) && routineAway(held.runtime), reset: () => held.runtime.onRelease?.() } : null} /> : null}
    </div>
  </ToolPanel>;
}

export { DEFAULT_POSE_VALUE, NO_PRESET_VALUE };
