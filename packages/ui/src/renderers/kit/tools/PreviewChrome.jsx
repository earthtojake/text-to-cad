import { useCallback, useEffect, useMemo, useSyncExternalStore } from "react";
import { ToolbarTooltipScope } from "@cad/ui/primitives/toolbar-button";
import { cn } from "@cad/ui/utils";
import { NAVBAR_CONTROLS_CLASS, NAVBAR_ROW_CLASS } from "../../../lib/navbarRow.js";
import { SETTINGS_CARD_GAP_PX, SettingsCardDock } from "../view-settings/SettingsCard.jsx";

/** How long Preview's chrome stays up after the pointer last moved, as a video player's controls do:
 * counted from the frame that shows it, so a long frame (a slow GPU drawing Render) is not idle time. */
export const PREVIEW_IDLE_MS = 2000;
// How what fades goes and comes back.
export const PREVIEW_FADE_CLASS = "transition-opacity duration-300 motion-reduce:transition-none";

/**
 * Preview's chrome, its bar at the top and its playbar at the bottom, shown and gone together: up as
 * Preview opens, gone after `PREVIEW_IDLE_MS` with no pointer movement over the view (its root), and
 * at once when the pointer leaves the view or the window (`pointerleave`/`mouseleave` on the root,
 * `blur` of the window), back on the next movement and on a press (a tap, on a touch screen). It stays while held (its settings
 * open) and while the pointer is on either piece or something in one has the keyboard's focus — a menu of theirs
 * open among them, its portal being theirs in React's tree. `hold(piece)` is the handlers each piece
 * spreads on its own element. Gone, the pieces are transparent and let presses through, but keep their
 * place in the tab order, so the keyboard brings them back.
 *
 * A store outside React (one per frame): the pieces read it (`usePreviewShown`) and nothing else
 * re-renders as it changes, so a hover in Preview redraws two rows, never the frame. A move shows it
 * at once, and its idle count starts once the frame after that move has been drawn and ends at a
 * frame: the time a long frame takes is never counted as the pointer resting, and a move that came
 * during it keeps the chrome up. Each piece says which it is in `data-state` ("visible" or "hidden").
 */
// The frame after this one, and its cancel: where there is no frame clock (a test's DOM), a task.
const nextFrame = callback => (typeof requestAnimationFrame === "function" ? requestAnimationFrame(callback) : setTimeout(callback));
const cancelFrame = handle => (typeof cancelAnimationFrame === "function" ? cancelAnimationFrame(handle) : clearTimeout(handle));
// Focus the keyboard gave (`:focus-visible`), or any where the browser cannot say.
const keyboardFocus = element => { try { return element.matches(":focus-visible"); } catch { return true; } };

// How long after a finger's press the browser's mouse events for it (iOS's emulated `mouseleave`) are the finger's.
const TOUCH_MOUSE_MS = 1000;

