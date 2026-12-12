import { Heart, Info, Languages, Monitor, Moon, Palette, RefreshCw, Shield, Sun } from "lucide-react";
import { VIEWPORT_BACKGROUNDS } from "@cad/core/lib/viewportTheme.js";
import { LOCALES } from "@cad/ui/i18n";

import { NAVIGATION_GIZMOS, normalizeNavigationGizmo } from "@cad/core/lib/navigationGizmo.js";

// What Settings shows (`SettingsDialog.jsx`), as data: its sections, in groups a hairline parts in its list, each a
// name, a glyph and its rows, under sub-headings where a section has more than one kind of row. A row is a label, one
// muted sentence that says what it does, and ONE control: a switch, a segmented control (two to four choices), a
// dropdown, a link out or a button that opens a dialog of its own (Send feedback's). Only what is the person's goes
// here, the same in every file: a file's own settings stay in its view (the display column). A row is there only where the host keeps that setting (an absent one is no row), and a section with no
// row is left out.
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
 *   | { kind: "dialog", label: string, open: boolean, onClick(): void }} SettingControl
 * @typedef {{ id: string, label: string, description?: string, control: SettingControl | null }} SettingRow
 * @typedef {{ heading?: string, rows: SettingRow[] }} SettingGroup
 * @typedef {{ id: string, label: string, Icon: any, groups: SettingGroup[] }} SettingSection
 */

/**
 * Settings' sections, in their list's groups: what the person sees (Appearance, Language), what leaves the computer and
 * what the navbar offers (Privacy, Community), then cad's own (Updates, About). `menu` is what the file viewer hands
 * the navbar: `colorScheme` (the tab's theme), `display` (the person's Background, Navigation and Show grid),
 * `language`, `appSettings` (the host's switches, each in its `section`: Privacy unless it says Updates),
 * `community` (navbar visibility) and `links` (the host's About and community links).
 * `follow` opens a link the host's way (`useFollow`); `used` counts what a change counts (`usage/controls.js`);
 * `feedback`, where the host sends reports (`ViewerHost.feedback`), is About's Send feedback: whether its dialog is
 * open, and how to open it.
 * @returns {SettingSection[][]}
 */
export function settingsSections(menu, { t, follow = undefined, used = () => {}, feedback = null }) {
  const { colorScheme = null, display = null, language = null, appSettings = [], community = null, links = null } = menu ?? {};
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
  const switchRow = setting => ({ id: setting.id, label: setting.label, ...(setting.info ? { description: setting.info } : {}),
    control: { kind: "switch", value: setting.checked, disabled: setting.disabled === true, onChange: value => setting.onCheckedChange(value) } });
  const privacy = appSettings.filter(setting => (setting.section ?? "privacy") === "privacy").map(switchRow);
  const updates = appSettings.filter(setting => setting.section === "updates").map(switchRow);
  // Community: a switch for each of the navbar's buttons the host links to and keeps a choice of.
  const button = (id, label, description) => (links?.[id] && community?.[id] ? { id: `community-${id}`, label, description,
    control: { kind: "switch", value: community[id].value !== false, onChange: value => { used(`community_${id}`); community[id].onChange(value); } } } : null);
  const communityRows = [button("donate", t("settings.showDonate"), t("settings.showDonateInfo")),
    button("discord", t("settings.showDiscord"), t("settings.showDiscordInfo"))].filter(Boolean);
  const about = [
    links?.version ? { id: "version", label: t("settings.version"), description: `v${links.version}`,
      control: links.release ? { kind: "link", label: t("settings.releaseNotes"), href: links.release, onClick: follow } : null } : null,
    // Send feedback: the feedback dialog, over Settings, where the host sends reports; a press counted.
    feedback ? { id: "feedback", label: t("menu.feedback"), description: t("settings.feedbackInfo"),
      control: { kind: "dialog", label: t("settings.open"), open: feedback.open, onClick: () => { used("feedback"); feedback.onOpen(); } } } : null,
    links?.github ? { id: "github", label: "GitHub", description: t("settings.githubInfo"),
      control: { kind: "link", label: t("settings.open"), href: links.github, onClick: follow } } : null,
  ].filter(Boolean);
  const section = (id, label, Icon, groups) => ({ id, label, Icon, groups: groups.filter(group => group.rows.length) });
  return [
    [section("appearance", t("settings.appearance"), Palette, appearance), section("language", t("menu.language"), Languages, [{ rows: languageRows }])],
    [section("privacy", t("settings.privacy"), Shield, [{ rows: privacy }]), section("community", t("settings.community"), Heart, [{ rows: communityRows }])],
    [section("updates", t("settings.updates"), RefreshCw, [{ rows: updates }]), section("about", t("settings.about"), Info, [{ rows: about }])],
  ].map(group => group.filter(found => found.groups.length)).filter(group => group.length);
}

/** The words a search reads in a row: its label and its description, lower-cased. */
const wordsOf = row => `${row.label} ${row.description ?? ""}`.toLocaleLowerCase();

/**
 * The rows that hold `query` in their label or description (whole, case aside: no fuzzy matching), each section with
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
