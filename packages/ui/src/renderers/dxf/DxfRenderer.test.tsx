import { useState, type ReactNode } from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { createCadClient } from '@cad/core/client';
import { fakeCore, fixtureDxf } from '@cad/core/lib/xbf/__fixtures__/served.js';
import userEvent from '@testing-library/user-event';
import { FileViewer } from '../../../dist/file-viewer/index.js';
import { createDxfRenderer } from '../../../dist/renderers/dxf/index.js';
// Loaded with the file, not inside the first test: the registration imports it lazily.
import '../../../dist/renderers/dxf/DxfRenderer.js';
import SAMPLE from './__fixtures__/sample.drawing.json';
import LAYERED from './__fixtures__/layered.drawing.json';

// The DXF tab's chrome and its answers to the host, mounted the way a host mounts it: the
// FileViewer over the real DXF registration and a real CAD client, whose backend is a fetch that
// answers the document's read and its file's bytes at their version, and an events port that says when the file is
// written again (`rewrite`), read by the page's stand-in for the view core, which draws them as
// the committed drawing (what the core makes of the fixture). Only the core, the canvas's 2D context and PNG
// encoder are stand-ins — what is PAINTED is the browser suite's; what the tab offers, what the
// cursor says and what a host is told are decided here, above the pixels.

const FILE = '/models/sample.dxf';

// Every transform the drawing is painted at, and the layers it was painted without: the picture
// itself is not jsdom's to draw.
const painted = vi.hoisted(() => [] as Array<{ scale: number; offsetX: number; offsetY: number; hidden?: string[] }>);
vi.mock('@cad/core/lib/drawing2d/index.js', async (importOriginal) => {
  const actual = await importOriginal<Record<string, unknown>>();
  return { ...actual, drawDrawing: (_ctx: unknown, _drawing: unknown, { transform, hiddenLayers }: { transform: any, hiddenLayers?: Set<string> }) => {
    painted.push({ ...transform, hidden: [...(hiddenLayers || [])] });
  } };
});

const noop = () => {};
const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } });

// The file as the backend serves it: a test rewrites it (its version), and decides how its next read answers: the
// drawing the core makes of its bytes, or the server's own answer.
let revision = 'one-sample';
let readDrawing: () => unknown = () => SAMPLE;
// What hears the engine's events (the client's events port): `rewrite` writes the file again and says so, as a stream does.
const hearing = new Set<(event: { event: string, data: unknown }) => void>();
const rewrite = (next: string) => {
  revision = next;
  for (const onEvent of [...hearing]) onEvent({ event: 'document', data: { id: 'sample', version: next, files: [] } });
};
const events = { subscribe(_watched: unknown, onEvent: (event: { event: string, data: unknown }) => void) { hearing.add(onEvent); return () => { hearing.delete(onEvent); }; } };
let copied: Promise<string> | string = '';
const context2d = new Proxy({}, { get: (_target, key) => (key === 'canvas' ? undefined : key === 'measureText' ? (text: string) => ({ width: text.length * 7 }) : noop), set: () => true });

beforeEach(() => {
  painted.length = 0;
  revision = 'one-sample';
  readDrawing = () => SAMPLE;
  copied = '';
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => setTimeout(() => callback(performance.now()), 0));
  vi.stubGlobal('cancelAnimationFrame', (handle: number) => clearTimeout(handle));
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: false, media: query, addEventListener: noop, removeEventListener: noop, addListener: noop, removeListener: noop }));
  // jsdom has no Path2D: the drawing's paths are prepared into these, and painted by the stand-in above.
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

