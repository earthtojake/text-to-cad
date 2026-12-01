import { useState } from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { createCadClient } from '@cad/core/client';
import { pageToScreen } from '@cad/core/lib/plot2d/plot.js';
import { exportChoices } from '../../export/formats.js';
import { FileViewer } from '../../../dist/file-viewer/index.js';
import { createSchematicRenderer } from '../../../dist/renderers/schematic/index.js';
import { createCadPreferences } from '../../../dist/renderers/workspace/index.js';
import { ExportContext } from '../../../dist/export/context.js';
// Loaded with the file, not inside the first test: the registration imports it lazily.
import '../../../dist/renderers/schematic/SchematicRenderer.js';
import SCHEMATIC from './__fixtures__/schematic.plot.json';

// The schematic tab's chrome and its answers to the host, mounted as a host mounts it: the FileViewer over
// the real registration and a real CAD client, whose backend answers the document's read and its file at their version
// and says when they move (an events port), and a stand-in for the page's KiCad reader that answers the committed
// payload a sheet at a time, as the reader plots one (`__fixtures__/schematic.plot.json`: the reader's divider — the root sheet,
// R1 and R2 between +5V and GND, the MID net, J1 on VOUT, the sheet Load at (127, 57.15), 31.75 x 19.05;
// Load holds C1 and R3). The pixels are the browser suite's; what the tab offers, what it reads, picks and
// shows are decided here.

const frames = vi.hoisted(() => [] as Array<{ scale: number; offsetX: number; offsetY: number }>);
const drawn = vi.hoisted(() => [] as Array<string>);
vi.mock('@cad/core/lib/plot2d/index.js', async (importOriginal) => {
  const actual = await importOriginal<Record<string, unknown>>();
  return {
    ...actual,
    drawPlot: (_ctx: unknown, _layout: unknown, { theme }: { theme: string }) => { drawn.push(theme); },
    drawPlotImages: (_ctx: unknown, _layout: unknown, { transform }: { transform: any }) => { frames.push({ ...transform }); }
  };
});

const noop = () => {};
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const context2d = new Proxy({}, { get: (_target, key) => (key === 'canvas' ? undefined : key === 'measureText' ? (text: string) => ({ width: text.length * 7 }) : noop), set: () => true });
let reads: string[] = [];
const DESTINATION = { kind: 'clipboard', available: true };

/** What the reader answers for a sheet and `index=0`: the one page, with or without the hierarchy's index (a test may hold it). */
let sheetPayload = (url: URL): Response | Promise<Response> => fixturePayload(url);
function fixturePayload(url: URL) {
  const sheet = url.searchParams.get('sheet') || '/';
  const page = SCHEMATIC.sheets.find(one => one.path === sheet);
  if (!page) return json({ error: `divider.kicad_sch has no sheet ${sheet}` }, 400);
  const { schematic, ...rest } = SCHEMATIC;
  return json({ ...rest, sheets: [page], ...(url.searchParams.get('index') === '0' ? {} : { schematic }) });
}

