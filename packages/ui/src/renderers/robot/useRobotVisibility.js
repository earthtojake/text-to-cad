import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import { readFileView } from "../kit/shell/fileView.js";
import { changeRobotVisibility } from "./visibility.js";

const EMPTY = Object.freeze([]);

/**
 * Which visuals are hidden: React state, since the Links rows draw it, scoped to this file. The
 * `visibility` slice of the file's view restores it against the robot's version (`revision`), and a live
 * reload keeps only the ids the loaded part list still has; the version read in place of the robot the page still
 * held as the file opened (`warm`) is a file opened afresh, and takes what was stored against it alone. The scene is
 * told on every change.
 */
export function useRobotVisibility({ robot, revision, warm = null, scene, requestRender, stored }) {
  const [visibility, setVisibility] = useState(null);
  const restored = useMemo(() => {
    if (!robot) return EMPTY;
    const ids = readFileView(stored, { visibility: revision }).renderer.visibility?.hiddenPartIds;
    return Array.isArray(ids) ? ids.filter(id => typeof id === "string") : EMPTY;
  }, [robot, revision, stored]);
  const hidden = visibility?.hiddenPartIds || restored;
  const validIds = useMemo(() => new Set((robot?.parts || EMPTY).map(part => part.id)), [robot]);
  const hiddenPartIds = useMemo(() => hidden.filter(id => validIds.has(id)), [hidden, validIds]);
  const changeVisibility = useCallback((partIds, visible) => {
    setVisibility(current => ({ hiddenPartIds: changeRobotVisibility(current?.hiddenPartIds || restored, partIds, visible, validIds) }));
  }, [validIds, restored]);
  const shown = useRef(null);
  useLayoutEffect(() => {
    const before = shown.current;
    shown.current = robot;
    if (!robot) return;
    const afresh = Boolean(warm) && before === warm && robot !== warm;
    setVisibility(current => ({ hiddenPartIds: ((afresh ? null : current?.hiddenPartIds) || restored).filter(id => validIds.has(id)) }));
  }, [robot, restored, validIds, warm]);
  useLayoutEffect(() => {
    if (!scene) return;
    scene.setHiddenPartIds(hiddenPartIds);
    requestRender();
  }, [scene, hiddenPartIds, requestRender]);
  return { hiddenPartIds, changeVisibility };
}
