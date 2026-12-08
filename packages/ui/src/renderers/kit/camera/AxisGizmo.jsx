import { memo, useContext, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { axisColors } from "@cad/core/lib/viewportTheme.js";
import { ViewerHostContext } from "../../../host/context.js";
import { useI18n } from "../../../i18n/react.js";
import { useControlUsage } from "../../../usage/controls.js";
import { DEFAULT_VIEW_DIRECTION } from "./viewportCameraKit.js";
import {
  GIZMO_BALLS, GIZMO_CENTER, GIZMO_DISC_RADIUS, GIZMO_EXTENT, GIZMO_HOME_RADIUS, ballAt, ballTarget, gizmoBalls, orientationLookingFrom
} from "./navigationGizmo.js";

/**
 * The axis balls: the default way a 3D view's corner turns the camera (the other is the view cube,
 * `ViewPlaneControl.js`; the person picks one in Settings, `NAVIGATION_GIZMOS`). With nothing behind them, a stem from the centre to each of the six
 * axis ends, solid in the axis's colour: a positive end's a large ball of the colour with its letter, bold, in white; a
 * negative end's a smaller ring of the colour dimmed, on a thinner stem, that fills under the pointer.
 * They turn with the camera, drawn back to front, those turned away dimmer and a touch smaller. The first sphere's yellow
 * centre ball is Home, drawn at its depth: under a ball facing the eye, where a press is that ball's; the keyboard
 * reaches Home first.
 *
 * A click on a ball looks down its axis at the model, as a cube's face does; on the axis already looked down, from the
 * other side. A drag anywhere within its circle orbits, as a drag across the cube does. Every ball is a button with its
 * view's name (`viewCube.view.*`), in the Tab order Home, X, Y, Z, -X, -Y, -Z. A finger's tap within 22px of a ball's
 * centre picks the nearest ball.
 */

// The views each ball turns to, in the view's language (`viewCube.view.*`).
const BALL_SIDES = Object.freeze({ x: "right", xNeg: "left", y: "back", yNeg: "front", z: "top", zNeg: "bottom" });
// The box the axis balls are drawn in (the 0–100 view box): 100px, a unit a pixel. A positive ball facing the eye is
// then 21px across, a ring 14.4px, a ball's centre 30px out from the centre, a letter 12px bold.
const SIZE_PX = 100;
const PX = SIZE_PX / 100;
// A positive ball's letter against its radius: it grows and shrinks with the ball.
const LETTER_SCALE = 1.15;
// How far the balls stand off the view's top and right edges in the opening view (the drawn balls), and never so close
// that a ball in another view, at its full reach, would leave it.
const EDGE_PX = 12;
const OPENING_BALLS = gizmoBalls(orientationLookingFrom(DEFAULT_VIEW_DIRECTION));
const reachUp = Math.max(...OPENING_BALLS.map(ball => GIZMO_CENTER - ball.y + ball.r)) * PX;
const reachRight = Math.max(...OPENING_BALLS.map(ball => ball.x + ball.r - GIZMO_CENTER)) * PX;
const fullReach = GIZMO_EXTENT * PX;
/**
 * Where the box stands, from the view's top and right edges (negative: past them, the box being larger than the balls):
 * its centre `EDGE_PX` plus the opening view's reach in from each edge, or the full reach where that is more.
 */
export const AXIS_GIZMO_PLACEMENT = Object.freeze({
  top: Math.max(EDGE_PX + reachUp, fullReach) - SIZE_PX / 2,
  right: Math.max(EDGE_PX + reachRight, fullReach) - SIZE_PX / 2
});
const reachDown = Math.max(...OPENING_BALLS.map(ball => ball.y + ball.r - GIZMO_CENTER)) * PX;
const reachLeft = Math.max(...OPENING_BALLS.map(ball => GIZMO_CENTER - ball.x + ball.r)) * PX;
/**
 * The corner's area: the opening view's balls as drawn, from the view's top and right edges (the host's corner variables
 * aside). The view cube is fitted to it (`ViewPlaneControl.js`'s placement), so the display column under either
 * (`DisplayColumn.jsx`) stands in one place.
 */
export const AXIS_GIZMO_AREA = Object.freeze({
  top: AXIS_GIZMO_PLACEMENT.top + SIZE_PX / 2 - reachUp,
  right: AXIS_GIZMO_PLACEMENT.right + SIZE_PX / 2 - reachRight,
  width: reachLeft + reachRight,
  height: reachUp + reachDown
});
// How far from a ball's centre a press still picks it: a finger's 22px (a 44px circle), a pointer's few.
const TOUCH_REACH_PX = 22;
const POINTER_REACH_PX = 3;
// A press that moves this far is a drag that orbits, not a click.
const DRAG_SLOP_PX = 3;
const DRAG_SLOP_TOUCH_PX = 6;
// The first sphere's yellow centre ball.
const HOME_FILL = "#fcd74a";
const HOME_RIM = "#b8901a";
// What a ball turned away fades toward, per viewport scheme: the viewport's own tone.
const GIZMO_INK = Object.freeze({
  dark: Object.freeze({ backdrop: "#24272d" }),
  light: Object.freeze({ backdrop: "#e7e9ec" })
});

const percent = value => `${value}%`;

function AxisGizmo({
  orientation: orientationStore,
  // The corner's inset from the view's right edge (a host's `--cad-viewport-corner-right`, else `offsetRight`), and how
  // much further in the gizmo's box stands.
  offsetRight,
  inset = 0,
  offsetTop,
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
  // Less motion, the host's (`environment.reducedMotion`) beside the system's (`motion-reduce:`): a ball lights at once.
  const still = useContext(ViewerHostContext)?.environment?.reducedMotion === true;
  const eased = classes => (still ? "" : classes);
  const [hoveredId, setHoveredId] = useState("");
  const [pressedId, setPressedId] = useState("");
  const [dragging, setDragging] = useState(false);
  const draggedRef = useRef(false);
  const pointerTypeRef = useRef("mouse");
  const dragCleanupRef = useRef(null);
  const rootRef = useRef(null);
  useEffect(() => () => dragCleanupRef.current?.(), []);

  const colors = axisColors(scheme);
  const balls = gizmoBalls(orientation);
  const size = SIZE_PX;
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
  // Resolve a finger by the drawn ball, then the nearest centre. The larger touch buttons can overlap.
  const pickAtPointer = (event, targets, reach) => {
    if (!clicked(event) || !rootRef.current) return;
    const rect = rootRef.current.getBoundingClientRect();
    const x = (event.clientX - rect.left) * unitsPerPx, y = (event.clientY - rect.top) * unitsPerPx;
    const id = ballAt(targets, x, y, reach * unitsPerPx);
    if (id === "home") home(); else if (id) turnTo(id);
  };
  const hoverProps = id => ({
    onPointerEnter: event => { if (event.pointerType === "mouse" && !dragCleanupRef.current) setHoveredId(id); },
    onPointerLeave: () => { setHoveredId(current => (current === id ? "" : current)); setPressedId(current => (current === id ? "" : current)); },
    onPointerDown: () => setPressedId(id),
    onPointerUp: () => setPressedId(""),
    onFocus: event => { if (event.currentTarget.matches(":focus-visible")) setHoveredId(id); },
    onBlur: () => setHoveredId(current => (current === id ? "" : current))
  });
  const order = Object.fromEntries(balls.map((ball, index) => [ball.id, index]));
  const ink = GIZMO_INK[scheme === "dark" ? "dark" : "light"];
  // A button of the scale's size, centred on (`x`, `y`) in the view box.
  const centred = (x, y, zIndex) => ({ left: percent(x), top: percent(y), zIndex, transform: "translate(-50%, -50%)" });
  const ballButtonClass = "pointer-events-auto absolute size-icon-button cursor-pointer rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";
  // A ball's colour: its axis's (`axisColors`, the grid's), a negative end's dimmed, taken back toward the disc as it turns
  // away from the eye (solid, so nothing behind shows through), its own under the pointer.
  const colourOf = (ball, hovered) => {
    const base = ball.positive ? colors[ball.axis] : `color-mix(in oklch, ${colors[ball.axis]} 72%, ${ink.backdrop})`;
    return hovered ? colors[ball.axis] : `color-mix(in oklch, ${base} ${Math.round(100 - (1 - ball.depth) * 28)}%, ${ink.backdrop})`;
  };
  // A stem runs from the centre ball's edge to its own ball's, never into either: nothing is drawn over Home or inside a
  // ring. None where the two meet (an axis looked nearly straight down).
  const drawStem = ball => {
    const dx = ball.x - GIZMO_CENTER, dy = ball.y - GIZMO_CENTER, length = Math.hypot(dx, dy);
    if (length <= ball.r + GIZMO_HOME_RADIUS) return null;
    const start = GIZMO_HOME_RADIUS / length, end = (length - ball.r) / length;
    return <line key={`${ball.id}-stem`} x1={GIZMO_CENTER + dx * start} y1={GIZMO_CENTER + dy * start} x2={GIZMO_CENTER + dx * end} y2={GIZMO_CENTER + dy * end}
      stroke={colourOf(ball, false)} strokeWidth={ball.positive ? 4.2 : 3.2} strokeLinecap="butt" pointerEvents="none" data-gizmo-stem={ball.id} />;
  };
  const drawBall = ball => {
    const hovered = hoveredId === ball.id, active = activeViewPlaneFace === ball.id;
    const colour = pressedId === ball.id ? `color-mix(in oklch, ${colors[ball.axis]} 80%, black)` : colourOf(ball, hovered);
    const letter = ball.axis.toUpperCase();
    // Under the pointer a ball grows a little in a soft ring of its colour, and a ring fills; pressed, it darkens.
    const filled = ball.positive || hovered;
    return (
      <g key={ball.id} data-gizmo-ball={ball.id} data-depth={ball.depth.toFixed(3)} pointerEvents="none">
        {hovered || active ? <circle cx={ball.x} cy={ball.y} r={ball.r * (hovered ? 1.08 : 1) + 2.6} fill="none" stroke={active && !hovered ? "currentColor" : colors[ball.axis]}
          strokeOpacity={active && !hovered ? 0.55 : 0.35} strokeWidth="2.4" {...(hovered ? { "data-gizmo-hover": "" } : {})} /> : null}
        <g className={eased("transition-transform duration-100 ease-out motion-reduce:transition-none")}
          style={{ transform: hovered ? "scale(1.08)" : "scale(1)", transformBox: "fill-box", transformOrigin: "center" }}>
          {filled
            ? <circle cx={ball.x} cy={ball.y} r={ball.r} fill={colour} />
            // A ring's hole is a tint of its own colour: faint across the view, so it reads as part of the ring over any
            // picture, and denser as it turns to face the eye, so the centre and the stems behind it do not show through.
            : <circle cx={ball.x} cy={ball.y} r={ball.r - 1.2} fill={colour} fillOpacity={0.28 + 0.62 * Math.min(1, Math.max(0, ball.depth * 2 - 1))}
              stroke={colour} strokeWidth="2.4" />}
          {ball.positive ? <text x={ball.x} y={ball.y} dy="0.05em" textAnchor="middle" dominantBaseline="central" fontWeight={800}
            fontSize={ball.r * LETTER_SCALE}
            fill={hovered ? "#ffffff" : `color-mix(in oklch, #ffffff ${Math.round(100 - (1 - ball.depth) * 18)}%, ${ink.backdrop})`} aria-hidden="true">
            {letter}
          </text> : null}
        </g>
      </g>
    );
  };
  const homeHovered = hoveredId === "home";
  // The centre is at depth 0: the balls turned away are behind it, the rest in front.
  const behind = balls.filter(ball => ball.z < 0), inFront = balls.filter(ball => ball.z >= 0);
  return (
    <div className="pointer-events-none absolute z-30" data-nav-gizmo="axes"
      style={{ right: `calc(var(--cad-viewport-corner-right, ${offsetRight}px) + ${inset}px)`, top: offsetTop }}>
      <div ref={rootRef} role="group" aria-label={t("display.navigation.axes")}
        className={`pointer-events-none relative touch-none select-none ${scheme === "dark" ? "text-white" : "text-black"}`} style={{ width: size, height: size }}
        onPointerDown={event => { event.stopPropagation(); startDrag(event); }}
        onClickCapture={event => {
          if (!event.detail || pointerTypeRef.current !== "touch") return;
          event.stopPropagation();
          const centre = { id: "home", x: GIZMO_CENTER, y: GIZMO_CENTER, r: GIZMO_HOME_RADIUS };
          pickAtPointer(event, [...behind, centre, ...inFront], TOUCH_REACH_PX);
        }}
        onClick={event => {
          event.stopPropagation();
          if (!event.target.closest?.("button")) {
            pickAtPointer(event, balls, pointerTypeRef.current === "mouse" ? POINTER_REACH_PX : TOUCH_REACH_PX);
          }
        }}
        onDoubleClick={event => event.stopPropagation()}
        onContextMenu={event => event.stopPropagation()}>
        <svg className="absolute inset-0 h-full w-full overflow-visible" viewBox="0 0 100 100" aria-hidden="true">
          {/* Strictly back to front, each stem then its ball, so a ball occludes every stem and ball behind it; the yellow
              centre ball, Home, at its own depth: in front of what faces away, behind what faces the eye. */}
          {behind.map(ball => [drawStem(ball), drawBall(ball)])}
          {/* Home, lit as a ball is: a soft ring of its yellow and a little growth under the pointer or the keyboard's
              focus, darker pressed. */}
          <g pointerEvents="none" data-gizmo-centre="">
            {homeHovered ? <circle cx={GIZMO_CENTER} cy={GIZMO_CENTER} r={GIZMO_HOME_RADIUS * 1.08 + 2.6} fill="none" stroke={HOME_RIM}
              strokeOpacity="0.45" strokeWidth="2.4" data-gizmo-hover="" /> : null}
            <circle cx={GIZMO_CENTER} cy={GIZMO_CENTER} r={GIZMO_HOME_RADIUS} fill={pressedId === "home" ? `color-mix(in oklch, ${HOME_FILL} 80%, black)` : HOME_FILL}
              stroke={HOME_RIM} strokeOpacity="0.55" strokeWidth="0.9"
              className={eased("transition-transform duration-100 ease-out motion-reduce:transition-none")}
              style={{ transform: homeHovered ? "scale(1.08)" : "scale(1)", transformBox: "fill-box", transformOrigin: "center" }} />
          </g>
          {inFront.map(ball => [drawStem(ball), drawBall(ball)])}
        </svg>
        {/* The shell takes the drags and the presses between the balls; nothing outside it does. */}
        <div className={`pointer-events-auto absolute rounded-full ${dragging ? "cursor-grabbing" : "cursor-grab"}`} data-gizmo-disc-hit=""
          style={{ left: percent(GIZMO_CENTER - GIZMO_DISC_RADIUS), top: percent(GIZMO_CENTER - GIZMO_DISC_RADIUS),
            width: percent(2 * GIZMO_DISC_RADIUS), height: percent(2 * GIZMO_DISC_RADIUS) }} />
        {/* Home, the yellow ball: first in the Tab order (the scale's button, for the keyboard), and for the pointer its
            own drawn size, at its depth as its drawing is: over the balls behind it, under those in front of it, where a
            press is theirs (a ball looked straight down at, which then turns the view to the other side). */}
        <button type="button" aria-label={t("viewCube.home")} data-gizmo-home="" className={ballButtonClass + " pointer-events-none!"}
          style={centred(GIZMO_CENTER, GIZMO_CENTER, 20)}
          onClick={event => { event.stopPropagation(); if (clicked(event)) home(); }}
          onFocus={event => { if (event.currentTarget.matches(":focus-visible")) setHoveredId("home"); }}
          onBlur={() => setHoveredId(current => (current === "home" ? "" : current))} />
        <div aria-hidden="true" data-gizmo-home-hit="" className="pointer-events-auto absolute cursor-pointer rounded-full"
          style={{ left: percent(GIZMO_CENTER), top: percent(GIZMO_CENTER), width: percent(4 * GIZMO_HOME_RADIUS), height: percent(4 * GIZMO_HOME_RADIUS),
            transform: "translate(-50%, -50%)", zIndex: 1 + 2 * behind.length }}
          onClick={event => { event.stopPropagation(); if (clicked(event)) home(); }} {...hoverProps("home")} />
        {/* The balls' buttons, over their drawing, in a fixed Tab order; the one in front takes a press where two meet. */}
        {GIZMO_BALLS.map(({ id }) => balls.find(ball => ball.id === id)).map(ball => (
          <button key={ball.id} type="button" aria-label={t(`viewCube.view.${BALL_SIDES[ball.id]}`)} data-gizmo-ball-button={ball.id}
            className={ballButtonClass} style={centred(ball.x, ball.y, 2 + 2 * order[ball.id])}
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
