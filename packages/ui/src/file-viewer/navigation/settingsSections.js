import { Bot, CircleHelp, Heart, Info, Languages, Monitor, Moon, Palette, Shield, Sun } from "lucide-react";
import { VIEWPORT_BACKGROUNDS } from "@cad/core/lib/viewportTheme.js";
import { LOCALES } from "@cad/ui/i18n";

import { NAVIGATION_GIZMOS, normalizeNavigationGizmo } from "@cad/core/lib/navigationGizmo.js";
import { DRAWING_SHORTCUTS, PROJECTION_SHORTCUT, TOOL_SHORTCUTS, pageShortcuts, undoShortcuts, zoomShortcuts } from "../../lib/shortcuts.js";

// What Settings shows (`SettingsDialog.jsx`), as data: its sections, in groups a hairline parts in its list, each a
// name, a glyph and its rows, under sub-headings where a section has more than one kind of row. A row is a label, one
// muted sentence that says what it does, and ONE control: a switch, a segmented control (two to four choices), a
// dropdown, a link out or a button that opens a dialog of its own (Send feedback's). Only what is the person's goes
// here, the same in every file: a file's own settings stay in its view (the display column). A row is there only where the host keeps that setting (an absent one is no row), and a section with no
// row is left out. Help is the one section of rows that set nothing: each says a control of the viewer and shows its
// key or its gesture where a setting's control would be, the key read from what binds it.
//
// Importing this module has no environmental effects.

/** The language row's "no choice": the context decides. */
export const AUTOMATIC = "automatic";
// The three colour schemes' glyphs, the theme's and the Background's alike: the screen, the sun and the moon.
const SCHEME_ICONS = Object.freeze({ system: Monitor, light: Sun, dark: Moon });

/**
 * @typedef {{ kind: "switch", value: boolean, disabled?: boolean, onChange(value: boolean): void }
 *   | { kind: "segmented", value: string, options: { value: string, label: string, Icon?: any }[], onChange(value: string): void }
 *   | { kind: "select", value: string, options: { value: string, label: string, lang?: string }[], onChange(value: string): void }
 *   | { kind: "link", label: string, href: string, onClick?(event: any): void }
 *   | { kind: "dialog", label: string, open: boolean, onClick(): void }
 *   | { kind: "text", value: string, inputType?: "text" | "password" | "number", onCommit(value: string): void }
 *   | { kind: "action", label: string, testingLabel: string, successLabel: string, failureLabel: string, onClick(): Promise<unknown> }
 *   | { kind: "keys", keys: string[] }} SettingControl
 * @typedef {{ id: string, label: string, description?: string, control: SettingControl | null }} SettingRow
 * @typedef {{ heading?: string, rows: SettingRow[] }} SettingGroup
 * @typedef {{ id: string, label: string, Icon: any, groups: SettingGroup[] }} SettingSection
 */

/**
 * Settings' sections, in their list's groups: what the person sees (Appearance, Language), what leaves the computer and
 * what the navbar offers (Privacy, Community), then About. `menu` is what the file viewer hands the navbar:
 * `colorScheme` (the tab's theme), `display` (the person's Background, Navigation and Show grid), `language`,
 * `appSettings` (Telemetry), `community` (navbar visibility) and `links` (the host's About and community links).
 * `studio` (the host's LLM config, `load`/`save`) adds the Studio section, loaded into `studioConfig` by the
 * dialog; absent, there is no such section. Text rows save on blur or Enter (`onCommit`), merging one field
 * into the loaded config — the backend requires baseURL and model on every PUT — and never send an API key
 * unless one was typed, so a blank key preserves the stored one.
 * `follow` opens a link the host's way (`useFollow`); `used` counts what a change counts (`usage/controls.js`);
 * `feedback`, where the host sends reports (`ViewerHost.feedback`), is About's Send feedback: whether its dialog is
 * open, and how to open it. `mobile`: a phone, whose Help says its gestures and no key.
 * @returns {SettingSection[][]}
 */