/** One pane of the harness: a host, a workspace, host commands and a live binding, and the tab. */
async function openDrawing(destinationKind = 'composer', notice: ReactNode = null, promptFiles?: any, { drawn = true, subject = null as object | null } = {}) {
  const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input));
    if (url.pathname.endsWith('/api/v1/documents')) {
      return json({ documents: [{ entry: { kind: 'dxf', file: FILE, url: '/sample.dxf', hash: revision, bytes: 4096 }, revision }] });
    }
    if (url.pathname.endsWith('/api/v1/server')) return json({ backend: 'cadgen' });
    // The document's read: its one file at the version it is now.
    if (url.pathname.endsWith('/api/documents') && url.searchParams.get('path') === FILE) {
      return json({ id: 'sample', kind: 'dxf', name: 'sample.dxf', version: revision, files: [{ name: 'sample.dxf', size: 4096, version: revision }], exports: [] });
    }
    if (url.pathname.endsWith('/api/documents/sample/file') && url.searchParams.get('name') === 'sample.dxf') {
      const found = await readDrawing();
      return found instanceof Response ? found : new Response(fixtureDxf(found as object), { headers: { 'x-cad-version': revision } });
    }
    return new Response('', { status: 404 });
  });
  const client = createCadClient({ origin: 'http://viewer.test/one', pollIntervalMs: 0, fetch: fetch as typeof globalThis.fetch,
    viewCore: fakeCore({ partOf: () => null }) as never, events });
  await client.refresh();

  let commandSnapshot: Record<string, any> = {};
  const listeners = new Set<() => void>();
  const commands = {
    getSnapshot: () => commandSnapshot,
    subscribe(listener: () => void) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    acknowledge: vi.fn((kind: string, key: string | number) => {
      if (commandSnapshot[kind]?.key !== key) return;
      commandSnapshot = { ...commandSnapshot, [kind]: null };
      for (const listener of listeners) listener();
    })
  };
  const request = (next: Record<string, any>) => act(() => { commandSnapshot = next; for (const listener of listeners) listener(); });

  let controller: any = null;
  const live = { bind(next: unknown) { controller = next; return () => { controller = null; }; } };
  const renderers = [createDxfRenderer({ client, commands, live })];

  const destination = { kind: destinationKind, available: destinationKind !== 'unavailable' };
  const delivered: Array<{ type: string; parts: string[] }> = [];
  const host = {
    promptFiles, ...(subject ? { promptSubject: subject } : {}),
    files: {
      id: 'one',
      stat: async (path: string) => ({ path, name: path.split('/').pop(), kind: 'file', size: 400, extension: 'dxf' })
    },
    navigation: { openFile: noop },
    environment: { colorScheme: 'light' },
    clipboard: { writeText: async (text: Promise<string> | string) => { copied = text; }, readText: async () => '', writeImage: async () => {} },
    promptContext: {
      getSnapshot: () => destination, subscribe: () => noop,
      deliver: async (context: any) => {
        const attachment = context.parts.find((part: any) => part.kind === 'attachment');
        const blob = attachment ? await attachment.content : null;
        delivered.push({ type: blob?.type ?? '', parts: context.parts.map((part: any) => part.kind) });
        return { status: 'added', partIds: context.parts.map((part: any) => part.id) };
      }
    }
  };
  function Pane() {
    const [state, setState] = useState<any>({ renderers: {} });
    // The host's Settings, as `CadViewer` hands it over: drawn by FileViewer over every file.
    return <section data-testid="one"><FileViewer file={FILE} host={host as any} renderers={renderers} state={state} onStateChange={setState} notice={notice}
      settings={<button type="button" aria-label="Settings" />} /></section>;
  }
  render(<Pane />);
  const pane = screen.getByTestId('one');
  if (!drawn) return { pane, dispose: () => client.dispose() };
  const canvas = await waitFor(() => {
    const element = pane.querySelector<HTMLCanvasElement>('[data-drawing-surface] canvas');
    expect(element).not.toBeNull();
    expect(pane.querySelector('[aria-busy="false"]')).not.toBeNull();
    return element!;
  });
  // The fitted picture is on the canvas.
  await waitFor(() => expect(painted.length).toBeGreaterThan(0));
  const refresh = () => act(async () => { await client.refresh(); });
  // A press that lets go where it went down, at a drawing point under the fitted view (the pane is
  // 1200 × 700 at the page's origin).
  const tap = (x: number, y: number, init: Record<string, unknown> = {}) => {
    const { scale, offsetX, offsetY } = painted.at(-1)!;
    const at = { pointerId: 1, pointerType: 'mouse', button: 0, clientX: x * scale + offsetX, clientY: offsetY - y * scale, ...init };
    fireEvent.pointerDown(canvas, at);
    fireEvent.pointerUp(canvas, at);
  };
  return { pane, canvas, commands, request, delivered, refresh, tap, get controller() { return controller; }, dispose: () => client.dispose() };
}

