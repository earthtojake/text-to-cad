import { domToCanvas } from "modern-screenshot";
import { pathsAsNames, withoutPaths } from "./paths.js";

/**
 * A picture of the page as the person sees it, for a report: the viewer, its panels and any alert card, drawn by a page
 * rasteriser (`modern-screenshot`: it copies the page's elements with their computed styles into an SVG and draws that),
 * with the view's 3D picture put in from the renderer's own capture, since a rasteriser reads a WebGL canvas as blank.
 * The dialogs and what floats over the page (menus, hints) are left out, the feedback dialog with them, so a picture
 * taken with the dialog open is the page under it. Nothing leaves the page: no font is fetched (the viewer's are the
 * system's), and an image from another origin is drawn blank rather than asked for. Nor does a path of this machine: the
 * picture's copy of the page says what a report would (`withoutPaths`), the page itself untouched.
 */

/** What a picture leaves out: every dialog and its overlay, and what floats over the page (menus, hints). */
export const LEFT_OUT = [
  '[data-slot="dialog-overlay"]', '[data-slot="dialog-content"]', '[data-slot="alert-dialog-overlay"]', '[data-slot="alert-dialog-content"]',
  "[data-radix-popper-content-wrapper]", '[role="tooltip"]',
].join(", ");
/** The longest a view's own capture is waited for before the page is drawn without it. */
const VIEW_WAIT_MS = 1500;

/**
 * A picture being taken: `taken` once the page has been read (what it shows from then on is not in it), `picture`
 * once it is drawn (a PNG), or refused where it could not be.
 */
export interface PageShot { taken: Promise<void>; picture: Promise<Blob> }

/**
 * Takes a picture of `root` (the page's body), as large as the window, at the screen's pixel ratio up to 2. `view` is the
 * view on screen's own capture where there is one (`ViewCaptureContext`): it is drawn where the view's canvas is (the
 * largest one marked `data-cad-view`).
 */
export function takePageShot({ root = document.body, view = null }: { root?: HTMLElement; view?: (() => Promise<Blob>) | null } = {}): PageShot {
  let read!: () => void;
  const taken = new Promise<void>(resolve => { read = resolve; });
  const picture = (async () => {
    const win = root.ownerDocument.defaultView ?? window;
    const canvas = view ? viewCanvas(root) : null;
    const drawn = canvas && view ? await dataUrl(view).catch(() => null) : null;
    // The view's canvas gives the renderer's picture while the page is read: the rasteriser asks it for its pixels.
    const own = canvas ? Object.getOwnPropertyDescriptor(canvas, "toDataURL") : undefined;
    if (canvas && drawn) Object.defineProperty(canvas, "toDataURL", { configurable: true, value: () => drawn });
    const restore = () => {
      if (!canvas || !drawn) return;
      if (own) Object.defineProperty(canvas, "toDataURL", own);
      else delete (canvas as { toDataURL?: unknown }).toDataURL;
    };
    try {
      const page = await domToCanvas(root, {
        width: win.innerWidth, height: win.innerHeight, scale: Math.min(2, win.devicePixelRatio || 1),
        backgroundColor: win.getComputedStyle(root).backgroundColor || null, font: false,
        filter: node => !(node instanceof win.Element && node.matches(LEFT_OUT)),
        fetchFn: async url => (sameOrigin(url, win) ? false : BLANK),
        onCloneNode: clone => { restore(); read(); withoutMachinePaths(clone); },
      });
      const blob = await new Promise<Blob | null>(resolve => page.toBlob(resolve, "image/png"));
      if (!blob) throw new Error("The page's picture could not be made");
      return blob;
    } finally {
      restore();
      read();
    }
  })();
  return { taken, picture };
}

// The attributes of the picture's copy of the page that may be drawn or name something.
const SAID = ["value", "title", "aria-label", "placeholder", "alt"];
const CARD = "[data-alert-file], [data-viewer-alert-card]";

/**
 * The picture's copy of the page (`clone`) with no path of this machine in it. An alert card (`data-alert-file`, the
 * file it is about) says what the bug report from it carries (`alertReport`): its file as its name, a home directory as
 * `~/`. Everywhere else, any path is written as its name (`pathsAsNames`).
 */
export function withoutMachinePaths(clone: Node) {
  if (clone.nodeType === Node.ELEMENT_NODE) (clone as Element).normalize();
  const walk = (node: Node, scrub: (text: string) => string, card: Element | null) => {
    if (node.nodeType === Node.TEXT_NODE) {
      const text = node as Text, said = scrub(text.data);
      if (said === text.data) return;
      text.data = said;
      // The copy holds each box at the height the page drew it: in a card, the shorter words take the height they need.
      for (let box = text.parentElement; card && box; box = box === card ? null : box.parentElement) {
        if (box instanceof HTMLElement) box.style.setProperty("height", "auto", "important");
      }
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    const element = node as Element;
    if (element.matches(CARD)) {
      scrub = withoutPaths(element.getAttribute("data-alert-file") ?? "").scrub;
      element.removeAttribute("data-alert-file");
      card = element;
    }
    for (const name of SAID) {
      const text = element.getAttribute(name);
      if (text) element.setAttribute(name, scrub(text));
    }
    for (const child of element.childNodes) walk(child, scrub, card);
  };
  walk(clone, pathsAsNames, null);
}

/** The view's canvas the page shows: the largest one marked as a view's, out of those laid out. */
function viewCanvas(root: HTMLElement) {
  let found: HTMLCanvasElement | null = null, area = 0;
  for (const canvas of root.querySelectorAll<HTMLCanvasElement>("canvas[data-cad-view]")) {
    const box = canvas.getBoundingClientRect();
    if (box.width * box.height > area) { found = canvas; area = box.width * box.height; }
  }
  return found;
}

/** The view's capture as a data URL, or refused where it does not come in `VIEW_WAIT_MS`. */
async function dataUrl(view: () => Promise<Blob>) {
  const blob = await Promise.race([view(), new Promise<never>((_, reject) => setTimeout(() => reject(new Error("The view's picture did not come")), VIEW_WAIT_MS))]);
  return await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

// A data or blob URL, or one of the page's own: read; any other is drawn as one clear pixel, never asked for.
const BLANK = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=";
function sameOrigin(url: string, win: Window) {
  if (/^(?:data|blob):/iu.test(url)) return true;
  try { return new URL(url, win.location.href).origin === win.location.origin; } catch { return false; }
}