export function settingsSections(menu, { t, follow = undefined, used = () => {}, feedback = null, mobile = false, studioConfig = null, onStudioConfigChange = () => {} }) {
  const { colorScheme = null, display = null, language = null, appSettings = [], community = null, links = null, platform = "", studio = null } = menu ?? {};
  const schemes = word => VIEWPORT_BACKGROUNDS.map(value => ({ value, label: value === "system" ? t("appearance.system") : t(`${word}.${value}`), Icon: SCHEME_ICONS[value] }));
  const appearance = [
    { heading: t("settings.interface"), rows: colorScheme ? [{ id: "theme", label: t("menu.theme"), description: t("settings.themeInfo"),
      control: { kind: "segmented", value: colorScheme.preference, options: schemes("appearance"),
        onChange: value => { used(`theme_${value}`); colorScheme.onPreferenceChange(value); } } }] : [] },
    { heading: t("settings.modelView"), rows: [
      display?.background ? { id: "background", label: t("display.background"), description: t("settings.backgroundInfo"),
        control: { kind: "segmented", value: display.background.value, options: schemes("display.background"),
          onChange: value => { used(value === "system" ? "viewport_background_theme" : `viewport_background_${value}`); display.background.onChange(value); } } } : null,
      display?.navigation ? { id: "navigation", label: t("display.navigation"), description: t("settings.navigationInfo"),
        control: { kind: "segmented", value: normalizeNavigationGizmo(display.navigation.value),
          // In words: the corner's own glyphs are the renderers', which the file viewer never loads up front.
          options: NAVIGATION_GIZMOS.map(gizmo => ({ value: gizmo, label: t(gizmo === "cube" ? "viewCube.label" : "display.navigation.axes") })),
          onChange: value => display.navigation.onChange(value) } } : null,
      display?.grid ? { id: "grid", label: t("display.showGrid"), description: t("settings.gridInfo"),
        control: { kind: "switch", value: display.grid.value === true, onChange: value => { used("display_grid"); display.grid.onChange(value); } } } : null,
    ].filter(Boolean) },
  ];
  const languageRows = language ? [{ id: "language", label: t("menu.language"), description: t("settings.languageInfo"),
    control: { kind: "select", value: language.choice ?? AUTOMATIC,
      options: [{ value: AUTOMATIC, label: t("menu.languageAutomatic", { language: t(`language.${language.inferred}`) }) },
        ...LOCALES.map(id => ({ value: id, label: t(`language.${id}`), lang: id }))],
      onChange: value => { used("language"); language.onChoiceChange(value === AUTOMATIC ? null : value); } } }] : [];
  const privacy = appSettings.map(setting => ({ id: setting.id, label: setting.label, ...(setting.info ? { description: setting.info } : {}),
    control: { kind: "switch", value: setting.checked, disabled: setting.disabled === true, onChange: value => setting.onCheckedChange(value) } }));
  // Community: a switch for each of the navbar's buttons the host links to and keeps a choice of.
  const button = (id, label, description) => (links?.[id] && community?.[id] ? { id: `community-${id}`, label, description,
    control: { kind: "switch", value: community[id].value !== false, onChange: value => { used(`community_${id}`); community[id].onChange(value); } } } : null);
  const communityRows = [button("donate", t("settings.showDonate"), t("settings.showDonateInfo")),
    button("discord", t("settings.showDiscord"), t("settings.showDiscordInfo"))].filter(Boolean);
  const handle = String(links?.x || "").replace(/\/+$/, "").split("/").pop();
  const about = [
    links?.version ? { id: "version", label: t("settings.version"), description: `v${links.version}`,
      control: links.release ? { kind: "link", label: t("settings.releaseNotes"), href: links.release, onClick: follow } : null } : null,
    // Send feedback: the feedback dialog, over Settings, where the host sends reports; a press counted.
    feedback ? { id: "feedback", label: t("menu.feedback"), description: t("settings.feedbackInfo"),
      control: { kind: "dialog", label: t("settings.open"), open: feedback.open, onClick: () => { used("feedback"); feedback.onOpen(); } } } : null,
    links?.github ? { id: "github", label: "GitHub", description: t("settings.githubInfo"),
      control: { kind: "link", label: t("settings.open"), href: links.github, onClick: follow } } : null,
    links?.x && handle ? { id: "made-by", label: t("menu.madeBy", { handle }), description: t("settings.madeByInfo"),
      control: { kind: "link", label: t("settings.open"), href: links.x, onClick: follow } } : null,
  ].filter(Boolean);
  const studioRows = studio && studioConfig ? (() => {
    const current = { baseURL: String(studioConfig.baseURL ?? ""), model: String(studioConfig.model ?? "") };
    if (studioConfig.temperature != null) current.temperature = studioConfig.temperature;
    if (studioConfig.maxTokens != null) current.maxTokens = studioConfig.maxTokens;
    const commit = (field, raw) => {
      if (!studio.save) return;
      let payload = { ...current };
      if (field === "apiKey") {
        if (!raw.trim()) return;  // blank keeps the stored key: it is never sent
        payload.apiKey = raw.trim();
      } else if (field === "temperature") {
        const value = Number(raw); if (raw.trim() === "" || Number.isNaN(value)) return; payload.temperature = value;
      } else if (field === "maxTokens") {
        const value = Number(raw); if (raw.trim() === "" || !Number.isInteger(value)) return; payload.maxTokens = value;
      } else {
        if (!raw.trim()) return; payload[field] = raw.trim();
      }
      if (!payload.baseURL || !payload.model) return;
      void studio.save(payload).then(() => studio.load ? studio.load().then(onStudioConfigChange).catch(() => {})
        : onStudioConfigChange({ ...studioConfig, ...payload })).catch(() => {});
    };
    const text = (id, label, description, value, inputType, field, optional = false) =>
      ({ id, label, description: optional ? `${description} ${t("studio.optional")}` : description,
         control: { kind: "text", value, ...(inputType ? { inputType } : {}), onCommit: raw => commit(field, raw) } });
    const rows = [
      text("studio-base-url", t("studio.baseUrl"), t("studio.baseUrlInfo"), current.baseURL, undefined, "baseURL"),
      text("studio-model", t("studio.model"), t("studio.modelInfo"), current.model, undefined, "model"),
      text("studio-api-key", t("studio.apiKey"), `${t("studio.apiKeyInfo")} ${t(studioConfig.hasApiKey ? "studio.apiKeySet" : "studio.apiKeyUnset")}`,
        "", "password", "apiKey", true),
      text("studio-temperature", t("studio.temperature"), t("studio.temperatureInfo"),
        studioConfig.temperature == null ? "" : String(studioConfig.temperature), "number", "temperature", true),
      text("studio-max-tokens", t("studio.maxTokens"), t("studio.maxTokensInfo"),
        studioConfig.maxTokens == null ? "" : String(studioConfig.maxTokens), "number", "maxTokens", true),
    ];
    if (studio.test) rows.push({ id: "studio-test", label: t("studio.test"), description: t("studio.testInfo"),
      control: { kind: "action", label: t("studio.test"), testingLabel: t("studio.testing"),
        successLabel: t("studio.testOk"), failureLabel: t("studio.testFailed"), onClick: () => studio.test() } });
    return rows;
  })() : [];
  const section = (id, label, Icon, groups) => ({ id, label, Icon, groups: groups.filter(group => group.rows.length) });
  return [
    [section("appearance", t("settings.appearance"), Palette, appearance), section("language", t("menu.language"), Languages, [{ rows: languageRows }])],
    [section("privacy", t("settings.privacy"), Shield, [{ rows: privacy }]), section("community", t("settings.community"), Heart, [{ rows: communityRows }])],
    [section("studio", t("studio.title"), Bot, [{ rows: studioRows }]),
     section("help", t("settings.help"), CircleHelp, helpGroups({ t, links, follow, platform, mobile })), section("about", t("settings.about"), Info, [{ rows: about }])],
  ].map(group => group.filter(found => found.groups.length)).filter(group => group.length);
}

