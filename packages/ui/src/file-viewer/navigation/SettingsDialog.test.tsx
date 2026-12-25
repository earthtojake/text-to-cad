import React, { useRef, useState } from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { SettingsDialog } from '../../../dist/file-viewer/navigation/SettingsDialog.js';
import { searchSettings, settingsSections } from '../../../dist/file-viewer/navigation/settingsSections.js';
import { viewerLinks } from '../../../dist/file-viewer/navigation/links.js';
import { ViewerMobileContext } from '../../../dist/file-viewer/responsive.js';
import { ControlUsageProvider } from '../../../dist/usage/controls.js';
import { ViewerHostContext } from '../../../dist/host/context.js';

beforeEach(() => vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

// Everything a host can hand Settings: the theme, the person's view settings, the language, Telemetry, the navbar's
// two buttons, and the links.
function everything() {
  const calls = { theme: vi.fn(), background: vi.fn(), navigation: vi.fn(), grid: vi.fn(), language: vi.fn(), telemetry: vi.fn(), donate: vi.fn(), discord: vi.fn(), opened: [] as string[] };
  const menu = {
    colorScheme: { preference: 'system', onPreferenceChange: calls.theme },
    display: { background: { value: 'system', onChange: calls.background }, navigation: { value: 'axes', onChange: calls.navigation }, grid: { value: true, onChange: calls.grid } },
    language: { locale: 'en', inferred: 'en', choice: null, onChoiceChange: calls.language },
    appSettings: [{ id: 'analytics', label: 'Telemetry', info: 'Anonymous counts of what is used.', checked: true, onCheckedChange: calls.telemetry }],
    community: { donate: { value: true, onChange: calls.donate }, discord: { value: false, onChange: calls.discord } },
    links: viewerLinks({ version: '0.7.15', github: 'https://github.com/earthtojake/text-to-cad', discord: 'https://discord.gg/x',
      open: async (url: string) => { calls.opened.push(url); } }),
    platform: 'darwin',
  };
  return { menu, calls };
}

// The dialog as the navbar's cog holds it: open while asked, the focus back on what opened it as it closes.
function Opener({ menu }: { menu: object }) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  return <><button ref={button} type="button" onClick={() => setOpen(true)}>Open settings</button>
    <SettingsDialog {...menu} open={open} onOpenChange={setOpen} returnFocus={button} /></>;
}
// A host that sends feedback (`ViewerHost.feedback`): About's Send feedback is there.
const FEEDBACK_HOST = { feedback: { send: async () => ({ id: '3f2a9c1e-0000-4000-8000-000000000000' }) } };
function settings(menu: object, { mobile = false, report = (_: unknown) => {}, host = FEEDBACK_HOST as object | null } = {}) {
  render(<ControlUsageProvider report={report}><ViewerHostContext.Provider value={host as never}>
    <ViewerMobileContext.Provider value={mobile}><Opener menu={menu} /></ViewerMobileContext.Provider>
  </ViewerHostContext.Provider></ControlUsageProvider>);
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
    .toEqual([['Appearance', 'true', 1], ['Language', 'false', 1], ['Privacy', 'false', 1], ['Community', 'false', 1], ['Help', 'false', 1], ['About', 'false', 1]]);
  // Three groups in the list, a hairline before each but the first.
  const list = within(dialog()).getByRole('tablist', { name: 'Sections' });
  expect([...list.children].map(group => group.querySelectorAll('[role="tab"]').length)).toEqual([2, 2, 2]);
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
  // A host that keeps only the theme, and sends no reports: Appearance, no sub-heading over its one group, and Help, which is no host's.
  await user.click(settings({ colorScheme: { preference: 'dark', onPreferenceChange() {} } }, { host: null }));
  expect([tabs().map(tab => tab.textContent), dialog().querySelectorAll('h3').length, rowsShown()]).toEqual([['Appearance', 'Help'], 0, ['theme']]);
});

