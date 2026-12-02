import { memo, useContext, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { axisColors } from "@cad/core/lib/viewportTheme.js";
import { useViewerMobile } from "../../../file-viewer/responsive.js";
import { ViewerHostContext } from "../../../host/context.js";
import { useI18n } from "../../../i18n/react.js";
import { useControlUsage } from "../../../usage/controls.js";
import {
  GIZMO_BALLS, GIZMO_CENTER, GIZMO_DISC_RADIUS, GIZMO_HOME_RADIUS, ballAt, ballTarget, gizmoBalls
} from "./navigationGizmo.js";

/**
 * The axis balls: the default way a 3D view's corner turns the camera (the other is the view cube,
 * `ViewPlaneControl.js`; the person picks one in Display, `NAVIGATION_GIZMOS`). In the viewer's first orientation
 * sphere's shell (a faint disc with a hairline rim and two orbit ellipses), a stem from the centre to each of the six
 * axis ends, solid in the axis's colour: a positive end's a large ball of the colour with its letter, bold, in white; a
 * negative end's a smaller ring of the colour dimmed, on a thinner stem, that fills and says "−X" under the pointer.
 * They turn with the camera, drawn back to front, those turned away dimmer and a touch smaller. The first sphere's yellow
 * centre ball is Home, drawn over everything, so it can always be pressed.
 *
 * A click on a ball looks down its axis at the model, as a cube's face does; on the axis already looked down, from the
 * other side. A drag anywhere on the shell orbits, as a drag across the cube does. Every ball is a button with its
 * view's name (`viewCube.view.*`), in the Tab order Home, X, Y, Z, -X, -Y, -Z. On a touch screen the shell is larger,
 * every button 36px, and a tap within 22px of a ball's centre picks the nearest ball.
 */

// The views each ball turns to, in the view's language (`viewCube.view.*`).
const BALL_SIDES = Object.freeze({ x: "right", xNeg: "left", y: "back", yNeg: "front", z: "top", zNeg: "bottom" });
// The box the shell is drawn in (the 0–100 view box): 8rem on a desktop, a positive ball then 27px across, its letter
// 16px bold; 120px on a phone, less where the room is less (`usePhoneCorner`, down to 88px).
const DESKTOP_SIZE_PX = 128;
const PHONE_SIZE_PX = 120;
// How far from a ball's centre a press still picks it: a finger's 22px (a 44px circle), a pointer's few.
const TOUCH_REACH_PX = 22;
const POINTER_REACH_PX = 3;
// A press that moves this far is a drag that orbits, not a click.
const DRAG_SLOP_PX = 3;
const DRAG_SLOP_TOUCH_PX = 6;
// The first sphere's yellow centre ball.
const HOME_FILL = "#fcd74a";
const HOME_RIM = "#b8901a";
// The gizmo's own ink per viewport scheme: the disc and its rim (a faint pane over the picture), its orbits, and what a
// ball turned away fades toward.
const GIZMO_INK = Object.freeze({
  dark: Object.freeze({ disc: "rgba(0, 0, 0, 0.16)", rim: "rgba(255, 255, 255, 0.13)", orbit: "rgba(255, 255, 255, 0.07)", backdrop: "#24272d" }),
  light: Object.freeze({ disc: "rgba(255, 255, 255, 0.45)", rim: "rgba(0, 0, 0, 0.11)", orbit: "rgba(0, 0, 0, 0.06)", backdrop: "#e7e9ec" })
});

const percent = value => `${value}%`;

function AxisGizmo({
  orientation: orientationStore,
  // The corner's inset from the view's right edge (a host's `--cad-viewport-corner-right`, else `offsetRight`), and how
  // much further in the gizmo's box stands.
  offsetRight,
  inset = 0,
  offsetTop,
  // On a phone, under the strip that spans the view's top.
  phoneOffsetTop = offsetTop,
  // On a phone, the box's size where the room under the strip is less than its own (`usePhoneCorner`).
  phoneSize = PHONE_SIZE_PX,
  scheme = "light",
  // The view preset on screen (`useViewportCamera`'s), ringed as the first sphere ringed it.
  activeViewPlaneFace = "",
  activateViewPlaneFace,
  orbitViewCube,
  goHome
}) {
  const orientation = useSyncExternalStore(orientationStore.subscribe, orientationStore.getSnapshot, orientationStore.getSnapshot);
  const usage = useControlUsage();
  const { t } = useI18n();
  const mobile = useViewerMobile();
  // Less motion, the host's (`environment.reducedMotion`) beside the system's (`motion-reduce:`): a ball lights at once.
  const still = useContext(ViewerHostContext)?.environment?.reducedMotion === true;
  const eased = classes => (still ? "" : classes);
  const [hoveredId, setHoveredId] = useState("");
  const [dragging, setDragging] = useState(false);
  const draggedRef = useRef(false);
  const pointerTypeRef = useRef("mouse");
  const dragCleanupRef = useRef(null);
  const rootRef = useRef(null);
  useEffect(() => () => dragCleanupRef.current?.(), []);

  const colors = axisColors(scheme);
  const balls = gizmoBalls(orientation);
  const size = mobile ? phoneSize : DESKTOP_SIZE_PX;
  const unitsPerPx = 100 / size;

  const turnTo = id => {
    usage.used("view_cube");
    activateViewPlaneFace?.(ballTarget(id, orientationStore.getSnapshot()));
  };
  const home = () => {
    usage.used("view_home");
    goHome?.();
  };

  const startDrag = event => {
    pointerTypeRef.current = event.pointerType || "mouse";
    if (event.button !== 0 || typeof orbitViewCube !== "function") return;
    dragCleanupRef.current?.();
    draggedRef.current = false;
    const slop = event.pointerType === "mouse" ? DRAG_SLOP_PX : DRAG_SLOP_TOUCH_PX;
    const startX = event.clientX, startY = event.clientY;
    let lastX = startX, lastY = startY;
    const move = moveEvent => {
      if (!draggedRef.current && Math.hypot(moveEvent.clientX - startX, moveEvent.clientY - startY) < slop) return;
      const starts = !draggedRef.current;
      if (starts) {
        draggedRef.current = true;
        setDragging(true);
        setHoveredId("");
        usage.used("view_cube_drag");
      }
      orbitViewCube(moveEvent.clientX - lastX, moveEvent.clientY - lastY, starts);
      lastX = moveEvent.clientX;
      lastY = moveEvent.clientY;
    };
    const end = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", end);
      setDragging(false);
      dragCleanupRef.current = null;
      // The drag flag stays through the click that ends it; the next press clears it.
    };
    dragCleanupRef.current = end;
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
  };
  // A click that ends a drag does nothing; one from the keyboard (no pointer: `detail` 0) always acts.
  const clicked = event => event.detail === 0 || !draggedRef.current;
  // A press on the disc between the balls: the ball within reach of it, nearest first.
  const pickOnDisc = event => {
    if (event.target instanceof Element && event.target.closest("button")) return;
    if (!clicked(event) || !rootRef.current) return;
    const rect = rootRef.current.getBoundingClientRect();
    const x = (event.clientX - rect.left) * unitsPerPx, y = (event.clientY - rect.top) * unitsPerPx;
    const reach = (pointerTypeRef.current === "mouse" ? POINTER_REACH_PX : TOUCH_REACH_PX) * unitsPerPx;
    const id = ballAt(balls, x, y, reach);
    if (id) turnTo(id);
  };
  const hoverProps = id => ({
    onPointerEnter: event => { if (event.pointerType === "mouse" && !dragCleanupRef.current) setHoveredId(id); },
    onPointerLeave: () => setHoveredId(current => (current === id ? "" : current)),
    onFocus: event => { if (event.currentTarget.matches(":focus-visible")) setHoveredId(id); },
    onBlur: () => setHoveredId(current => (current === id ? "" : current))
  });
  const order = Object.fromEntries(balls.map((ball, index) => [ball.id, index]));
  const ink = GIZMO_INK[scheme === "dark" ? "dark" : "light"];
  const buttonPx = mobile ? 36 : 28;
  // A button of the scale's size, centred on (`x`, `y`) in the view box.
  const centred = (x, y, zIndex) => ({ left: percent(x), top: percent(y), width: buttonPx, height: buttonPx, zIndex, transform: "translate(-50%, -50%)" });
  const ballButtonClass = "pointer-events-auto absolute cursor-pointer rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";
  // A ball's colour: its axis's (`axisColors`, the grid's), a negative end's dimmed, taken back toward the disc as it turns
  // away from the eye (solid, so nothing behind shows through), its own under the pointer.
  const colourOf = (ball, hovered) => {
    const base = ball.positive ? colors[ball.axis] : `color-mix(in oklch, ${colors[ball.axis]} 72%, ${ink.backdrop})`;
    return hovered ? colors[ball.axis] : `color-mix(in oklch, ${base} ${Math.round(100 - (1 - ball.depth) * 28)}%, ${ink.backdrop})`;
  };
  const back = balls.filter(ball => ball.z < 0), front = balls.filter(ball => ball.z >= 0);
  const drawStem = ball => (
    <line key={`${ball.id}-stem`} x1={GIZMO_CENTER} y1={GIZMO_CENTER} x2={ball.x} y2={ball.y} stroke={colourOf(ball, false)}
      strokeWidth={ball.positive ? 3.4 : 2.6} strokeLinecap="round" pointerEvents="none" data-gizmo-stem={ball.id} />
  );
  const drawBall = ball => {
    const hovered = hoveredId === ball.id, active = activeViewPlaneFace === ball.id;
    const colour = colourOf(ball, hovered);
    const letter = ball.axis.toUpperCase();
    // Under the pointer a ball grows a little in a soft ring of its colour; a ring fills and says its end.
    const filled = ball.positive || hovered;
    return (
      <g key={ball.id} data-gizmo-ball={ball.id} data-depth={ball.depth.toFixed(3)} pointerEvents="none">
        {hovered || active ? <circle cx={ball.x} cy={ball.y} r={ball.r * (hovered ? 1.08 : 1) + 2.6} fill="none" stroke={active && !hovered ? "currentColor" : colors[ball.axis]}
          strokeOpacity={active && !hovered ? 0.55 : 0.35} strokeWidth="2.4" {...(hovered ? { "data-gizmo-hover": "" } : {})} /> : null}
        <g className={eased("transition-transform duration-100 ease-out motion-reduce:transition-none")}
          style={{ transform: hovered ? "scale(1.08)" : "scale(1)", transformBox: "fill-box", transformOrigin: "center" }}>
          {filled
            ? <circle cx={ball.x} cy={ball.y} r={ball.r} fill={colour} />
            : <circle cx={ball.x} cy={ball.y} r={ball.r - 1.1} fill={ink.backdrop} fillOpacity="0.55" stroke={colour} strokeWidth="2.2" />}
          {filled ? <text x={ball.x} y={ball.y} dy="0.05em" textAnchor="middle" dominantBaseline="central" fontWeight={ball.positive ? 800 : 700}
            fontSize={ball.positive ? ball.r * 1.2 : ball.r * 1.05} letterSpacing={ball.positive ? 0 : -0.3}
            fill={hovered ? "#ffffff" : `color-mix(in oklch, #ffffff ${Math.round(100 - (1 - ball.depth) * 18)}%, ${ink.backdrop})`} aria-hidden="true">
            {ball.positive ? letter : `\u2212${letter}`}
          </text> : null}
        </g>
      </g>
    );
  };
  const homeHovered = hoveredId === "home";
  return (
    <div className="pointer-events-none absolute z-30" data-nav-gizmo="axes"
      style={{ right: `calc(var(--cad-viewport-corner-right, ${offsetRight}px) + ${inset}px)`, top: mobile ? phoneOffsetTop : offsetTop }}>
      <div ref={rootRef} role="group" aria-label={t("display.navigation.axes")}
        className={`pointer-events-none relative touch-none select-none ${scheme === "dark" ? "text-white" : "text-black"}`} style={{ width: size, height: size }}
        onPointerDown={event => { event.stopPropagation(); startDrag(event); }}
        onClick={event => { event.stopPropagation(); pickOnDisc(event); }}
        onDoubleClick={event => event.stopPropagation()}
        onContextMenu={event => event.stopPropagation()}>
        <svg className="absolute inset-0 h-full w-full overflow-visible" viewBox="0 0 100 100" aria-hidden="true">
          {/* The shell: a faint pane with a hairline rim, and the first sphere's two orbits. */}
          <circle cx={GIZMO_CENTER} cy={GIZMO_CENTER} r={GIZMO_DISC_RADIUS} fill={ink.disc} stroke={ink.rim} strokeWidth="0.8" data-gizmo-disc="" />
          <ellipse cx={GIZMO_CENTER} cy={GIZMO_CENTER} rx="32" ry="12.6" fill="none" stroke={ink.orbit} strokeWidth="0.8" />
          <ellipse cx={GIZMO_CENTER} cy={GIZMO_CENTER} rx="15" ry="32" fill="none" stroke={ink.orbit} strokeWidth="0.8" />
          {/* Back to front: the stems and balls behind the centre, then those in front of it, and over everything the
              yellow centre ball, Home, which a ball looked straight down at never hides. */}
          {back.map(drawStem)}
          {back.map(drawBall)}
          {front.map(drawStem)}
          {front.map(drawBall)}
          <g pointerEvents="none" data-gizmo-centre="">
            <circle cx={GIZMO_CENTER} cy={GIZMO_CENTER} r={GIZMO_HOME_RADIUS + 2.4} fill={HOME_FILL} fillOpacity="0.22" opacity={homeHovered ? 1 : 0}
              className={eased("transition-opacity duration-150 motion-reduce:transition-none")} />
            <circle cx={GIZMO_CENTER} cy={GIZMO_CENTER} r={GIZMO_HOME_RADIUS} fill={HOME_FILL} stroke={HOME_RIM} strokeOpacity="0.55" strokeWidth="0.9"
              className={eased("transition-transform duration-150 ease-out motion-reduce:transition-none")}
              style={{ transform: homeHovered ? "scale(1.12)" : "scale(1)", transformBox: "fill-box", transformOrigin: "center" }} />
          </g>
        </svg>
        {/* The shell takes the drags and the presses between the balls; nothing outside it does. */}
        <div className={`pointer-events-auto absolute rounded-full ${dragging ? "cursor-grabbing" : "cursor-grab"}`} data-gizmo-disc-hit=""
          style={{ left: percent(GIZMO_CENTER - GIZMO_DISC_RADIUS), top: percent(GIZMO_CENTER - GIZMO_DISC_RADIUS),
            width: percent(2 * GIZMO_DISC_RADIUS), height: percent(2 * GIZMO_DISC_RADIUS) }} />
        {/* Home, the yellow ball: first in the Tab order (the scale's button, for the keyboard), and for the pointer its
            own drawn size, over every ball as its drawing is, so a ball behind it keeps the rest of its face. */}
        <button type="button" aria-label={t("viewCube.home")} data-gizmo-home="" className={ballButtonClass + " pointer-events-none!"}
          style={{ ...centred(GIZMO_CENTER, GIZMO_CENTER, 20), width: mobile ? 36 : 24, height: mobile ? 36 : 24 }}
          onClick={event => { event.stopPropagation(); if (clicked(event)) home(); }}
          onFocus={event => { if (event.currentTarget.matches(":focus-visible")) setHoveredId("home"); }}
          onBlur={() => setHoveredId(current => (current === "home" ? "" : current))} />
        <div aria-hidden="true" data-gizmo-home-hit="" className="pointer-events-auto absolute cursor-pointer rounded-full"
          style={{ left: percent(GIZMO_CENTER), top: percent(GIZMO_CENTER), width: percent(4 * GIZMO_HOME_RADIUS), height: percent(4 * GIZMO_HOME_RADIUS),
            transform: "translate(-50%, -50%)", zIndex: 21 }}
          onClick={event => { event.stopPropagation(); if (clicked(event)) home(); }} {...hoverProps("home")} />
        {/* The balls' buttons, over their drawing, in a fixed Tab order; the one in front takes a press where two meet. */}
        {GIZMO_BALLS.map(({ id }) => balls.find(ball => ball.id === id)).map(ball => (
          <button key={ball.id} type="button" aria-label={t(`viewCube.view.${BALL_SIDES[ball.id]}`)} data-gizmo-ball-button={ball.id}
            className={ballButtonClass} style={centred(ball.x, ball.y, 2 + order[ball.id])}
            onClick={event => { event.stopPropagation(); if (clicked(event)) turnTo(ball.id); }}
            {...hoverProps(ball.id)} />
        ))}
      </div>
    </div>
  );
}

// Its props change with the camera and the theme, never with the model's pose: a viewer that re-renders per animation
// frame must not redraw it.
export default memo(AxisGizmo);