it('Select draws the shared box on a plain drag, one solid blue box taking what it touches whichever way it is drawn, and a Shift drag pans, with the 3D views\' cursor; a tap does not move the view', async () => {
  const drawing = await openDrawing();
  const { canvas, dispose } = drawing;
  const cursor = () => ['cursor-default', 'cursor-grab', 'cursor-grabbing', 'cursor-pointer'].filter(name => canvas.classList.contains(name));
  expect(cursor()).toEqual(['cursor-default']);
  // A secondary press that lets go where it went down is no drag: it opens the view's menu, the framing over bare paper.
  fireEvent.pointerDown(canvas, { pointerId: 2, pointerType: 'mouse', button: 2, clientX: 600, clientY: 350 });
  fireEvent.pointerUp(canvas, { pointerId: 2, pointerType: 'mouse', button: 2, clientX: 600, clientY: 350 });
  expect(cursor()).toEqual(['cursor-default']);
  const menu = await screen.findByRole('menu');
  expect(within(menu).getAllByRole('menuitem').map(item => item.textContent)).toEqual(['Zoom to fit', 'Zoom to selection']);
  fireEvent.keyDown(menu, { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('menu')).toBeNull());
  const fitted = painted.at(-1)!;
  const at = (x: number, y: number) => ({ clientX: x * fitted.scale + fitted.offsetX, clientY: fitted.offsetY - y * fitted.scale });
  // A plain drag right to left across the red circle's rim (handle 33): the box, every viewer's, a solid
  // blue outline while it is drawn, takes the circle it touches; the view stays.
  const press = { pointerId: 1, pointerType: 'mouse', button: 0 };
  const drag = (from: [number, number], to: [number, number]) => {
    fireEvent.pointerDown(canvas, { ...press, ...at(...from) });
    fireEvent.pointerMove(canvas, { ...press, ...at((from[0] + to[0]) / 2, (from[1] + to[1]) / 2) });
    fireEvent.pointerMove(canvas, { ...press, ...at(...to) });
    const { style } = canvas.parentElement!.querySelector<HTMLElement>('[data-box-select]')!;
    const drawn = `${style.borderStyle} ${style.borderColor}`;
    fireEvent.pointerUp(canvas, { ...press, ...at(...to) });
    return drawn;
  };
  expect(drag([36, 42], [33, 39])).toBe('solid rgb(59, 140, 240)');
  const controller = await waitFor(() => { expect(drawing.controller).not.toBeNull(); return drawing.controller; });
  await waitFor(() => expect(controller.readState().selectedEntities).toEqual(['33']));
  expect(painted.at(-1)).toEqual(fitted);
  // The same box left to right looks the same and takes the same circle, after a tap on nothing lets go of it.
  drawing.tap(80, 10);
  await waitFor(() => expect(controller.readState().selectedEntities).toEqual([]));
  expect(drag([33, 39], [36, 42])).toBe('solid rgb(59, 140, 240)');
  await waitFor(() => expect(controller.readState().selectedEntities).toEqual(['33']));
  // A Shift drag pans, as a right, middle, Ctrl or Cmd drag does: a press that wavers no further than a tap moves nothing.
  const shift = { ...press, shiftKey: true };
  fireEvent.pointerDown(canvas, { ...shift, clientX: 600, clientY: 350 });
  fireEvent.pointerMove(canvas, { ...shift, clientX: 602, clientY: 350 });
  expect(painted.at(-1)).toEqual(fitted);
  fireEvent.pointerMove(canvas, { ...shift, clientX: 630, clientY: 350 });
  expect(cursor()).toEqual(['cursor-default']);
  fireEvent.pointerUp(canvas, { ...shift, clientX: 630, clientY: 350 });
  expect(cursor()).toEqual(['cursor-default']);
  await waitFor(() => expect(painted.at(-1)!.offsetX).toBeCloseTo(fitted.offsetX + 30, 6));
  expect(controller.readState().selectedEntities).toContain('33');
  // Resting on what a press would pick (the red circle's rim): the pointing hand, as over a part.
  const { scale, offsetX, offsetY } = painted.at(-1)!;
  fireEvent.pointerMove(canvas, { pointerId: 1, pointerType: 'mouse', clientX: 34 * scale + offsetX, clientY: offsetY - 40 * scale });
  await waitFor(() => expect(cursor()).toEqual(['cursor-pointer']));
  dispose();
});

it("the host's notice shows at the top-right once the drawing is on screen", async () => {
  const { pane, dispose } = await openDrawing('composer', <div role="dialog" aria-label="A notice" />);
  expect(within(pane).getByRole('dialog', { name: 'A notice' }).closest('[data-viewport-top-right]')).not.toBeNull();
  dispose();
});