beforeEach(() => {
  frames.length = 0;
  drawn.length = 0;
  reads = [];
  sheetPayload = fixturePayload;
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => setTimeout(() => callback(performance.now()), 0));
  vi.stubGlobal('cancelAnimationFrame', (handle: number) => clearTimeout(handle));
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: false, media: query, addEventListener: noop, removeEventListener: noop, addListener: noop, removeListener: noop }));
  vi.stubGlobal('Path2D', class { constructor() { return new Proxy(this, { get: (target, key) => (key in target ? (target as any)[key] : noop) }); } });
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} });
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(
    { x: 0, y: 0, left: 0, top: 0, right: 1200, bottom: 700, width: 1200, height: 700, toJSON: noop } as DOMRect);
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(context2d as unknown as CanvasRenderingContext2D);
  vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(function (callback, type) {
    setTimeout(() => callback(new Blob(['png'], { type: type || 'image/png' })), 0);
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

// What the pane copied: a Quick Edit's prompt among it.
let copied: string[] = [];
async function open({ colorScheme = 'light', background = 'light', exports = null as ((shown: unknown) => void) | null } = {}) {
  copied = [];
  const file = '/models/divider.kicad_sch';
  // The version the project's files are together (here its second sheet's own too), as the engine's read says it; a
  // save of that sheet moves it, and the engine says so to what hears its events (the client's events port), as a stream does.
  let together = 'one';
  const hearing = new Set<(event: { event: string, data: unknown }) => void>();
  const events = { subscribe(_watched: unknown, onEvent: (event: { event: string, data: unknown }) => void) { hearing.add(onEvent); return () => { hearing.delete(onEvent); }; } };
  const fetch = vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(String(input));
    if (url.pathname.endsWith('/api/v1/documents')) {
      return json({ documents: [{ entry: { kind: 'kicad_sch', file, url: '/divider.kicad_sch', hash: 'one', bytes: 4096 }, revision: 'one' }] });
    }
    if (url.pathname.endsWith('/api/v1/server')) return json({ backend: 'cadgen' });
    // The schematic's document, as the engine reads it and sends its file; the page's reader is a stand-in (below).
    if (url.pathname.endsWith('/api/documents') && url.searchParams.get('path') === file) {
      return json({ id: 'sch', kind: 'kicad_sch', name: 'divider.kicad_sch', version: together, exports: ['pdf', 'svg', 'netlist', 'bom'],
        files: [{ name: 'divider.kicad_sch', size: 11, version: '1-1' }, { name: 'load.kicad_sch', size: 11, version: together }] });
    }
    if (url.pathname.endsWith('/api/documents/sch/file')) {
      return new Response('(kicad_sch)', { headers: { 'x-cad-version': url.searchParams.get('name') === 'load.kicad_sch' ? together : '1-1' } });
    }
    return new Response('', { status: 404 });
  });
  // The page's KiCad reader stood in for: the committed payload's sheet asked for (`?sheet=`, `index=0`), each ask
  // counted as the sheet and index it names, or its refusal in its words.
  const kicadPlotter = { plot: async ({ sheet, index }: { sheet: string | null; index: boolean }) => {
    const url = new URL(`http://reader.test/?${new URLSearchParams({ ...(sheet ? { sheet } : {}), ...(index ? {} : { index: '0' }) })}`);
    reads.push(url.search);
    const response = await sheetPayload(url);
    const body = await response.json();
    if (!response.ok) throw Object.assign(new Error(body.error), body.code ? { code: body.code } : {});
    return body;
  } };
  const client = createCadClient({ origin: 'http://viewer.test/one', pollIntervalMs: 0, fetch: fetch as typeof globalThis.fetch, events });
  await client.refresh();
  let controller: any = null;
  const live = { bind(next: unknown) { controller = next; return () => { controller = null; }; } };
  // The tab's settings: the viewport's Background (Light, the default, unless a test picks).
  const renderers = [createSchematicRenderer({ client, live, kicadPlotter, preferences: createCadPreferences({ initial: { viewportBackground: background as any } }) })];
  const host = {
    files: { id: 'one', stat: async (path: string) => ({ path, name: path.split('/').pop(), kind: 'file', size: 400, extension: 'kicad_sch' }) },
    navigation: { openFile: noop },
    environment: { colorScheme, locale: 'en' },
    clipboard: { writeText: async (text: string | Promise<string>) => { copied.push(await text); }, readText: async () => '', writeImage: async () => {} },
    promptContext: { getSnapshot: () => DESTINATION, subscribe: () => noop, deliver: async () => ({ status: 'copied', partIds: [] }) },
  };
  let latest: any = { renderers: {} };
  function Pane() {
    const [state, setState] = useState<any>(latest);
    latest = state;
    return <section data-testid="pane"><FileViewer file={file} host={host as any} renderers={renderers} state={state} onStateChange={setState} /></section>;
  }
  // A host's Export, which hears what the view publishes (`export/context.ts`).
  render(exports ? <ExportContext.Provider value={exports}><Pane /></ExportContext.Provider> : <Pane />);
  const pane = screen.getByTestId('pane');
  return { pane, get controller() { return controller; }, get state() { return latest; }, dispose: () => client.dispose(), fetch,
    // The project's second sheet saved: its version and the document's move, and the engine says so.
    saved: () => { together = `${together}+`; act(() => { for (const onEvent of [...hearing]) onEvent({ event: 'document', data: { id: 'sch', version: together } }); }); } };
}