it('writes each setting through its own control, at once, the dialog staying open; the changes counted', async () => {
  const user = userEvent.setup({ skipHover: true });
  const reports: { control: string; count: number }[][] = [];
  const { menu, calls } = everything();
  await user.click(settings(menu, { report: (counts: unknown) => reports.push(counts as { control: string; count: number }[]) }));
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
  // Language: Automatic naming what it infers, then each language in its own name.
  await user.click(within(dialog()).getByRole('tab', { name: 'Language' }));
  await user.click(within(row('language')).getByRole('button', { name: 'Language: Automatic (English)' }));
  expect(screen.getAllByRole('menuitemradio').map(option => [option.textContent, option.getAttribute('lang')]))
    .toEqual([['Automatic (English)', null], ['English', 'en'], ['简体中文', 'zh-CN'], ['繁體中文', 'zh-TW'], ['日本語', 'ja'], ['한국어', 'ko'], ['Türkçe', 'tr']]);
  await user.click(screen.getByRole('menuitemradio', { name: '日本語' }));
  // Privacy: the host's switch, its meaning the row's sentence.
  await user.click(within(dialog()).getByRole('tab', { name: 'Privacy' }));
  expect([rowsShown(), row('analytics').textContent]).toEqual([['analytics'], 'TelemetryAnonymous counts of what is used.']);
  await user.click(within(dialog()).getByRole('switch', { name: 'Telemetry' }));
  // Community: the navbar's two buttons, each a switch as it stands (Discord hidden here).
  await user.click(within(dialog()).getByRole('tab', { name: 'Community' }));
  const donate = within(dialog()).getByRole('switch', { name: 'Show Donate button' });
  const discord = within(dialog()).getByRole('switch', { name: 'Show Discord button' });
  expect([rowsShown(), donate.getAttribute('aria-checked'), discord.getAttribute('aria-checked')]).toEqual([['community-donate', 'community-discord'], 'true', 'false']);
  await user.click(donate);
  await user.click(discord);
  // About: the version and its release notes, Send feedback (the feedback dialog, over Settings), GitHub, and who made
  // it, each link followed the host's way.
  await user.click(within(dialog()).getByRole('tab', { name: 'About' }));
  expect([rowsShown(), row('version').textContent, row('feedback').textContent, row('github').textContent]).toEqual([['version', 'feedback', 'github', 'made-by'],
    'Versionv0.7.15Release notes', 'Send feedbackReport a problem or suggest an idea to the text-to-cad team.Open', "GitHubtext-to-cad's source code, issues and releases.Open"]);
  expect(fireEvent.click(within(row('version')).getByRole('link', { name: 'Release notes' }))).toBe(false);
  const feedback = within(row('feedback')).getByRole('button', { name: 'Open' });
  expect([feedback.getAttribute('aria-haspopup'), feedback.getAttribute('aria-expanded')]).toEqual(['dialog', 'false']);
  await user.click(feedback);
  const writing = await screen.findByRole('dialog', { name: 'Send feedback' });
  expect(feedback.getAttribute('aria-expanded')).toBe('true');
  // Its Cancel comes back to Settings, open as it was.
  await user.click(within(writing).getByRole('button', { name: 'Cancel' }));
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Send feedback' })).toBeNull());
  expect(dialog()).toBeTruthy();
  fireEvent.click(within(row('github')).getByRole('link', { name: 'Open' }));
  fireEvent.click(within(row('made-by')).getByRole('link', { name: 'Open' }));
  await waitFor(() => expect(calls.opened).toEqual(['https://github.com/earthtojake/text-to-cad/releases/tag/v0.7.15',
    'https://github.com/earthtojake/text-to-cad', 'https://x.com/earthtojake']));
  expect([calls.theme.mock.calls, calls.background.mock.calls, calls.navigation.mock.calls, calls.grid.mock.calls, calls.language.mock.calls,
    calls.telemetry.mock.calls, calls.donate.mock.calls, calls.discord.mock.calls, screen.queryByRole('dialog') !== null])
    .toEqual([[['dark']], [['light']], [['cube']], [[false]], [['ja']], [[false]], [[false]], [[true]], true]);
  cleanup();
  expect(Object.fromEntries(reports.flat().map(({ control, count }) => [control, count])))
    .toEqual({ theme_dark: 1, viewport_background_light: 1, display_grid: 1, language: 1, community_donate: 1, community_discord: 1, feedback: 1 });
});