it("a DXF's strip is Select (in hand), Draw and Measure, its zoom the corner's pill, no Preview; its Display card the Background alone, no rule and no Reset", async () => {
  const { pane, delivered, dispose } = await openDrawing();
  const inPane = within(pane);
  const strip = inPane.getByRole('group', { name: 'Interaction tools' });
  expect(within(strip).getAllByRole('button').map(button => button.getAttribute('aria-label'))).toEqual(['Select', 'Draw', 'Measure']);
  expect(within(strip).getByRole('button', { name: 'Select' }).getAttribute('aria-pressed')).toBe('true');
  // Tools alone, no rule: the drawing's zoom is the corner's pill (`ZoomControl.jsx`).
  expect(strip.querySelector('[data-strip-rule]')).toBeNull();
  expect(pane.querySelector('[data-zoom-pill] [data-zoom-control]')!.textContent).toBe('100%');
  for (const name of ['Orbit', 'Joints', 'Animation', 'Preview', 'Display settings', 'Projection', 'Explode', 'Clip']) {
    expect(inPane.queryByRole('button', { name }), name).toBeNull();
  }
  // Its view settings, the navbar's Display: its card the viewport's Background alone, System (the app's theme); a choice is the person's.
  expect([...pane.querySelectorAll('[data-navbar-view-controls] button')].map(button => button.getAttribute('aria-label'))).toEqual(['Display']);
  const user = userEvent.setup({ skipHover: true, pointerEventsCheck: 0 });
  await user.click(inPane.getByRole('button', { name: 'Display' }));
  const card = document.querySelector<HTMLElement>('[data-display-settings-card]')!;
  expect([[...card.querySelectorAll('[data-settings-row]')].map(row => [row.getAttribute('data-settings-row'), row.querySelector('[data-field-value]')!.textContent]),
    card.querySelectorAll('[data-settings-rule]').length, within(card).queryByRole('button', { name: 'Reset' })]).toEqual([[['background', 'System']], 0, null]);
  // Its dropdown opened as a tap opens it, Dark chosen.
  fireEvent.pointerDown(within(card).getByRole('button', { name: 'Background' }), { button: 0, ctrlKey: false, pointerType: 'mouse' });
  expect(screen.getAllByRole('menuitemradio').map(option => [option.textContent, option.getAttribute('data-state')])).toEqual([['System', 'checked'], ['Light', 'unchecked'], ['Dark', 'unchecked']]);
  fireEvent.click(screen.getByRole('menuitemradio', { name: 'Dark' }));
  await waitFor(() => expect(inPane.getByRole('button', { name: 'Display' }).getAttribute('data-view-background')).toBe('dark'));
  // A drawing always has its Layers (open, or its pill where the view starts it collapsed), one layer its one row.
  expect(pane.querySelector('[data-flat-panel], [data-flat-panel-pill]')).not.toBeNull();
  // Nothing is picked, drawn or measured yet: Quick Edit is its one row, with no attachments, and nothing went anywhere.
  expect([pane.querySelector('[data-quick-edit-box]') !== null, pane.querySelector('[data-quick-edit-context]')]).toEqual([true, null]);
  expect(inPane.queryByRole('button', { name: 'Take snapshot' })).toBeNull();
  expect(delivered).toHaveLength(0);

  // Measure in hand hangs no row under the strip; the drawing row has no placement.
  fireEvent.click(within(strip).getByRole('button', { name: 'Measure' }));
  expect(pane.querySelector('[data-cad-sub-toolbar]')).toBeNull();
  fireEvent.click(within(strip).getByRole('button', { name: 'Draw' }));
  expect(pane.querySelector('[data-annotation-controls]')).not.toBeNull();
  expect(inPane.queryByRole('button', { name: /Placement/ })).toBeNull();
  expect(pane.querySelector('[data-cad-annotation-overlay]')).not.toBeNull();
  dispose();
});

it('Select picks an entity by handle: lit, a Quick Edit chip by type and layer (two of them one chip), and a reference into the file', async () => {
  const drawing = await openDrawing();
  const { pane, tap, dispose } = drawing;
  // The red circle (handle 33) at its rightmost point; Shift adds the bottom edge (handle 2F).
  tap(34, 40);
  const box = await waitFor(() => { const element = pane.querySelector('[data-quick-edit-box]'); expect(element).not.toBeNull(); return element as HTMLElement; });
  expect(within(box).getByText('Circle on 0')).toBeTruthy();
  tap(50, 0, { shiftKey: true });
  // Two references are one chip ("2 refs"), its list naming each.
  await waitFor(() => expect(within(box).getByRole('button', { name: '2 refs' })).toBeTruthy());
  fireEvent.click(within(box).getByRole('button', { name: '2 refs' }));
  const list = await screen.findByRole('dialog', { name: '2 refs' });
  expect([within(list).getByText('Circle on 0'), within(list).getByText('Line on 0')].every(Boolean)).toBe(true);
  fireEvent.keyDown(list, { key: 'Escape' });
  const controller = await waitFor(() => { expect(drawing.controller).not.toBeNull(); return drawing.controller; });
  const state = controller.readState();
  expect(state.selectedEntities).toEqual(['33', '2F']);
  expect(state.selection.map((reference: any) => reference.target.selectors)).toEqual([['h33'], ['h2F']]);
  // The note carries them as references into the drawing, by handle.
  const field = box.querySelector<HTMLElement>('[data-quick-edit-note]')!;
  field.textContent = 'Make this hole 6 mm.';
  fireEvent.input(field);
  fireEvent.click(within(box).getByRole('button', { name: 'Copy Prompt' }));
  await waitFor(() => expect(copied).not.toBe(''));
  const text = await copied;
  expect(text).toContain('/models/sample.dxf#h33');
  expect(text).toContain('/models/sample.dxf#h2F');
  // A tap on nothing lets go (the note, written, keeps the box).
  tap(80, 10);
  await waitFor(() => expect(controller.readState().selectedEntities).toEqual([]));
  expect(within(box).queryByText('Circle on 0')).toBeNull();
  dispose();
});

