import { memo, useContext, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { FlipVertical2, House } from "lucide-react";
import { axisColors } from "@cad/core/lib/viewportTheme.js";
import { TooltipHint } from "@cad/ui/primitives/tooltip";
import { useViewerMobile } from "../../../file-viewer/responsive.js";
import { ViewerHostContext } from "../../../host/context.js";
import { useI18n } from "../../../i18n/react.js";
import { useControlUsage } from "../../../usage/controls.js";
import {
  GIZMO_BALLS, GIZMO_BALL_RADIUS, GIZMO_CENTER, GIZMO_DISC_RADIUS, ballAt, ballTarget, flipTarget, gizmoBalls
} from "./navigationGizmo.js";

/**
 * The axis balls: the default way a 3D view's corner turns the camera (the other is the view cube,
 * `ViewPlaneControl.js`; the person picks one in Display, `NAVIGATION_GIZMOS`). On a faint disc, a ball for each world
 * axis's positive end, filled in the axis's colour with its letter in white, on a line from the centre; a ring of the
 * same colour for its negative end. They turn with the camera, drawn back to front, a ball turned away dimmer. Home
 * (the opening view, framed whole) stands at the disc's top left, Flip (the view from the other side) at its top right.
 *
 * A click on a ball looks down its axis at the model, as a cube's face does; on the axis already looked down, from the
 * other side. A drag anywhere on it orbits, as a drag across the cube does. Every ball and button is a button with its
 * view's name (`viewCube.view.*`), in the Tab order Home, Flip, X, Y, Z, -X, -Y, -Z. On a touch screen the disc is
 * larger, Home and Flip take a 44px press, and a tap within 22px of a ball's centre picks the nearest ball (a 44px
 * circle round each where they stand apart).
 */

// The views each ball turns to, in the view's language (`viewCube.view.*`), and its letter.
const BALL_SIDES = Object.freeze({ x: "right", xNeg: "left", y: "back", yNeg: "front", z: "top", zNeg: "bottom" });
// The box the gizmo is drawn in (the 0–100 view box): a desktop's, and a phone's, read with a finger.
const DESKTOP_SIZE_PX = 112;
const PHONE_SIZE_PX = 128;
// Home and Flip, at the box's top corners clear of the disc: their centre in the view box. Every button is the scale's
// (`design-system.md`, "Two scales"): 24px on a desktop (`--cad-icon-button`), 36px on a phone (`--cad-control`), Home's
// and Flip's circle drawn 20px and 26px inside it; a ball's button is centred on the ball, a little wider than it.
const BUTTON_INSET = 10;
const PHONE_BUTTON_INSET = 9;
// How far from a ball's centre a press still picks it: a finger's 22px (a 44px circle), a pointer's few.
const TOUCH_REACH_PX = 22;
const POINTER_REACH_PX = 3;
// A press that moves this far is a drag that orbits, not a click.
const DRAG_SLOP_PX = 3;
const DRAG_SLOP_TOUCH_PX = 6;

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
  scheme = "light",
  activateViewPlaneFace,
  turnViewTo,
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
  const [over, setOver] = useState(false);
  const [dragging, setDragging] = useState(false);
  const draggedRef = useRef(false);
  const pointerTypeRef = useRef("mouse");
  const dragCleanupRef = useRef(null);
  const rootRef = useRef(null);
  useEffect(() => () => dragCleanupRef.current?.(), []);

  const colors = axisColors(scheme);
  const balls = gizmoBalls(orientation);
  const size = mobile ? PHONE_SIZE_PX : DESKTOP_SIZE_PX;
  const unitsPerPx = 100 / size;

  const turnTo = id => {
    usage.used("view_cube");
    activateViewPlaneFace?.(ballTarget(id, orientationStore.getSnapshot()));
  };
  const flip = () => {
    usage.used("view_cube");
    const target = flipTarget(orientationStore.getSnapshot());
    if (target.id) activateViewPlaneFace?.(target.id);
    else turnViewTo?.(target.direction);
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
  const buttonPx = mobile ? 36 : 24;
  // A button of the scale's size, centred on (`x`, `y`) in the view box.
  const centred = (x, y, zIndex) => ({ left: percent(x), top: percent(y), width: buttonPx, height: buttonPx, zIndex, transform: "translate(-50%, -50%)" });
  const buttonClass = "group/gizmo pointer-events-auto absolute flex cursor-pointer items-center justify-center rounded-full focus-visible:outline-none "
    // A finger's 44px round the button (`design-system.md`, "Touch").
    + (mobile ? "before:absolute before:-inset-[4px] before:content-['']" : "");
  const cornerButton = (side, label, Icon, act, data) => {
    const inset = mobile ? PHONE_BUTTON_INSET : BUTTON_INSET;
    const button = <button type="button" className={buttonClass} aria-label={label} {...{ [data]: "" }}
      style={centred(side === "left" ? inset : 100 - inset, inset, 10)}
      onClick={event => { event.stopPropagation(); if (clicked(event)) act(); }}>
      <span aria-hidden="true" className={"flex items-center justify-center rounded-full bg-background/50 text-foreground/70 ring-1 ring-inset ring-foreground/12 "
        + "group-hover/gizmo:bg-background/80 group-hover/gizmo:text-foreground group-focus-visible/gizmo:ring-2 group-focus-visible/gizmo:ring-ring "
        + eased("transition-colors duration-100 motion-reduce:transition-none ") + (mobile ? "size-[26px]" : "size-5")}>
        <Icon className={mobile ? "size-4" : "size-3"} strokeWidth={2} />
      </span>
    </button>;
    return mobile ? button : <TooltipHint content={label} side={side === "left" ? "left" : "bottom"}>{button}</TooltipHint>;
  };

  return (
    <div
      className="pointer-events-none absolute z-30" data-nav-gizmo="axes"
      style={{ right: `calc(var(--cad-viewport-corner-right, ${offsetRight}px) + ${inset}px)`, top: mobile ? phoneOffsetTop : offsetTop }}
    >
      <div
        ref={rootRef}
        role="group"
        aria-label={t("display.navigation.axes")}
        className={`pointer-events-auto relative touch-none select-none ${dragging ? "cursor-grabbing" : "cursor-grab"}`}
        style={{ width: size, height: size }}
        onPointerDown={event => { event.stopPropagation(); startDrag(event); }}
        onPointerEnter={() => setOver(true)}
        onPointerLeave={() => setOver(false)}
        onClick={event => { event.stopPropagation(); pickOnDisc(event); }}
        onDoubleClick={event => event.stopPropagation()}
        onContextMenu={event => event.stopPropagation()}
      >
        <svg className="absolute inset-0 h-full w-full overflow-visible" viewBox="0 0 100 100" aria-hidden="true">
          {/* The disc: a pane of the viewport's own background over the picture, faintly rimmed, a little denser under
              the pointer, so it reads on a light viewport and a dark one alike. */}
          <circle cx={GIZMO_CENTER} cy={GIZMO_CENTER} r={GIZMO_DISC_RADIUS}
            fill={`color-mix(in oklch, var(--background) ${over || dragging ? 72 : 50}%, transparent)`}
            stroke="color-mix(in oklch, var(--foreground) 12%, transparent)" strokeWidth="0.6"
            className={eased("transition-[fill] duration-150 motion-reduce:transition-none")} data-gizmo-disc="" />
          {balls.map(ball => {
            const color = colors[ball.axis];
            const hovered = hoveredId === ball.id;
            const opacity = hovered ? 1 : 0.38 + 0.62 * ball.depth;
            const letter = ball.axis.toUpperCase();
            return (
              <g key={ball.id} opacity={opacity} data-gizmo-ball={ball.id} data-depth={ball.depth.toFixed(3)}>
                {ball.positive ? <line x1={GIZMO_CENTER} y1={GIZMO_CENTER} x2={ball.x} y2={ball.y} stroke={color}
                  strokeWidth="1.9" strokeLinecap="round" /> : null}
                {hovered ? <circle cx={ball.x} cy={ball.y} r={GIZMO_BALL_RADIUS + 2.6} fill="none"
                  stroke="color-mix(in oklch, var(--foreground) 55%, transparent)" strokeWidth="1.1" data-gizmo-hover="" /> : null}
                <g className={eased("transition-transform duration-100 ease-out motion-reduce:transition-none")}
                  style={{ transform: hovered ? "scale(1.1)" : "scale(1)", transformBox: "fill-box", transformOrigin: "center" }}>
                  {ball.positive || hovered
                    ? <circle cx={ball.x} cy={ball.y} r={GIZMO_BALL_RADIUS} fill={color} />
                    : <circle cx={ball.x} cy={ball.y} r={GIZMO_BALL_RADIUS - 0.8} fill={`color-mix(in srgb, ${color} 16%, transparent)`}
                      stroke={color} strokeWidth="1.6" />}
                  {ball.positive || hovered ? <text x={ball.x} y={ball.y} dy="0.05em" textAnchor="middle" dominantBaseline="central"
                    fontSize={ball.positive ? 9.5 : 8.5} fontWeight="700" fill="#ffffff">
                    {ball.positive ? letter : `−${letter}`}
                  </text> : null}
                </g>
              </g>
            );
          })}
        </svg>
        {cornerButton("left", t("viewCube.home"), House, home, "data-gizmo-home")}
        {cornerButton("right", t("viewCube.flip"), FlipVertical2, flip, "data-gizmo-flip")}
        {/* The balls' buttons, over their drawing, in a fixed Tab order; the one in front takes a press where two meet. */}
        {GIZMO_BALLS.map(({ id }) => balls.find(ball => ball.id === id)).map(ball => (
          <button key={ball.id} type="button" aria-label={t(`viewCube.view.${BALL_SIDES[ball.id]}`)} data-gizmo-ball-button={ball.id}
            className="pointer-events-auto absolute cursor-pointer rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            style={centred(ball.x, ball.y, 1 + order[ball.id])}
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
