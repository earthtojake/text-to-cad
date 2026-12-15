import { createContext, createElement, useContext, useEffect, useRef, useState } from 'react';

/**
 * Which of a CAD view's controls a person used: the host's telemetry (`ViewerHost.usage.controls`), so
 * the tools and settings that matter can be told from the ones nobody touches. Counted once, here, for
 * every host: the CAD app's views and the browser viewer send the same names, and the batch's process
 * tells them apart.
 *
 * What a report says is a name of `CONTROLS` and two whole numbers: how many times a person used it
 * since the last report, and for a control that stays on (`active`: the tool in hand, Preview) the
 * seconds it was on while the page was shown. Never a value typed, a setting's value (unless the value
 * is itself a name here: a render mode, an axis), a file's or a part's name, or when.
 *
 * Three ways to count, each a person's own act (never a renderer's, a host command's or an agent's):
 *
 *  - `used(name)`: a press — a menu item, a button, a tool's mode chosen.
 *  - `changed(name)`: a setting moved. A burst of changes, each under a second after the last (a slider
 *    dragged, a colour picked by dragging), is one change.
 *  - `active(name, on)`: a control that stays on. Each turn on is a use; its seconds run while it is on
 *    and the page is shown.
 *
 * The page reports at most every minute it has something to say, as it is hidden, and as the view goes;
 * the host's server adds the reports up into its own batch, and sends nothing without the person's yes.
 * The same names are the receiver's and cadgen's (`apps/api/src/events.mjs`, `cad/_telemetry/recorder.py`:
 * `CONTROLS`), which refuse any other.
 */