it("where the host's prompts name the drawing otherwise (a shared model's link), Copy Reference names an entity by it", async () => {
  const link = 'https://cad.example/AbCdEfGhIjKlMnOpQrSt_-';
  const drawing = await openDrawing('clipboard', null, undefined, { subject: { resource: { kind: 'url', url: link } } });
  // A secondary press on the red circle (handle 33): its reference first in the view's menu.
  drawing.tap(34, 40, { pointerId: 2, button: 2 });
  const menu = await screen.findByRole('menu');
  fireEvent.click(within(menu).getByRole('menuitem', { name: 'Copy Reference' }));
  await waitFor(() => expect(copied).not.toBe(''));
  expect(await copied).toBe(`${link}#h33`);
  drawing.dispose();
});

// A finger has no Shift: its tap adds what it lands on and takes out what is picked, and on nothing it clears at once.
// A tap that would take something out waits the double-click window, which a double-click drops: a double-click never
// takes the selection away (`docs/viewer-ux.md`, "Selection and gestures").
it("a finger's tap adds, and takes out what is picked once its window has passed; a double-click never takes the selection away", async () => {
  const drawing = await openDrawing();
  const { canvas, tap, dispose } = drawing;
  const controller = await waitFor(() => { expect(drawing.controller).not.toBeNull(); return drawing.controller; });
  const entities = () => controller.readState().selectedEntities;
  const finger = { pointerType: 'touch' };
  tap(34, 40, finger);
  tap(50, 0, finger);
  expect(entities()).toEqual(['33', '2F']);
  tap(34, 40, finger);
  expect(entities()).toEqual(['33', '2F']);
  await waitFor(() => expect(entities()).toEqual(['2F']));
  tap(80, 10, finger);
  expect(entities()).toEqual([]);
  // A mouse: a double-click on the circle picks it with its first click; its second, which would take it out, waits,
  // and the double-click drops it, so the circle stays picked and nothing is left waiting (Shift adds).
  tap(34, 40);
  tap(34, 40);
  expect(entities()).toEqual(['33']);
  const { scale, offsetX, offsetY } = painted.at(-1)!;
  fireEvent.dblClick(canvas, { clientX: 34 * scale + offsetX, clientY: offsetY - 40 * scale });
  tap(50, 0, { shiftKey: true });
  expect(entities()).toEqual(['33', '2F']);
  dispose();
});

// Escape, a step a press, in every view's order: what is under way, then the tool in hand goes down with what is
// picked kept, and only then what is picked.
it('Escape cancels a measurement under way, then puts the tool in hand down with the pick kept, then lets go of the pick', async () => {
  const drawing = await openDrawing();
  const { canvas, tap, dispose } = drawing;
  const controller = await waitFor(() => { expect(drawing.controller).not.toBeNull(); return drawing.controller; });
  const entities = () => controller.readState().selectedEntities;
  const inHand = () => ['Select', 'Measure'].filter(name => screen.getByRole('button', { name, exact: true }).getAttribute('aria-pressed') === 'true');
  const escape = () => fireEvent.keyDown(canvas, { key: 'Escape' });
  tap(34, 40);
  fireEvent.click(screen.getByRole('button', { name: 'Measure', exact: true }));
  // A measurement's first end, let go: the next two ends measure afresh, the right edge's 60 mm.
  tap(0, 0);
  escape();
  expect([inHand(), entities()]).toEqual([['Measure'], ['33']]);
  tap(100, 0);
  tap(100, 60);
  await screen.findByRole('button', { name: 'Measurement 1: 60.00 mm' });
  escape();
  expect([inHand(), entities()]).toEqual([['Select'], ['33']]);
  escape();
  expect(entities()).toEqual([]);
  dispose();
});

it('a DXF has no snapshot in the navbar, whatever the destination: its note to the agent is Quick Edit\'s', async () => {
  const { pane, dispose } = await openDrawing('clipboard');
  await waitFor(() => expect(pane.querySelector('canvas')).not.toBeNull());
  expect(within(pane).queryByRole('button', { name: 'Take snapshot' })).toBeNull();
  dispose();
});

it('a DXF in a host with no prompt workflow has no snapshot', async () => {
  const { pane, dispose } = await openDrawing('unavailable');
  expect(within(pane).queryByRole('button', { name: 'Take snapshot' })).toBeNull();
  dispose();
});