it('has a Community switch only for a button the host links to and keeps a choice of', async () => {
  const user = userEvent.setup({ skipHover: true });
  const { menu } = everything();
  // A host with no donate link: Discord's switch alone.
  await user.click(settings({ ...menu, links: { ...menu.links, donate: '' } }));
  await user.click(within(dialog()).getByRole('tab', { name: 'Community' }));
  expect(rowsShown()).toEqual(['community-discord']);
  cleanup();
  // A host that keeps no choice of them: no Community section.
  await user.click(settings({ ...menu, community: null }));
  expect(tabs().map(tab => tab.textContent)).toEqual(['Appearance', 'Language', 'Privacy', 'Help', 'About']);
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
    .toEqual([['grid'], ['Appearance'], ['false', 'false', 'false', 'false', 'false', 'false'], true]);
  // By a description's words, across sections.
  await user.clear(search);
  await user.type(search, 'navbar');
  expect([rowsShown(), [...dialog().querySelectorAll('[data-settings-body]')].map(body => body.getAttribute('data-settings-body'))])
    .toEqual([['community-donate', 'community-discord'], ['community']]);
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
  expect([document.activeElement!.textContent, tabs().map(tab => tab.tabIndex)]).toEqual(['Appearance', [0, -1, -1, -1, -1, -1]]);
  await user.keyboard('{ArrowDown}');
  expect([selected(), document.activeElement!.textContent, rowsShown()]).toEqual(['Language', 'Language', ['language']]);
  await user.keyboard('{ArrowDown}{ArrowDown}');
  expect([selected(), rowsShown()]).toEqual(['Community', ['community-donate', 'community-discord']]);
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

it('Help lists the viewer\'s controls under their headings, each with its key for the platform, the documentation first; a search finds one by its key', async () => {
  const user = userEvent.setup({ skipHover: true });
  const { menu, calls } = everything();
  await user.click(settings(menu));
  await user.click(within(dialog()).getByRole('tab', { name: 'Help' }));
  const pane = within(dialog()).getByRole('tabpanel', { name: 'Help' });
  const keys = (id: string) => [...row(`help-${id}`).querySelectorAll('kbd')].map(key => key.textContent);
  expect([[...pane.querySelectorAll('h3')].map(heading => heading.textContent), rowsShown().slice(0, 5)])
    .toEqual([['Mouse', 'Tools', 'View', 'Edit'], ['help-docs', 'help-orbit', 'help-pan', 'help-zoom', 'help-menu']]);
  // A key is the one its binding has (`toolShortcuts.js`), a Mac's here; a gesture is in words.
  expect([row('help-orbit').textContent, keys('pan'), keys('select'), keys('highlighter'), keys('fit'), keys('zoom-in'), keys('projection'),
    keys('panel'), keys('settings'), keys('redo'), keys('copy'), keys('delete')])
    .toEqual(['OrbitTurns a 3D view about the model. The arrow keys turn it too.Drag← ↑ ↓ →', ['Right drag'], ['V'], ['⇧P'], ['F', '⇧1'], ['+', '⌘+'], ['5'],
      ['⌘\\'], ['⌘,'], ['⇧⌘Z'], ['⌘C'], ['⌫']]);
  // The documentation opens the host's way.
  await user.click(within(row('help-docs')).getByRole('link', { name: 'Open' }));
  expect(calls.opened).toEqual(['https://texttocad.dev/docs/viewer']);
  // By its key.
  await user.type(within(dialog()).getByRole('searchbox'), '⇧⌘Z');
  expect(rowsShown()).toEqual(['help-redo']);
  cleanup();
  // Elsewhere, Ctrl's; a host that links to no documentation has no such row.
  await user.click(settings({ ...menu, platform: 'linux', links: { ...menu.links, docs: '' } }));
  await user.click(within(dialog()).getByRole('tab', { name: 'Help' }));
  expect([rowsShown()[0], keys('zoom-in'), keys('panel'), keys('redo'), keys('delete')]).toEqual(['help-orbit', ['+', 'Ctrl+='], ['Ctrl+\\'], ['Ctrl+Y'], ['Delete']]);
  cleanup();
  // A phone's: its gestures, and no key.
  await user.click(settings(menu, { mobile: true }));
  await user.click(within(dialog()).getByRole('tab', { name: 'Help' }));
  expect([rowsShown(), keys('orbit'), keys('pan'), keys('menu')])
    .toEqual([['help-docs', 'help-orbit', 'help-pan', 'help-pick', 'help-menu'], ['One finger'], ['Two fingers'], ['Long press']]);
});

it('on a phone it is the whole window, its sections a row, ← and → its keys; the keyboard is not raised as it opens', async () => {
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

it('Studio section appears only with a studio capability and a loaded config, and text rows save on blur without an apiKey when blank', async () => {
  const user = userEvent.setup({ skipHover: true });
  const t = (key: string) => key;
  // No capability: no section. Capability but no loaded config: still none.
  expect(settingsSections(null, { t }).flat().map((section: { id: string }) => section.id)).not.toContain('studio');
  expect(settingsSections({ studio: { load: async () => ({}), save: async () => ({}) } }, { t }).flat().map((section: { id: string }) => section.id)).not.toContain('studio');
  const config = { baseURL: 'https://example.test/v1', model: 'm1', temperature: 0.5, maxTokens: 100, hasApiKey: true };
  const withConfig = settingsSections({ studio: { load: async () => config, save: async () => ({}) } }, { t, studioConfig: config });
  const studioSection = withConfig.flat().find((section: { id: string }) => section.id === 'studio')!;
  expect(studioSection.groups.flatMap((group: { rows: { id: string }[] }) => group.rows.map(row => row.id)))
    .toEqual(['studio-base-url', 'studio-model', 'studio-api-key', 'studio-temperature', 'studio-max-tokens']);

  const load = vi.fn(async () => config);
  const save = vi.fn(async () => ({ baseURL: config.baseURL, model: 'm2', temperature: 0.5, maxTokens: 100 }));
  await user.click(settings({ studio: { load, save } }));
  await user.click(await screen.findByRole('tab', { name: 'Agent' }));
  expect(rowsShown()).toEqual(['studio-base-url', 'studio-model', 'studio-api-key', 'studio-temperature', 'studio-max-tokens']);
  // The password field is never prefilled, and says a key is set.
  const apiKey = within(row('studio-api-key')).getByLabelText('API key');
  expect([(apiKey as HTMLInputElement).value, (apiKey as HTMLInputElement).type, /one is set/.test(row('studio-api-key').textContent ?? '')]).toEqual(['', 'password', true]);
  // Editing the model saves on blur, merged with the loaded config and with no apiKey.
  const model = within(row('studio-model')).getByLabelText('Model') as HTMLInputElement;
  await user.clear(model); await user.type(model, 'm2'); await user.tab();
  await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
  expect(save.mock.calls[0][0]).toEqual({ baseURL: 'https://example.test/v1', model: 'm2', temperature: 0.5, maxTokens: 100 });
  expect('apiKey' in save.mock.calls[0][0]).toBe(false);
  // Typing a key sends it, on blur.
  await user.type(apiKey, 'secret-key'); await user.tab();
  await waitFor(() => expect(save).toHaveBeenCalledTimes(2));
  expect(save.mock.calls[1][0].apiKey).toBe('secret-key');
  cleanup();
});

it('Agent section marks optional fields and its Test button reports the ping result', async () => {
  const user = userEvent.setup({ skipHover: true });
  const config = { baseURL: 'https://example.test/v1', model: 'm1', hasApiKey: false };
  const load = vi.fn(async () => config);
  const test = vi.fn(async () => ({ ok: true, model: 'm1', reply: 'OK' }));
  await user.click(settings({ studio: { load, save: vi.fn(async () => ({})), test } }));
  await user.click(await screen.findByRole('tab', { name: 'Agent' }));
  expect(rowsShown()).toEqual(['studio-base-url', 'studio-model', 'studio-api-key', 'studio-temperature', 'studio-max-tokens', 'studio-test']);
  for (const id of ['studio-api-key', 'studio-temperature', 'studio-max-tokens'])
    expect(row(id).textContent).toContain('(optional)');
  expect(row('studio-base-url').textContent).not.toContain('(optional)');
  expect(row('studio-model').textContent).not.toContain('(optional)');
  await user.click(within(row('studio-test')).getByRole('button', { name: 'Test' }));
  await waitFor(() => expect(test).toHaveBeenCalledTimes(1));
  const status = await within(row('studio-test')).findByRole('status');
  expect(status.textContent).toMatch(/Connection OK/);
  cleanup();
});

it('as data: a row is there only where the host keeps its setting, and a search with no words finds nothing', () => {
  const t = (key: string) => key;
  // Help's rows are no host's: they are there with nothing handed over, the documentation's link aside.
  expect(settingsSections(null, { t }).flat().map((section: { id: string }) => section.id)).toEqual(['help']);
  const groups = settingsSections({ display: { grid: { value: false, onChange() {} } } }, { t });
  expect(groups.flat().map((section: { id: string; groups: { rows: { id: string }[] }[] }) => [section.id, section.groups.flatMap(group => group.rows.map(row => row.id))]).slice(0, 1))
    .toEqual([['appearance', ['grid']]]);
  expect([searchSettings(groups, '  '), searchSettings(groups, 'settings.GRIDINFO').length]).toEqual([[], 1]);
});
