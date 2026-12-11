// What every page with an engine does alike, over the REAL workspace (`createWorkspace`) with an engine that is a fetch
// and an events port the test speaks through: the person's settings as one state, read once, written and shown at
// once, read again when the engine says they changed and never replaced by an older value; the usage stats answer
// heard as a settings event; the engine's description read once where the host had none; and the appearance.
import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import { createWorkspace } from '@cad/core/client';
import { feedbackOf, useAppearance, useViewerShell } from '../../dist/shell/index.js';
import { createTabStore, memoryTabRecord } from '../../dist/tab-store/index.js';

afterEach(() => { cleanup(); document.documentElement.classList.remove('dark'); });

const settle = () => new Promise(resolve => setTimeout(resolve, 0));
const SERVER = { instance: 'i1', identityToken: 't1', release: '0.12.0', update: null, notices: [], platform: 'darwin',
  features: { computer: { pick: true, pickAny: false, reveal: true, link: false }, openIn: {}, projects: {}, update: {}, usage: {} } };

/** The engine: its settings as it keeps them (`kept`), each request noted, a read held back while `hold` is set. */
function engine() {
  const asked: [string, string, unknown][] = [];
  const state = {
    kept: { language: { locale: null as string | null }, telemetry: { share: false, reason: 'choice', policy: 'p' }, whats_new: { seen: [] as string[], release: '0.12' },
      notices: { dismissed: [] as string[] } } as { language: { locale: string | null }; telemetry: { share: boolean; reason: string; policy: string };
      whats_new: { seen: string[]; release: string }; notices: { dismissed: string[] }; background?: { mode: string }; navigation?: { gizmo: string };
      grid?: { show: boolean }; theme?: { mode: string | null }; share?: { on: boolean }; auto_update?: { on: boolean } | null;
      community?: { donate: boolean; discord: boolean } },
    hold: null as Promise<void> | null,
  };
  const fetch = async (url: RequestInfo | URL, init: RequestInit = {}) => {
    const address = new URL(String(url));
    const body = init.body ? JSON.parse(String(init.body)) : null;
    asked.push([init.method ?? 'GET', address.pathname, body]);
    if (address.pathname === '/api/server') return Response.json(SERVER);
    if (state.hold) await state.hold;
    if (body?.telemetry) state.kept = { ...state.kept, telemetry: { ...state.kept.telemetry, share: body.telemetry.share } };
    if (body?.language) state.kept = { ...state.kept, language: body.language };
    if (body?.whats_new) state.kept = { ...state.kept, whats_new: { ...state.kept.whats_new, seen: [...new Set([...state.kept.whats_new.seen, ...body.whats_new.seen])] } };
    if (body?.notices) state.kept = { ...state.kept, notices: { dismissed: [...new Set([...state.kept.notices.dismissed, ...body.notices.dismissed])] } };
    if (body?.community) state.kept = { ...state.kept, community: { donate: true, discord: true, ...state.kept.community, ...body.community } };
    for (const section of ['background', 'navigation', 'grid', 'theme', 'share', 'auto_update'] as const) if (body?.[section]) state.kept = { ...state.kept, [section]: body[section] };
    return Response.json(state.kept);
  };
  return { asked, state, fetch: fetch as typeof globalThis.fetch, settings: () => asked.filter(([, path]) => path === '/api/settings') };
}
/** An events port the test speaks through: each new subscription told the last settings it said, as both ports do. */
function port() {
  const subscriptions = new Set<(event: { event: string; data: unknown }) => void>();
  let last: { event: string; data: unknown } | null = null;
  return {
    subscribe(_watched: unknown, onEvent: (event: { event: string; data: unknown }) => void) {
      subscriptions.add(onEvent);
      if (last) { const said = last; queueMicrotask(() => { if (subscriptions.has(onEvent)) onEvent(said); }); }
      return () => { subscriptions.delete(onEvent); };
    },
    say: (event: string, data: unknown) => act(async () => { last = { event, data }; for (const onEvent of [...subscriptions]) onEvent(last); await settle(); }),
  };
}
const shellOver = (workspace: ReturnType<typeof createWorkspace>, update: Record<string, unknown> = {}) => renderHook(() => useViewerShell({ workspace,
  tabStore: createTabStore(memoryTabRecord()), system: 'light', preferred: ['en'], clipboard: { writeText: async () => {} }, update: { onRestarted() {}, ...update } }));

