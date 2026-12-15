import { createViewportBuffer } from "./viewportBuffer.js";
import { useEffect, useLayoutEffect, useRef } from "react";
import { useI18n } from "@cad/ui/i18n";
import { isEditableTarget, prefersCoarsePointer } from "./dom.js";
import {
  isWebGlContextCreationError,
  isSoftwareWebGlRenderer,
  runtimeErrorMessage
} from "@cad/core/lib/viewer/webglSupport.js";
import {
  createCadWebGlRenderer
} from "@cad/core/common/webglRenderer.js";
import { fitCameraDepthToBounds } from "@cad/core/common/renderOptions.js";
import { CAMERA_TOUCH, touchCamera } from "../camera/cameraTouch.js";
import { keepOrthographicEyeOutside } from "../camera/orthographicEye.js";
import {
  screenSpaceLineDeviceResolution
} from "@cad/core/common/renderEdges.js";
import { renderWithSceneRig } from "@cad/core/lib/viewer/sceneRig.js";
import { createScribbleFrame } from "@cad/core/lib/viewer/scribble.js";
import {
  resolveInteractionPixelRatioCap
} from "@cad/core/lib/viewer/renderQuality.js";
import { updateOrbitControls } from "../camera/orbitControls.js";
import { guardedOrbitControls } from "../camera/orbitControlsPointers.js";
import { turnSense, turntableOrbitControls } from "../camera/turntable.js";
import { PERF_MEASURE_NAMES, perfMeasure, perfStart } from "@cad/core/lib/viewer/perfMarks.js";
import { viewerDepthSettings, viewerLogarithmicDepthBuffer } from "./renderDepthPolicy.js";
import { createZoomPivotReanchor } from "../camera/zoomPivotReanchor.js";
import { createFramePresentation } from "./framePresentation.js";
import { acquireGpuDevice } from "./gpuDevice.js";

// Scribble: how long its lines take to come in, and how often a moving camera redraws them.
const SCRIBBLE_INK_MS = 360;
const SCRIBBLE_BOIL_MS = 110;

// A pan moves what it grabs 1.35x as far as the cursor, in either projection (`handlePanPress`).
const PAN_SPEED = 1.35;

// three makes its state again from the context in its own `webglcontextrestored` listener, and throws there, uncaught,
// on a context lost again as it is restored (WebKit's, its GPU process short of memory or restarting: the lost context
// answers null for its precision). That is no restoration: a listener ahead of three's stops it, and every listener
// after it, until the next.
function createWebGlRenderer(THREE, canvas = document.createElement("canvas")) {
  if (canvas.style && !canvas.style.display) canvas.style.display = "block";
  let renderer = null;
  canvas.addEventListener("webglcontextrestored", (event) => {
    if (renderer?.getContext().isContextLost()) event.stopImmediatePropagation();
  }, false);
  renderer = createCadWebGlRenderer(THREE, {
    allowFallback: true,
    isRecoverableError: isWebGlContextCreationError,
    logarithmicDepthBuffer: viewerLogarithmicDepthBuffer(),
    canvas
  });
  return renderer;
}

// The viewport's renderer: a view of the page's GPU device (`gpuDevice.js`), drawn on a canvas
// of its own, or, where the browser cannot have a device, a renderer of its own.
function createViewRenderer(THREE) {
  const device = acquireGpuDevice(THREE, canvas => createWebGlRenderer(THREE, canvas));
  if (!device) return createWebGlRenderer(THREE);
  try {
    return device.createView(document.createElement("canvas"));
  } catch (error) {
    device.release();
    throw error;
  }
}