const canvasOf = (pane: HTMLElement) => pane.querySelector<HTMLCanvasElement>('[data-schematic-surface] canvas[data-schematic-sheet]')!;
const onSheet = (pane: HTMLElement, sheet: string) => waitFor(() => {
  expect(canvasOf(pane).dataset.schematicSheet).toBe(sheet);
  expect(pane.querySelector('[data-schematic-surface] [aria-busy="false"]')).not.toBeNull();
});
const point = (at: [number, number]) => {
  const [clientX, clientY] = pageToScreen(frames.at(-1)!, at[0], at[1]);
  return { pointerId: 1, pointerType: 'mouse', button: 0, clientX, clientY };
};
const tap = (pane: HTMLElement, at: [number, number], init: Record<string, unknown> = {}) => {
  const event = { ...point(at), ...init };
  fireEvent.pointerDown(canvasOf(pane), event);
  fireEvent.pointerUp(canvasOf(pane), event);
};
/** Zoom in about the pane's middle (jsdom's pane fits the page small): a pick's reach is a few pixels, in millimetres. */
const zoomIn = async (pane: HTMLElement) => {
  const before = frames.at(-1)!.scale;
  fireEvent.wheel(canvasOf(pane), { deltaY: -700, clientX: 600, clientY: 350 });
  await waitFor(() => expect(frames.at(-1)!.scale).toBeGreaterThan(before * 2));
};
const box = (pane: HTMLElement) => pane.querySelector<HTMLElement>('[data-quick-edit-box]');
const selected = (controller: any) => controller.readState().selection.map((reference: any) => reference.target.selectors[0]);
const controllerOf = (view: { controller: any }) => waitFor(() => { expect(view.controller).not.toBeNull(); return view.controller; });

it('opens on the root sheet, read with the index, drawn in the theme, its panel the Parts, the Nets, then the Hierarchy, and its zoom the corner pill', async () => {
  const view = await open();
  const { pane } = view;
  await onSheet(pane, '/');
  expect(reads).toEqual(['?sheet=%2F']);
  await waitFor(() => expect(drawn.includes('light')).toBe(true));
  const tools = within(pane).getByRole('group', { name: 'Interaction tools' });
  expect([...tools.querySelectorAll(':scope button[aria-pressed]')].map(button => button.getAttribute('aria-label'))).toEqual(['Select', 'Draw', 'Measure']);
  // Its zoom is the corner's pill.
  expect(pane.querySelector('[data-zoom-pill] [data-zoom-control]')!.textContent).toBe('100%');
  // The panel: one search over every tab, its icon at the head row's right end (its box in its place once pressed),
  // the Parts open first.
  const panel = pane.querySelector<HTMLElement>('[data-flat-panel]')!;
  fireEvent.click(within(panel).getByRole('button', { name: 'Search the schematic' }));
  expect((within(panel).getByRole('textbox', { name: 'Search the schematic' }) as HTMLInputElement).placeholder).toBe('Search');
  fireEvent.keyDown(within(panel).getByRole('textbox', { name: 'Search the schematic' }), { key: 'Escape' });
  expect(within(panel).getAllByRole('tab').map(tab => [tab.querySelector('[data-flat-panel-tab-name]')!.textContent, tab.getAttribute('aria-selected')])).toEqual([['Parts', 'true'], ['Nets', 'false'], ['Hierarchy', 'false']]);
  fireEvent.click(within(panel).getByRole('tab', { name: 'Hierarchy' }));
  // The Hierarchy: the root by its file's name, Load under it, the root shown.
  const rows = [...pane.querySelectorAll<HTMLElement>('[data-schematic-sheet-row]')];
  expect(rows.map(row => [row.dataset.schematicSheetRow, row.textContent])).toEqual([['/', 'divider1'], ['/Load/', 'Load2']]);
  expect(within(rows[0]).getByRole('button', { name: 'Show sheet divider' }).getAttribute('aria-current')).toBe('page');
  // The Model tree's rows: the root's chevron, a leaf sheet's glyph, each in the one slot; the file in a tooltip, never a native title.
  expect(rows.map(row => [row.querySelectorAll('[data-tree-row-glyph]').length, Boolean(row.firstElementChild!.querySelector('button[aria-expanded]')), Boolean(row.firstElementChild!.querySelector('svg'))]))
    .toEqual([[1, true, true], [1, false, true]]);
  expect(pane.querySelector('[data-flat-panel-section="hierarchy"] [title]')).toBeNull();
  const loadButton = within(rows[1]).getByRole('button', { name: 'Show sheet Load' });
  fireEvent.pointerMove(loadButton, { pointerType: 'mouse' });
  expect((await screen.findByRole('tooltip')).textContent).toMatch(/\.kicad_sch$/);
  fireEvent.pointerLeave(loadButton, { pointerType: 'mouse' });
  await waitFor(() => expect(screen.queryByRole('tooltip')).toBeNull());
  // Its rows walk by every tree's keys (`tree-keys`): Down to Load, Left up to the root, Left again shuts it, Right opens it.
  const rootButton = within(rows[0]).getByRole('button', { name: 'Show sheet divider' });
  const sheets = () => [...pane.querySelectorAll<HTMLElement>('[data-schematic-sheet-row]')].map(row => row.dataset.schematicSheetRow);
  rootButton.focus();
  fireEvent.keyDown(rootButton, { key: 'ArrowDown' });
  expect(document.activeElement).toBe(loadButton);
  fireEvent.keyDown(loadButton, { key: 'ArrowLeft' });
  expect(document.activeElement).toBe(rootButton);
  fireEvent.keyDown(rootButton, { key: 'ArrowLeft' });
  expect(sheets()).toEqual(['/']);
  fireEvent.keyDown(rootButton, { key: 'ArrowRight' });
  expect(sheets()).toEqual(['/', '/Load/']);
  // The Parts: a block per sheet, shut while it holds several parts; the Nets a list of their own.
  const blocks = [...pane.querySelectorAll<HTMLElement>('[data-flat-panel-section="parts"] [data-schematic-row]')].map(row => row.dataset.schematicRow);
  expect(blocks).toEqual(['sheet:/', 'sheet:/Load/']);
  expect([...pane.querySelectorAll<HTMLElement>('[data-flat-panel-section="nets"] [data-schematic-row]')].map(row => row.dataset.schematicRow))
    .toEqual(['net:/MID', 'net:+5V', 'net:GND', 'net:VOUT', 'group:unconnected']);
  expect(pane.querySelector('[data-schematic-row="part:R1"]')).toBeNull();
  // Its Export is KiCad's: the PDF, the SVGs, the netlist and the BOM.
  expect(exportChoices({ file: '/models/divider.kicad_sch', planar: false }).map(choice => choice.format)).toEqual(['pdf', 'svg', 'netlist', 'bom']);
  expect((await controllerOf(view)).readState().schematicDisplay).toEqual({ sheet: '/', border: true });
  view.dispose();
});

