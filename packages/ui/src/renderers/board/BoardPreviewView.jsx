/**
 * A board's Preview: Preview's own view (`kit/shell/PreviewView.jsx`: its own viewport, camera and Render) around
 * the board as it is made, lit: core's stage (`@cad/core/lib/board3d/boardStage.js`: the slab cut to the outline, its
 * two faces the 2D drawer's pictures of the two sides as lit surfaces, casting and taking shadows). A lazy chunk of
 * the board's view (`BoardRenderer.jsx`), loaded as Preview is first entered: a board that is never previewed loads
 * no viewport for it.
 *
 * It is a view of its own, as every Preview is: built as Preview opens, from the board's plot, and thrown away as it
 * closes. Nothing of the working view reaches it (its window, its Display, what is picked, isolated, measured or
 * drawn), and it changes nothing of it. It draws the WHOLE board, the Display every board opens with
 * (`BOARD_DISPLAY_DEFAULTS`: Board, poured, every layer), in the viewport's theme, in its stack-up's colours where
 * its file names them.
 *
 * The faces are uploaded through Preview's viewport's renderer (`view.overlay`, handed the viewport), and the
 * stage is `presentable` only once both are drawn, so Preview's first frame is the board, never the bare slab.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { createBoardStage } from "@cad/core/lib/board3d/boardStage.js";
import { BOARD_DISPLAY_DEFAULTS } from "@cad/core/lib/plot2d/index.js";
import PreviewView from "../kit/shell/PreviewView.jsx";

/**
 * @param {{ view: { layout: object, outline: number[][][] | null, thickness: number, colorScheme: "light" | "dark" },
 *   desired: object, modelKey: string, sceneScaleMode: string, viewRef: { current: object | null }, orbit?: boolean,
 *   orbitSpeed?: number, onPresented?: (presented: boolean) => void }} props  `PreviewView`'s, its `view` the board's.
 */
export default function BoardPreviewView({ view, ...preview }) {
  const { layout, outline, thickness, colorScheme } = view;
  const scheme = useRef(colorScheme);
  scheme.current = colorScheme;
  const stage = useMemo(() => createBoardStage(THREE, { layout, outline, thickness, theme: scheme.current }), [layout, outline, thickness]);
  useEffect(() => () => stage.dispose(), [stage]);

  // Preview's scene (`lib/viewer/sceneContract.js`): the stage, whole from the start.
  const scene = useMemo(() => {
    let shadowed = false;
    const shadow = () => stage.object3D.traverse(object => { if (object.isMesh) object.receiveShadow = shadowed; });
    return {
      object3D: stage.object3D, bounds: stage.bounds, restBounds: stage.bounds, complete: true,
      presentable: () => stage.presentable(),
      setShadowReception(receives) { shadowed = receives === true; shadow(); },
      // The stage is this view's, disposed with it.
      dispose() {}
    };
  }, [stage]);

  // The viewport Preview's view hands its overlay (`viewport`), and a tick as its runtime is made or replaced.
  const viewportRef = useRef(null);
  const [tick, setTick] = useState(0);
  const runtime = () => viewportRef.current?.runtimeRef.current || null;

  // ---- the faces: the whole board drawn, once Preview's renderer can take it ----------------------
  // Drawn as the 2D view draws the board fitted to this pane (its hairlines a pixel, its labels at that detail):
  // fixed once the pane is known. A pane with no size yet is drawn as its viewport settles (`onCameraSettled`).
  const lineScale = useRef(0);
  const applyLook = useCallback(() => {
    const now = runtime();
    if (!now?.renderer) return false;
    stage.setRenderer(now.renderer, { softwareRendering: now.softwareRendering === true });
    const element = now.renderer.domElement, sheet = stage.sheet;
    if (!lineScale.current && element.clientWidth > 0 && element.clientHeight > 0) {
      lineScale.current = Math.min(element.clientWidth / sheet.width, element.clientHeight / sheet.height) * 0.88;
    }
    if (!(lineScale.current > 0)) return false;
    const drew = stage.setLook({ display: BOARD_DISPLAY_DEFAULTS, theme: scheme.current, lineScale: lineScale.current });
    if (drew) now.requestRender?.();
    return drew;
  }, [stage]);
  useEffect(() => { applyLook(); }, [applyLook, colorScheme, tick]);

  const overlay = useCallback(viewport => {
    viewportRef.current = viewport;
    return <ReadyTick tick={viewport.viewerReadyTick} onTick={setTick} />;
  }, []);
  const drawn = useMemo(() => ({ scene, overlay, onCameraSettled: () => { if (!lineScale.current) applyLook(); } }), [scene, overlay, applyLook]);
  return <PreviewView view={drawn} {...preview} />;
}

/** Tells its owner the viewport's runtime changed (a first one, a recovered context). */
function ReadyTick({ tick, onTick }) {
  useEffect(() => { onTick(tick); }, [tick, onTick]);
  return null;
}
