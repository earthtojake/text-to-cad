import React from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { SettingsDialog } from '../../../dist/file-viewer/navigation/SettingsDialog.js';
import { searchSettings, settingsSections } from '../../../dist/file-viewer/navigation/settingsSections.js';
import { viewerLinks } from '../../../dist/file-viewer/navigation/links.js';
import { ViewerMobileContext } from '../../../dist/file-viewer/responsive.js';
import { ControlUsageProvider } from '../../../dist/usage/controls.js';

beforeEach(() => vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

// Everything a host can hand Settings: the theme, the person's view settings, the language, a switch of each section,
// and the links.
function everything() {
  const calls = { theme: vi.fn(), background: vi.fn(), navigation: vi.fn(), grid: vi.fn(), language: vi.fn(), telemetry: vi.fn(), sharing: vi.fn(), updates: vi.fn(), opened: [] as string[] };
  const menu = {
    colorScheme: { preference: 'system', onPreferenceChange: calls.theme },
    display: { background: { value: 'system', onChange: calls.background }, navigation: { value: 'axes', onChange: calls.navigation }, grid: { value: true, onChange: calls.grid } },
    language: { locale: 'en', inferred: 'en', choice: null, onChoiceChange: calls.language },
    appSettings: [
      { id: 'analytics', label: 'Telemetry', info: 'Anonymous counts of what is used.', checked: true, onCheckedChange: calls.telemetry },
      { id: 'sharing', section: 'privacy', label: 'Share by link', info: 'Lets your agent upload a model.', checked: true, onCheckedChange: calls.sharing },
      { id: 'autoUpdate', section: 'updates', label: 'Automatic updates', info: 'Install each new release.', checked: false, onCheckedChange: calls.updates },
    ],
    links: viewerLinks({ version: '0.7.15', github: 'https://github.com/earthtojake/text-to-cad', discord: 'https://discord.gg/x',
      open: async (url: string) => { calls.opened.push(url); } }),
    platform: 'darwin',
  };
  return { menu, calls };
}

function settings(menu: object, { outward = false, mobile = false, report = (_: unknown) => {} } = {}) {
  render(<ControlUsageProvider report={report}><ViewerMobileContext.Provider value={mobile}>
    <SettingsDialog {...menu} outward={outward} trigger={<button type="button">Open settings</button>} />
  </ViewerMobileContext.Provider></ControlUsageProvider>);
  return screen.getByRole('button', { name: 'Open settings' });
}
const dialog = () => screen.getByRole('dialog', { name: 'Settings' });
const tabs = () => within(dialog()).getAllByRole('tab');
const rowsShown = () => [...dialog().querySelectorAll('[data-setting]')].map(row => row.getAttribute('data-setting'));
const row = (id: string) => dialog().querySelector<HTMLElement>(`[data-setting="${id}"]`)!;

it('lists its sections in their groups, each with its glyph, the first shown; Appearance under two sub-headings; a section the host keeps nothing of is left out', async () => {
  const user = userEvent.setup({ skipHover: true });
  await user.click(settings(everything().menu));
  expect(tabs().map(tab => [tab.textContent, tab.getAttribute('aria-selected'), tab.querySelectorAll('svg').length]))
    .toEqual([['Appearance', 'true', 1], ['Language', 'false', 1], ['Privacy', 'false', 1], ['Updates', 'false', 1], ['About', 'false', 1]]);
  // Three groups in the list, a hairline before each but the first.
  const list = within(dialog()).getByRole('tablist', { name: 'Sections' });
  expect([...list.children].map(group => group.querySelectorAll('[role="tab"]').length)).toEqual([2, 2, 1]);
  // The pane: the section's name, its sub-headings and its rows, each a label, a muted sentence and one control.
  const pane = within(dialog()).getByRole('tabpanel', { name: 'Appearance' });
  expect([pane.querySelector('h2')!.textContent, [...pane.querySelectorAll('h3')].map(heading => heading.textContent), rowsShown()])
    .toEqual(['Appearance', ['Interface', 'Model view'], ['theme', 'background', 'navigation', 'grid']]);
  expect([...pane.querySelectorAll('[data-setting-control]')].map(control => control.getAttribute('data-setting-control'))).toEqual(['segmented', 'segmented', 'segmented', 'switch']);
  // No footer: nothing to apply; the header's X closes it, the focus back on what opened it.
  expect(within(dialog()).queryByRole('button', { name: /^(OK|Apply|Cancel|Save)$/ })).toBeNull();
  await user.click(within(dialog()).getByRole('button', { name: 'Close settings' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Open settings' }));
  cleanup();
  // A host that keeps only the theme: Appearance alone, no sub-heading over its one group, nothing else.
  await user.click(settings({ colorScheme: { preference: 'dark', onPreferenceChange() {} } }));
  expect([tabs().map(tab => tab.textContent), dialog().querySelectorAll('h3').length, rowsShown()]).toEqual([['Appearance'], 0, ['theme']]);
});

it('writes each setting through its own control, at once, the dialog staying open; the changes counted as the menu counted them', async () => {
  const user = userEvent.setup({ skipHover: true });
  const reports: { control: string; count: number }[][] = [];
  const { menu, calls } = everything();
  const view = { report: (counts: unknown) => reports.push(counts as { control: string; count: number }[]) };
  await user.click(settings(menu, view));
  // Appearance: Theme and Background as System, Light and Dark glyphs, each named; Navigation in words; Show grid a switch.
  const segments = (id: string) => within(row(id)).getAllByRole('button').map(button => [button.getAttribute('aria-label') ?? button.textContent, button.getAttribute('aria-pressed')]);
  expect([segments('theme'), segments('navigation')]).toEqual([[['System', 'true'], ['Light', 'false'], ['Dark', 'false']], [['Axis balls', 'true'], ['View cube', 'false']]]);
  expect(within(row('theme')).getByRole('group').getAttribute('aria-label')).toBe('Theme');
  await user.click(within(row('theme')).getByRole('button', { name: 'Dark' }));
  await user.click(within(row('background')).getByRole('button', { name: 'Light' }));
  await user.click(within(row('navigation')).getByRole('button', { name: 'View cube' }));
  const grid = within(row('grid')).getByRole('switch', { name: 'Show grid' });
  expect(grid.getAttribute('aria-describedby') && document.getElementById(grid.getAttribute('aria-describedby')!)!.textContent).toBe('The floor grid under 3D models.');
  await user.click(grid);
  // Language: Automatic naming what it infers, then each language in its own name; a choice, then Automatic again.
  await user.click(within(dialog()).getByRole('tab', { name: 'Language' }));
  const dropdown = within(row('language')).getByRole('button', { name: 'Language: Automatic (English)' });
  await user.click(dropdown);
  expect(screen.getAllByRole('menuitemradio').map(option => [option.textContent, option.getAttribute('lang')]))
    .toEqual([['Automatic (English)', null], ['English', 'en'], ['简体中文', 'zh-CN'], ['繁體中文', 'zh-TW'], ['日本語', 'ja'], ['한국어', 'ko'], ['Türkçe', 'tr']]);
  await user.click(screen.getByRole('menuitemradio', { name: '日本語' }));
  // Privacy, then Updates: the host's switches, each in its section.
  await user.click(within(dialog()).getByRole('tab', { name: 'Privacy' }));
  expect(rowsShown()).toEqual(['analytics', 'sharing']);
  await user.click(within(dialog()).getByRole('switch', { name: 'Telemetry' }));
  await user.click(within(dialog()).getByRole('switch', { name: 'Share by link' }));
  await user.click(within(dialog()).getByRole('tab', { name: 'Updates' }));
  await user.click(within(dialog()).getByRole('switch', { name: 'Automatic updates' }));
  // About: the version and its release notes, followed the host's way; the links out are the foot's here, not About's.
  await user.click(within(dialog()).getByRole('tab', { name: 'About' }));
  expect([rowsShown(), row('version').textContent]).toEqual([['version'], 'Versionv0.7.15Release notes']);
  expect(fireEvent.click(within(row('version')).getByRole('link', { name: 'Release notes' }))).toBe(false);
  await waitFor(() => expect(calls.opened).toEqual(['https://github.com/earthtojake/text-to-cad/releases/tag/v0.7.15']));
  expect([calls.theme.mock.calls, calls.background.mock.calls, calls.navigation.mock.calls, calls.grid.mock.calls, calls.language.mock.calls,
    calls.telemetry.mock.calls, calls.sharing.mock.calls, calls.updates.mock.calls, screen.queryByRole('dialog') !== null])
    .toEqual([[['dark']], [['light']], [['cube']], [[false]], [['ja']], [[false]], [[false]], [[true]], true]);
  cleanup();
  expect(Object.fromEntries(reports.flat().map(({ control, count }) => [control, count])))
    .toEqual({ theme_dark: 1, viewport_background_light: 1, display_grid: 1, language: 1 });
  // A language chosen: Automatic gives the choice back to the context.
  const chosen = vi.fn();
  await user.click(settings({ language: { locale: 'ja', inferred: 'en', choice: 'ja', onChoiceChange: chosen } }));
  await user.click(within(row('language')).getByRole('button', { name: 'Language: 日本語' }));
  await user.click(screen.getByRole('menuitemradio', { name: 'Automatic (English)' }));
  expect(chosen.mock.calls).toEqual([[null]]);
});

it("where nothing beside it draws them, About holds the links out: Send feedback, GitHub and Discord, each followed the host's way", async () => {
  const user = userEvent.setup({ skipHover: true });
  const { menu, calls } = everything();
  await user.click(settings(menu, { outward: true }));
  await user.click(within(dialog()).getByRole('tab', { name: 'About' }));
  expect(rowsShown()).toEqual(['version', 'feedback', 'github', 'discord']);
  expect([...dialog().querySelectorAll('[data-setting] a')].map(link => [link.textContent, link.getAttribute('target'), link.getAttribute('href')!.replace(/\?.*/, '')])).toEqual([
    ['Release notes', '_blank', 'https://github.com/earthtojake/text-to-cad/releases/tag/v0.7.15'],
    ['Open', '_blank', 'https://github.com/earthtojake/text-to-cad/issues/new'],
    ['Open', '_blank', 'https://github.com/earthtojake/text-to-cad'],
    ['Open', '_blank', 'https://discord.gg/x']]);
  fireEvent.click(within(row('github')).getByRole('link'));
  await waitFor(() => expect(calls.opened).toEqual(['https://github.com/earthtojake/text-to-cad']));
});

it('its search narrows every section to the rows whose label or description holds the words, under their sections; Enter takes the first, Escape empties it before it closes', async () => {
  const user = userEvent.setup({ skipHover: true });
  const { menu, calls } = everything();
  await user.click(settings(menu));
  const search = within(dialog()).getByRole('searchbox', { name: 'Search settings' });
  // It has the focus as the dialog opens.
  expect(document.activeElement).toBe(search);
  // By a label, whatever the case: the row under its section's name, no section chosen in the list.
  await user.type(search, 'GRID');
  expect([rowsShown(), [...dialog().querySelectorAll('[data-settings-body] h2')].map(heading => heading.textContent),
    tabs().map(tab => tab.getAttribute('aria-selected')), within(dialog()).getByRole('region', { name: 'Search results' }) !== null])
    .toEqual([['grid'], ['Appearance'], ['false', 'false', 'false', 'false', 'false'], true]);
  // By a description's words, across sections.
  await user.clear(search);
  await user.type(search, 'upload');
  expect(rowsShown()).toEqual(['sharing']);
  await user.clear(search);
  await user.type(search, 'release');
  expect([rowsShown(), [...dialog().querySelectorAll('[data-settings-body]')].map(body => body.getAttribute('data-settings-body'))]).toEqual([['autoUpdate'], ['updates']]);
  // Nothing found says so.
  await user.clear(search);
  await user.type(search, 'units');
  expect([rowsShown(), dialog().querySelector('[data-settings-empty]')!.textContent]).toEqual([[], 'No settings match “units”.']);
  // Enter takes the first row's control: the keyboard's way into what it found.
  await user.clear(search);
  await user.type(search, 'theme{Enter}');
  expect(document.activeElement).toBe(within(row('theme')).getByRole('button', { name: 'System' }));
  await user.keyboard('{ArrowRight}');
  expect(calls.theme.mock.calls).toEqual([['light']]);
  // Escape in the search empties it, the section shown again; a second closes the dialog.
  await user.click(search);
  await user.keyboard('{Escape}');
  expect([(search as HTMLInputElement).value, screen.queryByRole('dialog') !== null, rowsShown()]).toEqual(['', true, ['theme', 'background', 'navigation', 'grid']]);
  await user.keyboard('{Escape}');
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Open settings' }));
});

it('its list of sections is one Tab stop, ↓ and ↑ (wrapping), Home and End each showing the section reached; Tab stays inside the dialog', async () => {
  const user = userEvent.setup({ skipHover: true });
  await user.click(settings(everything().menu));
  const selected = () => tabs().find(tab => tab.getAttribute('aria-selected') === 'true')!.textContent;
  // Tab from the search: the section in the list, the only one that takes the focus.
  await user.tab();
  expect([document.activeElement!.textContent, tabs().map(tab => tab.tabIndex)]).toEqual(['Appearance', [0, -1, -1, -1, -1]]);
  await user.keyboard('{ArrowDown}');
  expect([selected(), document.activeElement!.textContent, rowsShown()]).toEqual(['Language', 'Language', ['language']]);
  await user.keyboard('{ArrowDown}{ArrowDown}');
  expect([selected(), rowsShown()]).toEqual(['Updates', ['autoUpdate']]);
  await user.keyboard('{End}');
  expect(selected()).toBe('About');
  await user.keyboard('{ArrowDown}');
  expect(selected()).toBe('Appearance');
  await user.keyboard('{ArrowUp}');
  expect(selected()).toBe('About');
  await user.keyboard('{Home}');
  expect([selected(), document.activeElement!.textContent]).toEqual(['Appearance', 'Appearance']);
  // The focus is held in the dialog: Tab after its last control comes round to its first.
  for (let step = 0; step < 12; step += 1) {
    await user.tab();
    expect(dialog().contains(document.activeElement)).toBe(true);
  }
});

it("on a phone it is the whole window, its sections a row, ← and → its keys; the keyboard is not raised as it opens", async () => {
  const user = userEvent.setup({ skipHover: true });
  await user.click(settings(everything().menu, { mobile: true }));
  const list = within(dialog()).getByRole('tablist');
  expect([dialog().className.includes('h-dvh'), dialog().className.includes('w-screen'), list.getAttribute('aria-orientation'),
    document.activeElement === within(dialog()).getByRole('searchbox')]).toEqual([true, true, 'horizontal', false]);
  act(() => tabs()[0].focus());
  await user.keyboard('{ArrowRight}');
  expect(tabs()[1].getAttribute('aria-selected')).toBe('true');
  await user.keyboard('{ArrowLeft}{ArrowLeft}');
  expect(tabs().at(-1)!.getAttribute('aria-selected')).toBe('true');
});

it('as data: a row is there only where the host keeps its setting, and a search with no words finds nothing', () => {
  const t = (key: string) => key;
  expect(settingsSections(null, { t })).toEqual([]);
  const groups = settingsSections({ display: { grid: { value: false, onChange() {} } } }, { t });
  expect(groups.flat().map((section: { id: string; groups: { rows: { id: string }[] }[] }) => [section.id, section.groups.flatMap(group => group.rows.map(row => row.id))]))
    .toEqual([['appearance', ['grid']]]);
  expect([searchSettings(groups, '  '), searchSettings(groups, 'settings.GRIDINFO').length]).toEqual([[], 1]);
});