it('the settings are one state: read once for the language, the usage stats and What\'s new, a change shown at once and kept by the engine', async () => {
  const engineReads = engine();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events: port(), server: SERVER });
  const { result } = shellOver(workspace);
  await act(settle);
  expect(engineReads.settings()).toEqual([['GET', '/api/settings', null]]);
  expect([result.current.viewer.appSettings?.[0].checked, result.current.viewer.whatsNew?.entry, result.current.locale]).toEqual([false, '0.11', 'en']);
  await act(async () => { result.current.viewer.whatsNew!.onDismiss(); await settle(); });
  expect(result.current.viewer.whatsNew?.entry).toBeNull();
  await act(async () => { result.current.viewer.appSettings![0].onCheckedChange(true); });
  expect(result.current.viewer.appSettings![0].checked).toBe(true);
  await act(async () => { result.current.viewer.language!.onChoiceChange('ja'); await settle(); });
  expect([result.current.locale, result.current.settings?.language.locale]).toEqual(['ja', 'ja']);
  await act(async () => { result.current.write({ notices: { dismissed: ['n1'] } }); await settle(); });
  expect(engineReads.settings()).toEqual([['GET', '/api/settings', null], ['PUT', '/api/settings', { whats_new: { seen: ['0.11'] } }],
    ['PUT', '/api/settings', { telemetry: { share: true } }],
    ['PUT', '/api/settings', { language: { locale: 'ja' } }], ['PUT', '/api/settings', { notices: { dismissed: ['n1'] } }]]);
  expect(result.current.settings?.notices.dismissed).toEqual(['n1']);
});

it('a change made in another view is heard as a settings event and read once; a focus reads nothing', async () => {
  const engineReads = engine();
  const events = port();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events, server: SERVER });
  const { result } = shellOver(workspace);
  await act(settle);
  engineReads.state.kept = { ...engineReads.state.kept, telemetry: { share: true, reason: 'choice', policy: 'p' } };
  await events.say('settings', engineReads.state.kept);
  expect(result.current.viewer.appSettings![0].checked).toBe(true);
  await act(async () => { window.dispatchEvent(new Event('focus')); await settle(); });
  // The event said what is held now: no news, nothing more read.
  await events.say('settings', engineReads.state.kept);
  expect(engineReads.settings().map(([method]) => method)).toEqual(['GET', 'GET']);
});

it('an older value never replaces a newer one: a settings event replayed from before a write, or said while it is under way, is read after it', async () => {
  const engineReads = engine();
  const events = port();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events, server: SERVER });
  const { result } = shellOver(workspace);
  await act(settle);
  const before = { ...engineReads.state.kept };
  const shown: boolean[] = [];
  // A write held back by the engine; an event from before it says the old value meanwhile.
  let release!: () => void;
  engineReads.state.hold = new Promise(resolve => { release = resolve; });
  await act(async () => { result.current.viewer.appSettings![0].onCheckedChange(true); });
  shown.push(result.current.viewer.appSettings![0].checked);
  await events.say('settings', before);
  shown.push(result.current.viewer.appSettings![0].checked);
  expect(engineReads.settings().map(([method]) => method)).toEqual(['GET', 'PUT'], 'nothing read while the write is under way');
  engineReads.state.hold = null;
  await act(async () => { release(); await settle(); await settle(); });
  shown.push(result.current.viewer.appSettings![0].checked);
  expect(engineReads.settings().map(([method]) => method)).toEqual(['GET', 'PUT', 'GET'], 'read once the write is kept');
  // A new watch is told the stream's last settings, older than what is held: a reason to read, never a value.
  const late = renderHook(() => useViewerShell({ workspace, tabStore: createTabStore(memoryTabRecord()), system: 'light', preferred: ['en'],
    clipboard: { writeText: async () => {} }, update: { onRestarted() {} } }));
  await act(settle);
  shown.push(result.current.viewer.appSettings![0].checked, late.result.current.viewer.appSettings![0].checked);
  expect(shown).toEqual([true, true, true, true, true]);
});