it('host commands a flat drawing cannot answer are declined in words', async () => {
  const drawing = await openDrawing();
  const { canvas, dispose } = drawing;
  const controller = await waitFor(() => { expect(drawing.controller).not.toBeNull(); return drawing.controller; });
  await expect(controller.select({ selectors: ['h2F'] })).rejects.toThrow(/picked by a person in the viewer under Select/);
  await act(async () => { await controller.clearSelection(); });
  await expect(controller.setCamera({ position: [0, 0, 1], target: [0, 0, 0], up: [0, 1, 0] })).rejects.toThrow(/no camera to pose/);
  await expect(controller.setDisplaySettings({ mode: 'wireframe' })).rejects.toThrow(/one Display setting is its Background/);

  // What it CAN do: report itself, fit again, and hand over a PNG. No zoom command, no zoom readout.
  const state = controller.readState();
  expect(state).toMatchObject({ active: true, loading: false, camera: null, selection: [] });
  expect('zoomPercent' in state).toBe(false);
  expect(controller.setZoom).toBeUndefined();

  const fitted = painted.at(-1)!;
  // A mouse's wheel (in lines, as Firefox's counts: a trackpad's fine pixel steps would pan) zooms.
  fireEvent.wheel(canvas, { deltaY: -Math.log(0.5) / 0.0015 / 16, deltaMode: 1, clientX: 300, clientY: 300 });
  await waitFor(() => expect(painted.at(-1)!.scale).toBeCloseTo(fitted.scale * 0.5, 6));
  await act(async () => { await controller.resetCamera(); });
  expect(painted.at(-1)).toEqual(fitted);

  const blob = await controller.capture();
  expect(blob.type).toBe('image/png');
  expect(HTMLCanvasElement.prototype.toBlob).toHaveBeenCalledWith(expect.any(Function), 'image/png');
  dispose();
});

it('a drawing with layers and blocks has the docked panel and its Layers tab: a layer hidden is not drawn, a block reference is picked from it', async () => {
  readDrawing = () => LAYERED;
  const { pane, dispose } = await openDrawing();
  // The view's panel, a board's: docked at the left, its search, then its one tab, Layers, its title.
  const aside = await waitFor(() => { const element = pane.querySelector<HTMLElement>('[data-flat-panel]'); expect(element).not.toBeNull(); return element!; });
  expect([aside.getAttribute('data-flat-panel'), aside.hidden, aside.getAttribute('aria-label')]).toEqual(['docked', false, 'Drawing panel']);
  expect([within(aside).queryAllByRole('tab').length, aside.querySelector('[data-flat-panel-heading]')!.textContent]).toEqual([0, 'Layers']);
  expect(within(aside).getByRole('tabpanel', { name: 'Layers' })).toBeTruthy();
  const list = aside.querySelector<HTMLElement>('[data-drawing-layers]')!;
  expect([...list.querySelectorAll('[data-layer-row]')].map(row => row.getAttribute('data-layer-row')))
    .toEqual(['CUT', 'BEND', 'ENGRAVE', 'HARDWARE', 'CENTRE']);
  // The Model tree's rows: ONE glyph slot each. A layer's colour takes it; a layer with blocks under it has its
  // chevron there, and its colour after its name; its block references hang a level under it, their slot a block's glyph.
  const slots = (row: Element) => [...row.querySelectorAll('[data-tree-row-glyph]')];
  for (const row of list.querySelectorAll('[data-tree-row]')) expect(slots(row)).toHaveLength(1);
  const centre = list.querySelector('[data-layer-row="CENTRE"]')!;
  expect([centre.firstElementChild!.getAttribute('data-layer-glyph'), centre.querySelector('[data-layer-glyph="mark"]')]).toEqual(['swatch', null]);
  const hardwareRow = list.querySelector('[data-layer-row="HARDWARE"]')!;
  expect([slots(hardwareRow)[0].querySelector('button')?.getAttribute('aria-label'), hardwareRow.querySelector('[data-layer-glyph="swatch"]')])
    .toEqual(['Collapse HARDWARE', null]);
  expect(hardwareRow.querySelector('[data-layer-glyph="mark"]')!.previousElementSibling!.textContent).toBe('HARDWARE');
  const insertRow = list.querySelector('[data-insert-row="99"]')!.closest<HTMLElement>('[data-tree-row]')!;
  expect([insertRow.style.paddingLeft, insertRow.querySelectorAll('[data-tree-guide]').length]).toEqual(['calc(var(--tree-row-pad, 5px) + 10px)', 1]);
  fireEvent.click(list.querySelector('[data-layer-visibility="CENTRE"]')!);
  await waitFor(() => expect(painted.at(-1)!.hidden).toEqual(['CENTRE']));
  // HARDWARE holds the two M5_NUT references; a click picks one, as a tap on the drawing would.
  const inserts = [...list.querySelectorAll('[data-insert-row]')];
  expect(inserts.map(row => row.getAttribute('data-insert-row'))).toEqual(['99', '9B']);
  // Each its block's name, then its handle marked as one (the payload holds no insertion point).
  expect(inserts.map(row => row.textContent)).toEqual(['M5_NUT#99', 'M5_NUT#9B']);
  fireEvent.click(inserts[0]);
  await waitFor(() => expect(within(pane.querySelector('[data-quick-edit-box]') as HTMLElement).getByRole('button', { name: 'Block M5_NUT on HARDWARE' })).toBeTruthy());

  // The panel's search keeps the layers whose names match, and the blocks whose names do, under their layer.
  fireEvent.click(within(aside).getByRole('button', { name: 'Search the drawing' }));
  const search = within(aside).getByRole('textbox', { name: 'Search the drawing' });
  const hits = (kind: string) => [...aside.querySelectorAll(`[data-flat-panel-hit] [data-${kind}-row]`)].map(row => row.getAttribute(`data-${kind}-row`));
  fireEvent.change(search, { target: { value: 'nut' } });
  await waitFor(() => expect(hits('layer')).toEqual(['HARDWARE']));
  expect(hits('insert')).toEqual(['99', '9B']);
  // The match lit in each hit's name, as the Model tree's search lights it.
  expect([...aside.querySelectorAll('[data-insert-row="99"] [data-tree-filter-hit]')].map(hit => hit.textContent).join('')).toBe('NUT');
  // A handle finds its reference, as it is shown or bare.
  fireEvent.change(search, { target: { value: '#9b' } });
  await waitFor(() => expect(hits('insert')).toEqual(['9B']));
  fireEvent.change(search, { target: { value: 'zzz' } });
  await waitFor(() => expect(aside.querySelector('[data-flat-panel-empty]')).not.toBeNull());
  // The search decides the candidates; among them HARDWARE's chevron folds its hits, its own row staying, and
  // the fold holds as the query is edited.
  const hardware = () => aside.querySelector<HTMLElement>('[data-layer-row="HARDWARE"]')!;
  fireEvent.change(search, { target: { value: 'nut' } });
  fireEvent.click(await waitFor(() => within(hardware()).getByRole('button', { name: 'Collapse HARDWARE' })));
  await waitFor(() => expect([hits('layer'), hits('insert')]).toEqual([['HARDWARE'], []]));
  fireEvent.change(search, { target: { value: 'm5' } });
  await waitFor(() => expect(within(hardware()).getByRole('button', { name: 'Expand HARDWARE' })).toBeTruthy());
  expect([hits('layer'), hits('insert')]).toEqual([['HARDWARE'], []]);
  // Cleared, the search's fold goes with it: the layer as the person left it, open. One they fold themselves
  // is opened on its hits by a search, and shut again when it is cleared.
  fireEvent.change(search, { target: { value: '' } });
  await waitFor(() => expect(aside.querySelectorAll('[data-insert-row]')).toHaveLength(2));
  fireEvent.click(within(hardware()).getByRole('button', { name: 'Collapse HARDWARE' }));
  await waitFor(() => expect(aside.querySelectorAll('[data-insert-row]')).toHaveLength(0));
  fireEvent.change(search, { target: { value: 'nut' } });
  await waitFor(() => expect(hits('insert')).toEqual(['99', '9B']));
  fireEvent.change(search, { target: { value: '' } });
  await waitFor(() => expect(within(hardware()).getByRole('button', { name: 'Expand HARDWARE' })).toBeTruthy());
  expect(aside.querySelectorAll('[data-insert-row]')).toHaveLength(0);

  // Its toggle is the navbar's, and hidden it leaves nothing over the drawing; the toggle brings it back.
  const navbar = pane.querySelector<HTMLElement>('[data-viewer-navbar]')!;
  fireEvent.click(within(navbar).getByRole('button', { name: 'Hide panel' }));
  await waitFor(() => expect(pane.querySelector<HTMLElement>('[data-flat-panel]')!.hidden).toBe(true));
  expect(pane.querySelector('[data-flat-panel-pill], [data-inspector-pill]')).toBeNull();
  fireEvent.click(within(navbar).getByRole('button', { name: 'Show panel' }));
  await waitFor(() => expect(pane.querySelector<HTMLElement>('[data-flat-panel]')!.hidden).toBe(false));
  dispose();
});