export const CONTROLS = Object.freeze(/** @type {const} */ ([
  // The tools on the strip, each one a mode that stays on (its seconds counted), and Preview; Explode
  // and Clip are popovers from their tiles, no mode, counted as used each time one opens (no seconds).
  // Draw is the one drawing tool since Pencil and Shapes became it: `draw` counts it, whichever of its
  // tools is in hand (each counted as chosen, `pencil_pen` ... `shapes_text`, unchanged); `pencil` and
  // `shapes`, the two tools it was, no view sends now, but older releases do.
  'select', 'pencil', 'shapes', 'measure', 'explode', 'clip', 'preview', 'draw',
  // Select's and Measure's filters, a press on each box of their Filter (`selectFilter.js`'s `filterControl`:
  // All, then each kind and extra of every file's); Group faces and Group edges, settings of Select's menu
  // once: no view sends them now, but older releases do.
  'select_filter_all', 'select_filter_parts', 'select_filter_faces', 'select_filter_edges', 'select_filter_position',
  'select_filter_links', 'select_group_faces', 'select_group_edges',
  'select_filter_annotations', 'select_filter_measurements', 'select_filter_texts', 'select_filter_tracks', 'select_filter_vias',
  'select_filter_pads', 'select_filter_graphics', 'select_filter_zones', 'select_filter_rule_areas', 'select_filter_dimensions',
  'select_filter_locked', 'select_filter_symbols', 'select_filter_pins', 'select_filter_wires', 'select_filter_labels',
  'select_filter_sheets', 'select_filter_other',
  'measure_filter_all', 'measure_filter_vertices', 'measure_filter_edges', 'measure_filter_faces',
  'measure_taken', 'measure_delete', 'measure_clear',
  // Pencil's and Shapes' tools, and what is done to their ink. Fill (`annotate_fill`), gone from the picked ink's bar:
  // no view sends it now, but older releases do.
  'pencil_pen', 'pencil_highlighter', 'pencil_eraser',
  'shapes_rectangle', 'shapes_line', 'shapes_arrow', 'shapes_ellipse', 'shapes_text',
  'annotate_mark', 'annotate_color', 'annotate_stroke_width', 'annotate_on_surface', 'annotate_on_plane',
  'annotate_restyle', 'annotate_fill', 'annotate_delete', 'annotate_clear', 'annotate_copy', 'undo', 'redo',
  // Explode's and Clip's controls.
  'explode_amount', 'explode_reset', 'clip_amount', 'clip_axis_x', 'clip_axis_y', 'clip_axis_z', 'clip_part_colors',
  'clip_reverse', 'clip_reset',
  // Display and Projection.
  'display_solid', 'display_shaded', 'display_parts', 'display_xray', 'display_hidden_line', 'display_wireframe',
  'display_grid', 'projection_orthographic', 'projection_perspective',
  // The viewport's Background (Settings'), and Home, the View menu's Reset view until a Display card replaced the menu:
  // no view sends it now, but older releases do.
  'viewport_background_light', 'viewport_background_dark', 'viewport_background_theme', 'view_home',
  // Preview's settings.
  'preview_settings', 'preview_orbit', 'preview_orbit_speed', 'preview_parts_color_mode', 'preview_parts_colors',
  'preview_parts_color', 'preview_lighting_quality', 'preview_lighting_exposure', 'preview_lighting_rotation',
  'preview_lighting_size', 'preview_lighting_fill', 'preview_background_color', 'preview_background_opacity',
  'preview_floor_enabled', 'preview_floor_color', 'preview_floor_opacity', 'preview_floor_placement',
  'preview_floor_finish', 'preview_reset',
  // A model's routines (the playbar, in the tools view and Preview), and its Position.
  'animation_play', 'animation_clip', 'animation_speed', 'animation_loop',
  // Autoplay, gone: kept so the page, cad and the receiver stay one list (released clients still send it).
  'animation_autoplay', 'animation_release',
  'position_joint', 'position_preset', 'position_reset', 'position_knob',
  // A model's Params tab: on screen (a control that stays on, its seconds counted), a preview of other values built,
  // and the values chosen sent to the agent in a prompt.
  'parameters_tab', 'parameters_preview', 'parameters_prompt',
  // The floating sidebar's sections: no view sends them now, but older releases do, and the three
  // lists are one vocabulary. Then the trees.
  'sidebar_tree', 'sidebar_position', 'sidebar_animation', 'sidebar_layers', 'sidebar_sdf',
  'tree_filter', 'tree_visibility', 'layer_visibility',
  // A part's menu, over the model or in its tree; Select tangent faces and edges, items of the view's menu
  // once: no view sends them now, but older releases do.
  'menu_copy_reference', 'menu_select', 'menu_isolate', 'menu_exit_all_isolates', 'menu_hide_others', 'menu_show_all',
  'menu_hide', 'menu_reveal', 'menu_expand', 'menu_collapse', 'menu_expand_all', 'menu_collapse_all', 'menu_zoom_fit',
  'menu_zoom_selection',
  'menu_select_tangent_faces', 'menu_select_tangent_edges',
  // Select's bar over picked parts, and the row of what is hidden or isolated under the strip.
  'selection_bar_isolate', 'selection_bar_hide', 'hidden_undo', 'hidden_show_all', 'hidden_exit_isolate',
  // The view itself: a double-click's Look at and isolate, the view cube, F's fit.
  'look_at', 'isolate', 'view_cube', 'view_cube_drag', 'fit',
  // Quick Edit's Copy, Queue and Send.
  'quick_edit_copy', 'quick_edit_queue', 'quick_edit_send',
  // Quick Edit's bar coming, and put away by its X: whether it is in the way. Then a board's Side (Display's, and ⇧F);
  // `board_dimension`, its 2D/3D Mode, gone with the board's 3D view: no view sends it now, but older releases do.
  'quick_edit_shown', 'quick_edit_dismissed', 'board_side', 'board_dimension',
  // The navbar, its file menu (Open in new tab, a standalone document's Import its folder as a project, a shared
  // document's Download files, Previous and Next in project, which [ and ] count too), the project's name before the
  // document's, the logo (`home`: the way home) and Settings' rows (Theme, Language, About's Send feedback). The name
  // menu's Models and Files (the explorer), gone since projects replaced them (`models` ... `explorer_filter`): no
  // view sends them now, but older releases do. Then the search of every document: opened, a document picked from
  // it, and one opened beside the view.
  'navbar_back', 'navbar_forward', 'models', 'models_open', 'models_filter',
  'explorer', 'explorer_filter', 'file_copy_path', 'file_copy_link', 'file_reveal', 'file_open_app', 'home',
  'file_import_folder', 'file_open_beside', 'file_download_files', 'project_crumb', 'project_previous', 'project_next',
  'search_open', 'search_pick', 'search_new_tab',
  'theme_system', 'theme_light', 'theme_dark', 'language', 'feedback',
  // Settings opened (the cog, or the logo where the host has no home), and the navbar's Donate and Discord: a press on
  // one, and either of Settings' Community switches turned (on or off: the name, never the value).
  'settings', 'donate', 'discord', 'community_donate', 'community_discord',
  // Export, by the format its file is written as, a model's own `.xbf` taken as it is `export_original`. A flat
  // document's DXF and a KiCad file's own (`export_dxf`, `export_gerbers` to `export_pdf`): no view sends them now,
  // but older releases do.
  'export_step', 'export_stl', 'export_threemf', 'export_glb', 'export_dxf', 'export_xbf', 'export_original',
  'export_gerbers', 'export_drill', 'export_pos', 'export_bom', 'export_odb', 'export_ipc', 'export_pdf',
  // The home: `home_pick` is Import's File (its Open,
  // before), `home_import_folder` its Folder (where one chooser takes either, a Mac's, by what was chosen in it; a
  // cancel counts neither); `home_pin` and `home_unpin` a card's Star and Unstar (the words they
  // shipped with); `home_delete` a document's Delete, as it is pressed, and `home_delete_cancel` its dialog put away
  // (an older release counted a card's Remove from Recents by them); and a project's menu. No view sends
  // `home_kind_<kind>` (the kinds' tabs, gone: `home_kind_all` and the rest), `home_sort_kind`, or a long place's Show
  // more, `home_project_more`: older releases do.
  'home_search', 'home_kind_all', 'home_kind_models', 'home_kind_drawings', 'home_kind_boards', 'home_kind_schematics', 'home_kind_robots',
  'home_layout_grid', 'home_layout_list',
  'home_open', 'home_pick', 'home_copy_path', 'home_copy_link', 'home_reveal', 'home_pin', 'home_unpin', 'home_delete', 'home_delete_cancel',
  'home_import_folder', 'home_project_copy_path', 'home_project_reveal', 'home_project_remove', 'home_project_more',
  // The home's places (a row of its sidebar: pinned, peeking or a phone's sheet; Starred is `home_place_pinned`, and no
  // view sends `home_place_standalone`, the place that is gone), its Sort, a document's and a project's Open in new tab
  // (or Open in browser), and the way back to the document just left (its button, or Escape).
  'home_place_recents', 'home_place_pinned', 'home_place_standalone', 'home_place_project',
  'home_sort_activity', 'home_sort_name', 'home_sort_kind', 'home_sort_viewed', 'home_sort_edited', 'home_open_new_tab', 'home_project_open_new_tab', 'home_back',
]));

