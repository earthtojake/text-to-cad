// The viewer's keys, as one table: a tool's letter, each drawing tool's, the projection's, the zoom's, Undo's and
// Redo's, and the page's own (Settings, the panel, Copy, Delete, the panel's search). What binds a key
// (`renderers/kit/tools/toolShortcuts.js`, `renderers/kit/shell/useViewerShortcuts.js`), the tooltip that shows it and
// Settings' Help (`file-viewer/navigation/settingsSections.js`) all read it here, so none of them can say another key.
// It is outside `renderers/` because the file viewer reads it before any renderer is loaded.
//
// Importing this module has no environmental effects.

/** A strip tool's key, by what it is. */
export const TOOL_SHORTCUTS = Object.freeze({ select: "V", measure: "M", fit: "F" });

/** The key that switches a 3D camera between Orthographic and Perspective (the display column's Projection), Blender's 5. */
export const PROJECTION_SHORTCUT = "5";

/** Each drawing tool's key: Pencil's and Shapes' variants. */
export const DRAWING_SHORTCUTS = Object.freeze({
  freedraw: "P", highlighter: "⇧P", eraser: "E",
  rectangle: "R", line: "L", arrow: "⇧L", ellipse: "O", text: "T",
});

/**
 * The zoom menu's keys, as Figma's shows them: Zoom in and out with ⌘ on a Mac (the host's
 * `environment.platform`) or Ctrl elsewhere — the plain + and - do the same — and ⇧0, F, ⇧2 (⇧1 fits too).
 */
export const zoomShortcuts = platform => (platform === "darwin"
  ? { in: "⌘+", out: "⌘-", actual: "⇧0", fit: TOOL_SHORTCUTS.fit, selection: "⇧2" }
  : { in: "Ctrl+=", out: "Ctrl+-", actual: "⇧0", fit: TOOL_SHORTCUTS.fit, selection: "⇧2" });

/**
 * Undo's and Redo's keys, as the viewer binds them (`kit/shell/useViewerShortcuts.js`) and a tooltip shows them: ⌘Z
 * and ⇧⌘Z on a Mac (the host's `environment.platform`), Ctrl+Z and Ctrl+Y elsewhere.
 */
export const undoShortcuts = platform => (platform === "darwin" ? { undo: "⌘Z", redo: "⇧⌘Z" } : { undo: "Ctrl+Z", redo: "Ctrl+Y" });

/**
 * The keys of what is not a view's: Settings (`file-viewer/navigation/SettingsButton.jsx` binds it), the panel
 * (`file-viewer/FileViewer.tsx`), Copy and Delete (`kit/shell/useViewerShortcuts.js`) and the panel's search, as a
 * tooltip and Settings' Help show them for the host's platform.
 */
export const pageShortcuts = platform => (platform === "darwin"
  ? { settings: "⌘,", panel: "⌘\\", copy: "⌘C", remove: "⌫", search: "/" }
  : { settings: "Ctrl+,", panel: "Ctrl+\\", copy: "Ctrl+C", remove: "Delete", search: "/" });