it('a select-reference request is consumed without a notification', async () => {
  const { pane, commands, request, dispose } = await openDrawing();
  await request({ selectReference: { selector: 'f:plate.make_box1.1', key: 7 } });
  await waitFor(() => expect(commands.getSnapshot().selectReference ?? null).toBeNull());
  expect(commands.acknowledge).toHaveBeenCalledWith('selectReference', 7);
  // Declined silently: no alert, no status, and the drawing is still the drawing.
  expect(within(pane).queryByRole('alert')).toBeNull();
  expect(pane.querySelector('[data-drawing-surface] canvas')).not.toBeNull();
  dispose();
});

it('a drawing the core answers no drawing of is said as a drawing the CAD reader could not read, and an empty one says it is empty', async () => {
  readDrawing = () => ({ ...SAMPLE, primitives: [{ type: 'nurbs-surface', layer: '0', color: null, geometry: [] }] });
  const broken = await openDrawing('composer', null, undefined, { drawn: false });
  const text = (await within(broken.pane).findByRole('alert')).textContent;
  for (const said of [/The drawing could not be read/, /The viewer’s CAD reader failed while reading “\/models\/sample\.dxf”/, /nurbs-surface/, /Retry/]) expect(text).toMatch(said);
  expect(text).not.toMatch(/the model|other open models|3D kernel/i);
  expect(broken.pane.querySelector('[data-viewer-loading]')).toBeNull();
  broken.dispose();
  cleanup();

  readDrawing = () => ({ schemaVersion: SAMPLE.schemaVersion, units: SAMPLE.units, bounds: null, layers: [], entities: [], fonts: [], primitives: [],
    skipped: { '3DSOLID': 2 } });
  const empty = await openDrawing('composer', null, undefined, { drawn: false });
  const said = await waitFor(() => { const found = empty.pane.querySelector('[data-drawing-empty]'); expect(found).not.toBeNull(); return found!; });
  expect(said.textContent).toMatch(/no geometry in its modelspace/);
  // What it holds and does not draw is in its details, as the core names it.
  expect(said.getAttribute('title')).toBe('3DSOLID × 2');
  expect(within(empty.pane).queryByRole('alert')).toBeNull();
  empty.dispose();
});