/**
 * @typedef {(typeof CONTROLS)[number]} Control
 * @typedef {{ control: Control, count: number, seconds: number }} ControlCount  One control in a report: a name of
 *   `CONTROLS`, its uses since the last report, and its whole seconds on.
 * @typedef {object} ControlUsage
 * @property {(control: string) => void} used  A press: a menu item, a button, a mode chosen.
 * @property {(control: string) => void} changed  A setting moved: a burst of moves under `BURST_MS` apart is one.
 * @property {(control: string, on: boolean, options?: { counted?: boolean }) => void} active  A control that stays
 *   on, turned on (a use, unless `counted` is false) or off; its seconds run while it is on.
 */

/** @type {ReadonlySet<string>} */
const KNOWN = new Set(CONTROLS);
/** A report at most this often while the page has something to say. */
export const REPORT_MS = 60_000;
/** Moves of one setting this close together are one change. */
export const BURST_MS = 1_000;

/**
 * The counter. It starts nothing until it counts something; `stop` reports what it holds and ends its
 * timer and its listeners, and counting again starts them again.
 *
 * @param {{ report(counts: ControlCount[]): void, now?: () => number, interval?: number,
 *   page?: { document: Document, window: Window } | null }} options  `page`: the page it counts in, for its
 *   visibility and its timer; absent (no page), it reports only when asked.
 */