it('a sheet is shown from the Hierarchy and by a double-click on its symbol, each read once, each kept where it was left', async () => {
  const user = userEvent.setup();
  const view = await open();
  const { pane } = view;
  await onSheet(pane, '/');
  // The root zoomed in before leaving it: coming back finds it as it was left.
  await zoomIn(pane);
  const left = { ...frames.at(-1)! };
  await user.click(within(pane).getByRole('tab', { name: 'Hierarchy' }));
  await user.click(within(pane).getByRole('button', { name: 'Show sheet Load' }));
  await onSheet(pane, '/Load/');
  expect(reads).toEqual(['?sheet=%2F', '?sheet=%2FLoad%2F&index=0']);
  // No trail under the strip: the Hierarchy is the way back up.
  expect(pane.querySelector('[data-schematic-trail]')).toBeNull();
  const fitted = { ...frames.at(-1)! };
  expect(fitted.scale).toBeLessThan(left.scale);
  // A sheet found by the panel's search is shown from its hit, the tree stepping aside.
  fireEvent.click(within(pane).getByRole('button', { name: 'Search the schematic' }));
  fireEvent.change(within(pane).getByRole('textbox', { name: 'Search the schematic' }), { target: { value: 'divid' } });
  await waitFor(() => expect([...pane.querySelectorAll('[data-flat-panel-section="hierarchy"] [data-flat-panel-hit] [data-tree-filter-hit]')].map(hit => hit.textContent).join('')).toBe('divid'));
  await user.click(within(pane.querySelector<HTMLElement>('[data-flat-panel-section="hierarchy"] [data-flat-panel-hit]')!).getByRole('button', { name: 'Show sheet divider' }));
  await onSheet(pane, '/');
  await waitFor(() => expect(frames.at(-1)).toEqual(left));
  // The sheet's symbol, double-clicked, enters it: read before, so read no more.
  fireEvent.dblClick(canvasOf(pane), point([140, 66]));
  await onSheet(pane, '/Load/');
  expect(reads).toHaveLength(2);
  expect((await controllerOf(view)).readState().schematicDisplay.sheet).toBe('/Load/');
  // Each sheet's view is kept with the file, so a reopen finds the root where it was left.
  await waitFor(() => expect(JSON.stringify(view.state)).toContain(`"views":{"/":{"scale":${left.scale}`));
  // The menu over bare paper in a sheet entered goes up one; Zoom to fit is there too.
  const right = { ...point([20, 20]), button: 2, pointerId: 3 };
  fireEvent.pointerDown(canvasOf(pane), right);
  fireEvent.pointerUp(canvasOf(pane), right);
  const menu = await screen.findByRole('menu');
  expect(within(menu).getAllByRole('menuitem').map(item => item.textContent)).toEqual(['Up one sheet', 'Zoom to fit', 'Zoom to selection']);
  await user.click(within(menu).getByRole('menuitem', { name: 'Up one sheet' }));
  await onSheet(pane, '/');
  view.dispose();
});