// Every file has its panel from the first frame: a drawing's Layers while it is read, its rows once it is in, the
// panel open then as it is once the drawing is on screen.
it('a drawing has its Layers from the first frame, open as it stays once the drawing is in', async () => {
  let release = noop;
  readDrawing = () => new Promise(resolve => { release = () => resolve(LAYERED); });
  const { pane, dispose } = await openDrawing('composer', null, undefined, { drawn: false });
  const aside = await waitFor(() => { const element = pane.querySelector<HTMLElement>('aside[data-flat-panel]'); expect(element).not.toBeNull(); return element!; });
  const toggle = () => pane.querySelector('[data-viewer-navbar] [data-navbar-panel]')!.getAttribute('aria-expanded');
  const rows = () => [...aside.querySelectorAll('[data-layer-row]')].map(row => row.getAttribute('data-layer-row'));
  const first = toggle();
  // While it loads, the Layers' placeholder rows in a busy tabpanel, said as loading; gone as the layers arrive.
  const placeholders = () => aside.querySelectorAll('[role="tabpanel"][aria-busy="true"] [data-tree-row-placeholder]').length;
  expect([first, aside.querySelector('[data-flat-panel-heading]')!.textContent, pane.querySelector('[aria-busy="true"]') !== null, rows(), placeholders(),
    within(aside).getByRole('status').textContent]).toEqual(['true', 'Layers', true, [], 6, 'Loading']);
  await act(async () => { release(); });
  await waitFor(() => expect(rows()).toEqual(['CUT', 'BEND', 'ENGRAVE', 'HARDWARE', 'CENTRE']));
  expect([placeholders(), aside.querySelector('[aria-busy="true"]')]).toEqual([0, null]);
  expect(toggle()).toBe(first);
  dispose();
});

it('a rewritten drawing stays on screen while its next version is read, and after one that will not read', async () => {
  const { pane, canvas, dispose } = await openDrawing();
  let release = noop;
  readDrawing = () => new Promise(resolve => { release = () => resolve(LAYERED); });
  // The file written again: the page hears its next version, and reads it.
  rewrite('two-sample');
  // The same drawing on the same canvas, nothing covering it: the update is said top-centre.
  expect(await within(pane).findByText('Updating drawing…', {}, { timeout: 5000 })).toBeTruthy();
  expect(pane.querySelector('[data-drawing-surface] canvas')).toBe(canvas);
  expect(pane.querySelector('[aria-busy="true"]')).not.toBeNull();
  expect(pane.textContent).not.toContain('Reading drawing');
  await act(async () => { release(); });
  await waitFor(() => expect(pane.querySelector('[aria-busy="false"]')).not.toBeNull());
  expect(within(pane).queryByText('Updating drawing…')).toBeNull();

  // A version that will not read leaves the last drawing to use, with the failure beside it.
  readDrawing = () => ({ ...SAMPLE, primitives: 'none' });
  rewrite('three-sample');
  expect(await within(pane).findByText(/couldn’t be read in this page. You’re still viewing the previous version/, {}, { timeout: 5000 })).toBeTruthy();
  expect(pane.querySelector('[data-drawing-surface] canvas')).toBe(canvas);
  expect(pane.textContent).not.toContain('Reading drawing');
  dispose();
});


it('a measurement on a drawing is Measure\'s row\'s chip, and opens no Quick Edit', async () => {
  const { tap, dispose } = await openDrawing('clipboard');
  fireEvent.click(screen.getByRole('button', { name: 'Measure', exact: true }));
  expect(screen.queryByRole('toolbar', { name: 'Measurements' })).toBeNull();
  tap(0, 0);
  tap(100, 0);
  const row = await screen.findByRole('toolbar', { name: 'Measurements' });
  expect(within(row).getByRole('button', { name: 'Measurement 1: 100.00 mm' })).toBeTruthy();
  expect(screen.getByRole('region', { name: 'Quick Edit' }).querySelector('[data-quick-edit-context]')).toBeNull();
  dispose();
});
