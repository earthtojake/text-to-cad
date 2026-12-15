import { forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { useViewerMobile } from "../../../file-viewer/responsive.js";
import * as THREE from "three";
import { createInspectEnvironmentResource, INSPECT_ENVIRONMENT_ID } from "@cad/core/common/inspectEnvironment.js";
import { resolveCadGridSettings } from "@cad/core/common/cadInk.js";
import { resolveSceneSurfaceLook, scenePhotographicLighting } from "@cad/core/common/sceneSettings.js";
import { boxFromDrag } from "@cad/core/lib/viewer/boxSelect.js";
import { applySceneRig, sceneRigFor } from "@cad/core/lib/viewer/sceneRig.js";
import {
  CAMERA_PROJECTION, normalizeCameraProjection, perspectiveSnapshotMatchesScene, resolvePerspectiveSnapshot
} from "@cad/core/lib/perspective.js";
import { mergeBoundsList } from "@cad/core/lib/viewer/autoZoom.js";
import { applyRuntimeModelBounds, resolveRuntimeModelFloorZ, sceneRadiusForBounds } from "@cad/core/lib/viewer/modelRuntime.js";
import { defaultSceneGridRadius, getSceneScaleSettings, normalizeSceneScaleMode, VIEWER_SCENE_SCALE } from "@cad/core/lib/viewer/sceneScale.js";
import { buildCompositeScreenshotBlob, resolveElementBackgroundColor } from "@cad/core/lib/viewer/screenshotCapture.js";
import {
  applySceneBackground, BASE_VIEWER_THEME, disposeTexture, getViewerThemeValue, updateSpotLightTarget
} from "@cad/core/lib/viewer/stageTheme.js";
import { buildRuntimeInitializationAlert } from "@cad/core/lib/viewer/webglSupport.js";
import { THEME_FLOOR_MODES } from "@cad/core/lib/themeSettings.js";
import ViewPlaneControl, { viewCubePlacement } from "../camera/ViewPlaneControl.js";
import AxisGizmo, { AXIS_GIZMO_AREA, AXIS_GIZMO_PLACEMENT } from "../camera/AxisGizmo.jsx";
import { DEFAULT_NAVIGATION_GIZMO, normalizeNavigationGizmo } from "../camera/navigationGizmo.js";
import { CAD_DEFAULT_VERTICAL_FOV_DEGREES, explicitViewerFocalLength, perspectiveDistanceScale } from "../camera/cameraLens.js";
import { PREVIEW_AUTO_ROTATE_SPEED } from "../camera/orbitControls.js";
import {
  DEFAULT_DAMPING_FACTOR, applyPerspectiveSnapshot, boundsModelRadius, cancelCameraTransition, captureRuntimeViewportFitScale,
  readOrthographicHalfHeight, readPerspectiveSnapshot, readRuntimeZoomPercent, readScopedPerspectiveSnapshot, resetRuntimeZoomBaseline, setRuntimePerspectiveFocalLength, setRuntimeZoomPercent, CAMERA_ZOOMED_EVENT, stepCameraTransition,
  syncRuntimeCameraClipPlanes, syncRuntimeCameraProjection, syncRuntimeViewportFraming, transitionCameraToPerspectiveSnapshot,
  zoomRuntimeToBounds
} from "../camera/runtimeCamera.js";
import { useViewportCamera } from "../camera/useViewportCamera.js";
import { CAMERA_TOUCH, cameraUntouched, fitCamera, rebuildRefits, touchCamera } from "../camera/cameraTouch.js";
import {
  DEFAULT_VIEW_DIRECTION, DEFAULT_VIEW_PLANE_ORIENTATION, KEYBOARD_ORBIT_NUDGE_RAD, VIEWING_MODE, VIEW_PLANE_FACES,
  WHEEL_PINCH_DELTA_BOOST, WORLD_UP, applyOrbitDelta, clearKeyboardOrbitState, createViewPlaneOrientationStore,
  getActiveViewPlaneFaceId, getKeyboardOrbitAxes, getKeyboardOrbitCommand, orbitControlsBoostsPinch, isTrackpadLikeWheelEvent,
  reframeReason, stepKeyboardOrbit, viewPlaneCameraBasis
} from "../camera/viewportCameraKit.js";
import { boundsAbout, lineOfPoints, lookAtFor, planeOfPoints, planeThroughLine } from "../camera/lookAt.js";
import {
  ACCELERATED_WHEEL_ZOOM_SPEED, COARSE_POINTER_PINCH_ZOOM_SPEED, COARSE_POINTER_ZOOM_SPEED, DEFAULT_ZOOM_SPEED,
  TRACKPAD_PINCH_ZOOM_SPEED, restingZoomSpeed
} from "../camera/zoomSpeeds.js";
import { loadStudioScene, studioScene } from "../look/renderStudioChunk.js";
import { DEFAULT_LIGHTING, syncRuntimeScaledLightingAndShadow, updateGridHelper, updateStageEffects } from "../look/stageEffects.js";
import { CONTACT_SHADOW_HEIGHT_INTERVAL_MS, stageFitCurrent, stageFitInputs } from "../look/stageFollow.js";
import { studioEnvironmentCacheFor } from "../look/studioEnvironmentCache.js";
import { isKitScene } from "../scene.js";
import LoadingIndicator from "../status/LoadingIndicator.js";
import AnnotationOverlay from "../tools/annotate/AnnotationOverlay.jsx";
import { backdropScheme } from "../tools/PreviewChrome.jsx";
import { useSceneEffects } from "../tools/model-effects/useSceneEffects.js";
import { TOUCH_HIT_PX, prefersCoarsePointer } from "../viewport/dom.js";
import { annotationAt, annotationsInBox } from "../../../annotation/geometry.js";
import { annotationWorldPoints, annotationsOnScreen, mountAnnotations } from "../tools/annotate/annotation3d.js";
import { createViewerRenderStateResolver } from "../view-settings/renderState.js";
import { shareSettingsValue } from "../view-settings/shareSettingsValue.js";
import { createViewUpdateGate } from "../view-settings/viewUpdateGate.js";
import { viewerTransitionBackdrop } from "../viewport/framePresentation.js";
import { IDLE_PIXEL_RATIO_CAP, INTERACTION_IDLE_DELAY_MS, INTERACTION_PIXEL_RATIO_CAP, getPixelRatioCap } from "../viewport/pixelRatio.js";
import { disposeSceneObject } from "../viewport/sceneObjects.js";
import { requestSceneFrame } from "../viewport/sceneFrames.js";
import { renderThumbnail } from "../viewport/thumbnail.js";
import { useViewerRuntime } from "../viewport/useViewerRuntime.js";
import ViewportError from "../status/ViewportError.jsx";
import { useI18n } from "@cad/ui/i18n";
import { VIEWPORT_CORNER_INSET_PX } from "./viewportLayout.js";

// The cube fitted to the axis balls' area, so the corner's control is the same size and in the same place whichever the
// person chose, and the display column stands under either in one place.
// A phone in landscape can use the desktop layout while its primary input is still touch.
const touchNavigationMedia = () => globalThis.matchMedia?.("(hover: none) and (pointer: coarse)");
const touchNavigation = () => Boolean(touchNavigationMedia()?.matches);
const observeTouchNavigation = notify => {
  const media = touchNavigationMedia();
  media?.addEventListener("change", notify);
  return () => media?.removeEventListener("change", notify);
};
const CUBE_PLACE = viewCubePlacement(AXIS_GIZMO_AREA);

const STORED_CAMERA_COORDINATES = "cad-z-up-v1";
// The theme's lights on the viewer runtime (`useViewerRuntime`): what Render and a scene's own rig hide.
const THEME_LIGHTS = Object.freeze(["hemisphereLight", "ambientLight", "keyLight", "fillLight", "rimLight", "spotLight", "pointLight"]);
/** How long after the open-time fit the viewport and projection may still be settling. */
const OPEN_FIT_SETTLE_MS = 600;
// The stage group holds only what the look put there.
function clearGroup(group) {
  for (const child of [...(group?.children || [])]) disposeSceneObject(child);
}

/**
 * The viewport every file-family renderer mounts: the kit's WebGL runtime, camera,
 * look and Annotate overlay around ONE scene the renderer built (`kit/scene.js`). It
 * adopts `scene.object3D`, frames `restBounds`, lights and floors `bounds`, hands
 * the scene the surface look the view's settings resolved, and never reaches inside
 * it. The scene stays its renderer's: this component detaches it, never disposes it.
 *
 * The imperative handle is what the shell drives: view settings preparation and
 * presentation, screenshot pixels and a library card's picture, the reset that frames the model,
 * framing a given box, and stored perspectives.
 */
const ShellViewport = forwardRef(function ShellViewport({
  scene = null,
  modelKey = "",
  presentationKey = "",
  sceneScaleMode = VIEWER_SCENE_SCALE.CAD,
  perspective = null,
  perspectiveRef = null,
  projection = CAMERA_PROJECTION.ORTHOGRAPHIC,
  focalLength = null,
  themeSettings = null,
  displaySettings = null,
  // The viewport applies the model effects `displaySettings` holds to the scene, through the scene
  // contract (`tools/model-effects/useSceneEffects.js`); a renderer whose own layers apply them
  // leaves this off.
  sceneEffects = false,
  appearance = "light",
  receiveShadows = false,
  renderMode = false,
  renderConfiguration = null,
  quality = null,
  // Preview's viewport (`PreviewView.jsx`): opened on the model at rest, framed afresh,
  // keeping no camera, no cube, no Annotate; its Orbit turns the camera at `orbitSpeed`.
  preview = false,
  orbit = false,
  orbitSpeed = 1,
  // Covered by another view (the editor's, under Preview): it draws nothing until uncovered,
  // and then, before that paint, whatever it was asked to meanwhile.
  suspended = false,
  isLoading = false,
  viewCube = true,
  // The corner's control, while `viewCube` draws one: the axis balls (`camera/AxisGizmo.jsx`, the default) or the view
  // cube (`camera/ViewPlaneControl.js`), the person's choice (Settings' Navigation, `navigationGizmo.js`).
  navigationGizmo = DEFAULT_NAVIGATION_GIZMO,
  viewUpdate = null,
  loadingPresentation = null,
  annotationEnabled = false,
  annotation = null,
  // The ink Select's pointer rests on (ids, the marks drawn with it), haloed fainter than a pick.
  hoveredAnnotation = null,
  // The view on screen as a prompt carries it (`annotation/views.js`), for each mark Annotate puts down.
  annotationView = null,
  // What the model is under a point of the view, for what each mark touches (`RendererShell`'s `inkTouches`).
  annotationTouches = null,
  onPerspectiveChange = null,
  onPresentationChange = null,
  onViewerAlertChange = null,
  // The camera came to rest on a new view: a preview camera that moved (preview's
  // orbit, which persists nothing and so emits no perspective), or a viewport whose size
  // changed. A renderer that samples the camera — to decide what detail the scene needs,
  // say — cannot see either from the stored perspective alone: an aspect change can expose
  // a part without changing position, target or zoom. The viewport says the camera settled;
  // what that is worth is the renderer's.
  onCameraSettled = null,
  // A scene drawn with hairlines keeps the idle pixel ratio while the camera moves: dropping
  // it mid-orbit turns one-pixel linework into a shimmer the surfaces never show.
  preserveInteractionPixelRatio = false,
  // What happens to the WebGL runtime UNDER the scene, for a renderer that hangs its own
  // objects or in-flight work on it: `onRelease(runtime, { handoff })` at teardown, while the
  // renderer is still alive (`handoff` says a replacement runtime follows: a context recovery,
  // not an unmount); `onContextLost()`; `onInitializationError(error)`.
  runtimeLifecycle = null,
  // A renderer's own layer over the canvas: a node, or `(viewport) => node` for one that
  // needs the viewport itself ({ runtimeRef, hostRef, mountRef, viewerReadyTick, commitScene }:
  // the live runtime, the element pointer events arrive on, the element the canvas is mounted
  // in, a tick that changes when the runtime does, and `commitScene()` for a scene that
  // changed IN PLACE — see `commitScene` below).
  children = null
}, ref) {
  if (scene && !isKitScene(scene)) {
    throw new Error("ShellViewport needs a kit scene: { object3D, bounds, dispose() } (kit/scene.js).");
  }
  const mobile = useViewerMobile();
  const touchOnly = useSyncExternalStore(observeTouchNavigation, touchNavigation, () => false);
  const normalizedSceneScaleMode = normalizeSceneScaleMode(sceneScaleMode);
  const normalizedProjection = normalizeCameraProjection(projection);
  const defaultGridRadius = defaultSceneGridRadius(normalizedSceneScaleMode);
  const viewerTheme = BASE_VIEWER_THEME;
  // The view's language, read when an alert is raised (an effect's or a callback's, which do not rerun for it).
  const { t } = useI18n();
  const tRef = useRef(t);
  tRef.current = t;
  const interactionHostRef = useRef(null);
  const mountRef = useRef(null);
  const runtimeRef = useRef(null);
  const perspectiveChangeRef = useRef(onPerspectiveChange);
  const viewerAlertChangeRef = useRef(onViewerAlertChange);
  viewerAlertChangeRef.current = onViewerAlertChange;
  const lastEmittedPerspectiveRef = useRef(null);
  const lastProjectionRef = useRef(normalizedProjection);
  const suppressPerspectiveEventsRef = useRef(0);
  const viewUpdateBindingRef = useRef(null);
  viewUpdateBindingRef.current = viewUpdate?.binding;
  useLayoutEffect(() => {
    const runtime = runtimeRef.current;
    if (runtime && viewUpdate?.revision) {
      runtime.viewUpdateGate ??= createViewUpdateGate(runtime);
      runtime.viewUpdateGate.hold();
    }
  }, [viewUpdate?.revision]);
  const framedModelKeyRef = useRef("");
  // Inspect's orthographic frustum and Render's photographic lens are two cameras:
  // each fits the rest placement itself rather than inheriting the other's pose.
  const framedViewingModeRef = useRef("");
  const modelTransformRef = useRef({ offset: new THREE.Vector3(0, 0, 0) });
  const [error, setError] = useState("");
  const [viewerReadyTick, setViewerReadyTick] = useState(0);
  const [runtimeResetToken, setRuntimeResetToken] = useState(0);
  const presentationEpoch = useMemo(() => ({}), [runtimeResetToken]);
  const [presentedEpoch, setPresentedEpoch] = useState(null);
  const [presentedKey, setPresentedKey] = useState("");
  const resolvedPresentationKey = String(presentationKey || modelKey || "");
  const presentationRequestRef = useRef({ key: "", ready: false });
  const handleFramePresented = useCallback((key) => {
    setPresentedEpoch(presentationEpoch);
    setPresentedKey(String(key || ""));
  }, [presentationEpoch]);
  useLayoutEffect(() => {
    // Cover only an actual context recovery. View edits reuse the live canvas.
    const canvas = runtimeRef.current?.renderer?.domElement;
    if (canvas) canvas.style.visibility = "hidden";
  }, [presentationEpoch]);
  useLayoutEffect(() => {
    presentationRequestRef.current = { key: resolvedPresentationKey, ready: false };
  }, [presentationEpoch, resolvedPresentationKey]);
  const markPresentationReady = useCallback((runtime) => {
    if (!runtime || !resolvedPresentationKey) return;
    presentationRequestRef.current = { key: resolvedPresentationKey, ready: true };
    runtime.requestRender?.();
  }, [resolvedPresentationKey]);
  const [activeViewPlaneFace, setActiveViewPlaneFace] = useState("");
  // The cube's alone: it changes every frame the camera moves, and only the cube reads it.
  const [viewPlaneOrientation] = useState(() => createViewPlaneOrientationStore(DEFAULT_VIEW_PLANE_ORIENTATION));
  const setViewPlaneOrientation = viewPlaneOrientation.set;
  const activeViewPlaneFaceRef = useRef("");
  const previewRef = useRef(preview);
  useLayoutEffect(() => { runtimeRef.current?.setSuspended?.(suspended); }, [suspended, viewerReadyTick]);
  const suspendedRef = useRef(suspended);
  suspendedRef.current = suspended;
  const perspectivePropRef = useRef(perspective);
  const modelKeyRef = useRef(modelKey);
  const sceneScaleModeRef = useRef(normalizedSceneScaleMode);
  const cameraMovedRef = useRef(null);
  cameraMovedRef.current = onCameraSettled;
  const runtimeLifecycleRef = useRef(runtimeLifecycle);
  runtimeLifecycleRef.current = runtimeLifecycle;
  // Which model was framed once its rest box was FINAL. A scene whose box still grows while it
  // arrives in pieces is framed on its first piece, so something is on screen at once, and again
  // when the last piece lands; one that declares its box is final, and framed once, from the first.
  const framedCompleteModelKeyRef = useRef("");
  // Which model is wearing a camera RESTORED from what was stored for it, rather than one this
  // viewport fitted. Only the fit is the viewport's to take back.
  const restoredCameraModelKeyRef = useRef("");

  const resolveViewerRenderState = useMemo(() => createViewerRenderStateResolver(), []);
  const renderState = useMemo(() => resolveViewerRenderState({ themeSettings, displaySettings }),
    [resolveViewerRenderState, themeSettings, displaySettings]);
  const normalizedThemeSettings = renderState.themeSettings;
  const normalizedDisplaySettings = renderState.displaySettings;
  const photographicLighting = scenePhotographicLighting({ renderMode, renderConfiguration });
  // The look a scene wears, resolved where the parity page resolves it (core's
  // `resolveSceneSurfaceLook`). Photographic Render keeps what the file authored; the
  // Surfaces section (colour mode, style, opacity) applies in both. The look keeps its
  // identity while its VALUE holds, so a guide or a stage setting never re-dresses the scene.
  const surfaceLookRef = useRef(null);
  const surfaceLook = useMemo(() => (surfaceLookRef.current = shareSettingsValue(surfaceLookRef.current, resolveSceneSurfaceLook({
    themeSettings: normalizedThemeSettings, displaySettings: normalizedDisplaySettings, renderMode, renderConfiguration, appearance
  }))), [normalizedThemeSettings, normalizedDisplaySettings, renderMode, renderConfiguration, appearance]);
  // Scribble: the model in the frame redrawn as an ink sketch (`lib/viewer/scribble.js`), never in Render.
  const scribble = !renderMode && normalizedDisplaySettings.surfaces?.scribble === true;
  useEffect(() => {
    const runtime = runtimeRef.current;
    if (!runtime) return;
    runtime.scribble = scribble ? { appearance } : null;
    runtime.requestFrame?.();
  }, [scribble, appearance, viewerReadyTick]);
  const floorSettings = normalizedThemeSettings.floor || {};
  const guideFloorSettings = useMemo(() => ({
    ...floorSettings,
    grid: resolveCadGridSettings(normalizedDisplaySettings.guides.grid, { colorMode: appearance }),
    axis: normalizedDisplaySettings.guides.axis
  }), [floorSettings, normalizedDisplaySettings.guides, appearance]);
  const resolvedFloorMode = floorSettings.enabled === true ? THEME_FLOOR_MODES.STAGE : THEME_FLOOR_MODES.NONE;
  const floorFollowsModel = floorSettings.enabled === true && floorSettings.followModel !== false;
  const renderEnvironmentMapSize = Number(quality?.environmentMapSize) > 0 ? Number(quality.environmentMapSize) : 256;
  const renderShadowMapSize = receiveShadows && Number(quality?.shadowMapSize) > 0 ? Number(quality.shadowMapSize) : 2048;
  const renderShadowMapSizeRef = useRef(renderShadowMapSize);
  renderShadowMapSizeRef.current = renderShadowMapSize;

  // Render's studio is a lazy chunk. The shell warms it once a model is on screen; this is the
  // backstop for Preview entered before that warm-up has landed.
  const [studioSceneTick, setStudioSceneTick] = useState(() => (studioScene() ? 1 : 0));
  useEffect(() => {
    if (!renderMode || studioScene()) return undefined;
    let cancelled = false;
    loadStudioScene().then(
      () => { if (!cancelled) setStudioSceneTick((tick) => tick + 1); },
      (loadError) => {
        if (cancelled) return;
        viewerAlertChangeRef.current?.({
          severity: "error",
          summary: tRef.current("alert.lighting.summary"),
          title: tRef.current("alert.lighting.title"),
          message: tRef.current("alert.lighting.message"),
          recovery: tRef.current("alert.lighting.recovery"),
          details: String(loadError?.message || loadError)
        });
        console.error("Failed to load the Render studio chunk", loadError);
      }
    );
    return () => { cancelled = true; };
  }, [renderMode]);

  const renderConfigurationRef = useRef(renderConfiguration);
  renderConfigurationRef.current = renderConfiguration;
  const applyActivePhotographicStudio = useCallback((runtime, bounds = runtime?.modelBounds) => {
    const configuration = renderConfigurationRef.current;
    const studio = studioScene();
    if (!renderMode || !configuration || !runtime?.THREE || !studio) return;
    // The studio floor is sized and centred from the REST placement, as the grid is: a pose or a
    // routine never rescales the ground under the model. Its lights and its height follow the model.
    const studioState = studio.applyPhotographicStudio(runtime.THREE, runtime, configuration, {
      bounds, groundBounds: runtime.zeroPoseBounds || null,
      shadowMapSize: renderShadowMapSizeRef.current,
      // While a routine plays or a pose is dragged, the floor shadow's heights are measured at
      // most this often (its cast shadow still follows every frame), and once more at rest, in
      // a frame of their own that keeps the shadow maps.
      contactShadow: { heightInterval: CONTACT_SHADOW_HEIGHT_INTERVAL_MS, requestFrame: () => runtime.requestFrame?.() }
    });
    runtime.photographicGroundZ = Number.isFinite(Number(studioState?.ground?.position?.z))
      ? Number(studioState.ground.position.z) : null;
  }, [normalizedSceneScaleMode, renderMode, studioSceneTick]);
  useEffect(() => {
    applyActivePhotographicStudio(runtimeRef.current);
  }, [applyActivePhotographicStudio, renderConfiguration, viewerReadyTick]);

  const updateActiveGridHelper = useCallback((runtime, activeViewerTheme, radius, floorZ = 0,
    scaleMode = VIEWER_SCENE_SCALE.CAD, floorMode = THEME_FLOOR_MODES.STAGE) => updateGridHelper(
    runtime, activeViewerTheme, radius, floorZ, scaleMode, floorMode, guideFloorSettings
  ), [guideFloorSettings]);

  perspectivePropRef.current = perspective;
  modelKeyRef.current = modelKey;
  sceneScaleModeRef.current = normalizedSceneScaleMode;
  const runWithoutPerspectiveEvents = (callback) => {
    suppressPerspectiveEventsRef.current += 1;
    try { return callback(); }
    finally { suppressPerspectiveEventsRef.current = Math.max(0, suppressPerspectiveEventsRef.current - 1); }
  };
  const coordinateSystemFor = useCallback(() => STORED_CAMERA_COORDINATES, []);
  // Zoom to fit frames what is shown now: the scene's own word for it (`shownBounds`: hidden and
  // ghosted parts left out), else where it stands posed (`bounds`). 100% is the authored box's still.
  const fitSceneRef = useRef(scene);
  fitSceneRef.current = scene;
  const fitBounds = useCallback(() => {
    const live = fitSceneRef.current;
    return live ? live.shownBounds?.() || live.bounds || null : null;
  }, []);
  const {
    activateViewPlaneFace, turnViewTo, orbitFromViewCube, applyInitialPerspective, emitPerspectiveChange,
    resetZoomAndPan, syncViewPlaneOrientation
  } = useViewportCamera({
    coordinateSystemFor, activeViewPlaneFaceRef,
    lastEmittedPerspectiveRef, cameraMovedRef, modelBounds: scene?.restBounds || scene?.bounds || null, shownBounds: fitBounds, modelKeyRef,
    modelTransformRef, perspectiveChangeRef, perspectivePropRef, perspectiveRef,
    runWithoutPerspectiveEvents, runtimeRef, sceneScaleModeRef, setActiveViewPlaneFace,
    setViewPlaneOrientation, suppressPerspectiveEventsRef
  });
  // Home: the view it opened with — from the opening direction, what is shown framed whole. A board's 3D view
  // eases to it as it opens (`Board3dView.jsx`), and the axis balls' Home button asks for it. A view seen from another
  // side hands its own direction (`direction`, from the target to the eye, and its `up`), what is shown framed whole from there.
  const goHome = useCallback(({ direction = DEFAULT_VIEW_DIRECTION, up = WORLD_UP } = {}) => {
    const runtime = runtimeRef.current;
    if (!runtime) return false;
    const live = fitSceneRef.current;
    const bounds = live?.shownBounds?.() || live?.bounds || runtime.zeroPoseBounds;
    const moved = zoomRuntimeToBounds(runtime, bounds, sceneScaleModeRef.current, { animate: true, modelOffset: modelTransformRef.current.offset,
      resetZoomBaseline: true, viewDirection: direction, viewUp: up });
    if (moved) {
      activeViewPlaneFaceRef.current = "";
      setActiveViewPlaneFace("");
      fitCamera(runtime);
    }
    return moved;
  }, []);
  const goHomeFromGizmo = useCallback(() => goHome(), [goHome]);
  // The open-time fit is taken under the lens the viewport opens with, and the file's own
  // projection arrives a moment later. CONVERTING that fit to the other projection is not the
  // same as fitting under it: a wide, flat model came up at ~89% of its own ruler. So while
  // the camera is still the one the viewer itself fitted, a projection change re-FITS along
  // the direction it looks now. A camera the person turned, by any means (`userMovedCamera`),
  // is theirs and is not re-fitted.
  //
  // Only while opening settles (`armOpenFit`). Afterwards a viewport RESIZE keeps its
  // long-standing answer (`syncRuntimeViewportFraming`: the model holds its apparent size),
  // because opening or closing a panel is not a request to reframe the model.
  //
  // A camera TRANSITION in flight is a deliberate move being made right now (a view-cube
  // face, entering a plan view): re-fitting mid-flight would read the half-turned direction
  // as "the direction it looks now" and cancel the move. So the open fit waits.
  // Opening SETTLES: after the fit, the file's projection arrives a beat later. That stretch
  // is the viewer's to re-fit in; once it has been quiet for OPEN_FIT_SETTLE_MS, opening is
  // over, and a resize rescales and a projection change converts, as they always have for a
  // view a person is looking at.
  const armOpenFit = useCallback((runtime) => {
    runtime.openFitPending = true;
    clearTimeout(runtime.openFitTimer);
    runtime.openFitTimer = setTimeout(() => { runtime.openFitPending = false; }, OPEN_FIT_SETTLE_MS);
  }, []);
  const refitOpenFraming = useCallback((runtime) => {
    const framing = runtime.interactiveFraming;
    const target = runtime.controls?.target;
    if (!runtime.openFitPending || runtime.userMovedCamera
      || runtime.cameraTransition || !framing?.bounds || !target) return false;
    const fitted = zoomRuntimeToBounds(runtime, framing.bounds, sceneScaleModeRef.current, {
      animate: false, modelOffset: modelTransformRef.current.offset,
      viewDirection: runtime.camera.position.clone().sub(target).normalize().toArray(), viewUp: runtime.camera.up.toArray()
    });
    if (!fitted) return false;
    captureRuntimeViewportFitScale(runtime);
    resetRuntimeZoomBaseline(runtime);
    armOpenFit(runtime);
    return true;
  }, [armOpenFit]);
  const handleViewportResize = useCallback(() => {
    const runtime = runtimeRef.current;
    if (!runtime) return;
    // A covered view (the editor's, under Preview) is resized with the page around it, not by
    // anyone looking at it: it rescales and is never re-fitted to a size it is not seen at. A fit
    // frames in the room under the strip, which depends on the height, so a fit to Preview's
    // height kept after it would leave the view off the open fit when it is uncovered.
    if (suspendedRef.current || !refitOpenFraming(runtime)) syncRuntimeViewportFraming(runtime);
    // The zoom's reading follows: a pane that changed size (a panel docked, the page's chrome gone under Preview and
    // back) rescales an orthographic camera without moving it, which the controls report to no one.
    runtime.controls?.dispatchEvent?.({ type: CAMERA_ZOOMED_EVENT });
    emitPerspectiveChange(runtime);
    // A resize can change what is on screen without changing the stored perspective,
    // so the settle is reported here rather than left to perspective deduplication.
    cameraMovedRef.current?.();
  }, []);

  const hasViewportContent = Boolean(scene);
  const annotationOverlayActive = annotationEnabled && hasViewportContent;
  // The annotation's ink in the model (`tools/annotate/annotation3d.js`), from every angle, Annotate up or not: each
  // change to it draws it again.
  const items = annotation?.items;
  const annotationRef = useRef(annotation);
  annotationRef.current = annotation;
  // The annotation's ink in the scene, mounted once it has some and kept for the runtime: each change
  // draws only the marks it adds.
  const annotationMount = useRef(null);
  useEffect(() => () => { annotationMount.current?.dispose(); annotationMount.current = null; }, [viewerReadyTick]);
  useEffect(() => {
    const runtime = runtimeRef.current;
    if (!runtime?.scene || !runtime?.THREE) return;
    if (!annotationMount.current && items?.length) annotationMount.current = mountAnnotations(runtime);
    annotationMount.current?.update(items || [], annotation?.selected || [], hoveredAnnotation || []);
  }, [items, annotation?.selected, hoveredAnnotation, viewerReadyTick]);

  // The camera turned square to a look-at subject (`camera/lookAt.js`): framed about its zero
  // point, or — nothing to frame — moved to it at the zoom it is.
  const lookAtSubject = subject => {
    const runtime = runtimeRef.current;
    if (!runtime?.camera || !runtime?.controls || !subject) return false;
    runtime.camera.updateMatrixWorld();
    const view = new THREE.Vector3();
    runtime.camera.getWorldDirection(view);
    const look = lookAtFor(subject, view.negate().toArray());
    const basis = look && viewPlaneCameraBasis({ direction: look.direction, up: [0, 1, 0] }, WORLD_UP);
    if (!basis) return false;
    runtime.openFitPending = false;
    let moved;
    if (look.fit) {
      moved = zoomRuntimeToBounds(runtime, boundsAbout(look.point, look.fit), sceneScaleModeRef.current, {
        modelOffset: modelTransformRef.current.offset, viewDirection: basis.direction, viewUp: basis.up });
    } else {
      const now = readPerspectiveSnapshot(runtime);
      const distance = runtime.camera.position.distanceTo(runtime.controls.target);
      moved = transitionCameraToPerspectiveSnapshot(runtime, { ...now, target: look.point,
        position: look.point.map((c, i) => c + basis.direction[i] * distance), up: basis.up }, { orthographicHalfHeight: now?.orthographicHalfHeight });
    }
    if (moved) touchCamera(runtime, CAMERA_TOUCH.LOOK_AT);
    return moved;
  };
  // The zoom set to `next(percent now)` about the camera's target: the camera touched, as a wheel's.
  const zoomTo = next => {
    const runtime = runtimeRef.current;
    if (!runtime?.camera) return false;
    const applied = setRuntimeZoomPercent(runtime, next(readRuntimeZoomPercent(runtime)));
    if (applied) {
      runtime.openFitPending = false;
      touchCamera(runtime, CAMERA_TOUCH.WHEEL);
      emitPerspectiveChange(runtime);
      // An orthographic step moves only the zoom, which the controls do not report: say so for them.
      runtime.controls?.dispatchEvent?.({ type: CAMERA_ZOOMED_EVENT });
    }
    return applied;
  };
  useImperativeHandle(ref, () => ({
    async prepareViewSettings(nextScene, signal) {
      const runtime = runtimeRef.current;
      if (nextScene.render.enabled) {
        const studio = await loadStudioScene();
        signal.throwIfAborted();
        if (runtime?.renderer && nextScene.view.lighting.enabled) {
          await studioEnvironmentCacheFor(runtime).prepare(studio, runtime.renderer,
            nextScene.render.configuration, nextScene.quality.environmentMapSize, signal, runtime.environmentResource);
        }
      }
    },
    presentViewSettings() { return runtimeRef.current?.viewUpdateGate?.present(); },
    // Whether WebGL runs on a software renderer (SwiftShader, llvmpipe): the runtime's own fact,
    // read once as it was made (`useViewerRuntime.js`).
    softwareRendering() { return runtimeRef.current?.softwareRendering === true; },
    // How far the picture on screen has converged: Render's studio frame's samples drawn of those
    // it takes (`studioFrame.js`), or null where there is no frame to converge (anything but lit Render).
    pictureProgress() {
      const studioFrame = runtimeRef.current?.photographicStudio?.frame;
      return studioFrame ? { sample: studioFrame.sample, samples: studioFrame.samples } : null;
    },
    // The viewport produces pixels. Its host owns clipboard and prompt delivery.
    // The view as it is on screen, the annotation's ink in it (it is in the model).
    async captureScreenshotBlob() {
      await viewUpdateBindingRef.current?.whenReady();
      const runtime = runtimeRef.current;
      if (!runtime?.renderer || !runtime?.scene || !runtime?.camera) throw new Error("The viewer is not ready");
      return await buildCompositeScreenshotBlob(runtime, {
        backgroundColor: resolveElementBackgroundColor(runtime.renderer.domElement)
      });
    },
    // The model on its own, for a library card: framed whole from the default direction at the
    // card's size, whatever the camera on screen (`kit/viewport/thumbnail.js`).
    async captureThumbnail({ width, height }) {
      await viewUpdateBindingRef.current?.whenReady();
      const runtime = runtimeRef.current;
      if (!runtime?.renderer || !scene) throw new Error("The viewer is not ready");
      return renderThumbnail(runtime, {
        bounds: scene.restBounds || scene.bounds, modelOffset: modelTransformRef.current.offset,
        sceneScaleMode: normalizedSceneScaleMode, width, height
      });
    },
    activateViewPlaneFace,
    requestRender() { runtimeRef.current?.requestRender?.(); },
    // A frame that keeps the shadow maps: for a highlight, which moves and reshapes no caster.
    requestFrame() { requestSceneFrame(runtimeRef.current, false); },
    getPerspective() {
      return readScopedPerspectiveSnapshot(runtimeRef.current, {
        modelKey, sceneScaleMode: normalizedSceneScaleMode, coordinateSystem: STORED_CAMERA_COORDINATES
      });
    },
    // The annotation's mark under a point of the page (client pixels), by its id: what Select picks
    // before a part. Null over no ink. A touch reaches further (`TOUCH_HIT_PX`) than a cursor.
    annotationAt(clientX, clientY, pointerType = "") {
      const runtime = runtimeRef.current, element = runtime?.renderer?.domElement;
      const marks = annotationRef.current?.items;
      if (!runtime || !element || !marks?.length) return null;
      const rect = element.getBoundingClientRect();
      const screen = annotationsOnScreen(runtime, marks, { width: rect.width, height: rect.height });
      return annotationAt({ x: clientX - rect.left, y: clientY - rect.top }, screen, pointerType === "touch" ? TOUCH_HIT_PX : undefined)[0]?.id ?? null;
    },
    // The annotation's marks Box select's box touches (`box`: client pixels), by their ids, in drawing
    // order. Ink behind the eye is not there.
    annotationsInBox(box) {
      const runtime = runtimeRef.current, element = runtime?.renderer?.domElement;
      const marks = annotationRef.current?.items;
      if (!runtime || !element || !marks?.length || !box) return [];
      const rect = element.getBoundingClientRect();
      const screen = annotationsOnScreen(runtime, marks, { width: rect.width, height: rect.height });
      const local = boxFromDrag({ x: box.left - rect.left, y: box.top - rect.top }, { x: box.right - rect.left, y: box.bottom - rect.top });
      return annotationsInBox(local, screen).map(ink => ink.id);
    },
    // The camera as a snapshot job says it, and the viewport's size: a prompt's view
    // (`annotation/views.js`), including the actual projection and lens. The equivalent half-height
    // also lets annotation view grouping detect perspective zooms and pans.
    promptCamera() {
      const runtime = runtimeRef.current;
      const camera = runtime?.camera, target = runtime?.controls?.target, element = runtime?.renderer?.domElement;
      if (!camera || !target || !(element?.clientWidth > 0) || !(element?.clientHeight > 0)) return null;
      const halfHeight = camera.isOrthographicCamera
        ? Math.abs(camera.top - camera.bottom) / 2 / (camera.zoom || 1)
        : camera.position.distanceTo(target) * Math.tan(runtime.THREE.MathUtils.degToRad(camera.getEffectiveFOV()) / 2);
      return {
        camera: { position: camera.position.toArray(), target: target.toArray(), up: camera.up.toArray(), orthographicHalfHeight: halfHeight,
          ...(camera.isPerspectiveCamera ? { zoom: camera.zoom } : {}) },
        display: { camera: camera.isPerspectiveCamera
          ? { projection: "perspective", focalLength: camera.getFocalLength() }
          : { projection: "orthographic" } },
        width: element.clientWidth, height: element.clientHeight
      };
    },
    setPerspective(nextPerspective, options = {}) {
      // A camera somebody hands the viewport (the live `setCamera`) replaces the open-time fit,
      // so re-fitting it on the next resize would throw it away. And it is theirs, as a camera
      // they dragged is: the completion fit of a model still arriving must not take it back.
      const runtime = runtimeRef.current;
      if (runtime) runtime.openFitPending = false;
      const applied = options?.animate
        ? transitionCameraToPerspectiveSnapshot(runtime, nextPerspective, options)
        : applyPerspectiveSnapshot(runtime, nextPerspective);
      if (applied) touchCamera(runtime, CAMERA_TOUCH.SET_CAMERA);
      if (applied && !options?.animate && options?.resetZoomBaseline) resetRuntimeZoomBaseline(runtime);
      return applied;
    },
    // Frame the model again, from where the camera looks now. A renderer's "Zoom to
    // fit" and the live `resetCamera` command are both this one act.
    resetZoom() { return resetZoomAndPan({ animate: true }); },
    // Home (`goHome`, above): the view it opened with, framed whole.
    goHome,
    // The zoom's reading (`ZoomControl.jsx`'s `viewportZoom`): the zoom against the authored box (100%, which
    // nothing shown redefines), a step of it about the camera's target, and word of the camera moving.
    zoomPercent() { return runtimeRef.current?.camera ? readRuntimeZoomPercent(runtimeRef.current) : 100; },
    zoomBy(factor) { return zoomTo(percent => percent * factor); },
    // 100%: the authored box framed at the camera's angle, about its target (`zoomPercent`'s ruler).
    zoomTo100() { return zoomTo(() => 100); },
    subscribeCamera(listener) {
      const controls = runtimeRef.current?.controls;
      controls?.addEventListener?.("change", listener);
      controls?.addEventListener?.(CAMERA_ZOOMED_EVENT, listener);
      window.addEventListener("resize", listener);
      return () => {
        controls?.removeEventListener?.("change", listener);
        controls?.removeEventListener?.(CAMERA_ZOOMED_EVENT, listener);
        window.removeEventListener("resize", listener);
      };
    },
    // The scene moved its own bounds (a pose, a frame of a routine): lighting, shadows and
    // the floor follow it NOW, with no React render, no re-adoption and no reframe.
    syncSceneBounds() {
      const runtime = runtimeRef.current;
      if (!runtime?.kitScene || runtime.kitScene !== scene) return false;
      syncSceneBounds();
      runtime.requestRender?.();
      return true;
    },
    // Turn the view square to what a double-click under Select was on (`camera/lookAt.js`): a face,
    // an edge or ink, its zero point the orbit centre, framed, or at the zoom it is for what has no
    // plane. The camera is then the person's, as a dragged one is: navigation only, it sets no
    // plane for ink.
    lookAt(subject) { return lookAtSubject(subject); },
    // The same for the annotation's mark `id`: a straight line, the plane through it as square to the
    // view as it can be; flat ink, its plane; else the view it was drawn in.
    lookAtAnnotation(id) {
      const runtime = runtimeRef.current, session = annotationRef.current;
      const item = session?.items?.find(mark => mark.id === id);
      if (!runtime || !item) return false;
      const all = annotationWorldPoints(runtime, item).map(point => point.toArray());
      const points = item.kind === "area" && item.outline ? all.slice(0, item.outline) : all;
      const span = Math.max(0, ...points.map(point => Math.hypot(...point.map((c, i) => c - points[0][i]))));
      // Drawn ink is noisy: straight, or flat, within 5% of its size.
      const tolerance = Math.max(span * 0.05, 1e-6);
      const line = lineOfPoints(points, tolerance);
      if (line) {
        runtime.camera.updateMatrixWorld();
        const toEye = new THREE.Vector3();
        runtime.camera.getWorldDirection(toEye);
        const normal = planeThroughLine(line.direction, toEye.negate().toArray());
        // Framed on the model as the plane shows it, not the line alone.
        const bounds = runtime.modelBounds;
        const corners = Array.isArray(bounds?.min) && Array.isArray(bounds?.max)
          ? [0, 1, 2, 3, 4, 5, 6, 7].map(corner => [0, 1, 2].map(axis => ((corner >> axis) & 1 ? bounds.max : bounds.min)[axis]))
            .map(corner => { const off = [0, 1, 2].reduce((sum, axis) => sum + (corner[axis] - line.origin[axis]) * normal[axis], 0); return corner.map((value, axis) => value - off * normal[axis]); })
          : [];
        if (normal) return lookAtSubject({ kind: "plane", normal, origin: line.origin, points: [...points, ...corners] });
      }
      const flat = planeOfPoints(points, tolerance);
      if (flat) return lookAtSubject({ kind: "plane", normal: flat.normal, points });
      const drawn = session.views?.find(view => view.label === item.view)?.camera;
      if (drawn?.position && drawn?.target) {
        runtime.openFitPending = false;
        const moved = transitionCameraToPerspectiveSnapshot(runtime, { ...readPerspectiveSnapshot(runtime),
          position: drawn.position, target: drawn.target, up: drawn.up || [0, 0, 1] }, { orthographicHalfHeight: drawn.orthographicHalfHeight });
        if (moved) touchCamera(runtime, CAMERA_TOUCH.LOOK_AT);
        return moved;
      }
      return lookAtSubject({ kind: "free", points });
    },
    // Frame part of the scene: what a renderer's "Zoom to selection" moves the camera to. The
    // camera is then the person's choice, as one they dragged is.
    zoomToBounds(bounds, { animate = true } = {}) {
      const runtime = runtimeRef.current;
      if (!bounds || !runtime) return false;
      const zoomed = zoomRuntimeToBounds(runtime, bounds, sceneScaleModeRef.current, { animate, modelOffset: modelTransformRef.current.offset });
      if (zoomed) touchCamera(runtime, CAMERA_TOUCH.ZOOM_TO);
      return zoomed;
    }
  }), [activateViewPlaneFace, goHome, modelKey, normalizedSceneScaleMode, resetZoomAndPan, scene]);

  // Read-only debug/test seam: the LIVE camera of the view on screen, so a browser test can
  // assert that moving a model leaves the framing exactly where it was.
  useEffect(() => {
    const read = () => {
      const active = runtimeRef.current;
      const camera = active?.camera;
      if (!camera) return null;
      return {
        projection: camera.isOrthographicCamera ? "orthographic" : "perspective",
        position: camera.position.toArray(), target: active.controls?.target?.toArray?.() || null, up: camera.up.toArray(),
        zoom: Number(camera.zoom), halfHeight: readOrthographicHalfHeight(active), zoomPercent: readRuntimeZoomPercent(active),
        // The width-to-height ratio the projection is drawn at, which must be the viewport's.
        aspect: camera.isOrthographicCamera
          ? (camera.right - camera.left) / Math.max(camera.top - camera.bottom, 1e-9) : Number(camera.aspect),
        // The depth range the viewport last fitted to what is PLACED in the scene: a
        // scene that grew in place has a new one, and only a commit re-reads it.
        near: Number(camera.near), far: Number(camera.far),
        originalBounds: active.zeroPoseBounds,
        // How far down the last fit shifted the picture into the room between the strip and Quick Edit, in CSS pixels
        // (`runtimeCamera.js`'s `setRuntimeViewShift`): a point's pixel is its projection moved down by it.
        viewShift: Number(camera.userData?.cadViewShiftY) || 0,
        // The camera is still the fit, nobody's yet: a rebuild whose box changed fits it again
        // (`camera/cameraTouch.js`).
        untouched: cameraUntouched(active),
        // The camera is still moving by itself: a gesture, a transition, a held key, Preview's
        // orbit, or the controls' damping (their last update moved it).
        settling: Boolean(active.interactionState?.active || active.cameraTransition || active.previewOrbitEnabled
          || active.keyboardOrbitState?.pressedKeys?.size || active.controlsMovedLastFrame)
      };
    };
    // Beside it: where the STAGE stands. The ground's size comes from the rest placement and
    // must not change under a pose; the bounds lighting is fitted to and the floor's height do.
    const stage = () => {
      const active = runtimeRef.current;
      const ground = active?.photographicStudio?.ground || null;
      return active ? { gridRadius: active.gridRadius ?? null, gridVisible: active.gridHelper?.visible === true, bounds: active.modelBounds || null,
        floorZ: active.modelFloorZBelowModel ?? null, studioGroundZ: active.photographicGroundZ ?? null,
        studioGround: ground ? { size: ground.scale.x, center: [ground.position.x, ground.position.y] } : null,
        // How many planes cut the model just now (Clip).
        cut: (active.activeClipPlanes || []).length,
        // How far Render's picture has converged (`pictureProgress`).
        studioFrame: active.photographicStudio?.frame ? { sample: active.photographicStudio.frame.sample, samples: active.photographicStudio.frame.samples } : null } : null;
    };
    // The view on screen answers: Preview's while it is open, and as it closes the view it
    // covered (the editor's) answers again.
    const covered = { __cadCamera: window.__cadCamera, __cadStage: window.__cadStage };
    Object.assign(window, { __cadCamera: read, __cadStage: stage });
    return () => {
      for (const [name, own] of [["__cadCamera", read], ["__cadStage", stage]]) {
        if (window[name] !== own) continue;
        if (covered[name]) window[name] = covered[name]; else delete window[name];
      }
    };
  }, []);
  useEffect(() => { perspectiveChangeRef.current = onPerspectiveChange; }, [onPerspectiveChange]);

  const handleRuntimeContextRestored = useCallback(() => {
    framedModelKeyRef.current = "";
    framedCompleteModelKeyRef.current = "";
    framedViewingModeRef.current = "";
    lastEmittedPerspectiveRef.current = null;
    viewerAlertChangeRef.current?.(null);
    setRuntimeResetToken((value) => value + 1);
  }, []);
  const handleRuntimeInitializationError = useCallback((runtimeError) => {
    runtimeLifecycleRef.current?.onInitializationError?.(runtimeError);
    viewerAlertChangeRef.current?.(buildRuntimeInitializationAlert(runtimeError));
  }, []);
  const handleRuntimeContextLost = useCallback(() => { runtimeLifecycleRef.current?.onContextLost?.(); }, []);
  // The scene is its renderer's: teardown detaches it and leaves disposal to its owner.
  const detachScene = useCallback((runtime) => {
    runtime?.kitScene?.object3D?.removeFromParent?.();
    if (runtime) { runtime.kitScene = null; runtime.hasVisibleModel = false; }
    return null;
  }, []);
  // Teardown: the renderer releases what it hung on the runtime FIRST, while the WebGL
  // renderer is still alive, then the viewport detaches the scene it never owned.
  const releasingRuntimeRef = useRef(null);
  const releaseScene = useCallback((runtime) => {
    releasingRuntimeRef.current = runtime;
    return detachScene(runtime);
  }, [detachScene]);
  const handleSceneReleased = useCallback((_source, { handoff = false } = {}) => {
    const runtime = releasingRuntimeRef.current;
    releasingRuntimeRef.current = null;
    runtimeLifecycleRef.current?.onRelease?.(runtime, { handoff });
  }, []);

  useViewerRuntime({
    mountRef, runtimeRef, previewRef, setError, setViewerReadyTick, viewerTheme, emitPerspectiveChange,
    setActiveViewPlaneFace, activeViewPlaneFaceRef, stepCameraTransition, stepKeyboardOrbit, getActiveViewPlaneFaceId,
    cancelCameraTransition, clearKeyboardOrbitState, isTrackpadLikeWheelEvent, orbitControlsBoostsPinch, WHEEL_PINCH_DELTA_BOOST,
    getKeyboardOrbitCommand, getKeyboardOrbitAxes, applyOrbitDelta, getViewerThemeValue, getPixelRatioCap,
    applySceneBackground, onViewportResize: handleViewportResize, applyInitialPerspective,
    updateGridHelper: updateActiveGridHelper, disposeScene: releaseScene,
    onSceneDisposed: handleSceneReleased,
    disposeStudio: (runtime) => studioScene()?.disposePhotographicStudio(runtime),
    disposeSceneObject, disposeTexture, syncViewPlaneOrientation, DEFAULT_LIGHTING,
    DEFAULT_DAMPING_FACTOR, DEFAULT_ZOOM_SPEED, COARSE_POINTER_ZOOM_SPEED, INTERACTION_PIXEL_RATIO_CAP,
    IDLE_PIXEL_RATIO_CAP: Number(quality?.idlePixelRatioCap) > 0 ? Number(quality.idlePixelRatioCap) : IDLE_PIXEL_RATIO_CAP,
    INTERACTION_IDLE_DELAY_MS, TRACKPAD_PINCH_ZOOM_SPEED, COARSE_POINTER_PINCH_ZOOM_SPEED, ACCELERATED_WHEEL_ZOOM_SPEED,
    KEYBOARD_ORBIT_NUDGE_RAD, defaultGridRadius, sceneScaleMode: normalizedSceneScaleMode, floorMode: resolvedFloorMode,
    renderMode, onInitializationError: handleRuntimeInitializationError, onFramePresented: handleFramePresented,
    presentationRequestRef, onContextLost: handleRuntimeContextLost, onContextRestored: handleRuntimeContextRestored,
    preserveInteractionPixelRatio, runtimeResetToken
  });

  // Lens.
  useEffect(() => {
    const runtime = runtimeRef.current;
    const camera = runtime?.perspectiveCamera;
    const nextFocalLength = explicitViewerFocalLength(focalLength);
    if (runtime?.controls && camera && nextFocalLength == null) {
      delete camera.userData.cadFocalLength;
      if (Math.abs(camera.fov - CAD_DEFAULT_VERTICAL_FOV_DEGREES) >= 1e-4) {
        camera.fov = CAD_DEFAULT_VERTICAL_FOV_DEGREES;
        camera.updateProjectionMatrix();
        camera.lookAt(runtime.controls.target);
        runtime.controls.update?.();
        emitPerspectiveChange(runtime);
        requestSceneFrame(runtime, false);
      }
      return;
    }
    if (!runtime?.controls || !camera?.getFocalLength || nextFocalLength == null) return;
    const previousFocalLength = camera.getFocalLength();
    if (Math.abs(previousFocalLength - nextFocalLength) < 1e-4) {
      camera.userData.cadFocalLength = nextFocalLength;
      return;
    }
    const previousFov = camera.fov;
    const offset = camera.position.clone().sub(runtime.controls.target);
    setRuntimePerspectiveFocalLength(runtime, nextFocalLength);
    if (runtime.camera === camera && offset.lengthSq() > 1e-8) {
      const distanceScale = perspectiveDistanceScale(previousFov, camera.fov);
      if (Number.isFinite(distanceScale) && distanceScale > 0) {
        camera.position.copy(runtime.controls.target).add(offset.multiplyScalar(distanceScale));
      }
    }
    camera.lookAt(runtime.controls.target);
    runtime.controls.update?.();
    emitPerspectiveChange(runtime);
    runtime.scheduleIdleQuality?.();
    // A lens is a camera change: the shadow maps are kept.
    requestSceneFrame(runtime, false);
  }, [focalLength, renderMode, viewerReadyTick]);

  useEffect(() => {
    if (runtimeRef.current) runtimeRef.current.sceneScaleMode = normalizedSceneScaleMode;
  }, [normalizedSceneScaleMode]);

  // Shadow map size.
  useEffect(() => {
    const runtime = runtimeRef.current;
    if (renderMode) { applyActivePhotographicStudio(runtime); return; }
    const shadow = runtime?.keyLight?.shadow;
    if (!runtime?.THREE || !shadow?.mapSize) return;
    if (Math.abs(Number(runtime.shadowMapSize) - renderShadowMapSize) < 1) return;
    const previousMap = shadow.map;
    shadow.map = null;
    previousMap?.dispose?.();
    shadow.mapSize.set(renderShadowMapSize, renderShadowMapSize);
    runtime.shadowMapSize = renderShadowMapSize;
    if (runtime.modelBounds) {
      applyRuntimeModelBounds(runtime.THREE, runtime, runtime.modelBounds, normalizedSceneScaleMode, { shadowMapSize: renderShadowMapSize });
    }
    runtime.invalidateShadows?.();
    runtime.requestRender?.();
  }, [applyActivePhotographicStudio, normalizedSceneScaleMode, renderMode, renderShadowMapSize, viewerReadyTick]);

  // Projection. Its dependencies are deliberately the projection and readiness alone:
  // the camera helpers are fresh closures every render.
  useEffect(() => {
    const runtime = runtimeRef.current;
    if (!runtime) return;
    const projectionChanged = lastProjectionRef.current !== normalizedProjection;
    lastProjectionRef.current = normalizedProjection;
    if (!syncRuntimeCameraProjection(runtime, normalizedProjection,
      projectionChanged ? { scheduleIdle: false, requestRender: false } : undefined)) return;
    refitOpenFraming(runtime);
    emitPerspectiveChange(runtime);
    syncViewPlaneOrientation(runtime);
  }, [normalizedProjection, viewerReadyTick]);

  // The scene's surface look, and whether it takes shadows.
  useEffect(() => {
    const runtime = runtimeRef.current;
    if (!runtime || !scene) return;
    scene.setSurfaceLook?.(surfaceLook);
    // Every mesh takes shadows or none does -- unless the scene has surfaces that must not (unlit
    // or see-through ones), in which case it is told the setting and applies its own rule.
    if (scene.setShadowReception) scene.setShadowReception(receiveShadows);
    else scene.object3D.traverse((object) => { if (object.isMesh) object.receiveShadow = receiveShadows; });
    // Read-only test seam: how often a scene was dressed. A guide's or the stage's paint must never be one.
    (window.__viewerSurfaceLooks ||= { count: 0 }).count += 1;
    runtime.requestRender();
  }, [scene, surfaceLook, receiveShadows, viewerReadyTick]);

  // The model effects on the scene, after its look (`useSceneEffects.js`).
  useSceneEffects({ runtimeRef, scene, displaySettings, enabled: sceneEffects, look: surfaceLook, loading: isLoading,
    viewerReadyTick, onBoundsChanged: () => syncSceneBounds() });

  // The look: lighting rig or studio, background, floor, grid and axes. A scene that brings its own
  // lighting (`sceneContract.js`'s `rig`, or `rigFor` the look it wears) is lit by it outside
  // Preview's Render, in place of the theme's lights, its environment the scene's (`sceneRig.js`);
  // the theme's background, floor and grid stay.
  const sceneRig = !renderMode ? sceneRigFor(scene, surfaceLook) : null;
  useEffect(() => {
    const runtime = runtimeRef.current;
    if (!runtime) return;
    // A rig going away is taken down first, so the theme below finds the stage as it left it; one
    // replaced by another comes down after the next is up, which shares its environment's PMREM.
    const shown = runtime.sceneRig || null;
    if (shown && !sceneRig) shown.dispose();
    if (photographicLighting) {
      for (const light of THEME_LIGHTS) {
        runtime[light].visible = false;
      }
      runtime.gridConfig = null;
      updateActiveGridHelper(runtime, viewerTheme, runtime.gridRadius ?? defaultGridRadius, 0, normalizedSceneScaleMode, THEME_FLOOR_MODES.NONE);
      clearGroup(runtime.stageGroup);
      applyActivePhotographicStudio(runtime);
      runtime.requestRender();
      return;
    }
    if (!renderMode) studioScene()?.disposePhotographicStudio(runtime);
    const lighting = normalizedThemeSettings.lighting;
    applySceneBackground(runtime, viewerTheme, normalizedThemeSettings.background);
    runtime.renderer.toneMappingExposure = Math.max(lighting.toneMappingExposure, 0.05);
    runtime.hemisphereLight.visible = lighting.hemisphere.enabled;
    runtime.hemisphereLight.color.set(lighting.hemisphere.skyColor);
    runtime.hemisphereLight.groundColor.set(lighting.hemisphere.groundColor);
    runtime.hemisphereLight.intensity = lighting.hemisphere.intensity;
    runtime.ambientLight.visible = lighting.ambient.enabled;
    runtime.ambientLight.color.set(lighting.ambient.color);
    runtime.ambientLight.intensity = lighting.ambient.intensity;
    runtime.keyLight.visible = lighting.directional.enabled;
    runtime.keyLight.color.set(lighting.directional.color);
    runtime.keyLight.intensity = lighting.directional.intensity;
    runtime.fillLight.visible = lighting.fill.enabled && lighting.fill.intensity > 0.0001;
    runtime.fillLight.color.set(lighting.fill.color);
    runtime.fillLight.intensity = Math.max(lighting.fill.intensity, 0);
    runtime.rimLight.visible = lighting.rim.enabled && lighting.rim.intensity > 0.0001;
    runtime.rimLight.color.set(lighting.rim.color);
    runtime.rimLight.intensity = Math.max(lighting.rim.intensity, 0);
    runtime.spotLight.visible = lighting.spot.enabled;
    runtime.spotLight.color.set(lighting.spot.color);
    runtime.spotLight.intensity = lighting.spot.intensity;
    runtime.spotLight.angle = lighting.spot.angle;
    runtime.pointLight.visible = lighting.point.enabled;
    runtime.pointLight.color.set(lighting.point.color);
    runtime.pointLight.intensity = lighting.point.intensity;
    syncRuntimeScaledLightingAndShadow(runtime.THREE, runtime, lighting, runtime.modelRadius ?? runtime.gridRadius ?? defaultGridRadius,
      runtime.modelBounds, normalizedSceneScaleMode, renderShadowMapSizeRef.current);
    updateSpotLightTarget(runtime);
    // One primary shadow; the spot light drives the floor glow.
    runtime.keyLight.castShadow = runtime.keyLight.visible && runtime.softwareRendering !== true;
    runtime.spotLight.castShadow = false;
    if (sceneRig) {
      for (const light of THEME_LIGHTS) runtime[light].visible = false;
      runtime.keyLight.castShadow = false;
      if (shown?.rig === sceneRig) shown.restate();
      else {
        applySceneRig(runtime.THREE, runtime, sceneRig);
        shown?.dispose();
      }
    }
    runtime.gridConfig = null;
    const floorZCandidate = floorFollowsModel ? runtime.modelFloorZBelowModel : runtime.modelFloorZBase;
    const floorZ = Number.isFinite(floorZCandidate) ? floorZCandidate : runtime.gridFloorZ ?? 0;
    updateActiveGridHelper(runtime, viewerTheme, runtime.gridRadius ?? defaultGridRadius, floorZ, normalizedSceneScaleMode, resolvedFloorMode);
    updateSpotLightTarget(runtime);
    if (runtime.hasVisibleModel) {
      updateStageEffects(runtime, viewerTheme, normalizedThemeSettings, runtime.gridRadius ?? defaultGridRadius, floorZ, resolvedFloorMode, normalizedSceneScaleMode);
    } else clearGroup(runtime.stageGroup);
    if (renderMode) applyActivePhotographicStudio(runtime);
    runtime.requestRender();
  }, [
    defaultGridRadius, photographicLighting, appearance, normalizedThemeSettings, normalizedSceneScaleMode, resolvedFloorMode,
    renderMode, floorFollowsModel, viewerReadyTick, viewerTheme, updateActiveGridHelper, applyActivePhotographicStudio, sceneRig
  ]);

  // The reflection environment: Inspect's small fill for authored materials, or the studio's.
  useEffect(() => {
    const runtime = runtimeRef.current;
    if (!runtime?.THREE || !runtime?.scene) return;
    const studio = studioScene();
    const clearEnvironmentResource = () => {
      runtime.scene.environment = null;
      if (!runtime.studioEnvironmentCache?.owns(runtime.environmentResource)) runtime.environmentResource?.dispose();
      runtime.environmentResource = null;
      runtime.environmentResourceIdentity = "";
    };
    // Render asked for, chunk not here yet: leaving environmentReady false keeps the
    // canvas under the destination backdrop until this re-runs with the studio loaded.
    if (renderMode && renderConfiguration && !studio) { runtime.environmentReady = false; return; }
    if (!photographicLighting || !renderConfiguration) {
      runtime.environmentReady = true;
      if (sceneRig) {
        // A scene's own rig lights it with its own environment (the look above put it up).
      } else if (scene?.keepsAuthoredFinish) {
        if (runtime.environmentResourceIdentity !== INSPECT_ENVIRONMENT_ID) {
          clearEnvironmentResource();
          runtime.environmentResource = createInspectEnvironmentResource(runtime.THREE);
          runtime.environmentResourceIdentity = INSPECT_ENVIRONMENT_ID;
        }
        runtime.scene.environment = runtime.environmentResource.texture;
        runtime.scene.environmentIntensity = 1;
      } else {
        clearEnvironmentResource();
        runtime.scene.environmentIntensity = 0;
      }
      if (renderMode) applyActivePhotographicStudio(runtime);
      else applySceneBackground(runtime, viewerTheme, normalizedThemeSettings.background);
      viewerAlertChangeRef.current?.(null);
      runtime.requestRender();
      return;
    }
    runtime.scene.environmentIntensity = 1;
    const applyBackgroundFallback = () => {
      clearEnvironmentResource();
      applyActivePhotographicStudio(runtime);
      runtime.environmentReady = true;
      runtime.requestRender();
    };
    try {
      const resourceIdentity = studio.environmentResourceIdentity(renderConfiguration, { size: renderEnvironmentMapSize });
      if (!resourceIdentity) {
        viewerAlertChangeRef.current?.(null);
        applyBackgroundFallback();
        return;
      }
      if (!runtime.environmentResource || runtime.environmentResourceIdentity !== resourceIdentity) {
        const nextResource = studioEnvironmentCacheFor(runtime).get(resourceIdentity)
          || studio.createEnvironmentResource(runtime.renderer, renderConfiguration, { size: renderEnvironmentMapSize });
        const previousResource = runtime.environmentResource;
        runtime.scene.environment = null;
        runtime.environmentResource = nextResource;
        runtime.environmentResourceIdentity = resourceIdentity;
        if (!runtime.studioEnvironmentCache?.owns(previousResource)) studio.disposeEnvironmentResource(previousResource);
      }
      runtime.scene.environment = runtime.environmentResource.texture;
      runtime.environmentReady = true;
      viewerAlertChangeRef.current?.(null);
      applyActivePhotographicStudio(runtime);
      runtime.requestRender();
    } catch (environmentError) {
      applyBackgroundFallback();
      viewerAlertChangeRef.current?.({
        severity: "warning",
        summary: tRef.current("alert.environment.summary"),
        title: tRef.current("alert.environment.title"),
        message: tRef.current("alert.environment.message"),
        recovery: tRef.current("alert.environment.recovery"),
        details: String(environmentError?.message || environmentError)
      });
      console.error("Failed to apply environment resource", environmentError);
    }
  }, [
    applyActivePhotographicStudio, renderConfiguration, renderEnvironmentMapSize, photographicLighting,
    scene?.keepsAuthoredFinish, renderMode, studioSceneTick, viewerReadyTick, viewerTheme, normalizedThemeSettings.background,
    sceneRig
  ]);

  // Preview's orbit.
  useEffect(() => {
    const runtime = runtimeRef.current;
    if (!runtime) return;
    if (runtime.interactionState.restoreTimerId) {
      window.clearTimeout(runtime.interactionState.restoreTimerId);
      runtime.interactionState.restoreTimerId = 0;
    }
    clearKeyboardOrbitState(runtime.keyboardOrbitState);
    // The orbit is Preview's alone, and runs at its full pixel ratio (`previewViewScene.js`).
    const orbitActive = preview && orbit && orbitSpeed > 0;
    runtime.previewOrbitEnabled = orbitActive;
    runtime.orbitControlsLastTimestamp = 0;
    runtime.controls.autoRotate = orbitActive;
    runtime.controls.autoRotateSpeed = PREVIEW_AUTO_ROTATE_SPEED * orbitSpeed;
    if (preview) runtime.controls.enabled = true;
    runtime.controls.enableDamping = true;
    runtime.controls.dampingFactor = DEFAULT_DAMPING_FACTOR;
    if (orbitActive) {
      cancelCameraTransition(runtime, { scheduleIdle: false });
      runtime.beginInteraction?.();
    } else runtime.scheduleIdleQuality();
    runtime.requestRender();
  }, [preview, orbit, orbitSpeed, viewerReadyTick]);

  // Everything that follows where the scene IS, and nothing that frames it: lighting and
  // shadow reach and the floor's height. The ground's SIZE comes from the rest
  // placement, so animating or posing the scene never rescales the floor under it.
  const fitStageToScene = useCallback((runtime, fitted) => {
    const displayBounds = fitted.bounds;
    const modelOffset = modelTransformRef.current.offset;
    runtime.modelFloorZBase = Number(resolveRuntimeModelFloorZ(displayBounds, modelOffset, normalizedSceneScaleMode));
    runtime.modelFloorZBelowModel = Number(resolveRuntimeModelFloorZ(displayBounds, modelOffset, normalizedSceneScaleMode, { followModel: true }));
    const floorZ = floorFollowsModel ? runtime.modelFloorZBelowModel : runtime.modelFloorZBase;
    const { radius } = applyRuntimeModelBounds(THREE, runtime, displayBounds, normalizedSceneScaleMode, {
      shadowMapSize: renderShadowMapSizeRef.current
    });
    if (renderMode) applyActivePhotographicStudio(runtime, displayBounds);
    else syncRuntimeScaledLightingAndShadow(THREE, runtime, normalizedThemeSettings.lighting, radius, displayBounds,
      normalizedSceneScaleMode, renderShadowMapSizeRef.current);
    const groundRadius = sceneRadiusForBounds(THREE, mergeBoundsList([fitted.restBounds || fitted.bounds]), normalizedSceneScaleMode);
    updateActiveGridHelper(runtime, viewerTheme, groundRadius, floorZ, normalizedSceneScaleMode, resolvedFloorMode);
    if (!renderMode) {
      updateSpotLightTarget(runtime);
      updateStageEffects(runtime, viewerTheme, normalizedThemeSettings, groundRadius, runtime.gridFloorZ ?? 0, resolvedFloorMode, normalizedSceneScaleMode);
    }
    return radius;
  }, [applyActivePhotographicStudio, floorFollowsModel, normalizedSceneScaleMode, normalizedThemeSettings, renderMode,
    resolvedFloorMode, updateActiveGridHelper, viewerTheme]);
  const fitStageToSceneRef = useRef(fitStageToScene);
  fitStageToSceneRef.current = fitStageToScene;

  // Scene adoption: place the scene under the model group, fit lighting, floor and
  // depth to where it is now, and frame the camera on its rest placement.
  const adoptScene = (runtime, { frame = true } = {}) => {
    const { modelGroup, controls } = runtime;
    if (isLoading || !scene) {
      cancelCameraTransition(runtime);
      runtime.zeroPoseBounds = null;
      runtime.placedObjects = [];
      detachScene(runtime);
      runtime.requestRender();
      if (isLoading) setError("");
      return;
    }
    if (runtime.kitScene !== scene) {
      detachScene(runtime);
      modelGroup.add(scene.object3D);
      runtime.kitScene = scene;
    }
    runtime.hasVisibleModel = true;
    runtime.activeModelKey = modelKey || "";
    runtime.placedObjects = scene.placedObjects?.() || [];
    // TWO boxes: `bounds` is the scene as posed now, which lighting, shadows and the
    // floor follow; the camera is grounded on the rest placement, so a playing
    // routine never re-frames the model and 100% keeps meaning "framed at rest".
    const framingBounds = mergeBoundsList([scene.restBounds || scene.bounds]);
    runtime.zeroPoseBounds = framingBounds;
    const framingRadius = boundsModelRadius(THREE, framingBounds, normalizedSceneScaleMode);
    const modelOffset = modelTransformRef.current.offset;
    const stageFit = stageFitInputs(fitStageToSceneRef.current, scene, modelOffset?.toArray?.());
    const radius = stageFit.fit(runtime, scene);
    runtime.stageFit = stageFit;
    modelGroup.position.copy(modelOffset);
    modelGroup.updateMatrixWorld(true);
    syncRuntimeCameraClipPlanes(runtime, Math.max(radius / 1200, 0.01), Math.max(radius * 600, 2000));
    controls.minDistance = Math.max(radius / 2200, 0.02);
    // The camera's reach covers the box it frames as well as what is placed: a package framed on
    // its declared box from its first publish may have only a corner of itself on screen yet.
    controls.maxDistance = Math.max(Math.max(radius, framingRadius) * 140, 50);
    // At rest, between gestures: on a touch page a pinch is OrbitControls' own dolly at this speed, so
    // a commit must not leave it at a mouse wheel's (a first pinch after a load zoomed ~22x for 2x).
    controls.zoomSpeed = restingZoomSpeed(prefersCoarsePointer());

    // The camera is framed by the pass that runs AFTER this render's lens and projection have
    // been applied; a commit from a child's effect that lands ahead of them leaves it to that pass.
    if (!frame) { setError(""); runtime.requestRender(); return; }
    const viewingMode = renderMode ? VIEWING_MODE.RENDER : VIEWING_MODE.INSPECT;
    // A scene whose rest box may still grow (`complete: false`) is framed on the box as it stands
    // and once more when it can grow no more; every other scene is framed once. A rebuild of the
    // same file keeps the camera exactly, unless the camera is still the fit and the rebuild
    // changed the box (below).
    const sceneComplete = scene.complete !== false;
    // The rest box the last whole scene was adopted at: a rebuild that changed it, under a camera
    // that is still the fit, is fitted again (`camera/cameraTouch.js`).
    const previousRestBounds = runtime.autoFitBounds;
    if (sceneComplete) runtime.autoFitBounds = framingBounds;
    const reframe = reframeReason({
      modelKey, framedModelKey: framedModelKeyRef.current, framedCompleteModelKey: framedCompleteModelKeyRef.current,
      mode: viewingMode, framedMode: framedViewingModeRef.current, modelComplete: sceneComplete,
      userMovedCamera: runtime.userMovedCamera
    });
    if (sceneComplete) framedCompleteModelKeyRef.current = modelKey || "";
    if (reframe) {
      if (reframe === "model") fitCamera(runtime);
      const nextPerspective = resolvePerspectiveSnapshot(perspectiveRef ? perspectiveRef.current : undefined, perspective);
      const storedMatches = perspectiveSnapshotMatchesScene(nextPerspective, {
        modelKey, sceneScaleMode: normalizedSceneScaleMode, coordinateSystem: STORED_CAMERA_COORDINATES,
        requireModelKey: true, requireSceneScaleMode: true, requireCoordinateSystem: true
      });
      // WHOSE CAMERA IS ON SCREEN. The completion fit exists for a camera NOBODY set: a
      // progressive model with no declared box is framed on the handful of components that
      // arrived first, and that frame belongs to no one, so the whole model gets framed again. A
      // camera the person set is a different thing, and `reframeReason` already stands "complete"
      // down for the one it can see (`userMovedCamera`). It cannot see the OTHER way this file's
      // camera becomes the person's: the stored one, restored when the model was first framed. So
      // a completion that follows a restore restores again rather than fitting -- re-applying the
      // same snapshot is a no-op for the camera, and it keeps the framing bookkeeping below
      // (interactiveFraming) moving to the WHOLE model's box rather than the first batch's.
      const restorable = reframe === "model" || reframe === "mode"
        || (reframe === "complete" && restoredCameraModelKeyRef.current === (modelKey || ""));
      runWithoutPerspectiveEvents(() => {
        const restored = restorable && storedMatches
          && applyPerspectiveSnapshot(runtime, nextPerspective, { scheduleIdle: false });
        restoredCameraModelKeyRef.current = restored ? (modelKey || "") : "";
        // A view a reload put back is the person's: a rebuild keeps it until they fit.
        if (restored) touchCamera(runtime, CAMERA_TOUCH.RESTORE);
        // Only a camera the viewer chose is the viewer's to re-fit when the viewport changes.
        if (restored) runtime.openFitPending = false; else armOpenFit(runtime);
        if (restored) {
          runtime.interactiveFraming = { bounds: framingBounds,
            minRadius: getSceneScaleSettings(normalizedSceneScaleMode).minModelRadius,
            nearClip: Math.max(framingRadius / 1200, 0.01),
            direction: runtime.camera.position.clone().sub(controls.target).normalize().toArray(),
            up: runtime.camera.up.toArray() };
        } else {
          cancelCameraTransition(runtime);
          // Fit with the destination lens, so the first Render entry frames like later ones.
          const fitFocalLength = explicitViewerFocalLength(focalLength);
          if (fitFocalLength != null) setRuntimePerspectiveFocalLength(runtime, fitFocalLength);
          zoomRuntimeToBounds(runtime, framingBounds, normalizedSceneScaleMode, {
            animate: false, modelOffset,
            viewDirection: DEFAULT_VIEW_DIRECTION,
            viewUp: WORLD_UP
          });
          runtime.requestRender();
        }
      });
      captureRuntimeViewportFitScale(runtime);
      resetRuntimeZoomBaseline(runtime);
      framedModelKeyRef.current = modelKey || "";
      framedViewingModeRef.current = viewingMode;
      lastEmittedPerspectiveRef.current = readScopedPerspectiveSnapshot(runtime, { modelKey, sceneScaleMode: normalizedSceneScaleMode });
    } else if (sceneComplete && !preview && rebuildRefits(runtime, previousRestBounds, framingBounds)) {
      // A rebuild of the open file whose box changed, under a camera nobody has touched since the
      // page opened or the last fit: it is framed again, the fit F makes, animated as F's is (along
      // the direction it looks now, which untouched is the opening one). Preview keeps no camera
      // and draws a model opened afresh; it re-fits nothing.
      resetZoomAndPan({ animate: true });
    }
    // A replaced runtime (context recovery) restores framing independently of what drew last.
    if (runtime.previousViewState) {
      if (runtime.previousViewState.modelKey === modelKey) Object.assign(runtime, runtime.previousViewState.framing);
      runtime.previousViewState = null;
    }
    setError("");
    runtime.requestRender();
    markPresentationReady(runtime);
  };
  const adoptSceneRef = useRef(adoptScene);
  adoptSceneRef.current = adoptScene;
  // The lens, projection and viewing mode this render asks for, and the ones the camera has
  // already been given: the effects above run in order, so by here they are the same.
  const cameraRequest = `${normalizedProjection}|${explicitViewerFocalLength(focalLength) ?? ""}|${renderMode ? 1 : 0}`;
  const cameraRequestRef = useRef(cameraRequest);
  cameraRequestRef.current = cameraRequest;
  const cameraAppliedRef = useRef("");
  useEffect(() => { cameraAppliedRef.current = cameraRequest; }, [cameraRequest, viewerReadyTick]);
  useEffect(() => {
    if (runtimeRef.current) adoptSceneRef.current(runtimeRef.current);
  }, [
    scene, markPresentationReady, modelKey, perspective, perspectiveRef, isLoading, viewerReadyTick,
    normalizedSceneScaleMode, resolvedFloorMode, renderMode, floorFollowsModel, viewerTheme,
    applyActivePhotographicStudio, detachScene
  ]);

  // A queued view update is acknowledged once the viewport holds (and, when the
  // change is expensive, has compiled) the frame that shows it.
  useEffect(() => {
    if (!viewUpdate?.revision) return undefined;
    const { revision, expensive, binding } = viewUpdate;
    const runtime = runtimeRef.current;
    let cancelled = false;
    const complete = (updateError) => {
      if (cancelled) return;
      const acknowledged = binding.complete(revision, updateError);
      if (!acknowledged && !updateError) runtime?.viewUpdateGate?.present().catch(() => {});
    };
    if (!runtime) { complete(); return undefined; }
    runtime.viewUpdateGate ??= createViewUpdateGate(runtime);
    runtime.viewUpdateGate.hold();
    (expensive ? runtime.viewUpdateGate.compile() : Promise.resolve()).then(() => complete(), complete);
    return () => { cancelled = true; };
  }, [viewUpdate?.revision, viewUpdate?.binding, viewerReadyTick]);

  // A scene that changes IN PLACE (it arrives in pieces, swaps its detail, is rebuilt under
  // the same identity) says so from its own effect, and the viewport adopts it THEN: placed
  // objects, bounds, stage, depth range and the framing rules, synchronously, so whatever the
  // renderer does next in that effect pass already sees the fitted stage. A child's effects
  // run before this component's, so the adoption effect above cannot do that for it.
  //
  // The one thing it may not do ahead of the viewport's own effects is FRAME: when the same
  // render also changed the lens, the projection or the viewing mode, a fit taken now would be
  // taken under the old camera and then converted, which is not the fit under the new one. The
  // stage is adopted at once and the framing follows when the camera has been given its props.
  const commitScene = useCallback(() => {
    const runtime = runtimeRef.current;
    if (!runtime) return false;
    const cameraCurrent = cameraAppliedRef.current === cameraRequestRef.current;
    adoptSceneRef.current(runtime, { frame: cameraCurrent });
    if (!cameraCurrent) queueMicrotask(() => { if (runtimeRef.current === runtime) adoptSceneRef.current(runtime); });
    return true;
  }, []);
  // A scene pass says where the scene is now. The stage follows only a scene that moved: a pass
  // that moved nothing (a pose pass a hover re-ran, a routine's frame that holds still) refits
  // nothing and leaves the shadow maps as they are.
  const syncSceneBounds = useCallback(() => {
    const runtime = runtimeRef.current;
    if (!runtime?.kitScene) return;
    const stageFit = stageFitInputs(fitStageToSceneRef.current, runtime.kitScene, modelTransformRef.current.offset?.toArray?.());
    if (stageFitCurrent(runtime.stageFit, stageFit)) return;
    stageFit.fit(runtime, runtime.kitScene);
    runtime.stageFit = stageFit;
    runtime.invalidateShadows?.();
  }, []);
  const viewportContext = useMemo(() => ({ runtimeRef, hostRef: interactionHostRef, mountRef, viewerReadyTick, commitScene, syncSceneBounds }),
    [viewerReadyTick, commitScene, syncSceneBounds]);
  // The renderer's overlay is re-rendered when the renderer hands a new one or the viewport is
  // replaced — not when this viewport redraws for its own state (a lit cube face, a frame presented).
  const overlay = useMemo(() => (typeof children === "function" ? children(viewportContext) : children), [children, viewportContext]);
  const preparingFrame = Boolean(resolvedPresentationKey) &&
    (presentedEpoch !== presentationEpoch || presentedKey !== resolvedPresentationKey) && !error;
  const coveringModeTransition = presentedEpoch !== presentationEpoch && !error && hasViewportContent;
  useEffect(() => {
    onPresentationChange?.({
      file: modelKey, renderMode, key: resolvedPresentationKey,
      preparing: Boolean(preparingFrame), covering: Boolean(coveringModeTransition)
    });
  }, [modelKey, renderMode, resolvedPresentationKey, preparingFrame, coveringModeTransition, onPresentationChange]);
  const transitionBackdrop = viewerTransitionBackdrop({
    renderMode, renderConfiguration, background: normalizedThemeSettings.background, viewerTheme
  });
  // The indicator in the ink of the backdrop it is on (Render's, where it has its own), else the viewport's: never the app's.
  const transitionScheme = backdropScheme({ color: transitionBackdrop.backgroundColor }, appearance);

  return (
    <div
      ref={interactionHostRef}
      className="relative h-full w-full"
      style={coveringModeTransition ? { backgroundColor: transitionBackdrop.backgroundColor } : undefined}
      aria-busy={preparingFrame}
    >
      <div className="h-full w-full" ref={mountRef} />
      {coveringModeTransition ? (
        <div className={`pointer-events-none absolute inset-0 z-20 flex items-center justify-center ${transitionScheme}`} style={transitionBackdrop} role="status"
          data-viewer-transition={renderMode ? "render" : "inspect"} data-scheme={transitionScheme}>
          <div data-loading-centre="">
            <LoadingIndicator
              progress={loadingPresentation?.busy ? loadingPresentation.progress : { label: "Preparing view" }}
              operationKey={`${resolvedPresentationKey}:${renderMode}`}
            />
          </div>
        </div>
      ) : null}
      {annotationOverlayActive ? <AnnotationOverlay annotation={annotation} runtimeRef={runtimeRef} viewOf={annotationView} touchesAt={annotationTouches} /> : null}
      {overlay}
      {/* The corner's control is the tools view's: preview has none to draw or keep in step with the orbit,
          a model still loading has none to orient, and a compact view (`viewCube`) has no room. */}
      {viewCube && !mobile && !touchOnly && !isLoading && <div className="pointer-events-none absolute inset-0">
      {normalizeNavigationGizmo(navigationGizmo) === "axes" ? <AxisGizmo
        orientation={viewPlaneOrientation}
        // The drawn balls 12px off the view's top and right edges in the opening view, and their full reach inside it
        // (`AXIS_GIZMO_PLACEMENT`), measured from the host's corner inset (2px unset) and lowered by its corner top.
        offsetRight={VIEWPORT_CORNER_INSET_PX}
        inset={AXIS_GIZMO_PLACEMENT.right - VIEWPORT_CORNER_INSET_PX}
        offsetTop={`calc(${AXIS_GIZMO_PLACEMENT.top}px + var(--cad-viewport-corner-top, 0px))`}
        scheme={appearance}
        activeViewPlaneFace={activeViewPlaneFace}
        activateViewPlaneFace={activateViewPlaneFace}
        turnViewTo={turnViewTo}
        orbitViewCube={orbitFromViewCube}
        goHome={goHomeFromGizmo}
      /> : <ViewPlaneControl
        showViewPlane
        isLoading={isLoading}
        meshData={scene}
        // In the axis balls' area (`CUBE_PLACE`), measured from the host's corner inset (2px unset) and lowered by its
        // corner top: the cube's box is larger than the cube, whose labels it holds.
        viewPlaneOffsetRight={VIEWPORT_CORNER_INSET_PX}
        viewPlaneInset={CUBE_PLACE.right - VIEWPORT_CORNER_INSET_PX}
        viewPlaneOffsetTop={`calc(${CUBE_PLACE.top}px + var(--cad-viewport-corner-top, 0px))`}
        viewPlaneSize={`${CUBE_PLACE.size}px`}
        compact={false}
        activeViewPlaneFace={activeViewPlaneFace}
        viewPlaneFaces={VIEW_PLANE_FACES}
        orientation={viewPlaneOrientation}
        viewerTheme={viewerTheme}
        scheme={appearance}
        activateViewPlaneFace={activateViewPlaneFace}
        orbitViewCube={orbitFromViewCube}
      />}
      </div>}
      <ViewportError message={error} />
    </div>
  );
});

export default ShellViewport;