export function createPreviewIdle() {
  let shown = true, active = false, held = false, root = null, timer, leaving, counting;
  const holders = new Set();
  const listeners = new Set();
  const set = next => { if (next !== shown) { shown = next; for (const listener of [...listeners]) listener(); } };
  const holding = () => held || holders.size > 0;
  const still = () => { clearTimeout(timer); cancelFrame(counting); };
  const wake = () => {
    set(true);
    still();
    // Two frames on, the frame drawing the chrome has been drawn, however long it took: the count
    // starts. And it ends at a frame: a move waiting for that frame is handled first, and keeps it up.
    if (active && !holding()) {
      counting = nextFrame(() => {
        counting = nextFrame(() => { timer = setTimeout(() => { counting = nextFrame(() => set(false)); }, PREVIEW_IDLE_MS); });
      });
    }
  };
  // The pointer gone from the view or the window: down at once, unless something holds it (its
  // settings, the keyboard's focus, or the pointer on a menu of theirs, whose portal is outside the
  // view: the pointer reaches it after leaving, so the check waits for the events of the one move).
  // A finger's lift is no leaving: after a touch the browser sends the pointer's (and, on iOS, the mouse's) leave as
  // the finger goes up, which hid the chrome a tap had just brought up. A finger leaves nothing: its chrome stays its
  // `PREVIEW_IDLE_MS`, a tap shows it and a tap while it shows starts the count again.
  let touched = -Infinity;
  const leave = event => {
    if (event?.pointerType === "touch" || (event?.type === "mouseleave" && event.timeStamp - touched < TOUCH_MOUSE_MS)) return;
    clearTimeout(leaving);
    leaving = setTimeout(() => { if (active && !holding()) { still(); set(false); } });
  };
  const listen = (element, on) => {
    if (!element) return;
    const method = on ? "addEventListener" : "removeEventListener";
    element[method]("pointermove", wake);
    element[method]("pointerdown", press);
    element[method]("pointerleave", leave);
    element[method]("mouseleave", leave);
    if (typeof window !== "undefined") window[method]("blur", leave);
  };
  function press(event) { if (event.pointerType === "touch") touched = event.timeStamp; wake(); }
  const hold = (key, on) => {
    if (holders.has(key) === on) return;
    if (on) holders.add(key); else holders.delete(key);
    wake();
  };
  const handlers = new Map();
  return {
    subscribe(listener) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    shown: () => shown,
    /** Preview opened or closed, over the view's root: each entry starts up. */
    setActive(next, element) {
      listen(root, false);
      active = next; root = next ? element : null; holders.clear();
      listen(root, true);
      if (active) wake(); else { still(); clearTimeout(leaving); set(true); }
    },
    /** Its settings open: held for as long as they are. */
    setHeld(next) { if (next !== held) { held = next; wake(); } },
    hold(piece) {
      if (!handlers.has(piece)) handlers.set(piece, {
        onPointerOver: () => hold(`${piece}:over`, true),
        onPointerOut: event => { if (!event.currentTarget.contains(event.relatedTarget)) hold(`${piece}:over`, false); },
        // Keyboard focus holds it; the focus a press leaves on a button does not (it would never go).
        onFocus: event => { if (keyboardFocus(event.target)) hold(`${piece}:focus`, true); },
        onBlur: event => { if (!event.currentTarget.contains(event.relatedTarget)) hold(`${piece}:focus`, false); },
      });
      return handlers.get(piece);
    },
  };
}