export function createControlUsage({ report, now = () => Date.now(), interval = REPORT_MS,
  page = typeof window === 'undefined' ? null : { document, window } }) {
  /** @type {Map<Control, { count: number, ms: number }>} */
  const counts = new Map();
  /** @type {Map<Control, number | null>} a control that is on -> since when (null: the page is hidden) */
  const on = new Map();
  /** @type {Map<Control, number>} */
  const lastChange = new Map();
  /** @type {number | null} */
  let timer = null;
  /** @type {(name: string) => name is Control} */
  const known = name => KNOWN.has(name);
  const shown = () => !page || page.document.visibilityState !== 'hidden';
  /** @param {Control} name */
  const entry = name => {
    let found = counts.get(name);
    if (!found) counts.set(name, found = { count: 0, ms: 0 });
    return found;
  };
  // The time each control that is on has been on since it was last added up, added up now.
  /** @param {number} at */
  const accrue = at => {
    for (const [name, since] of on) {
      if (since === null) continue;
      entry(name).ms += Math.max(0, at - since);
      on.set(name, at);
    }
  };
  /** Report what was counted since the last report: whole seconds, the rest kept for the next. */
  const flush = () => {
    accrue(now());
    /** @type {ControlCount[]} */
    const sending = [];
    for (const [control, found] of counts) {
      const seconds = Math.floor(found.ms / 1000);
      if (!found.count && !seconds) continue;
      sending.push({ control, count: found.count, seconds });
      found.count = 0;
      found.ms -= seconds * 1000;
    }
    for (const [control, found] of counts) if (!found.count && !found.ms && !on.has(control)) counts.delete(control);
    if (!sending.length) return;
    try { report(sending); } catch { /* counting never fails what was counted */ }
  };
  // Hidden, a control that is on stops running, and what is held is reported (the page may not come back).
  const visibility = () => {
    const at = now();
    if (shown()) { for (const name of on.keys()) on.set(name, at); return; }
    accrue(at);
    for (const name of on.keys()) on.set(name, null);
    flush();
  };
  const start = () => {
    if (timer !== null || !page) return;
    timer = page.window.setInterval(flush, interval);
    page.document.addEventListener('visibilitychange', visibility);
    page.window.addEventListener('pagehide', flush);
  };
  const usage = {
    /** @param {string} name */
    used(name) {
      if (!known(name)) return;
      entry(name).count += 1;
      start();
    },
    /** @param {string} name */
    changed(name) {
      if (!known(name)) return;
      const at = now();
      const last = lastChange.get(name);
      lastChange.set(name, at);
      if (last === undefined || at - last >= BURST_MS) usage.used(name);
    },
    /** @param {string} name @param {boolean} turnedOn @param {{ counted?: boolean }} [options] */
    active(name, turnedOn, { counted = true } = {}) {
      if (!known(name)) return;
      if (turnedOn) {
        if (on.has(name)) return;
        on.set(name, shown() ? now() : null);
        if (counted) entry(name).count += 1;
        start();
        return;
      }
      if (!on.has(name)) return;
      const since = on.get(name);
      if (typeof since === 'number') entry(name).ms += Math.max(0, now() - since);
      on.delete(name);
    },
    flush,
    /** Report what it holds and stop: no timer and no listener until it counts again. A control on stays on. */
    stop() {
      flush();
      if (timer === null || !page) return;
      page.window.clearInterval(timer);
      timer = null;
      page.document.removeEventListener('visibilitychange', visibility);
      page.window.removeEventListener('pagehide', flush);
    },
  };
  return usage;
}

/** @type {ControlUsage} */
const NOTHING = Object.freeze({ used() {}, changed() {}, active() {} });
const ControlUsageContext = createContext(NOTHING);

/** The view's counter: one that counts nothing outside a host that counts (a picture drawn out of sight, a test). */
/** @returns {ControlUsage} */
export function useControlUsage() {
  return useContext(ControlUsageContext);
}

/**
 * Counts what a person does in the views under it, for `report` (the host's `usage.controls`); with none,
 * nothing is counted. One counter for as long as it is mounted, whatever `report` the host hands it next.
 *
 * @param {{ report?: ((counts: ControlCount[]) => void) | null, children?: import('react').ReactNode }} props
 */
export function ControlUsageProvider({ report, children }) {
  const latest = useRef(report);
  latest.current = report;
  const [usage] = useState(() => createControlUsage({ report: counts => latest.current?.(counts) }));
  useEffect(() => () => usage.stop(), [usage]);
  return createElement(ControlUsageContext.Provider, { value: report ? usage : NOTHING }, children);
}

/**
 * The tool in hand, by its mode id (null: none, as in Preview), on while it is: a use each time a person
 * takes up another, and its seconds while it is up. The tool a view opens with is not the person's choice,
 * and neither is the tool coming back as Preview closes: a use only when it differs from the last one on.
 *
 * @param {string | null} mode
 */
export function useToolControl(mode) {
  const name = mode || null;
  const usage = useControlUsage();
  /** @type {import('react').MutableRefObject<string | null>} */
  const last = useRef(null);
  useEffect(() => {
    if (!name) return undefined;
    usage.active(name, true, { counted: last.current !== null && last.current !== name });
    last.current = name;
    return () => usage.active(name, false);
  }, [usage, name]);
}