// A double-click fits under Select alone, as in every view: under Measure (or Draw) it is the tool's.
it('a double-click on bare paper fits under Select, and under Measure leaves the view where it is', async () => {
  const user = userEvent.setup();
  const view = await open();
  const { pane } = view;
  await onSheet(pane, '/');
  const fitted = { ...frames.at(-1)! };
  await zoomIn(pane);
  const zoomed = { ...frames.at(-1)! };
  await user.click(within(pane.querySelector<HTMLElement>('[data-cad-toolbar]')!).getByRole('button', { name: /^Measure/ }));
  fireEvent.dblClick(canvasOf(pane), point([20, 20]));
  await new Promise(resolve => requestAnimationFrame(resolve));
  expect(frames.at(-1)!.scale).toBe(zoomed.scale);
  await user.click(within(pane.querySelector<HTMLElement>('[data-cad-toolbar]')!).getAllByRole('button', { name: /^Select/ })[0]);
  fireEvent.dblClick(canvasOf(pane), point([20, 20]));
  await waitFor(() => expect(frames.at(-1)!.scale).toBe(fitted.scale));
  view.dispose();
});

it('a press picks what is under it and reveals its row; a net from the Nets lights; a part on another sheet shows that sheet; nothing of a pick under the lists', async () => {
  const user = userEvent.setup();
  const view = await open();
  const { pane } = view;
  await onSheet(pane, '/');
  const controller = await controllerOf(view);
  await zoomIn(pane);
  // R1's body, in the middle of its symbol: its part, its chip, its block opened and its row brought into view; the panel draws no pane of it.
  tap(pane, [101.6, 59.69]);
  await waitFor(() => expect(selected(controller)).toEqual(['#R1']));
  expect([pane.querySelector('[data-schematic-detail-head]'), pane.querySelector('[data-flat-panel-detail]')]).toEqual([null, null]);
  await waitFor(() => expect(pane.querySelector('[data-schematic-row="part:R1"] button[aria-pressed="true"]')).not.toBeNull());
  // The MID label's text, then its wire to the sheet: each by its uuid.
  tap(pane, [115.2, 63.4]);
  await waitFor(() => expect(selected(controller)).toEqual(['#label:5c4e0000-0000-4000-8000-0000000000a2']));
  tap(pane, [124, 64.77]);
  await waitFor(() => expect(selected(controller)).toEqual(['#wire:5c4e0000-0000-4000-8000-0000000000a1']));
  // Nothing: nothing.
  tap(pane, [20, 20]);
  await waitFor(() => expect(selected(controller)).toEqual([]));
  // /MID pressed in the Nets: the net selected, on the sheet shown.
  await user.click(within(pane).getByRole('tab', { name: 'Nets' }));
  await user.click(within(pane.querySelector<HTMLElement>('[data-schematic-row="net:/MID"]')!).getByRole('button', { name: 'Select /MID' }));
  expect(selected(controller)).toEqual(['#net:/MID']);
  expect(canvasOf(pane).dataset.schematicSheet).toBe('/');
  // C1 is on Load alone: pressed in the Parts, Load is shown, at its own view.
  await user.click(within(pane).getByRole('tab', { name: 'Parts' }));
  await user.click(within(pane.querySelector<HTMLElement>('[data-schematic-row="sheet:/Load/"]')!).getByRole('button', { name: 'Expand Load' }));
  await user.click(within(pane.querySelector<HTMLElement>('[data-schematic-row="part:C1"]')!).getByRole('button', { name: 'Select C1' }));
  await onSheet(pane, '/Load/');
  expect(selected(controller)).toEqual(['#C1']);
  // A double-click frames it there.
  const atView = { ...frames.at(-1)! };
  await user.dblClick(within(pane.querySelector<HTMLElement>('[data-schematic-row="part:C1"]')!).getByRole('button', { name: 'Select C1' }));
  await waitFor(() => expect(frames.at(-1)!.scale).toBeGreaterThan(atView.scale));
  // Selected from outside, it shows its sheet too.
  await controller.select('#R1');
  await onSheet(pane, '/');
  await controller.select('#C1');
  await onSheet(pane, '/Load/');
  expect(selected(controller)).toEqual(['#C1']);
  await expect(controller.select('#R99')).rejects.toThrow(/Not in this schematic: #R99/);
  view.dispose();
});

// A finger has no Shift: its tap adds what it lands on and takes out what is picked (once a double tap's window has
// passed, `docs/viewer-ux.md`, "Selection and gestures"); on bare paper it clears at once.
it("a finger's tap adds what it lands on and takes out what is picked, once its window has passed; on bare paper it clears at once", async () => {
  const view = await open();
  const { pane } = view;
  await onSheet(pane, '/');
  const controller = await controllerOf(view);
  await zoomIn(pane);
  const finger = { pointerType: 'touch' };
  const wire = '#wire:5c4e0000-0000-4000-8000-0000000000a1';
  tap(pane, [101.6, 59.69], finger);
  tap(pane, [124, 64.77], finger);
  expect(selected(controller)).toEqual(['#R1', wire]);
  tap(pane, [101.6, 59.69], finger);
  expect(selected(controller)).toEqual(['#R1', wire]);
  await waitFor(() => expect(selected(controller)).toEqual([wire]));
  tap(pane, [20, 20], finger);
  expect(selected(controller)).toEqual([]);
  view.dispose();
});

it("a plain drag under Select draws the shared box, taking what it touches whichever way it is drawn; Shift at its release adds; a Shift drag pans", async () => {
  const view = await open();
  const { pane } = view;
  await onSheet(pane, '/');
  const controller = await controllerOf(view);
  await zoomIn(pane);
  const canvas = canvasOf(pane);
  const drag = (from: [number, number], to: [number, number], init: Record<string, unknown> = {}, release: Record<string, unknown> = {}) => {
    fireEvent.pointerDown(canvas, { ...point(from), ...init });
    fireEvent.pointerMove(canvas, { ...point([(from[0] + to[0]) / 2, (from[1] + to[1]) / 2]), ...init });
    fireEvent.pointerMove(canvas, { ...point(to), ...init });
    fireEvent.pointerUp(canvas, { ...point(to), ...init, ...release });
  };
  // A sliver drawn right to left across the MID wire's middle: the wire it touches.
  drag([124.5, 65.5], [123.5, 64]);
  await waitFor(() => expect(selected(controller)).toEqual(['#wire:5c4e0000-0000-4000-8000-0000000000a1']));
  // Shift at the release adds the MID label's text it touches.
  drag([115.6, 63.8], [114.8, 63], {}, { shiftKey: true });
  await waitFor(() => expect(selected(controller)).toEqual(['#wire:5c4e0000-0000-4000-8000-0000000000a1', '#label:5c4e0000-0000-4000-8000-0000000000a2']));
  // Over empty paper it takes nothing, in place of it all.
  drag([20, 20], [30, 30]);
  await waitFor(() => expect(selected(controller)).toEqual([]));
  // The same sliver left to right takes the same wire: the box takes what it touches, whichever way it is drawn.
  drag([123.5, 64], [124.5, 65.5]);
  await waitFor(() => expect(selected(controller)).toEqual(['#wire:5c4e0000-0000-4000-8000-0000000000a1']));
  // One round the whole sheet takes R1 and the wire.
  drag([0, 0], [400, 300]);
  await waitFor(() => expect(selected(controller)).toEqual(expect.arrayContaining(['#R1', '#wire:5c4e0000-0000-4000-8000-0000000000a1'])));
  // A drag with Shift held from its press pans, and draws no box.
  const before = { ...frames.at(-1)! };
  drag([20, 20], [30, 30], { shiftKey: true });
  expect(pane.querySelector('[data-box-select]')).toBeNull();
  await waitFor(() => expect(frames.at(-1)!.offsetX).not.toBe(before.offsetX));
  view.dispose();
});

it("Select's filter is KiCad's boxes in one row's submenu, each its name alone; without Pins a press on a pin inside its body takes the symbol", async () => {
  const user = userEvent.setup();
  const view = await open();
  const { pane } = view;
  await onSheet(pane, '/');
  const controller = await controllerOf(view);
  await user.click(within(pane).getByRole('button', { name: 'Filter: everything' }));
  // One row, Filter, its summary at its right; its submenu All, a rule, then the kinds in one column, no Locked items.
  const row = await waitFor(() => { const found = document.querySelector<HTMLElement>('[data-select-filter-row]'); expect(found).not.toBeNull(); return found!; });
  expect(row.getAttribute('aria-label')).toBe('Filter: All');
  await user.click(row);
  const menu = await waitFor(() => { const found = document.querySelector<HTMLElement>('[data-slot=dropdown-menu-sub-content][aria-label="Filter"]'); expect(found).not.toBeNull(); return found!; });
  expect([...menu.querySelectorAll('[data-select-filter], [role=separator]')].map(item => item.getAttribute('data-select-filter') ?? 'rule'))
    .toEqual(['all', 'rule', 'symbols', 'pins', 'wires', 'labels', 'sheets', 'other']);
  expect([within(menu).getAllByRole('menuitemcheckbox')[0].textContent, menu.querySelectorAll('[data-select-filter] svg:not(.lucide-check):not(.lucide-minus)').length]).toEqual(['All', 0]);
  const badge = () => within(pane).getByRole('button', { name: 'Select' }).querySelector('[data-tool-icon-badge]')?.getAttribute('data-tool-icon-badge') ?? '';
  expect(badge()).toBe('');
  // jsdom has no geometry for a submenu's pointer grace area: the keyboard ticks, the same handler.
  within(menu).getByRole('menuitemcheckbox', { name: 'Pins' }).focus();
  await user.keyboard('{Enter}');
  expect(row.getAttribute('aria-label')).toBe('Filter: 5 of 6');
  // Select's button wears the funnel while some kinds are unticked.
  expect(badge()).toBe('filter');
  await user.keyboard('{Escape}');
  await zoomIn(pane);
  tap(pane, [101.6, 57.1]);
  await waitFor(() => expect(selected(controller)).toEqual(['#R1']));
  view.dispose();
});

it('the sheet is drawn in the viewport\'s theme: System by default, so dark in the dark app and light in the light app, and a stored Follow theme read as System; dark where the Background is Dark; the view a snapshot replays names no theme', async () => {
  const light = await open({ colorScheme: 'dark' });
  await onSheet(light.pane, '/');
  expect([drawn.includes('dark'), light.pane.querySelector('[data-viewport-scheme]')!.getAttribute('data-viewport-scheme')]).toEqual([true, 'dark']);
  light.dispose();
  cleanup();
  drawn.length = 0;
  const old = await open({ colorScheme: 'dark', background: 'theme' });
  await onSheet(old.pane, '/');
  expect([drawn.includes('dark'), old.pane.querySelector('[data-viewport-scheme]')!.getAttribute('data-viewport-scheme')]).toEqual([true, 'dark']);
  old.dispose();
  cleanup();
  drawn.length = 0;
  const view = await open({ colorScheme: 'light', background: 'dark' });
  await onSheet(view.pane, '/');
  await waitFor(() => expect(drawn.includes('dark')).toBe(true));
  expect((await controllerOf(view)).readState().schematicDisplay).toEqual({ sheet: '/', border: true });
  view.dispose();
});

it("a note on a pick is the note, the file and the pick, with no snapshot packet: cad draws no still of a schematic", async () => {
  const view = await open();
  const { pane } = view;
  await onSheet(pane, '/');
  const controller = await controllerOf(view);
  await zoomIn(pane);
  tap(pane, [101.6, 59.69]);
  await waitFor(() => expect(selected(controller)).toEqual(['#R1']));
  const quickEdit = await waitFor(() => { expect(box(pane)).not.toBeNull(); return box(pane)!; });
  const note = within(quickEdit).getByRole('textbox', { name: 'Describe your changes' });
  note.textContent = 'Make R1 10k.';
  fireEvent.input(note);
  fireEvent.click(within(quickEdit).getByRole('button', { name: 'Copy Prompt' }));
  await waitFor(() => expect(copied.at(-1)).toContain('#R1'));
  expect(copied.at(-1)!.startsWith('Make R1 10k.')).toBe(true);
  expect(copied.at(-1)).toMatch(/^File: /m);
  expect(copied.at(-1)).not.toMatch(/Snapshot JSON|cad snapshot|```json/);
  view.dispose();
});

it("a new version reads the index with the sheet on screen behind it, which stays until it lands; a sheet read before is read again only as it is shown", async () => {
  const user = userEvent.setup();
  const view = await open();
  const { pane } = view;
  await onSheet(pane, '/');
  await user.click(within(pane).getByRole('tab', { name: 'Hierarchy' }));
  await user.click(within(pane).getByRole('button', { name: 'Show sheet Load' }));
  await onSheet(pane, '/Load/');
  expect(reads).toEqual(['?sheet=%2F', '?sheet=%2FLoad%2F&index=0']);
  // The next read is held: the sheet on screen stays, updating.
  let answer: (() => void) | null = null;
  sheetPayload = url => new Promise<Response>((resolve) => { answer = () => resolve(fixturePayload(url)); });
  view.saved();
  await waitFor(() => expect(answer).not.toBeNull());
  expect(reads.at(-1)).toBe('?sheet=%2FLoad%2F');
  expect(canvasOf(pane).dataset.schematicSheet).toBe('/Load/');
  expect(pane.querySelector('[data-schematic-surface] [aria-busy="true"]')).not.toBeNull();
  await act(async () => { answer!(); });
  await onSheet(pane, '/Load/');
  sheetPayload = fixturePayload;
  // The root, read at the version before, is this version's to read again as it is shown.
  await user.click(within(pane).getByRole('button', { name: 'Show sheet divider' }));
  await onSheet(pane, '/');
  expect(reads.slice(2)).toEqual(['?sheet=%2FLoad%2F', '?sheet=%2F&index=0']);
  view.dispose();
});

it("a sheet that would not read leaves the sheet on screen, the refusal beside it, and a later version that would not read leaves it too", async () => {
  const user = userEvent.setup();
  const view = await open();
  const { pane } = view;
  await onSheet(pane, '/');
  sheetPayload = url => (url.searchParams.get('sheet') === '/Load/' ? json({ error: 'load.kicad_sch is not a readable KiCad schematic' }, 400) : fixturePayload(url));
  await user.click(within(pane).getByRole('tab', { name: 'Hierarchy' }));
  await user.click(within(pane).getByRole('button', { name: 'Show sheet Load' }));
  const alert = await within(pane).findByRole('alert');
  expect(alert.textContent).toContain('Couldn’t read the sheet');
  expect(alert.textContent).toContain('Sheet “Load” could not be read (load.kicad_sch is not a readable KiCad schematic).');
  expect(alert.textContent).toContain('The schematic shown is still the one before.');
  expect(canvasOf(pane).dataset.schematicSheet).toBe('/');
  await user.click(within(pane).getByRole('button', { name: 'Show sheet divider' }));
  await waitFor(() => expect(within(pane).queryByRole('alert')).toBeNull());
  sheetPayload = () => json({ error: 'divider.kicad_sch is not a readable KiCad schematic' }, 400);
  view.saved();
  expect((await within(pane).findByRole('alert', {}, { timeout: 4000 })).textContent).toContain('Couldn’t read the latest version');
  expect(canvasOf(pane).dataset.schematicSheet).toBe('/');
  view.dispose();
});

it("a schematic the engine reads offers its document's Export, at the version on screen", async () => {
  const published: any[] = [];
  const view = await open({ exports: shown => published.push(shown) });
  await onSheet(view.pane, '/');
  await waitFor(() => expect(published.at(-1)).toBeTruthy());
  const shown = published.at(-1);
  expect([shown.doc, shown.revision, shown.file, [...shown.exports.formats]]).toEqual(['sch', 'one', '/models/divider.kicad_sch', ['pdf', 'svg', 'netlist', 'bom']]);
  view.dispose();
});

it("a sheet whose file moved since the document was read has the document opened again, and is read of that: the sheets read before are kept where no file moved", async () => {
  const user = userEvent.setup();
  const view = await open();
  const { pane } = view;
  await onSheet(pane, '/');
  const opens = () => view.fetch.mock.calls.filter(([input]) => new URL(String(input)).pathname.endsWith('/api/documents')).length;
  const before = opens();
  // The sheet's read finds its file moved, once (as the document's `read` refuses one written since its listing).
  let refusals = 0;
  sheetPayload = (url) => {
    if (url.searchParams.get('sheet') !== '/Load/' || refusals) return fixturePayload(url);
    refusals += 1;
    return json({ error: 'load.kicad_sch changed while it was read.', code: 'cad-document-moved' }, 409);
  };
  await user.click(within(pane).getByRole('tab', { name: 'Hierarchy' }));
  await user.click(within(pane).getByRole('button', { name: 'Show sheet Load' }));
  await onSheet(pane, '/Load/');
  expect(opens()).toBe(before + 1);
  expect(within(pane).queryByRole('alert')).toBeNull();
  // The listing it was opened to again names the same files at the same versions: the root, plotted before, is not again.
  expect(reads).toEqual(['?sheet=%2F', '?sheet=%2FLoad%2F&index=0', '?sheet=%2FLoad%2F&index=0']);
  view.dispose();
});
