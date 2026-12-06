import { useCallback, useEffect, useMemo, useState } from "react";
import { readFileView } from "../../shell/fileView.js";

const EMPTY = Object.freeze([]);

/** Each row's parts: the row's own (where it draws) and every part under it, as a pick of it lights them. */
function partsByRow(roots) {
  const parts = new Map();
  const visit = (node) => {
    const under = [...(node.part ? [node.part] : []), ...node.children.flatMap(visit)];
    parts.set(node.id, under);
    return under;
  };
  roots.forEach(visit);
  return parts;
}

const ids = value => (Array.isArray(value) ? value.filter(id => typeof id === "string") : EMPTY);

/**
 * What a person hid and isolated in a scene whose rows are its `nodeTree` (the file's nodes, objects or bodies): React state, since the rows' eyes and the phone's row (`VisibilityRow.jsx`) draw it, and the scene told on
 * every change (`setHiddenParts`, `setFocusedParts`). A row hides or isolates its parts: its own and those under it.
 * Hiding lets go of what it hid in the selection, and Undo brings both back. Both are the file's (a renderer slice,
 * `visibility`, against the file's revision), so they come back with the file; an id the scene on screen has not
 * (a file's bodies before they are split apart) is kept, and counts for nothing, until it does.
 *
 * @param {{ scene: object | null, selection: ReturnType<typeof import("./useSceneSelection.js").useSceneSelection>,
 *   stored: unknown, revision: string, requestRender(): void }} options  `stored`: the file's view as it opened;
 *   `requestRender`: the frame, the fit's box and the view's save that a change asks for.
 */
export function useSceneVisibility({ scene, selection, stored, revision, requestRender }) {
  const restored = useMemo(() => {
    const kept = readFileView(stored, { visibility: revision }).renderer.visibility;
    return { hidden: ids(kept?.hidden), isolated: ids(kept?.isolated) };
  }, [stored, revision]);
  const [chosen, setChosen] = useState(null);
  const [lastHide, setLastHide] = useState(null);
  const hiddenAll = chosen?.hidden || restored.hidden;
  const isolatedAll = chosen?.isolated || restored.isolated;
  const tree = scene?.nodeTree || EMPTY;
  const rows = useMemo(() => partsByRow(tree), [tree]);
  const known = useCallback(list => (scene?.hasPart ? list.filter(id => scene.hasPart(id)) : EMPTY), [scene]);
  const hidden = useMemo(() => known(hiddenAll), [known, hiddenAll]);
  const isolated = useMemo(() => isolatedAll.filter(id => rows.has(id)), [isolatedAll, rows]);
  const partsOf = useCallback(list => [...new Set(list.flatMap(id => rows.get(id) || (scene?.hasPart?.(id) ? [id] : EMPTY)))], [rows, scene]);

  useEffect(() => {
    if (!scene?.setHiddenParts) return;
    scene.setHiddenParts(hiddenAll);
    scene.setFocusedParts(partsOf(isolatedAll));
    requestRender();
  }, [scene, hiddenAll, isolatedAll, partsOf, requestRender]);

  const change = useCallback(next => setChosen(current => ({ hidden: current?.hidden || restored.hidden,
    isolated: current?.isolated || restored.isolated, ...next })), [restored]);
  /** Hide rows or parts: what they hid goes from the selection, and from an isolation that held only it. */
  const hide = useCallback((list) => {
    const parts = partsOf(list);
    const before = new Set(hiddenAll);
    const newly = parts.filter(id => !before.has(id));
    if (!newly.length) return;
    setLastHide({ parts: newly, selected: selection.selected });
    const gone = new Set([...before, ...newly]);
    selection.take(selection.selected.filter(id => !gone.has(id)));
    change({ hidden: [...gone], isolated: isolatedAll.filter(id => (rows.get(id) || [id]).some(part => !gone.has(part))) });
  }, [partsOf, hiddenAll, isolatedAll, rows, selection, change]);
  const reveal = useCallback((list) => {
    const back = new Set(partsOf(list));
    change({ hidden: hiddenAll.filter(id => !back.has(id)) });
  }, [partsOf, hiddenAll, change]);
  /** Whether a row draws anything, itself or under it: a row that draws nothing has no eye. */
  const draws = useCallback(id => (rows.get(id) || EMPTY).length > 0, [rows]);
  // Isolate is for a file of several parts: a single part has nothing to isolate it from.
  const isolates = useMemo(() => new Set([...rows.values()].flat()).size > 1, [rows]);
  /** Whether everything a row draws is hidden: its eye then shows it again. A row that draws nothing is never hidden. */
  const rowHidden = useCallback((id) => {
    const parts = rows.get(id) || EMPTY;
    return parts.length > 0 && parts.every(part => hiddenAll.includes(part));
  }, [rows, hiddenAll]);
  const toggle = useCallback(id => (rowHidden(id) ? reveal([id]) : hide([id])), [rowHidden, reveal, hide]);
  const showAll = useCallback(() => { change({ hidden: EMPTY }); setLastHide(null); }, [change]);
  const undoable = Boolean(lastHide?.parts.every(id => hiddenAll.includes(id)));
  const undoHide = useCallback(() => {
    if (!lastHide) return;
    const back = new Set(lastHide.parts);
    change({ hidden: hiddenAll.filter(id => !back.has(id)) });
    selection.take(lastHide.selected);
    setLastHide(null);
  }, [lastHide, hiddenAll, selection, change]);
  /** Hide every part but those of `list`, and leave isolation: the view's menu's Hide others. */
  const hideOthers = useCallback((list) => {
    const keep = new Set(partsOf(list));
    const others = [...rows.values()].flat().filter(id => !keep.has(id));
    hide([...new Set(others)]);
    change({ isolated: EMPTY });
  }, [partsOf, rows, hide, change]);
  /** Isolate rows: every other part is left out. A row isolated already is let go of; with none left, nothing is. */
  const toggleIsolate = useCallback((list) => {
    const all = list.every(id => isolatedAll.includes(id));
    change({ isolated: all ? isolatedAll.filter(id => !list.includes(id)) : [...new Set([...isolatedAll, ...list])] });
  }, [isolatedAll, change]);
  const exitIsolate = useCallback(() => change({ isolated: EMPTY }), [change]);

  // The slice the file's view keeps, read when the view is written.
  const rendererState = useMemo(() => (scene ? {
    signatures: { visibility: revision },
    read: () => ({ visibility: { hidden: hiddenAll, isolated: isolatedAll } })
  } : null), [scene, revision, hiddenAll, isolatedAll]);
  return { hidden, isolated, draws, isolates, rowHidden, hide, reveal, toggle, showAll, undoable, undoHide, hideOthers, toggleIsolate, exitIsolate, rendererState };
}