it("Settings' Background, Navigation and Show grid are the person's: their defaults until the engine keeps one, a choice shown at once and kept, rapid choices sent in the order made", async () => {
  const engineReads = engine();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events: port(), server: SERVER });
  const { result } = shellOver(workspace);
  const display = () => { const { background, navigation, grid } = result.current.viewer.display!; return [background.value, navigation.value, grid.value]; };
  // Before the settings are read, and from an engine that keeps none of the three: System, the axis balls, the grid shown.
  expect(display()).toEqual(['system', 'axes', true]);
  await act(settle);
  expect(display()).toEqual(['system', 'axes', true]);
  // A choice is shown at once, and kept by the engine.
  await act(async () => { result.current.viewer.display!.navigation.onChange('cube'); });
  expect(display()).toEqual(['system', 'cube', true]);
  await act(async () => { result.current.viewer.display!.grid.onChange(false); await settle(); });
  expect([display(), engineReads.state.kept]).toEqual([['system', 'cube', false], expect.objectContaining({ navigation: { gizmo: 'cube' }, grid: { show: false } })]);
  // Two choices in a row, the first held by the engine: the second is sent once the first is answered, so the engine
  // keeps the last, and the view shows it throughout.
  let release!: () => void;
  engineReads.state.hold = new Promise(resolve => { release = resolve; });
  await act(async () => { result.current.viewer.display!.background.onChange('dark'); });
  await act(async () => { result.current.viewer.display!.background.onChange('light'); await settle(); });
  const puts = () => engineReads.settings().filter(([method, , body]) => method === 'PUT' && (body as { background?: unknown }).background);
  expect([display()[0], puts().map(([, , body]) => body)]).toEqual(['light', [{ background: { mode: 'dark' } }]]);
  engineReads.state.hold = null;
  await act(async () => { release(); await settle(); await settle(); });
  expect([display()[0], puts().map(([, , body]) => body), engineReads.state.kept.background])
    .toEqual(['light', [{ background: { mode: 'dark' } }, { background: { mode: 'light' } }], { mode: 'light' }]);
  // A view opened after reads what the person chose, and a value the engine keeps that is none of the choices reads as the default.
  engineReads.state.kept = { ...engineReads.state.kept, navigation: { gizmo: 'sphere' } };
  const next = shellOver(createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events: port(), server: SERVER }));
  await act(settle);
  const { background, navigation, grid } = next.result.current.viewer.display!;
  expect([background.value, navigation.value, grid.value]).toEqual(['light', 'axes', false]);
});

it("Settings' Community is the person's: Donate and Discord shown until hidden, from an engine that says nothing of it too, a choice shown at once and kept", async () => {
  const engineReads = engine();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events: port(), server: SERVER });
  const { result } = shellOver(workspace);
  const shown = () => { const { donate, discord } = result.current.viewer.community!; return [donate.value, discord.value]; };
  expect(shown()).toEqual([true, true]);
  await act(settle);
  expect(shown()).toEqual([true, true]);
  await act(async () => { result.current.viewer.community!.discord.onChange(false); });
  expect(shown()).toEqual([true, false]);
  await act(async () => { result.current.viewer.community!.donate.onChange(false); await settle(); });
  expect([shown(), engineReads.settings().filter(([method]) => method === 'PUT').map(([, , body]) => body)])
    .toEqual([[false, false], [{ community: { discord: false } }, { community: { donate: false } }]]);
  expect(engineReads.state.kept.community).toEqual({ donate: false, discord: false });
});

it('a host with no description of the engine has it read once, and its file menu made by it', async () => {
  const engineReads = engine();
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events: port() });
  const { result } = shellOver(workspace, { described: false });
  // Until the service says what it is, it is no computer of the asker's: nothing of a file on a disk is offered.
  expect(Object.keys(result.current.host.fileActions.perform ?? {})).toEqual([]);
  await act(settle);
  expect(engineReads.asked.filter(([, path]) => path === '/api/server')).toHaveLength(1);
  expect([result.current.host.fileActions.platform, Object.keys(result.current.host.fileActions.perform ?? {}).sort()]).toEqual(['darwin', ['copy-path', 'reveal']]);
});