/**
 * Help's rows: the viewer's controls, each with its key or its gesture. The documentation first, where the host links
 * to it; then, at a mouse and a keyboard, the mouse, the tools' letters, the view's keys and the edit's, each read
 * from what binds it (`lib/shortcuts.js`) for the host's platform; on a phone, its gestures alone. The same
 * list over every file: a key does something only in a view that has what it is for.
 * @returns {SettingGroup[]}
 */
function helpGroups({ t, links, follow, platform, mobile }) {
  const row = (id, label, keys, description = "") => ({ id: `help-${id}`, label, ...(description ? { description } : {}), control: { kind: "keys", keys } });
  const docs = { rows: links?.docs ? [{ id: "help-docs", label: t("help.docs"), description: t("help.docsInfo"),
    control: { kind: "link", label: t("settings.open"), href: links.docs, onClick: follow } }] : [] };
  if (mobile) {
    return [docs, { heading: t("help.touch"), rows: [
      row("orbit", t("help.orbit"), [t("help.oneFinger")], t("help.orbitTouchInfo")),
      row("pan", t("help.panZoom"), [t("help.twoFingers")]),
      row("pick", t("tool.select"), [t("help.tap")], t("help.tapInfo")),
      row("menu", t("help.viewMenu"), [t("help.longPress")], t("help.viewMenuInfo")),
    ] }];
  }
  const zoom = zoomShortcuts(platform), undo = undoShortcuts(platform), page = pageShortcuts(platform);
  return [docs,
    { heading: t("help.mouse"), rows: [
      row("orbit", t("help.orbit"), [t("help.drag"), "← ↑ ↓ →"], t("help.orbitInfo")),
      row("pan", t("help.pan"), [t("help.rightDrag")]),
      row("zoom", t("zoom.label"), [t("help.scroll")], t("help.zoomInfo")),
      row("menu", t("help.viewMenu"), [t("help.rightClick")], t("help.viewMenuInfo")),
    ] },
    { heading: t("help.tools"), rows: [
      row("select", t("tool.select"), [TOOL_SHORTCUTS.select]),
      row("measure", t("tool.measure"), [TOOL_SHORTCUTS.measure]),
      ...Object.entries(DRAWING_SHORTCUTS).map(([tool, key]) => row(tool, t(`annotate.tool.${tool}`), [key])),
    ] },
    { heading: t("help.view"), rows: [
      row("fit", t("menu.zoomToFit"), [zoom.fit, "⇧1"]),
      row("selection", t("menu.zoomToSelection"), [zoom.selection]),
      row("actual", t("zoom.to100"), [zoom.actual]),
      row("zoom-in", t("zoom.in"), ["+", zoom.in]),
      row("zoom-out", t("zoom.out"), ["-", zoom.out]),
      row("projection", t("projection.label"), [PROJECTION_SHORTCUT], t("help.projectionInfo")),
      row("panel", t("help.panel"), [page.panel]),
      row("search", t("flatPanel.searchModel"), [page.search]),
      row("settings", t("menu.settings"), [page.settings]),
    ] },
    { heading: t("help.edit"), rows: [
      row("undo", t("annotate.undo"), [undo.undo]),
      row("redo", t("annotate.redo"), [undo.redo]),
      row("copy", t("alert.copy"), [page.copy], t("help.copyInfo")),
      row("delete", t("annotate.delete"), [page.remove], t("help.deleteInfo")),
    ] },
  ];
}

/** The words a search reads in a row: its label, its description and its keys, lower-cased. */
const wordsOf = row => `${row.label} ${row.description ?? ""} ${row.control?.kind === "keys" ? row.control.keys.join(" ") : ""}`.toLocaleLowerCase();

/**
 * The rows that hold `query` in their label, description or keys (whole, case aside: no fuzzy matching), each section with
 * what it keeps of them, in the list's order; a section that keeps none is left out. An empty query keeps nothing.
 * @param {SettingSection[][]} groups
 * @param {string} query
 * @returns {SettingSection[]}
 */
export function searchSettings(groups, query) {
  const words = query.trim().toLocaleLowerCase();
  if (!words) return [];
  return groups.flat().map(found => ({ ...found, groups: found.groups
    .map(group => ({ ...group, rows: group.rows.filter(row => wordsOf(row).includes(words)) }))
    .filter(group => group.rows.length) })).filter(found => found.groups.length);
}