/** A `#rrggbb` colour's relative luminance (WCAG), or null for anything else. */
export function relativeLuminance(color) {
  const match = /^#([0-9a-f]{6})$/i.exec(String(color ?? ""));
  if (!match) return null;
  const channel = at => {
    const value = parseInt(match[1].slice(at, at + 2), 16) / 255;
    return value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(0) + 0.7152 * channel(2) + 0.0722 * channel(4);
}

/**
 * The ink Preview's chrome over the model is drawn in: the backdrop's, never the app's — `"light"` (dark ink) over a
 * light backdrop, `"dark"` (light ink) over a dark one, as the corner and the cube follow the viewport. The backdrop is
 * Preview's Background (`background`, the scene's: `{ enabled, color, opacity }`); one mostly see-through, or none,
 * shows the viewport's canvas, whose scheme is `fallback`. Light where black ink has the better contrast on it.
 * @param {{ enabled?: boolean, color?: string, opacity?: number } | null | undefined} background
 * @param {"light" | "dark"} fallback
 */
export function backdropScheme(background, fallback) {
  const luminance = background?.enabled !== false && Number(background?.opacity ?? 1) >= 0.5 ? relativeLuminance(background?.color) : null;
  if (luminance === null) return fallback === "dark" ? "dark" : "light";
  return (luminance + 0.05) / 0.05 >= 1.05 / (luminance + 0.05) ? "light" : "dark";
}

/** Whether Preview's chrome is up, from its store (`createPreviewIdle`); up where there is none. */
export function usePreviewShown(idle) {
  const subscribe = useCallback(listener => (idle ? idle.subscribe(listener) : () => {}), [idle]);
  return useSyncExternalStore(subscribe, () => (idle ? idle.shown() : true), () => true);
}

/** The frame's store for Preview's chrome, following `active` over `root` and held while `held`. */
export function usePreviewIdle(root, active, held) {
  const idle = useMemo(createPreviewIdle, []);
  useEffect(() => { idle.setActive(active, root); }, [idle, active, root]);
  useEffect(() => () => idle.setActive(false, null), [idle]);
  useEffect(() => { idle.setHeld(held); }, [idle, held]);
  return idle;
}

/**
 * The viewer's chrome around Preview. `children` — the tool strip and its stack, Quick Edit, the
 * host's notice, everything a person edits with — is hidden and inert while `active`. The host's
 * navbar is gone too (FileViewer hides it while the renderer says Preview is up); in its place, over
 * the view's top edge, Preview's own bar: the file's name at the left, as words, and `controls` at
 * the right (its settings and the way out), nothing else, with no surface of its own: the picture runs under it.
 * It comes and goes with the playbar (`idle`, `usePreviewIdle`). Under its right end `panel`,
 * Preview's settings, a settings card docked at the view's right edge (`SettingsCard.jsx`'s dock, the Display
 * card's place under the navbar, here under the bar), sliding in from it while `panelOpen` and out again as it closes.
 *
 * The bar is drawn in the backdrop's ink (`scheme`, `backdropScheme`), its token scope `.light` or `.dark`; the panel,
 * on a surface of its own, keeps the app's.
 *
 * @param {{ active: boolean, name?: string, controls?: import("react").ReactNode, panel?: import("react").ReactNode,
 *   panelOpen?: boolean, idle?: ReturnType<typeof createPreviewIdle> | null, scheme?: "light" | "dark" | null, children?: import("react").ReactNode }} props
 */
export default function PreviewChrome({ active, name = "", controls = null, panel = null, panelOpen = false, idle = null, scheme = null, children }) {
  return <>
    <div data-preview-chrome="" hidden={active} inert={active}
      className="pointer-events-none absolute inset-0 z-20">
      <ToolbarTooltipScope enabled={!active}>{children}</ToolbarTooltipScope>
    </div>
    {active ? <ToolbarTooltipScope enabled>
      <PreviewBar name={name} controls={controls} idle={idle} scheme={scheme} />
      {/* `panel`, the bar's height and the card's gap under the view's top edge, as tall as its content up to the room
          under it. */}
      {panel ? <SettingsCardDock open={panelOpen} className="z-30" style={{ top: `calc(var(--preview-bar-height, calc(var(--cad-control) + 12px)) + ${SETTINGS_CARD_GAP_PX}px)` }}
        data-preview-panel="">{panel}</SettingsCardDock> : null}
    </ToolbarTooltipScope> : null}
  </>;
}

// The navbar's row (`NAVBAR_ROW_CLASS`: the control and 12px, 40px, a phone's 48px, THE scale in `globals.css`) with no
// surface, no blur and no rule: the picture runs under it to the view's top edge, as a presentation does. Its ink is the
// backdrop's (`scheme`), so it reads on the backdrop as the navbar's does on the navbar; its hover and open fills are a
// wash of that ink (`globals.css`), which reads on any backdrop. The only part of the frame that redraws as it comes and
// goes. The name is the navbar's, in the foreground; its controls the navbar's, in the foreground too (`globals.css`:
// with no surface under them the muted ink was too faint).
function PreviewBar({ name, controls, idle, scheme }) {
  const shown = usePreviewShown(idle);
  const reach = shown ? "pointer-events-auto" : "pointer-events-none";
  return <div data-preview-bar="" data-state={shown ? "visible" : "hidden"} {...idle?.hold("bar")}
    data-scheme={scheme ?? undefined}
    className={cn(NAVBAR_ROW_CLASS, "pointer-events-none absolute inset-x-0 top-0 z-30 justify-between border-transparent bg-transparent text-foreground", scheme, PREVIEW_FADE_CLASS,
      shown ? "opacity-100" : "opacity-0")}>
    <span data-preview-name="" className={cn("min-w-0 truncate px-1 text-sm text-foreground", reach)}>{name}</span>
    {/* Its controls stand where the navbar's view buttons stood (`NavbarViewControls.jsx`): 4px apart, so Preview
        settings' cube is where Display's was. */}
    {controls ? <div data-preview-controls="" className={cn(NAVBAR_CONTROLS_CLASS, reach)}>{controls}</div> : null}
  </div>;
}