it('Send feedback is the host\'s only where the engine offers it to this person, and comes and goes with what it says', async () => {
  // A computer's service, or the hosted one to a signed-in account, names it; a visitor of a shared document, or a
  // deployment that names no API, is told nothing of it: no Feedback, Send feedback or Report bug is shown there.
  const offered = { ...SERVER, features: { ...SERVER.features, feedback: {} } };
  const visitor = { ...SERVER, platform: null, features: { account: { home: '/home' } } };
  expect(feedbackOf(createWorkspace({ server: offered }))).toBeDefined();
  expect(feedbackOf(createWorkspace({ server: visitor }))).toBeUndefined();
  expect(feedbackOf(createWorkspace({ server: null }))).toBeUndefined();
  const said: object = offered;
  const asked: string[] = [];
  const fetch = (async (url: RequestInfo | URL, init: RequestInit = {}) => {
    const path = new URL(String(url)).pathname;
    asked.push(`${init.method ?? 'GET'} ${path}`);
    if (path === '/api/server') return Response.json(said);
    if (path === '/api/feedback') return init.method === 'POST' ? Response.json({ id: 'r1' }, { status: 201 }) : Response.json({ source: 'viewer' });
    return Response.json({});
  }) as typeof globalThis.fetch;
  // Handed what a visitor was told, the host has no port; the engine read again (here: a host with no description of
  // it) says the person may send one now, and the port is there.
  const workspace = createWorkspace({ origin: 'http://one.test', fetch, events: port(), server: visitor });
  const { result } = shellOver(workspace, { described: false });
  expect(result.current.host.feedback).toBeUndefined();
  await act(settle);
  expect(asked.filter(each => each === 'GET /api/server')).toHaveLength(1);
  expect(result.current.host.feedback).toBeDefined();
  expect(await result.current.host.feedback!.send({ kind: 'idea', message: 'Bolts.', include_context: false } as never)).toEqual({ id: 'r1' });
  expect(asked).toContain('POST /api/feedback');
});

it("the appearance is the tab's choice over the system's, on the document, kept in the tab's settings", async () => {
  const tabStore = createTabStore(memoryTabRecord());
  const { result, rerender } = renderHook(({ system }: { system: 'light' | 'dark' }) => useAppearance(tabStore, system), { initialProps: { system: 'light' as 'light' | 'dark' } });
  expect([result.current.colorScheme.preference, result.current.scheme, document.documentElement.classList.contains('dark')]).toEqual(['system', 'light', false]);
  rerender({ system: 'dark' });
  expect([result.current.scheme, document.documentElement.classList.contains('dark'), document.documentElement.style.colorScheme]).toEqual(['dark', true, 'dark']);
  act(() => { result.current.colorScheme.onPreferenceChange('light'); });
  expect([result.current.colorScheme.preference, result.current.scheme, document.documentElement.classList.contains('dark'), tabStore.settings.getSnapshot().appearance])
    .toEqual(['light', 'light', false, 'light']);
  rerender({ system: 'light' });
  rerender({ system: 'dark' });
  expect(result.current.scheme).toBe('light');
});

it("the theme is the person's where the engine keeps it: the tab's copy stands until it is read, then follows it; a choice is kept by the engine", async () => {
  const engineReads = engine();
  engineReads.state.kept = { ...engineReads.state.kept, theme: { mode: 'dark' } };
  const tabStore = createTabStore(memoryTabRecord());
  tabStore.settings.update({ appearance: 'light' });
  const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events: port(), server: SERVER });
  const { result } = renderHook(() => useViewerShell({ workspace,
    tabStore, system: 'light', preferred: ['en'], clipboard: { writeText: async () => {} }, update: { onRestarted() {} } }));
  // Until read: the tab's copy, which the page's first paint drew.
  expect([result.current.viewer.colorScheme!.preference, result.current.scheme]).toEqual(['light', 'light']);
  await act(settle);
  // Read: the person's, on the document, and the tab's copy follows it; nothing is written.
  expect([result.current.viewer.colorScheme!.preference, document.documentElement.classList.contains('dark'), tabStore.settings.getSnapshot().appearance,
    engineReads.settings().filter(([method]) => method === 'PUT')]).toEqual(['dark', true, 'dark', []]);
  await act(async () => { result.current.viewer.colorScheme!.onPreferenceChange('system'); await settle(); });
  expect([result.current.viewer.colorScheme!.preference, engineReads.state.kept.theme, tabStore.settings.getSnapshot().appearance, result.current.scheme])
    .toEqual(['system', { mode: 'system' }, 'system', 'light']);
});

