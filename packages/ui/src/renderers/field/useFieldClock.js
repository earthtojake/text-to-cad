import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  advanceAnimationElapsed, animationNowMs, clampAnimationElapsed, clampAnimationSpeed
} from "@cad/core/common/animationClock.js";
import { createAnimationClock } from "../kit/tools/playbar/animationClock.js";
import { playbackFrameTime, usePlaybackFrames } from "../kit/tools/playbar/usePlaybackFrames.js";

// A GSL model that reads its clock (`time`, the payload's `timed`) is played as one routine of the panel's Motion
// tab (the kit's Animation tab, named by the runtime's `tabTitle`): its time, from 0 to FIELD_TIME_SPAN seconds and
// round again, written into the field's block
// (`scene.setTime`) and drawn, nothing built. A model's time has no end of its own: the span is the playbar's.
export const FIELD_TIME_SPAN = 60;
const ROUTINE_ID = "field:time";
const REST = Object.freeze({ enabled: false, playing: false, elapsedSec: 0, speed: 1, loopEnabled: true });

/**
 * The field's clock as the kit's routine runtime (the shape `useGlbAnimation` hands the shell), or null for a model
 * that reads no clock. At rest the model is drawn at time 0; letting the routine go puts it back there.
 *
 * @param {{ setTime(seconds: number): boolean, timed: boolean } | null} scene
 * @param {string} label  The routine's name, as the tab lists it.
 * @param {() => void} requestFrame  Asks the viewport for a frame.
 * @param {string} [tabTitle]  The tab's name.
 */
export function useFieldClock(scene, label, requestFrame, tabTitle = "") {
  const clock = useMemo(() => createAnimationClock(), []);
  const timed = Boolean(scene?.timed);
  const clips = useMemo(() => (timed ? [{ id: ROUTINE_ID, label, duration: FIELD_TIME_SPAN }] : []), [timed, label]);
  const [state, setState] = useState(REST);
  const stateRef = useRef(state);
  stateRef.current = state;
  const requestRef = useRef(requestFrame);
  requestRef.current = requestFrame;
  const update = useCallback((patch) => {
    const next = { ...stateRef.current, ...patch };
    stateRef.current = next;
    setState(next);
  }, []);
  // Each new field (another revision) opens at rest, at time 0, keeping the Speed and Loop chosen.
  useLayoutEffect(() => {
    clock.resetAnimationClock();
    update({ enabled: false, playing: false, elapsedSec: 0 });
  }, [scene, clock, update]);

  // Its one routine chosen: at its start, not yet playing.
  const onClipSelect = useCallback((id) => {
    if (id !== ROUTINE_ID) return;
    clock.resetAnimationClock();
    update({ enabled: true, playing: false, elapsedSec: 0 });
  }, [clock, update]);
  const onPlayToggle = useCallback(() => {
    if (!timed) return;
    if (stateRef.current.playing) {
      update({ playing: false, elapsedSec: clampAnimationElapsed(clock.getAnimationClock(), FIELD_TIME_SPAN) });
      return;
    }
    const elapsedSec = stateRef.current.elapsedSec >= FIELD_TIME_SPAN ? 0 : stateRef.current.elapsedSec;
    clock.setAnimationClock(elapsedSec);
    update({ enabled: true, playing: true, elapsedSec });
  }, [timed, clock, update]);
  const onRestart = useCallback(() => {
    clock.resetAnimationClock();
    update({ enabled: true, playing: false, elapsedSec: 0 });
  }, [clock, update]);
  const onRelease = useCallback(() => {
    if (!stateRef.current.enabled && !stateRef.current.playing) return;
    clock.resetAnimationClock();
    update({ enabled: false, playing: false, elapsedSec: 0 });
  }, [clock, update]);
  const onScrub = useCallback((value) => {
    const elapsedSec = clampAnimationElapsed(value, FIELD_TIME_SPAN);
    clock.setAnimationClock(elapsedSec);
    update({ enabled: true, elapsedSec });
  }, [clock, update]);
  const savePlayback = useCallback(() => {
    const { enabled, playing, elapsedSec, speed, loopEnabled } = stateRef.current;
    return { activeClipId: ROUTINE_ID, enabled, playing, elapsedSec: playing ? clock.getAnimationClock() : elapsedSec, speed, loopEnabled };
  }, [clock]);
  const resetPlayback = useCallback(() => { onRelease(); update({ speed: REST.speed, loopEnabled: REST.loopEnabled }); }, [onRelease, update]);
  const restorePlayback = useCallback((saved) => {
    if (saved?.activeClipId !== ROUTINE_ID) return;
    const enabled = saved.enabled === true;
    const elapsedSec = clampAnimationElapsed(saved.elapsedSec, FIELD_TIME_SPAN);
    clock.setAnimationClock(elapsedSec);
    update({ enabled, playing: enabled && saved.playing === true, elapsedSec, speed: clampAnimationSpeed(saved.speed), loopEnabled: saved.loopEnabled !== false });
  }, [clock, update]);

  // The clock advances on animation frames while playing; React hears of it when it stops.
  useEffect(() => {
    if (!timed || !state.playing) return undefined;
    let frameId = 0;
    let previous = animationNowMs();
    const tick = (now) => {
      const current = stateRef.current;
      if (!current.playing) return;
      const next = advanceAnimationElapsed({
        elapsedSec: clock.getAnimationClock(), deltaSec: Math.max(now - previous, 0) / 1000,
        speed: current.speed, duration: FIELD_TIME_SPAN, loopEnabled: current.loopEnabled
      });
      previous = now;
      clock.setAnimationClock(next.elapsedSec);
      if (!next.playing) { update({ playing: false, elapsedSec: next.elapsedSec }); return; }
      frameId = window.requestAnimationFrame(tick);
    };
    frameId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(frameId);
  }, [timed, state.playing, clock, update]);

  // One function, two callers: React for a scrub, the clock per playing tick. At rest the field is at time 0.
  const frameRef = useRef(null);
  usePlaybackFrames(clock, state.playing, frameRef);
  useEffect(() => {
    if (!scene || !timed) return undefined;
    frameRef.current = (elapsedSec) => { if (scene.setTime(elapsedSec)) requestRef.current?.(); };
    frameRef.current(state.enabled ? playbackFrameTime(clock, stateRef.current) : 0);
    return () => { frameRef.current = null; };
  }, [scene, timed, state.enabled, clock]);
  useEffect(() => { if (!state.playing) frameRef.current?.(state.enabled ? state.elapsedSec : 0); }, [state.elapsedSec, state.playing, state.enabled]);

  return useMemo(() => (clips.length ? {
    clips, tabTitle, activeClipId: ROUTINE_ID, enabled: state.enabled, playing: state.playing,
    elapsedSec: state.elapsedSec, speed: state.speed, loopEnabled: state.loopEnabled,
    clock, showRestart: false,
    onClipSelect, onPlayToggle, onRestart, onScrub, onRelease, savePlayback, resetPlayback, restorePlayback,
    onSpeedChange: (speed) => update({ speed: clampAnimationSpeed(speed) }),
    onLoopToggle: (loopEnabled) => update({ loopEnabled: loopEnabled !== false })
  } : null), [clips, tabTitle, state, clock, onPlayToggle, onRestart, onScrub, onRelease, savePlayback, resetPlayback, restorePlayback, update]);
}
