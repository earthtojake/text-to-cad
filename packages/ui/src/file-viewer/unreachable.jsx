import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { isEngineUnreachable } from "@cad/core/client";
import { useI18n } from "../i18n/index.js";

// What the page says when a person asks for something only its backend does (Reveal, Open in, Copy link, a setting
// kept, another document opened) and nothing answers there: one plain line beside the control they used, at that
// moment, and nothing else -- no notice over the page, no toast, and the action is not tried again. One line at a
// time: a second failure replaces the first. It goes at the person's next press or key, or after `SHOWN_MS`.
//
// Where it was said is a page's one store, so a failure caught anywhere (the file viewer's actions, the shell's
// settings) says it without a port of its own; `UnreachableLine` draws it, once per page (`CadViewer`).

/** How long the line stays when nothing else is pressed. */
export const UNREACHABLE_SHOWN_MS = 6000;
/** The room between the line and its control, as a hint's (`TooltipHint`'s `sideOffset`). */
const OFFSET = 6;
const MARGIN = 8;

let said = 0;
const listeners = new Set();
const snapshot = () => said;
const subscribe = listener => { listeners.add(listener); return () => listeners.delete(listener); };

/**
 * Says, beside the control last used, that what it asked for needs the backend, where `error` is a backend that did
 * not answer (`isEngineUnreachable`); true where it said so, false for any other failure, which is its caller's.
 */
export function sayUnreachable(error) {
  if (!isEngineUnreachable(error)) return false;
  said += 1;
  for (const listener of [...listeners]) listener();
  return true;
}

// The control a person last pressed or typed in, which the line stands beside, taken as they press it: a menu's item
// goes with its menu, so it is the button that opened the menu (its outermost menu's, for a submenu's item). Where that
// control has gone since (a list's option, closed), the element focus went back to (the list's own button).
const CONTROL = "button, a[href], input, select, textarea, [role=menuitem], [role=menuitemradio], [role=menuitemcheckbox], [role=option], [role=switch], [tabindex]";
function controlOf(element, page) {
  let control = element instanceof Element ? element.closest(CONTROL) ?? element : null;
  for (let menu = control?.closest("[role=menu]"); menu?.id; menu = control?.closest("[role=menu]")) {
    const trigger = page.querySelector(`[aria-controls="${globalThis.CSS?.escape ? CSS.escape(menu.id) : menu.id}"]`);
    if (!trigger || trigger === control) break;
    control = trigger;
  }
  return control;
}
function anchorOf(used, page) {
  if (used?.isConnected) return used;
  const focused = page.activeElement;
  return focused && focused !== page.body && focused.isConnected ? controlOf(focused, page) : null;
}

/** Where the line stands: under its control, centred on it, kept on screen; above it where there is no room below. */
function placeOf(anchor, line, view) {
  const box = anchor.getBoundingClientRect();
  const width = line?.offsetWidth ?? 0, height = line?.offsetHeight ?? 0;
  const left = Math.min(Math.max(MARGIN, box.left + box.width / 2 - width / 2), Math.max(MARGIN, view.innerWidth - width - MARGIN));
  const below = box.bottom + OFFSET;
  const top = below + height + MARGIN > view.innerHeight ? Math.max(MARGIN, box.top - OFFSET - height) : below;
  return { left, top };
}

/**
 * The line itself: `text-tiny` on the popover surface with a border, as a hint is ([Tooltips](../../docs/design-system.md#tooltips)),
 * portalled at the page's end over everything, and taking no pointer. Said politely to assistive technology.
 */
export function UnreachableLine() {
  const { t } = useI18n();
  const count = useSyncExternalStore(subscribe, snapshot, snapshot);
  const [shown, setShown] = useState(null);
  const pressed = useRef(null);
  const line = useRef(null);
  const [place, setPlace] = useState(null);
  const seen = useRef(count);
  useEffect(() => {
    const page = globalThis.document;
    if (!page) return undefined;
    // A press or a key puts the line away; and the control pressed is where the next line stands.
    const press = event => { pressed.current = controlOf(event.target, page); setShown(null); };
    const key = event => { pressed.current = controlOf(event.target, page); setShown(null); };
    page.addEventListener("pointerdown", press, true);
    page.addEventListener("keydown", key, true);
    return () => { page.removeEventListener("pointerdown", press, true); page.removeEventListener("keydown", key, true); };
  }, []);
  useEffect(() => {
    if (count === seen.current) return undefined;
    seen.current = count;
    const page = globalThis.document;
    setShown({ at: count, anchor: page ? anchorOf(pressed.current, page) : null });
    return undefined;
  }, [count]);
  useEffect(() => {
    if (!shown) return undefined;
    const timer = setTimeout(() => setShown(current => (current === shown ? null : current)), UNREACHABLE_SHOWN_MS);
    return () => clearTimeout(timer);
  }, [shown]);
  useLayoutEffect(() => {
    if (!shown) { setPlace(null); return; }
    const view = globalThis.window;
    // No control to stand beside (one gone since): under the top of the page, centred.
    setPlace(shown.anchor?.isConnected ? placeOf(shown.anchor, line.current, view)
      : { left: Math.max(MARGIN, view.innerWidth / 2 - (line.current?.offsetWidth ?? 0) / 2), top: 56 });
  }, [shown]);
  if (!shown || !globalThis.document) return null;
  return createPortal(<div ref={line} role="status" data-unreachable-line="" style={place ?? { left: 0, top: 0, visibility: "hidden" }}
    className="pointer-events-none fixed z-50 w-fit max-w-64 rounded-md border border-border bg-popover px-3 py-1.5 text-tiny leading-(--cad-leading-tiny) text-balance text-popover-foreground shadow-lg shadow-black/10">
    {t("live.needed")}
  </div>, globalThis.document.body);
}