export function useViewerRuntime({
  mountRef,
  runtimeRef,
  previewRef,
  setError,
  setViewerReadyTick,
  viewerTheme,
  emitPerspectiveChange,
  setActiveViewPlaneFace,
  activeViewPlaneFaceRef,
  stepCameraTransition,
  stepKeyboardOrbit,
  getActiveViewPlaneFaceId,
  cancelCameraTransition,
  clearKeyboardOrbitState,
  isTrackpadLikeWheelEvent,
  orbitControlsBoostsPinch,
  WHEEL_PINCH_DELTA_BOOST,
  getKeyboardOrbitCommand,
  getKeyboardOrbitAxes,
  applyOrbitDelta,
  getViewerThemeValue,
  getPixelRatioCap,
  applySceneBackground,
  applyInitialPerspective,
  updateGridHelper,
  disposeScene,
  disposeStudio,
  onSceneDisposed,
  disposeSceneObject,
  disposeTexture,
  syncViewPlaneOrientation,
  DEFAULT_LIGHTING,
  DEFAULT_DAMPING_FACTOR,
  DEFAULT_ZOOM_SPEED,
  COARSE_POINTER_ZOOM_SPEED,
  INTERACTION_PIXEL_RATIO_CAP,
  IDLE_PIXEL_RATIO_CAP,
  INTERACTION_IDLE_DELAY_MS,
  TRACKPAD_PINCH_ZOOM_SPEED,
  COARSE_POINTER_PINCH_ZOOM_SPEED,
  ACCELERATED_WHEEL_ZOOM_SPEED,
  KEYBOARD_ORBIT_NUDGE_RAD,
  defaultGridRadius,
  sceneScaleMode,
  floorMode,
  renderMode = false,
  onViewportResize,
  onContextRestored,
  onInitializationError,
  onFramePresented,
  presentationRequestRef,
  preserveInteractionPixelRatio = false,
  runtimeResetToken = 0
}) {
  const renderModeRef = useRef(renderMode);
  // The view's language, read when the context is lost (in a listener that does not rerun for it).
  const { t } = useI18n();
  const tRef = useRef(t);
  tRef.current = t;
  renderModeRef.current = renderMode;
  useLayoutEffect(() => {
    if (runtimeRef.current) runtimeRef.current.renderMode = renderMode;
  }, [renderMode, runtimeRef]);
  // A dependency change replaces this WebGL runtime while the viewport component remains
  // mounted. Layout cleanup runs before passive runtime cleanup on a final
  // unmount, so the latter can distinguish a renderer handoff from the last
  // owner going away.
  const viewerMountedRef = useRef(false);
  const previousViewStateRef = useRef(null);
  useLayoutEffect(() => {
    viewerMountedRef.current = true;
    return () => { viewerMountedRef.current = false; };
  }, []);
  // OrbitControls listens for the Control key on its canvas's ROOT NODE (`getRootNode()`: the
  // document, while the canvas is on the page) and removes that listener from whatever the root is
  // when it disconnects. The passive teardown below runs after React has taken the viewport off the
  // page, when the root is the detached subtree: the document kept the listener, and through it the
  // controls, the canvas and its WebGL context, one more on every file switch. So the controls let
  // go here, in a layout cleanup, which runs before React detaches anything; a viewport a Suspense
  // boundary only hid takes them back when it is shown again.
  useLayoutEffect(() => {
    const runtime = runtimeRef.current;
    if (runtime?.resetToken === runtimeResetToken && runtime.controlsReleased) {
      runtime.controlsReleased = false;
      runtime.controls.connect(runtime.renderer.domElement);
      runtime.renderer.domElement.style.cursor = "";
    }
    return () => {
      const current = runtimeRef.current;
      if (!current || current.controlsReleased) return;
      current.controlsReleased = true;
      current.controls.disconnect();
    };
  }, [runtimeResetToken, runtimeRef]);

  useEffect(() => {
    if (runtimeRef.current) {
      runtimeRef.current.preserveInteractionPixelRatio = preserveInteractionPixelRatio === true;
    }
  }, [preserveInteractionPixelRatio, runtimeRef, runtimeResetToken]);

  useEffect(() => {
    runtimeRef.current?.setIdlePixelRatioCap?.(IDLE_PIXEL_RATIO_CAP);
  }, [IDLE_PIXEL_RATIO_CAP, runtimeRef, runtimeResetToken]);

  // Runtime setup/teardown should run once per WebGL runtime epoch.
  useEffect(() => {
    let cancelled = false;
    let cleanup = () => {};

    async function initializeViewer() {
      const [
        THREE,
        { OrbitControls },
        { Line2 },
        { LineGeometry },
        { LineSegments2 },
        { LineSegmentsGeometry },
        { LineMaterial }
      ] = await Promise.all([
        import("three"),
        import("three/examples/jsm/controls/OrbitControls.js"),
        import("three/examples/jsm/lines/Line2.js"),
        import("three/examples/jsm/lines/LineGeometry.js"),
        import("three/examples/jsm/lines/LineSegments2.js"),
        import("three/examples/jsm/lines/LineSegmentsGeometry.js"),
        import("three/examples/jsm/lines/LineMaterial.js")
      ]);
      if (cancelled || !mountRef.current) {
        return;
      }

      const container = mountRef.current;
      const coarsePointer = prefersCoarsePointer();
      const getDefaultZoomSpeed = () => (coarsePointer ? COARSE_POINTER_ZOOM_SPEED : DEFAULT_ZOOM_SPEED);
      const getPinchZoomSpeed = () => (coarsePointer ? COARSE_POINTER_PINCH_ZOOM_SPEED : TRACKPAD_PINCH_ZOOM_SPEED);
      const width = container.clientWidth || 800;
      const height = container.clientHeight || 640;

      const scene = new THREE.Scene();

      const syncCameraViewport = (targetCamera, nextWidth = width, nextHeight = height) => {
        if (!targetCamera) {
          return;
        }
        const aspect = Math.max(nextWidth, 1) / Math.max(nextHeight, 1);
        if (targetCamera.isPerspectiveCamera) {
          targetCamera.aspect = aspect;
          const focalLength = Number(targetCamera.userData?.cadFocalLength);
          if (Number.isFinite(focalLength) && focalLength > 0) {
            targetCamera.setFocalLength(focalLength);
          }
        } else if (targetCamera.isOrthographicCamera) {
          const halfHeight = Math.max(Number(targetCamera.userData?.cadHalfHeight) || 120, 1e-3);
          targetCamera.left = -halfHeight * aspect;
          targetCamera.right = halfHeight * aspect;
          targetCamera.top = halfHeight;
          targetCamera.bottom = -halfHeight;
        }
        // The picture shifted into the room the chrome left it at the last fit (`runtimeCamera.js`'s
        // `setRuntimeViewShift`), the same pixels at any size.
        const shift = Number(targetCamera.userData?.cadViewShiftY) || 0;
        if (shift && nextWidth > 0 && nextHeight > 0) {
          targetCamera.setViewOffset?.(nextWidth, nextHeight, 0, -shift, nextWidth, nextHeight);
        } else if (targetCamera.view?.enabled) {
          targetCamera.clearViewOffset?.();
        }
        targetCamera.updateProjectionMatrix?.();
      };

      const perspectiveCamera = new THREE.PerspectiveCamera(48, width / height, 0.1, 50000);
      const orthographicCamera = new THREE.OrthographicCamera(-120, 120, 120, -120, 0.1, 50000);
      orthographicCamera.userData.cadHalfHeight = 120;
      const camera = perspectiveCamera;
      camera.up.set(0, 0, 1);
      camera.position.set(180, -180, 120);
      orthographicCamera.up.copy(camera.up);
      orthographicCamera.position.copy(camera.position);
      syncCameraViewport(perspectiveCamera, width, height);
      syncCameraViewport(orthographicCamera, width, height);

      const renderer = createViewRenderer(THREE);
      const presentation = createFramePresentation({ canvas: renderer.domElement, renderMode, onPresent: onFramePresented });
      const softwareRendering = isSoftwareWebGlRenderer(renderer);
      let idlePixelRatioCap = softwareRendering
        ? 1
        : Math.max(Number(IDLE_PIXEL_RATIO_CAP) || 1, 0.25);
      const interactionPixelRatioCap = softwareRendering ? 1 : INTERACTION_PIXEL_RATIO_CAP;
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = getViewerThemeValue(viewerTheme, "toneMappingExposure", DEFAULT_LIGHTING.toneMappingExposure);
      renderer.localClippingEnabled = true;
      renderer.shadowMap.enabled = !softwareRendering;
      renderer.shadowMap.type = THREE.PCFShadowMap;
      // Shadow maps are re-rendered only when the scene changes (see
      // interactionState.shadowsDirty); camera-only frames reuse the last map.
      renderer.shadowMap.autoUpdate = false;
      renderer.setPixelRatio(getPixelRatioCap(idlePixelRatioCap));
      renderer.setSize(width, height);
      renderer.domElement.style.width = "100%";
      renderer.domElement.style.height = "100%";
      // A view's picture, which a page's screenshot (`feedback/pageShot.ts`) takes from the view's own capture: a page
      // rasteriser reads a WebGL canvas as blank.
      renderer.domElement.dataset.cadView = "";
      const viewportBuffer = createViewportBuffer(renderer, {
        width, height, pixelRatio: renderer.getPixelRatio(),
      });
      container.innerHTML = "";
      container.appendChild(renderer.domElement);

      // It turns as a turntable that goes over the top (`turntable.js`), and its pointerup is guarded
      // against a mouse or pen left among touches (`orbitControlsPointers.js`).
      const controls = new (turntableOrbitControls(guardedOrbitControls(OrbitControls)))(camera, renderer.domElement);
      // three's controls write `cursor: auto` inline on the canvas when they (re)connect, and
      // `auto` does not inherit: it would pin the arrow over every tool's cursor (Select's
      // pointer, Pose's grab, Measure's crosshair), which the tools set on the viewport host.
      renderer.domElement.style.cursor = "";
      controls.enableDamping = true;
      controls.dampingFactor = DEFAULT_DAMPING_FACTOR;
      controls.rotateSpeed = 1;
      controls.panSpeed = PAN_SPEED;
      controls.zoomSpeed = getDefaultZoomSpeed();
      if ("zoomToCursor" in controls) {
        controls.zoomToCursor = true;
      }

      const hemisphereLight = new THREE.HemisphereLight(
        getViewerThemeValue(viewerTheme, "hemisphereSky", DEFAULT_LIGHTING.hemisphereSky),
        getViewerThemeValue(viewerTheme, "hemisphereGround", DEFAULT_LIGHTING.hemisphereGround),
        getViewerThemeValue(viewerTheme, "hemisphereIntensity", DEFAULT_LIGHTING.hemisphereIntensity)
      );
      scene.add(hemisphereLight);
      const ambientLight = new THREE.AmbientLight("#ffffff", 0);
      scene.add(ambientLight);
      const keyLight = new THREE.DirectionalLight(
        getViewerThemeValue(viewerTheme, "keyLightColor", DEFAULT_LIGHTING.keyLightColor),
        getViewerThemeValue(viewerTheme, "keyLightIntensity", DEFAULT_LIGHTING.keyLightIntensity)
      );
      keyLight.position.set(240, -150, 340);
      keyLight.castShadow = !softwareRendering;
      keyLight.shadow.mapSize.set(2048, 2048);
      keyLight.shadow.bias = -0.00025;
      keyLight.shadow.normalBias = 0.024;
      scene.add(keyLight);
      const fillLight = new THREE.DirectionalLight(
        getViewerThemeValue(viewerTheme, "fillLightColor", DEFAULT_LIGHTING.fillLightColor),
        getViewerThemeValue(viewerTheme, "fillLightIntensity", DEFAULT_LIGHTING.fillLightIntensity)
      );
      fillLight.position.set(120, 80, 210);
      scene.add(fillLight);
      const rimLight = new THREE.DirectionalLight(
        getViewerThemeValue(viewerTheme, "rimLightColor", DEFAULT_LIGHTING.rimLightColor),
        getViewerThemeValue(viewerTheme, "rimLightIntensity", DEFAULT_LIGHTING.rimLightIntensity)
      );
      rimLight.position.set(-260, 240, 180);
      scene.add(rimLight);
      const spotLight = new THREE.SpotLight("#ffffff", 0, 0, Math.PI / 6);
      spotLight.position.set(160, -120, 140);
      spotLight.visible = false;
      spotLight.castShadow = false;
      spotLight.shadow.mapSize.set(1024, 1024);
      spotLight.shadow.bias = -0.00025;
      spotLight.shadow.normalBias = 0.01;
      scene.add(spotLight);
      scene.add(spotLight.target);
      const pointLight = new THREE.PointLight("#ffffff", 0, 0);
      pointLight.position.set(-120, 80, 140);
      pointLight.visible = false;
      pointLight.castShadow = false;
      scene.add(pointLight);
      const axesHelper = null;

      const stageGroup = new THREE.Group();
      const modelGroup = new THREE.Group();
      const edgesGroup = new THREE.Group();
      const facePickGroup = new THREE.Group();
      const edgePickGroup = new THREE.Group();
      // Pick proxies are opacity-0 raycast targets; keep them out of the render
      // pass entirely. Raycaster does not check `visible`, so picking still works.
      facePickGroup.visible = false;
      edgePickGroup.visible = false;
      scene.add(stageGroup);
      scene.add(modelGroup);
      scene.add(edgesGroup);
      scene.add(facePickGroup);
      scene.add(edgePickGroup);

      const raycaster = new THREE.Raycaster();
      const pointer = new THREE.Vector2();
      const interactionState = {
        active: false,
        pixelRatioCap: idlePixelRatioCap,
        pixelRatio: getPixelRatioCap(idlePixelRatioCap),
        renderQueued: false,
        renderQueuedAt: 0,
        // Whether anything but the camera changed since the last frame drawn: a scene
        // mutation or a highlight (`runtime.requestRender`/`requestFrame`). The Render studio's
        // frame starts its picture again then; a camera that moved it judges for itself.
        sceneChanged: true,
        renderFallbackTimerId: 0,
        restoreTimerId: 0,
        shadowsDirty: true,
        interactionQuality: false
      };
      const keyboardOrbitState = {
        pressedKeys: new Set(),
        directionCounts: {
          left: 0,
          right: 0,
          up: 0,
          down: 0
        },
        lastFrameTime: 0,
        // The sideways sense of the arrows held together (`turntable.js`'s `turnSense`): picked as the
        // first goes down, held until the last is up, as a drag holds its own.
        sense: 1
      };
      const screenSpaceLineMaterials = new Set();

      const getScreenSpaceLineMaterialCount = () => screenSpaceLineMaterials.size;

      // A screen-space line's `resolution` is the DRAWING BUFFER, in device
      // pixels — not the CSS size the container reports and `setSize` takes.
      // The shaders normalise their extrusion by resolution.y, so syncing CSS
      // pixels would make every configured edge thickness devicePixelRatio
      // times wider on screen. See screenSpaceLineDeviceResolution.
      const lineMaterialResolution = () => screenSpaceLineDeviceResolution(
        renderer,
        container.clientWidth || width || 1,
        container.clientHeight || height || 1
      );

      // Every screen-space line at one resolution: the viewport's own, or — for a frame drawn
      // off to the side at another size (a library card's picture) — that frame's, until the
      // viewport's is synced back.
      const setScreenSpaceLineResolution = (nextWidth, nextHeight) => {
        for (const material of screenSpaceLineMaterials) {
          material?.resolution?.set?.(nextWidth, nextHeight);
        }
      };
      const syncScreenSpaceLineMaterials = () => {
        const { width: nextWidth, height: nextHeight } = lineMaterialResolution();
        setScreenSpaceLineResolution(nextWidth, nextHeight);
      };

      const registerScreenSpaceLineMaterial = (material) => {
        if (!material?.resolution?.set) {
          return;
        }
        screenSpaceLineMaterials.add(material);
        const { width: nextWidth, height: nextHeight } = lineMaterialResolution();
        material.resolution.set(nextWidth, nextHeight);
      };

      const unregisterScreenSpaceLineMaterial = (material) => {
        if (!material) {
          return;
        }
        screenSpaceLineMaterials.delete(material);
      };
      const handleContextLost = (event) => {
        event.preventDefault();
        clearKeyboardOrbitState(keyboardOrbitState);
        setError(tRef.current("viewer.contextLost"));
      };
      const handleContextRestored = () => {
        interactionState.shadowsDirty = true;
        setError("");
        onContextRestored?.();
      };

      // A render type may tighten the pixel ratio further than the shared
      // idle/interaction caps (a renderer may trade resolution for
      // step budget while the camera moves). It only ever caps DOWN, so the
      // mesh path — which installs no resolver — is unaffected.
      const resolveRenderPixelRatio = (pixelRatioCap, interaction) => {
        const base = getPixelRatioCap(pixelRatioCap);
        const extraCap = Number(runtimeRef.current?.resolveExtraPixelRatioCap?.(interaction));
        return Number.isFinite(extraCap) && extraCap > 0 ? Math.min(base, extraCap) : base;
      };

      const applyRenderQuality = (pixelRatioCap, { force = false, interaction = null } = {}) => {
        const nextInteraction = interaction === null
          ? interactionState.interactionQuality === true
          : interaction === true;
        interactionState.interactionQuality = nextInteraction;
        const nextPixelRatio = resolveRenderPixelRatio(pixelRatioCap, nextInteraction);
        if (
          !force &&
          Math.abs(interactionState.pixelRatioCap - pixelRatioCap) < 1e-4 &&
          Math.abs((interactionState.pixelRatio || 0) - nextPixelRatio) < 1e-4
        ) {
          return;
        }
        interactionState.pixelRatioCap = pixelRatioCap;
        interactionState.pixelRatio = nextPixelRatio;
        viewportBuffer.request({ pixelRatio: nextPixelRatio,
          width: container.clientWidth || width, height: container.clientHeight || height });
      };

      const setIdlePixelRatioCap = (nextCap) => {
        idlePixelRatioCap = softwareRendering
          ? 1
          : Math.max(Number(nextCap) || 1, 0.25);
        if (!interactionState.active) {
          applyRenderQuality(idlePixelRatioCap, { interaction: false });
          requestRender();
        }
      };

      const fitCameraDepthRange = (runtime) => {
        const activeCamera = runtime?.camera;
        if (!activeCamera?.isCamera) {
          return;
        }
        // The model's box, and the ink's where it reaches beyond it (`annotation3d.js`).
        const ink = runtime?.annotationBounds, model = runtime?.modelBounds;
        const bounds = ink && model?.min && model?.max
          ? { min: model.min.map((value, axis) => Math.min(value, ink.min[axis])), max: model.max.map((value, axis) => Math.max(value, ink.max[axis])) }
          : model;
        // Picks and the depth range start at the eye: an orthographic one stands outside it all.
        keepOrthographicEyeOutside(activeCamera, runtime?.controls?.target, bounds);
        if (renderer.capabilities?.logarithmicDepthBuffer) {
          return;
        }
        fitCameraDepthToBounds(activeCamera, bounds, {
          ...viewerDepthSettings(runtime), pivot: runtime?.controls?.target
        });
      };

      let rafId = 0;
      // Set at teardown. Its context is lost then, so a frame something still asks of this
      // runtime (a timer, a holder of its `requestRender`) draws nothing.
      let released = false;
      // Suspended (`setSuspended`): the view is covered by another (Preview over the editor) and
      // draws nothing; a frame asked of it meanwhile is owed, and drawn the moment it is resumed.
      let suspended = false;
      let owedWhileSuspended = false;
      const frameTime = () => (typeof performance !== "undefined" && typeof performance.now === "function"
        ? performance.now()
        : Date.now());
      const requestRender = () => {
        if (released) return;
        if (suspended) { owedWhileSuspended = true; return; }
        if (interactionState.renderQueued) {
          if (interactionState.renderQueuedAt && frameTime() - interactionState.renderQueuedAt < 120) {
            return;
          }
          window.cancelAnimationFrame(rafId);
          interactionState.renderQueued = false;
          interactionState.renderQueuedAt = 0;
        }
        interactionState.renderQueued = true;
        interactionState.renderQueuedAt = frameTime();
        rafId = window.requestAnimationFrame(renderFrame);
        if (interactionState.renderFallbackTimerId) {
          window.clearTimeout(interactionState.renderFallbackTimerId);
        }
        // The frame is the browser's: drawn in its next animation frame, however late that comes. A
        // VISIBLE document whose frame is late is a browser behind on the frames already handed to it
        // (its GPU still drawing them, a software one by the second), and the frame waits for its turn:
        // drawn from this timer instead, it would hand the GPU another frame every 120 ms for as long as
        // frames were asked for, and leave it drawing them -- nothing shown, no pointer heard -- long after
        // the camera had stopped (a drag in Preview under SwiftShader queued five draws for every frame it
        // showed). A HIDDEN document (a background tab, an agent app's browser pane) gets no animation
        // frames at all: its frame is drawn from this timer, and a document that hides while its frame
        // waits draws it as it hides (`handleVisibilityChange`).
        interactionState.renderFallbackTimerId = window.setTimeout(() => {
          interactionState.renderFallbackTimerId = 0;
          if (!interactionState.renderQueued || document.visibilityState === "visible") {
            return;
          }
          window.cancelAnimationFrame(rafId);
          renderFrame(frameTime());
        }, 120);
        if (runtimeRef.current) {
          runtimeRef.current.rafId = rafId;
        }
      };

      // Draw the frame now, in the caller's task, in place of any frame already
      // queued. For a caller that runs after layout and before paint (a
      // ResizeObserver), whose picture a frame scheduled for later would leave stale.
      const renderNow = () => {
        if (released) return;
        if (suspended) { owedWhileSuspended = true; return; }
        if (interactionState.renderQueued) {
          window.cancelAnimationFrame(rafId);
        }
        renderFrame(frameTime());
      };

      // Scribble (`runtime.scribble`, the viewport's): the frame drawn as a sketch
      // (`lib/viewer/scribble.js`). Its lines are drawn in over SCRIBBLE_INK_MS from the frame
      // that turned it on. The drawing itself holds still; while the camera moves its ink alone
      // shivers by a fraction of a pixel (`boil`), stepped at most every SCRIBBLE_BOIL_MS.
      const scribble = { frame: null, boil: 0, boiledAt: 0, startedAt: null, growing: false,
        view: new THREE.Matrix4(), projection: new THREE.Matrix4() };
      const drawScribble = (runtime, drawCamera, timestamp) => {
        scribble.frame ||= createScribbleFrame(THREE);
        if (scribble.startedAt === null) scribble.startedAt = timestamp;
        const ink = Math.min(Math.max((timestamp - scribble.startedAt) / SCRIBBLE_INK_MS, 0), 1);
        scribble.growing = ink < 1;
        drawCamera.updateMatrixWorld();
        if (!scribble.view.equals(drawCamera.matrixWorld) || !scribble.projection.equals(drawCamera.projectionMatrix)) {
          if (timestamp - scribble.boiledAt >= SCRIBBLE_BOIL_MS) {
            scribble.boil += 1;
            scribble.boiledAt = timestamp;
          }
          scribble.view.copy(drawCamera.matrixWorld);
          scribble.projection.copy(drawCamera.projectionMatrix);
        }
        const target = runtime.controls?.target;
        scribble.frame.render(renderer, scene, drawCamera, {
          drawScene: () => renderWithSceneRig(runtime.sceneRig, renderer, scene, drawCamera),
          surfaces: modelGroup, appearance: runtime.scribble.appearance, boil: scribble.boil, ink,
          focus: target ? drawCamera.position.distanceTo(target) : null, clippingPlanes: runtime.activeClipPlanes
        });
      };

      function renderFrame(timestamp) {
        if (released) return;
        if (suspended) { owedWhileSuspended = true; interactionState.renderQueued = false; return; }
        const frameStartedAt = perfStart();
        interactionState.renderQueued = false;
        interactionState.renderQueuedAt = 0;
        if (interactionState.renderFallbackTimerId) {
          window.clearTimeout(interactionState.renderFallbackTimerId);
          interactionState.renderFallbackTimerId = 0;
        }
        const cameraTransitionActive = stepCameraTransition(runtimeRef.current, timestamp);
        const keyboardOrbitMoved = stepKeyboardOrbit(runtimeRef.current, timestamp);
        const needsMoreFrames = updateOrbitControls(controls, timestamp, runtimeRef.current);
        // Whether this frame's controls update still moved the camera (damping, autoRotate),
        // which the `__cadCamera()` seam reports as `settling`.
        if (runtimeRef.current) runtimeRef.current.controlsMovedLastFrame = needsMoreFrames;
        if (cameraTransitionActive || keyboardOrbitMoved) {
          emitPerspectiveChange(runtimeRef.current);
        }
        fitCameraDepthRange(runtimeRef.current);
        // Nothing changed but, perhaps, the camera: the Render studio's frame may draw the next
        // sample of the picture on screen (it starts again itself if the camera really moved).
        const still = interactionState.sceneChanged !== true && interactionState.shadowsDirty !== true;
        let refining = false;
        if (!runtimeRef.current?.viewUpdateGate?.held) {
          renderer.shadowMap.needsUpdate = interactionState.shadowsDirty === true;
          interactionState.shadowsDirty = false;
          const didDraw = presentation.draw(
            runtimeRef.current,
            () => {
              if (viewportBuffer.flush()) {
                syncScreenSpaceLineMaterials();
              }
              const drawCamera = runtimeRef.current?.camera || camera;
              // Render's lighting is drawn through its studio's frame, which converges a still
              // view over its next frames (`photographicStudio.js`); anything else is one draw, as
              // the scene's own rig blends it (`sceneRig.js`).
              const studioFrame = runtimeRef.current?.photographicStudio?.frame;
              const scribbling = !studioFrame && Boolean(runtimeRef.current?.scribble);
              if (!scribbling) {
                // Out of Scribble its frame is let go: it holds a float target the size of the canvas.
                scribble.frame?.dispose();
                scribble.frame = null;
                scribble.startedAt = null;
                scribble.growing = false;
              }
              if (studioFrame) refining = studioFrame.render(renderer, scene, drawCamera, { still }).refining;
              else if (scribbling) drawScribble(runtimeRef.current, drawCamera, timestamp);
              else renderWithSceneRig(runtimeRef.current?.sceneRig, renderer, scene, drawCamera);
            },
            presentationRequestRef?.current,
          );
          if (didDraw) {
            interactionState.sceneChanged = false;
            runtimeRef.current?.viewUpdateGate?.didDraw();
          } else {
            refining = false;
          }
        }
        perfMeasure(PERF_MEASURE_NAMES.frame, frameStartedAt, { interacting: interactionState.active === true });
        const previewOrbitActive = !!runtimeRef.current?.previewOrbitEnabled;
        if (!previewOrbitActive) {
          const nextActiveFace = getActiveViewPlaneFaceId(runtimeRef.current);
          if (nextActiveFace !== activeViewPlaneFaceRef.current) {
            activeViewPlaneFaceRef.current = nextActiveFace;
            setActiveViewPlaneFace(nextActiveFace);
          }
          syncViewPlaneOrientation(runtimeRef.current);
        }
        if (
          cameraTransitionActive ||
          keyboardOrbitMoved ||
          needsMoreFrames ||
          // Hold the loop open for the whole gesture so a mesh scene keeps
          // repainting at interaction quality. A render type whose frame costs
          // tens of milliseconds opts out: it would
          // otherwise re-render every vsync between wheel ticks even though the
          // camera has not moved, and a 60 Hz pinch saturates the queue. Camera
          // movement still repaints through the controls `change` handler, and
          // damping/transition/keyboard/preview keep their own terms above.
          (interactionState.active && runtimeRef.current?.renderOnDemandOnly !== true) ||
          previewOrbitActive
        ) {
          requestRender();
        } else if (refining || scribble.growing) {
          // The next sample of a still view, or the next of a sketch's lines coming in: a frame
          // nothing else asked for.
          requestRender();
        }
      }

      const beginInteraction = () => {
        if (interactionState.restoreTimerId) {
          window.clearTimeout(interactionState.restoreTimerId);
          interactionState.restoreTimerId = 0;
        }
        interactionState.active = true;
        applyRenderQuality(resolveInteractionPixelRatioCap({
          idlePixelRatioCap,
          interactionPixelRatioCap,
          preservePixelRatio: runtimeRef.current?.preserveInteractionPixelRatio === true,
          screenSpaceLineMaterialCount: getScreenSpaceLineMaterialCount()
        }), { interaction: true });
        requestRender();
      };

      const scheduleIdleQuality = () => {
        if (interactionState.restoreTimerId) {
          window.clearTimeout(interactionState.restoreTimerId);
        }
        // Restoring full quality costs one expensive frame plus a drawing-buffer
        // reallocation. At 140 ms that lands BETWEEN discrete wheel ticks, so a
        // slow render type pays it repeatedly mid-gesture; such a type raises the
        // delay past a comfortable tick cadence.
        const idleDelayMs = Math.max(
          Number(runtimeRef.current?.idleQualityDelayMs) || 0,
          INTERACTION_IDLE_DELAY_MS
        );
        interactionState.restoreTimerId = window.setTimeout(() => {
          interactionState.restoreTimerId = 0;
          interactionState.active = false;
          controls.enableDamping = true;
          controls.dampingFactor = DEFAULT_DAMPING_FACTOR;
          controls.zoomSpeed = getDefaultZoomSpeed();
          // Two-stage restore: give the render type its idle quality and let it
          // repaint, then raise the pixel ratio on the next tick so the costly
          // frame and the buffer reallocation do not land on the same vsync.
          const onIdleQuality = runtimeRef.current?.onIdleQualityRestore;
          if (typeof onIdleQuality === "function") {
            onIdleQuality();
            requestRender();
            window.setTimeout(() => {
              applyRenderQuality(idlePixelRatioCap, { interaction: false });
              requestRender();
            }, 0);
            return;
          }
          applyRenderQuality(idlePixelRatioCap, { interaction: false });
          requestRender();
        }, idleDelayMs);
      };

      // The canvas is sized 100% by CSS, so the moment its box changes the browser
      // stretches the last picture over the new box. Whatever resizes the box in one
      // layout step (the tool stack widened, a window snap) must
      // therefore be answered with a picture at the new size IN THE FRAME that layout
      // lands in, or the model is painted squashed or stretched until the next frame.
      //
      // A ResizeObserver callback runs after layout and before paint, but after this
      // frame's animation callbacks: a render requested from it with
      // requestAnimationFrame only runs in the NEXT frame, one frame behind the box.
      // So the observer draws the frame itself, synchronously: the drawing buffer, the
      // cameras and the line resolution are brought to the new box and the frame is
      // rendered before the browser paints. A drag resizes once per frame, and that one
      // render replaces the queued one rather than adding to it.
      //
      // Where no frame can be drawn now (the view-update gate is holding the last one,
      // or nothing has been presented yet), the draw is skipped exactly as a scheduled
      // frame would skip it, the buffer stays at its old size so the held picture is not
      // wiped, and the frame that releases the hold catches up.
      let handledViewport = { width, height, pixelRatio: window.devicePixelRatio || 1 };
      const onResize = ({ paintNow = false } = {}) => {
        const w = container.clientWidth || 800;
        const h = container.clientHeight || 640;
        const pixelRatio = window.devicePixelRatio || 1;
        // The window's resize event has already answered a box the observer now reports
        // (its frame was drawn at the new size): nothing is left to redo.
        if (
          paintNow && !interactionState.renderQueued &&
          handledViewport.width === w && handledViewport.height === h && handledViewport.pixelRatio === pixelRatio
        ) {
          return;
        }
        handledViewport = { width: w, height: h, pixelRatio };
        applyRenderQuality(interactionState.pixelRatioCap);
        viewportBuffer.request({ width: w, height: h });
        syncCameraViewport(perspectiveCamera, w, h);
        syncCameraViewport(orthographicCamera, w, h);
        syncScreenSpaceLineMaterials();
        runtimeRef.current?.onViewportResize?.();
        if (paintNow && runtimeRef.current) {
          renderNow();
        } else {
          requestRender();
        }
      };
      // The window's resize event runs before this frame's animation callbacks, so a
      // scheduled frame still lands in the same paint. It also covers a device pixel
      // ratio change (a window dragged to another display), which moves no box.
      const onWindowResize = () => onResize();
      window.addEventListener("resize", onWindowResize);
      const resizeObserver = typeof ResizeObserver === "function"
        ? new ResizeObserver(() => {
          onResize({ paintNow: true });
        })
        : null;
      resizeObserver?.observe(container);

      // Perspective pan and dolly both scale by the camera->pivot distance (controls.target),
      // where an orthographic pan or zoom moves everything on screen alike; so in Render a
      // gesture over a surface nearer than the pivot ran faster than the same gesture in Solid.
      // Each wheel step first re-anchors the pivot's depth onto the surface under the cursor
      // (the model's centre on a miss), keeping it on the forward axis so the camera never
      // re-orients or jumps the view, and is then a fraction of the distance to what the cursor
      // is on. A pan scales its speed by that surface's depth instead (`handlePanPress`).
      const zoomReanchor = createZoomPivotReanchor(THREE);
      const zoomReanchorPointer = zoomReanchor.pointer;
      const setReanchorPointer = (event) => {
        const rect = renderer.domElement.getBoundingClientRect();
        if (!(rect.width > 0 && rect.height > 0)) return false;
        zoomReanchorPointer.set(
          ((event.clientX - rect.left) / rect.width) * 2 - 1,
          -((event.clientY - rect.top) / rect.height) * 2 + 1
        );
        return true;
      };

      const handleControlsStart = () => {
        // Any drag on the controls — orbit, pan or zoom — means the view is the
        // user's now. A progressive load with no declared box re-frames the camera
        // when the model finishes arriving, and must not do that over someone's shoulder.
        touchCamera(runtimeRef.current, CAMERA_TOUCH.DRAG);
        cancelCameraTransition(runtimeRef.current);
        beginInteraction();
      };
      const handleControlsChange = () => {
        emitPerspectiveChange(runtimeRef.current);
        requestRender();
      };
      const handleControlsEnd = () => {
        scheduleIdleQuality();
      };
      const handleWheel = (event) => {
        touchCamera(runtimeRef.current, CAMERA_TOUCH.WHEEL);
        cancelCameraTransition(runtimeRef.current);
        controls.enableDamping = false;
        // Three input classes, three speeds. OrbitControls (r161+) normalizes the delta
        // itself -- deltaMode to pixels, and a pinch multiplied by 10 because browsers
        // report a trackpad PINCH as a tiny ctrl+wheel. That last boost is already applied
        // by the time zoomSpeed is used, so the pinch speed here is divided by it rather
        // than stacked on top; otherwise a pinch lands ten times hotter than a two-finger
        // scroll of the same size. Only what OrbitControls itself takes for a pinch is
        // divided (`orbitControlsBoostsPinch`): its idea of the Control key can go stale.
        controls.zoomSpeed = orbitControlsBoostsPinch(event, controls)
          ? getPinchZoomSpeed() / WHEEL_PINCH_DELTA_BOOST
          : (isTrackpadLikeWheelEvent(event) ? getPinchZoomSpeed() : ACCELERATED_WHEEL_ZOOM_SPEED);
        // This listener captures, so it runs before OrbitControls takes the step.
        if (controls.enabled && controls.enableZoom && setReanchorPointer(event)) {
          zoomReanchor.apply(runtimeRef.current);
        }
        beginInteraction();
      };
      const wheelListenerOptions = { passive: true, capture: true };
      // A press that starts a mouse pan sets its speed before OrbitControls reads it on the
      // first move: the surface under the cursor then moves with it at PAN_SPEED, in either
      // projection. A miss, a touch and every other press keep the one speed.
      const panPress = (event) => {
        if (event.pointerType === "touch" || !controls.enabled || !controls.enablePan) return false;
        const { LEFT, MIDDLE, RIGHT } = controls.mouseButtons;
        const action = [LEFT, MIDDLE, RIGHT][event.button];
        const modified = event.ctrlKey || event.metaKey || event.shiftKey;
        return action === THREE.MOUSE.PAN ? !modified : action === THREE.MOUSE.ROTATE && modified;
      };
      const handlePanPress = (event) => {
        controls.panSpeed = PAN_SPEED;
        if (panPress(event) && setReanchorPointer(event)) {
          controls.panSpeed = PAN_SPEED * zoomReanchor.panScale(runtimeRef.current);
        }
      };
      const panPressListenerOptions = { capture: true };

      controls.addEventListener("start", handleControlsStart);
      controls.addEventListener("change", handleControlsChange);
      controls.addEventListener("end", handleControlsEnd);
      renderer.domElement.addEventListener("wheel", handleWheel, wheelListenerOptions);
      renderer.domElement.addEventListener("pointerdown", handlePanPress, panPressListenerOptions);
      renderer.domElement.addEventListener("webglcontextlost", handleContextLost, false);
      renderer.domElement.addEventListener("webglcontextrestored", handleContextRestored, false);

      // Arrow keys orbit the viewer that owns them: the key landed inside it, or on the page
      // background while the pointer is over it. Another viewer, a panel or the page keeps its arrows.
      const keyOwner = container.closest("[data-cad-surface]") || container;
      let pointerOverViewer = false;
      const handlePointerEnter = () => { pointerOverViewer = true; };
      const handlePointerLeave = () => { pointerOverViewer = false; };
      keyOwner.addEventListener("pointerenter", handlePointerEnter);
      keyOwner.addEventListener("pointerleave", handlePointerLeave);
      const ownsKey = (event) => {
        const target = event.target;
        if (target instanceof Node && keyOwner.contains(target)) return true;
        // The file viewer around it has the keyboard (it takes it as its file is shown): its view's.
        if (target instanceof Element && target.hasAttribute("data-viewer-layout") && target.contains(keyOwner)) return true;
        const ownerDocument = keyOwner.ownerDocument;
        return pointerOverViewer && (target === ownerDocument.body || target === ownerDocument.documentElement || target === ownerDocument);
      };

      const handleKeyDown = (event) => {
        if (
          previewRef.current ||
          event.defaultPrevented ||
          !ownsKey(event) ||
          event.ctrlKey ||
          event.metaKey ||
          event.altKey ||
          isEditableTarget(event.target)
        ) {
          return;
        }

        const command = getKeyboardOrbitCommand(event);
        if (!command) {
          return;
        }
        if (keyboardOrbitState.pressedKeys.has(command.keyId)) {
          event.preventDefault();
          return;
        }

        if (!keyboardOrbitState.pressedKeys.size) {
          keyboardOrbitState.sense = turnSense(runtimeRef.current?.camera, runtimeRef.current?.controls?.target);
        }
        keyboardOrbitState.pressedKeys.add(command.keyId);
        keyboardOrbitState.directionCounts[command.direction] += 1;
        keyboardOrbitState.lastFrameTime = 0;
        // Orbiting by the keys makes the view the user's, as a drag does.
        touchCamera(runtimeRef.current, CAMERA_TOUCH.KEYS);
        cancelCameraTransition(runtimeRef.current);
        beginInteraction();
        applyOrbitDelta(
          runtimeRef.current,
          (command.direction === "right" ? 1 : command.direction === "left" ? -1 : 0) * KEYBOARD_ORBIT_NUDGE_RAD,
          (command.direction === "down" ? 1 : command.direction === "up" ? -1 : 0) * KEYBOARD_ORBIT_NUDGE_RAD,
          keyboardOrbitState.sense
        );
        emitPerspectiveChange(runtimeRef.current);
        requestRender();
        event.preventDefault();
      };

      const handleKeyUp = (event) => {
        const command = getKeyboardOrbitCommand(event);
        if (!command) {
          return;
        }
        if (!keyboardOrbitState.pressedKeys.delete(command.keyId)) {
          return;
        }

        keyboardOrbitState.directionCounts[command.direction] = Math.max(
          0,
          keyboardOrbitState.directionCounts[command.direction] - 1
        );
        const axes = getKeyboardOrbitAxes(keyboardOrbitState);
        if (!axes.azimuth && !axes.polar) {
          keyboardOrbitState.lastFrameTime = 0;
          scheduleIdleQuality();
        }
        event.preventDefault();
      };

      const clearKeyboardOrbit = () => {
        if (!keyboardOrbitState.pressedKeys.size) {
          return;
        }
        clearKeyboardOrbitState(keyboardOrbitState);
        scheduleIdleQuality();
      };

      const handleVisibilityChange = () => {
        if (document.visibilityState !== "visible") {
          clearKeyboardOrbit();
          // A frame still waiting for an animation frame the hidden document will not get: drawn now, as
          // the timer draws a hidden document's (`requestRender`).
          if (interactionState.renderQueued) {
            window.cancelAnimationFrame(rafId);
            renderFrame(frameTime());
          }
        }
      };

      runtimeRef.current = {
        // Covered by another view, or uncovered: resuming draws, now, a frame owed meanwhile (the
        // caller runs before paint, so the view is current in the frame it is uncovered in).
        setSuspended(next) {
          suspended = next === true;
          if (!suspended && owedWhileSuspended) {
            owedWhileSuspended = false;
            renderNow();
          }
        },
        renderMode: renderModeRef.current,
        previousViewState: previousViewStateRef.current,
        THREE,
        scene,
        camera,
        perspectiveCamera,
        orthographicCamera,
        projection: "perspective",
        syncCameraViewport,
        renderer,
        softwareRendering,
        // The epoch this runtime belongs to, and whether a layout cleanup took its controls off
        // the page (the layout effect above).
        resetToken: runtimeResetToken,
        controlsReleased: false,
        Line2,
        LineGeometry,
        LineSegments2,
        LineSegmentsGeometry,
        LineMaterial,
        controls,
        stageGroup,
        modelGroup,
        edgesGroup,
        facePickGroup,
        edgePickGroup,
        facePickMesh: null,
        edgePickLines: null,
        edgePickObjects: [],
        // What a scene tells the depth fit it has placed, each with its own bounds and
        // transforms (`fitCameraDepthToBounds`). A scene that says nothing leaves it empty
        // and the fit uses the whole model's box.
        placedObjects: [],
        modelBounds: null,
        modelRadius: 1,
        activeModelKey: "",
        sceneScaleMode,
        raycaster,
        pointer,
        hemisphereLight,
        ambientLight,
        keyLight,
        fillLight,
        rimLight,
        spotLight,
        pointLight,
        axesHelper,
        sceneBackgroundTexture: null,
        environmentResource: null,
        environmentResourceIdentity: "",
        environmentReady: !renderMode,
        photographicStudio: null,
        shadowMapSize: 2048,
        gridConfig: null,
        gridHelper: null,
        floorMode,
        hasVisibleModel: false,
        hasDrawingDocument: false,
        edgePickThreshold: 1.5,
        cameraTransition: null,
        previewOrbitEnabled: false,
        // Scribble, while the display asks for it: `{ appearance }` (the viewport's), else null.
        scribble: null,
        orbitControlsLastTimestamp: 0,
        preserveInteractionPixelRatio: preserveInteractionPixelRatio === true,
        interactionState,
        keyboardOrbitState,
        onResize,
        onWindowResize,
        resizeObserver,
        rafId,
        // Renders requested through the runtime come from scene mutations
        // (model/theme/params/overlay effects), so they also refresh shadows.
        // Camera-driven paths use the closure-local requestRender and keep the
        // last shadow map.
        requestRender: () => {
          interactionState.shadowsDirty = true;
          interactionState.sceneChanged = true;
          requestRender();
        },
        // A frame for a change that moves, shows, hides and reshapes no shadow caster (a
        // highlight's colour, an overlay, the floor shadow's deferred bake): the shadow maps
        // it has are kept, as on a frame that only moved the camera.
        requestFrame: () => {
          interactionState.sceneChanged = true;
          requestRender();
        },
        invalidateShadows: () => {
          interactionState.shadowsDirty = true;
        },
        beginInteraction,
        scheduleIdleQuality,
        setIdlePixelRatioCap,
        // Hooks a render type installs to tune the shared loop for its own frame
        // cost. All are inert on the mesh path, which leaves them at these
        // defaults.
        //
        // renderOnDemandOnly  - do not hold the loop open for the whole gesture
        // idleQualityDelayMs  - raise the idle-restore delay above the default
        // onIdleQualityRestore- restore full quality before the pixel ratio
        // resolveExtraPixelRatioCap - cap resolution below the shared caps
        renderOnDemandOnly: false,
        idleQualityDelayMs: 0,
        onIdleQualityRestore: null,
        resolveExtraPixelRatioCap: null,
        refreshRenderQuality: () => {
          applyRenderQuality(interactionState.pixelRatioCap, { force: true });
        },
        onViewportResize,
        registerScreenSpaceLineMaterial,
        unregisterScreenSpaceLineMaterial,
        // The scene sync calls this after building or updating a model so line
        // materials created for it start at the viewport's resolution rather than
        // waiting for a resize.
        syncScreenSpaceLineMaterials,
        setScreenSpaceLineResolution
      };
      applySceneBackground(runtimeRef.current, viewerTheme);
      applyInitialPerspective?.(runtimeRef.current);
      window.addEventListener("keydown", handleKeyDown);
      window.addEventListener("keyup", handleKeyUp);
      window.addEventListener("blur", clearKeyboardOrbit);
      document.addEventListener("visibilitychange", handleVisibilityChange);
      requestRender();
      updateGridHelper(runtimeRef.current, viewerTheme, defaultGridRadius, 0, sceneScaleMode, floorMode);
      setViewerReadyTick((value) => value + 1);

      cleanup = () => {
        const runtime = runtimeRef.current;
        if (!runtime) {
          return;
        }
        released = true;
        scribble.frame?.dispose();
        scribble.frame = null;
        if (runtime.activeModelKey && runtime.interactiveFraming) previousViewStateRef.current = {
          modelKey: runtime.activeModelKey,
          framing: Object.fromEntries([
            "zoomBaseDistance", "zoomBaseHalfHeight", "viewportFitScale", "interactiveFraming", "userMovedCamera", "cameraTouch",
            "autoFitBounds"
          ].map(key => [key, runtime[key]]))
        };
        if (runtime.interactionState.restoreTimerId) {
          window.clearTimeout(runtime.interactionState.restoreTimerId);
        }
        if (runtime.interactionState.renderFallbackTimerId) {
          window.clearTimeout(runtime.interactionState.renderFallbackTimerId);
        }
        cancelCameraTransition(runtime, { scheduleIdle: false });
        window.cancelAnimationFrame(runtime.rafId);
        window.removeEventListener("resize", runtime.onWindowResize);
        runtime.resizeObserver?.disconnect();
        runtime.controls.removeEventListener("start", handleControlsStart);
        runtime.controls.removeEventListener("change", handleControlsChange);
        runtime.controls.removeEventListener("end", handleControlsEnd);
        runtime.renderer.domElement.removeEventListener("wheel", handleWheel, wheelListenerOptions);
        runtime.renderer.domElement.removeEventListener("pointerdown", handlePanPress, panPressListenerOptions);
        runtime.renderer.domElement.removeEventListener("webglcontextlost", handleContextLost, false);
        runtime.renderer.domElement.removeEventListener("webglcontextrestored", handleContextRestored, false);
        window.removeEventListener("keydown", handleKeyDown);
        window.removeEventListener("keyup", handleKeyUp);
        keyOwner.removeEventListener("pointerenter", handlePointerEnter);
        keyOwner.removeEventListener("pointerleave", handlePointerLeave);
        window.removeEventListener("blur", clearKeyboardOrbit);
        document.removeEventListener("visibilitychange", handleVisibilityChange);
        // Usually released already, while the canvas was still on the page (the layout effect above).
        runtime.controls.dispose();
        // The scene in the viewport is its owner's: the owner releases it (and
        // whatever it hung on the runtime) and names what it released.
        const disposedSource = disposeScene?.(runtime);
        onSceneDisposed?.(disposedSource, { handoff: viewerMountedRef.current });
        disposeSceneObject(runtime.gridHelper);
        disposeSceneObject(runtime.axesHelper);
        disposeTexture(runtime.sceneBackgroundTexture);
        runtime.viewUpdateGate?.dispose();
        // A device's studio environments are every view's: they go with the device.
        if (!runtime.renderer.sharedDevice) runtime.studioEnvironmentCache?.dispose();
        else if (runtime.studioEnvironmentCache?.owns(runtime.environmentResource)) runtime.environmentResource = null;
        runtime.environmentResource?.dispose();
        disposeStudio?.(runtime);
        runtime.keyLight?.shadow?.map?.dispose?.();
        if (runtime.keyLight?.shadow) {
          runtime.keyLight.shadow.map = null;
        }
        runtime.renderer.dispose();
        if (container.contains(runtime.renderer.domElement)) {
          container.removeChild(runtime.renderer.domElement);
        }
        // Shadow maps belong to their lights, which the context never freed for us on a shared
        // device: every light of this view's scene lets go of its own.
        runtime.scene?.traverse?.(object => { if (object.isLight) object.shadow?.dispose?.(); });
        // A view of the GPU device lets go of the view (`dispose` above): the device and what it
        // shares stay. A renderer of its own is ended here: dispose() frees what the renderer tracks,
        // not the context: three's shared textures (its module-level empty and lookup textures) keep
        // a dispose listener of every renderer that drew them, so the context stays reachable, and
        // alive with its GPU memory, for as long as the page. Losing it now frees that memory whatever
        // still holds it. A handoff loses nothing in use: `onRelease` above ran first.
        if (!runtime.renderer.sharedDevice && !runtime.renderer.getContext().isContextLost()) runtime.renderer.forceContextLoss();
        runtimeRef.current = null;
      };
    }

    initializeViewer().catch((err) => {
      if (!cancelled) {
        setError(runtimeErrorMessage(err));
        onInitializationError?.(err);
      }
    });

    return () => {
      cancelled = true;
      cleanup();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runtimeResetToken]);
}