it("a tab's theme an earlier release kept is carried over once where the person has none; System, a choice kept, or an engine that keeps no theme carries nothing", async () => {
  const open = (appearance: 'system' | 'light' | 'dark', kept: { mode: string | null } | undefined) => {
    const engineReads = engine();
    if (kept) engineReads.state.kept = { ...engineReads.state.kept, theme: kept };
    const tabStore = createTabStore(memoryTabRecord());
    tabStore.settings.update({ appearance });
    const workspace = createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events: port(), server: SERVER });
    const view = renderHook(() => useViewerShell({ workspace,
      tabStore, system: 'light', preferred: ['en'], clipboard: { writeText: async () => {} }, update: { onRestarted() {} } }));
    return { ...view, engineReads, themes: () => engineReads.settings().filter(([method, , body]) => method === 'PUT' && (body as { theme?: unknown }).theme).map(([, , body]) => body) };
  };
  // None chosen, the tab's Dark: carried over, once, and shown throughout.
  const carried = open('dark', { mode: null });
  await act(settle);
  await act(settle);
  expect([carried.themes(), carried.engineReads.state.kept.theme, carried.result.current.viewer.colorScheme!.preference]).toEqual([[{ theme: { mode: 'dark' } }], { mode: 'dark' }, 'dark']);
  cleanup();
  // System in the tab: nothing to carry.
  const plain = open('system', { mode: null });
  await act(settle);
  expect([plain.themes(), plain.result.current.viewer.colorScheme!.preference]).toEqual([[], 'system']);
  cleanup();
  // The person chose already: theirs wins, the tab's is not sent.
  const chosen = open('dark', { mode: 'light' });
  await act(settle);
  expect([chosen.themes(), chosen.result.current.viewer.colorScheme!.preference]).toEqual([[], 'light']);
  cleanup();
  // An engine that keeps no theme (an earlier release's): the tab's stands, and nothing is sent it does not know.
  const earlier = open('dark', undefined);
  await act(settle);
  act(() => { earlier.result.current.viewer.colorScheme!.onPreferenceChange('light'); });
  await act(settle);
  expect([earlier.themes(), earlier.result.current.viewer.colorScheme!.preference]).toEqual([[], 'light']);
});

it("Settings' Privacy and Updates rows: Share by link and Automatic updates where the engine answers them, each kept by it", async () => {
  const engineReads = engine();
  engineReads.state.kept = { ...engineReads.state.kept, share: { on: true }, auto_update: { on: true } };
  const { result } = shellOver(createWorkspace({ origin: 'http://one.test', fetch: engineReads.fetch, events: port(), server: SERVER }));
  await act(settle);
  const rows = () => result.current.viewer.appSettings!.map(row => [row.id, row.section ?? 'privacy', row.checked]);
  expect(rows()).toEqual([['analytics', 'privacy', false], ['sharing', 'privacy', true], ['autoUpdate', 'updates', true]]);
  await act(async () => { result.current.viewer.appSettings!.find(row => row.id === 'sharing')!.onCheckedChange(false); await settle(); });
  await act(async () => { result.current.viewer.appSettings!.find(row => row.id === 'autoUpdate')!.onCheckedChange(false); await settle(); });
  expect([rows(), engineReads.state.kept.share, engineReads.state.kept.auto_update]).toEqual([
    [['analytics', 'privacy', false], ['sharing', 'privacy', false], ['autoUpdate', 'updates', false]], { on: false }, { on: false }]);
  cleanup();
  // An engine with no update of its own (a development checkout, the CAD app) answers none: no row.
  const bare = engine();
  bare.state.kept = { ...bare.state.kept, auto_update: null };
  const other = shellOver(createWorkspace({ origin: 'http://one.test', fetch: bare.fetch, events: port(), server: SERVER }));
  await act(settle);
  expect(other.result.current.viewer.appSettings!.map(row => row.id)).toEqual(['analytics']);
});
