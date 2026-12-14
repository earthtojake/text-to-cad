import { useState } from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import * as THREE from 'three';
import { createCadClient } from '@cad/core/client';
import { FileViewer } from '../../../dist/file-viewer/index.js';
import { createRobotRenderer } from '../../../dist/renderers/robot/index.js';
// Loaded with the file, not inside the first test: the registration imports it lazily.
import '../../../dist/renderers/robot/RobotRenderer.js';
import { fixtureGlb, fixturePayload } from './__tests__/robotFixtures.js';


// The robot renderer's tools and tool stack, mounted the way a host mounts it: the FileViewer over the
// real robot registration, a real CAD client whose backend is a fetch answering what the server answers
// (the resolved robot payload and the stored meshes it names), the
// real robot loader and the real robot scene graph (three.js objects need no WebGL). What is stood in
// for is the WebGL viewport alone — `ShellViewport` is a box that hands the renderer's overlay its
// viewport — and the two overlays that only draw into it: the Position knobs (present or not is the
// contract here, their drawing is the browser suite's) and the pointer pick, whose tap is a real ray
// through the real scene.

const FILE = '/models/arm.urdf';
// The checked-in native payload, narrowed to the two links and one control this tool flow uses.
// Its primitive GLBs are the exact objects the server wrote for the fixture description.
const robotPayload = () => {
  const robot = fixturePayload('arm.urdf');
  robot.root = 'base';
  robot.links = robot.links.filter((link: any) => ['base', 'upper_arm'].includes(link.name));
  robot.joints = robot.joints.filter((joint: any) => joint.name === 'shoulder');
  robot.visuals = robot.visuals.filter((visual: any) => ['base', 'upper_arm'].includes(visual.link));
  robot.articulation.controls = robot.articulation.controls.filter((control: any) => control.id === 'shoulder');
  robot.articulation.joints = robot.articulation.joints.filter((joint: any) => joint.id === 'shoulder')
    .map((joint: any) => ({ ...joint, parent: null }));
  robot.articulation.carries = { shoulder: ['upper_arm'] };
  robot.articulation.handles = robot.articulation.handles.filter((handle: any) => handle.id === 'shoulder');
  robot.articulation.opening = { shoulder: 0 };
  return robot;
};
let nextRobot = 0;

// ---- the WebGL stand-ins ------------------------------------------------------------------------
const picks = vi.hoisted(() => ({ latest: null as null | { enabled: boolean; scene: any; onPick: (hit: unknown, modifiers: { multiSelect: boolean }) => void } }));
// The scene Preview's own viewport draws, while it is open (`PreviewView.jsx`).
const previewView = vi.hoisted(() => ({ scene: null as any }));
vi.mock('../../../dist/renderers/kit/shell/ShellViewport.js', async () => {
  const { createElement, forwardRef: forward, useImperativeHandle: handle, useRef: ref } = await import('react');
  return {
    default: forward(function ShellViewport({ children, preview, scene }: { children?: (viewport: object) => unknown, preview?: boolean, scene?: any }, viewerRef) {
      const runtimeRef = ref(null), hostRef = ref(null), mountRef = ref(null);
      if (preview) previewView.scene = scene ?? null;
      handle(viewerRef, () => ({
        prepareViewSettings: async () => {}, presentViewSettings() {}, requestRender() {}, syncSceneBounds() {},
        getPerspective: () => null, captureScreenshotBlob: async () => new Blob(['png'], { type: 'image/png' }),
      }), []);
      const viewport = { runtimeRef, hostRef, mountRef, viewerReadyTick: 1, commitScene: () => true };
      return createElement('div', { ref: hostRef, 'data-test-viewport': '' },
        createElement('canvas', null), typeof children === 'function' ? children(viewport) : children);
    }),
  };
});
vi.mock('../../../dist/renderers/kit/tools/pose/JointHandleOverlay.js', async () => {
  const { createElement } = await import('react');
  return { default: () => createElement('div', { 'data-cad-joint-handles': '' }) };
});
vi.mock('../../../dist/renderers/kit/tools/select/usePointerPick.js', async (importOriginal) => {
  const actual = await importOriginal<Record<string, unknown>>();
  return { ...actual, PointerPick: (props: any) => { picks.latest = props; return null; } };
});

const noop = () => {};
beforeEach(() => {
  picks.latest = null;
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => setTimeout(() => callback(performance.now()), 0));
  vi.stubGlobal('cancelAnimationFrame', (handle: number) => clearTimeout(handle));
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: false, media: query, addEventListener: noop, removeEventListener: noop, addListener: noop, removeListener: noop }));
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} });
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(
    { x: 0, y: 0, left: 0, top: 0, right: 1200, bottom: 720, width: 1200, height: 720, toJSON: noop } as DOMRect);
  Element.prototype.scrollIntoView ??= noop;
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

async function openRobot({ phone = false } = {}) {
  // The file as the catalog lists it now: a save is a new revision, under a new version of its URL,
  // and the loader reads the server's resolved payload for that revision.
  const id = ++nextRobot;
  const served = { revision: 1, robot: robotPayload() };
  const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://viewer.test');
    if (url.pathname.endsWith('/api/v1/documents') && init?.method === 'POST') {
      // The description opened by its path: where its document's reads are.
      expect(JSON.parse(String(init.body))).toEqual({ path: FILE });
      return new Response(JSON.stringify({ id: `arm-${id}`, kind: 'urdf', api: `/api/v1/documents/urdf/arm-${id}` }), { status: 201 });
    }
    if (url.pathname.endsWith('/api/v1/documents')) {
      const entry = { kind: 'urdf', file: FILE, url: `/arm.urdf?v=${served.revision}`, hash: `tools-arm-${id}-${served.revision}`, bytes: 1 };
      return json({ documents: [{ entry, revision: entry.hash }] });
    }
    if (url.pathname.endsWith('/api/v1/server')) return json({ backend: 'cadgen' });
    if (url.pathname.endsWith(`/api/v1/documents/urdf/arm-${id}/structure`)) {
      return json(served.robot);
    }
    if (/\/primitives\/[^/]+\.glb$/.test(url.pathname)) {
      return new Response(fixtureGlb(url.pathname), { headers: { 'content-type': 'model/gltf-binary' } });
    }
    return new Response('', { status: 404 });
  });
  const client = createCadClient({ origin: 'http://viewer.test/one', pollIntervalMs: 0, fetch: fetch as typeof globalThis.fetch });
  await client.refresh();
  const renderers = [createRobotRenderer({ client })];
  const destination = { kind: 'composer', available: true };
  const host = {
    files: {
      id: 'one',
      stat: async (path: string) => ({ path, name: path.split('/').pop(), kind: 'file', size: 1, extension: 'urdf' }),
    },
    navigation: { openFile: noop },
    environment: { colorScheme: 'light' },
    clipboard: { writeText: async () => {}, writeImage: async () => {} },
    promptContext: { getSnapshot: () => destination, subscribe: () => noop, deliver: async () => ({ status: 'added', partIds: [] }) },
  };
  // The tab's state, held as a host holds it.
  function Pane() {
    const [state, setState] = useState<any>({ renderers: {} });
    return <section data-testid="one"><FileViewer file={FILE} host={host as any} renderers={renderers} state={state} onStateChange={setState} /></section>;
  }
  render(<Pane />);
  const pane = screen.getByTestId('one');
  // Its Links are in the view's panel once the robot has loaded (on a phone the panel is a sheet, shut until its
  // toggle opens it, so the strip, which comes with the robot, is what is waited for).
  await waitFor(() => expect(phone ? within(pane).queryByRole('group', { name: 'Interaction tools' }) : pane.querySelector('[aria-label="Robot links"] li')).not.toBeNull());
  const tools = () => within(pane).getByRole('group', { name: 'Interaction tools' });
  const robot = {
    pane, client,
    /** Save the file again, as the server now resolves it, and let the catalog say so: the robot on screen loads the new revision. */
    async publish(next: ReturnType<typeof robotPayload>) {
      served.revision += 1;
      served.robot = next;
      await act(async () => { await client.refresh(); });
    },
    tool: (name: string) => within(tools()).getByRole('button', { name }),
    // The display column at the corner (`DisplayColumn.jsx`): its buttons top to bottom, by name, and one by its id.
    column: () => [...pane.querySelectorAll('[data-view-column] [data-view-column-item]')].map(button => button.getAttribute('aria-label')!.split(':')[0]),
    columnItem: (id: string) => pane.querySelector<HTMLElement>(`[data-view-column] [data-view-column-item="${id}"]`)!,
    // The strip's tools (its buttons pressed or not, before the view's controls), and what Select's chevron says it picks.
    toolNames: () => within(tools()).getAllByRole('button').filter(button => button.hasAttribute('aria-pressed'))
      .map(button => `${button.getAttribute('aria-label')}:${button.getAttribute('aria-pressed')}`),
    filter: () => tools().querySelector('[data-select-filter-trigger]')!.getAttribute('aria-label'),
    /** Open Select's Filter submenu from its chevron: its boxes on screen, the row it opened from returned. */
    async openFilter(user = userEvent.setup()) {
      await user.click(tools().querySelector<HTMLElement>('[data-select-filter-trigger]')!);
      const row = await waitFor(() => document.querySelector<HTMLElement>('[data-select-filter-row]')!);
      await user.click(row);
      await waitFor(() => expect(document.querySelector('[data-select-filter="position"]')).not.toBeNull());
      return row;
    },
    /** In the open submenu, tick the boxes to `mode` ("all": Links and Position; "links" or "position" alone; "none"). */
    async tick(mode: string, user = userEvent.setup()) {
      for (const id of ['links', 'position']) {
        const box = document.querySelector<HTMLElement>(`[data-select-filter="${id}"]`)!;
        const want = String(mode === 'all' || mode === id);
        if (box.getAttribute('aria-checked') === want) continue;
        // jsdom has no geometry for a submenu's pointer grace area: the keyboard ticks, the same handler.
        box.focus();
        await user.keyboard('{Enter}');
        await waitFor(() => expect(document.querySelector(`[data-select-filter="${id}"]`)!.getAttribute('aria-checked')).toBe(want));
      }
    },
    /** Escape puts the menu away. */
    async closeFilter(user = userEvent.setup()) {
      await user.keyboard('{Escape}');
      await waitFor(() => expect(document.querySelector('[data-select-filter]')).toBeNull());
    },
    /** Tick Select's Filter to `mode` through its menu, then put the menu away. */
    async choose(mode: string) {
      const user = userEvent.setup();
      await robot.openFilter(user);
      await robot.tick(mode, user);
      await robot.closeFilter(user);
    },
    menuItems: () => [...document.querySelectorAll('[data-select-filter]')].map(item => `${item.textContent}:${item.getAttribute('aria-checked')}`),
    // The tool stack's panels on screen, top to bottom, and the view's panel's sections (each a tab of it).
    stack: () => [...pane.querySelectorAll('[data-cad-tool-stack] [data-tool-panel]')]
      .filter(panel => !panel.closest('[hidden]')).map(panel => panel.getAttribute('aria-label')),
    sidebar: () => [...pane.querySelectorAll('[data-flat-panel] [data-tool-panel]')]
      // A section with its tab, or the panel's one tab's title (both its id).
      .filter(panel => pane.querySelector(`#flat-panel-tab-${CSS.escape(panel.getAttribute('data-flat-panel-section') || '')}`)).map(panel => panel.getAttribute('aria-label')),
    // The panel's tabs' names, in order: Links, then Joints.
    tabs: () => [...pane.querySelectorAll('[data-flat-panel] [data-flat-panel-tab-name]')].map(name => name.textContent),
    knobs: () => pane.querySelectorAll('[data-cad-joint-handles]').length,
    jointField: (name: string) => within(pane).getByLabelText(`${name} value in deg`) as HTMLInputElement,
    // Joints: the panel's tab after Links (its ToolPanel drawn as one).
    position: () => within(pane.querySelector('[data-flat-panel] [data-flat-panel-section="position"]') as HTMLElement),
    open: (name: string) => fireEvent.click(name === 'Clip' ? robot.columnItem('clip') : robot.tool(name)),
    type(name: string, value: string) {
      // On Position's tab, as a person reaches the joints.
      const tab = pane.querySelector<HTMLElement>('[data-flat-panel-tab="position"]');
      if (tab && tab.getAttribute('aria-selected') !== 'true') fireEvent.click(tab);
      const field = robot.jointField(name);
      fireEvent.change(field, { target: { value } });
      fireEvent.keyDown(field, { key: 'Enter' });
    },
    /** A tap on the model: a real ray, down onto the upper arm, through the robot scene's own pick. */
    tapUpperArm() {
      const pick = picks.latest!;
      expect(pick.enabled).toBe(true);
      const root = pick.scene.object3D as THREE.Object3D;
      root.updateMatrixWorld();
      const from = root.localToWorld(new THREE.Vector3(0.25, 0, 5));
      const onto = root.localToWorld(new THREE.Vector3(0.25, 0, 0.2));
      const hit = pick.scene.pick(new THREE.Ray(from, onto.sub(from).normalize()));
      // Every visual is a component: the pick names the upper arm's visual, on its link.
      expect(hit).toMatchObject({ kind: 'component', linkName: 'upper_arm', componentId: 'upper_arm:v1' });
      act(() => pick.onPick(hit, { multiSelect: false }));
    },
    pressedRows: () => [...pane.querySelectorAll('[aria-label="Robot tree area"] button[aria-pressed="true"]')].map(button => button.getAttribute('aria-label')),
  };
  return robot;
}

// The strip with Select in hand: a robot's three tools (`robot/tools.js`); Clip, a model effect, is the display column's.
const SELECT_IN_HAND = ['Select:true', 'Draw:false', 'Measure:false'];

it('robot Select opens in hand, before Draw and Measure: it picks links and drags the knobs, and its filter picks either alone', async () => {
  const robot = await openRobot();
  expect([robot.toolNames(), robot.filter()]).toEqual([SELECT_IN_HAND, 'Filter: everything']);
  expect([robot.sidebar(), robot.tabs(), robot.stack()]).toEqual([['Links', 'Joint controls'], ['Links', 'Joints'], []]);
  // Select's button is the pointer, badged with what its Filter ticks: none while Links is.
  const badge = () => robot.tool('Select').querySelector('svg[data-tool-icon-base="select"] [data-tool-icon-badge]')?.getAttribute('data-tool-icon-badge') ?? '';
  expect([robot.tool('Select').querySelectorAll('svg[data-tool-icon-base="select"]').length, badge()]).toEqual([1, '']);
  expect([robot.knobs(), picks.latest!.enabled]).toEqual([1, true]);

  // The chevron's menu: one row, Filter, summing up what is ticked; its submenu All, a rule, Links, a rule, and
  // Position, no kind: its knobs, shown while it is ticked, beside the links a click picks. The submenu stays
  // open while its boxes are ticked, and each tick takes at once: the chevron's label, the knobs, the pick.
  const user = userEvent.setup();
  expect((await robot.openFilter(user)).getAttribute('aria-label')).toBe('Filter: All');
  expect(robot.menuItems()).toEqual(['All:true', 'Links:true', 'Position:true']);
  const picksNow = () => [robot.filter(), robot.knobs(), picks.latest!.enabled, badge()];
  for (const [mode, expected] of [['links', ['Filter: Links', 0, true, '']], ['position', ['Filter: Position', 1, false, 'position']],
    ['none', ['Filter: nothing', 0, false, 'filter']], ['all', ['Filter: everything', 1, true, '']]] as const) {
    await robot.tick(mode, user);
    await waitFor(() => expect(picksNow()).toEqual(expected));
  }
  await robot.tick('position', user);
  await robot.closeFilter(user);
  expect([robot.toolNames(), robot.filter()]).toEqual([SELECT_IN_HAND, 'Filter: Position']);
  robot.client.dispose();
});

it('a robot\'s display column leaves Select the tool, and a pose set by hand stays when Select\'s filter puts the knobs away', async () => {
  const robot = await openRobot();
  const user = userEvent.setup();
  // The column's Projection is no tool: a press switches it and leaves Select the tool, with its knobs.
  await user.click(robot.columnItem('projection'));
  expect([robot.columnItem('projection').getAttribute('data-view-projection'), robot.toolNames(), robot.knobs()]).toEqual(['perspective', SELECT_IN_HAND, 1]);

  // A pose off its default stays in the section when the filter puts the knobs away; its Pose row
  // says the joints were set by hand.
  robot.type('shoulder', '25');
  await robot.choose('links');
  expect([robot.filter(), robot.knobs()]).toEqual(['Filter: Links', 0]);
  expect(robot.jointField('shoulder').value).toBe('25');
  expect(robot.position().getByRole('button', { name: /^Position: / }).getAttribute('aria-label')).toBe('Position: Custom');
  // Select is the only tool: pressing it again leaves it the tool, and its filter as it was.
  robot.open('Select');
  expect([robot.toolNames(), robot.filter(), robot.knobs()]).toEqual([SELECT_IN_HAND, 'Filter: Links', 0]);
  robot.client.dispose();
});

it("a robot is a 3D view: Preview the navbar's, the corner the camera's control alone, the display column under it Style, Projection then Clip, the strip ending at Measure, no rule", async () => {
  const robot = await openRobot();
  const strip = within(robot.pane).getByRole('group', { name: 'Interaction tools' });
  // One row, no rule: the tools, Measure last.
  expect([strip.querySelectorAll('[data-strip-rule]').length, [...strip.querySelectorAll('button')].at(-1)?.getAttribute('aria-label')]).toEqual([0, 'Measure']);
  // The navbar holds Preview alone; the corner nothing beside the camera's control; the column the view's settings and Clip.
  expect([...robot.pane.querySelectorAll('[data-viewer-navbar] [data-navbar-view-controls] button')].map(button => button.getAttribute('aria-label'))).toEqual(['Preview']);
  expect(robot.pane.querySelector('[data-view-corner]')!.childElementCount).toBe(0);
  expect(robot.column()).toEqual(['Style', 'Orthographic', 'Clip']);
  robot.client.dispose();
});

it('robot Links and Joints are the view\'s panel\'s whatever Select picks, a Position control leaves the tool and its filter, and no pick opens or turns the host\'s column', async () => {
  const robot = await openRobot();
  // With the knobs put away, Position's section is on screen and drives the joints all the same.
  await robot.choose('links');
  expect(robot.tabs()).toEqual(['Links', 'Joints']);
  robot.type('shoulder', '30');
  expect(robot.jointField('shoulder').closest('[hidden]')).toBeNull();
  expect(robot.jointField('shoulder').value).toBe('30');

  // A visual picked in the viewport is Quick Edit's chip, not a panel; the sidebar is as it was.
  robot.tapUpperArm();
  await waitFor(() => expect(robot.pressedRows()).toHaveLength(1));
  expect(robot.pane.querySelectorAll('[data-quick-edit-ref]')).toHaveLength(1);
  expect([robot.tabs(), robot.stack()]).toEqual([['Links', 'Joints'], []]);
  // Reaching for a Position control changes neither the tool nor what it picks.
  fireEvent.pointerDown(robot.jointField('shoulder'));
  expect([robot.toolNames(), robot.filter(), robot.knobs()]).toEqual([SELECT_IN_HAND, 'Filter: Links', 0]);
  robot.client.dispose();
});

it('robot Links and Joints are the panel\'s two tabs, whatever Select picks: Links first and never folds, Joints its controls on its tab', async () => {
  const robot = await openRobot();
  const links = () => robot.pane.querySelector<HTMLElement>('[data-flat-panel] [data-tool-panel][aria-label="Links"]')!;
  const joints = () => robot.pane.querySelector<HTMLElement>('[data-flat-panel] [data-flat-panel-section="position"]')!;
  expect([robot.tabs(), robot.toolNames()]).toEqual([['Links', 'Joints'], SELECT_IN_HAND]);
  await robot.choose('position');
  expect([robot.filter(), robot.tabs()]).toEqual(['Filter: Position', ['Links', 'Joints']]);
  expect([links().hidden, joints().hidden, within(links()).queryByRole('button', { name: /^(?:Collapse|Expand) links$/ })]).toEqual([false, true, null]);
  // The Joints tab shows its controls, Links' page put away (kept mounted); nothing folds.
  fireEvent.click(within(robot.pane.querySelector<HTMLElement>('[data-flat-panel]')!).getByRole('tab', { name: 'Joints' }));
  expect([links().hidden, joints().hidden, robot.jointField('shoulder').closest('[hidden]'), joints().querySelector('[data-tool-panel-collapse], [data-inspector-section-head]')]).toEqual([true, false, null, null]);
  robot.client.dispose();
});

// A phone's Preview: the navbar's ⋯'s first row (`ViewerNavbar.jsx`), not a button on the row.
async function phonePreviewRow(within_: HTMLElement | Document = document) {
  const more = await findByRoleIn(within_, 'More');
  await act(async () => { fireEvent.pointerDown(more, { button: 0, ctrlKey: false, pointerType: 'mouse' }); });
  const row = await screen.findByRole('menuitem', { name: 'Preview' });
  const first = screen.getByRole('menu').querySelector('[role="menuitem"]');
  fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' });
  await waitFor(() => expect(screen.queryByRole('menu')).toBeNull());
  return row === first;
}
const findByRoleIn = (scope: HTMLElement | Document, name: string) =>
  scope === document ? screen.findByRole('button', { name }) : within(scope as HTMLElement).findByRole('button', { name });

it('on a phone a robot\'s panel is a sheet behind the navbar\'s toggle, closed at the start: no pill, the strip, Preview, and the display column', async () => {
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(
    { x: 0, y: 0, left: 0, top: 0, right: 390, bottom: 844, width: 390, height: 844, toJSON: noop } as DOMRect);
  const robot = await openRobot({ phone: true });
  expect(robot.pane.querySelector('[data-viewer-layout]')!.getAttribute('data-viewer-layout')).toBe('mobile');
  expect(within(robot.pane).getByRole('group', { name: 'Interaction tools' })).toBeTruthy();
  expect([within(robot.pane).getByRole('button', { name: 'Show panel' }).getAttribute('aria-expanded'), robot.pane.querySelector('[data-flat-panel]')]).toEqual(['false', null]);
  expect(robot.pane.querySelector('[data-viewer-navbar] [data-navbar-view-controls]')).toBeNull();
  expect(await phonePreviewRow(robot.pane)).toBe(true);
  expect(robot.column()).toEqual(['Style', 'Orthographic', 'Clip']);
  robot.client.dispose();
});

it('a new revision of the robot keeps its pose while its controls and named poses are the same, and opens at its opening pose when they changed', async () => {
  const robot = await openRobot();
  await robot.choose('position');
  robot.type('shoulder', '25');
  await waitFor(() => expect(robot.jointField('shoulder').value).toBe('25'));
  // The robot on screen is the scene the viewport's pick is handed: a new revision is a new one.
  const scene = () => picks.latest!.scene;
  const before = scene();

  // Saved again with the same articulation (the upper arm's visual moved): the pose stays,
  // and Select's filter with it. The primitive's stored mesh is unchanged.
  const shifted = robotPayload();
  shifted.links.find((link: any) => link.name === 'upper_arm').visuals[0].origin.xyz[0] += 0.2;
  shifted.visuals.find((visual: any) => visual.link === 'upper_arm').placement[3] += 0.2;
  await robot.publish(shifted);
  await waitFor(() => expect(scene()).not.toBe(before));
  expect(robot.jointField('shoulder').value).toBe('25');
  expect([robot.toolNames(), robot.filter(), robot.knobs()]).toEqual([SELECT_IN_HAND, 'Filter: Position', 1]);

  // The shoulder's range changed: the robot opens at its opening pose, though 25° would still fit.
  const kept = scene();
  const narrower = robotPayload();
  narrower.joints[0].limit = { ...narrower.joints[0].limit, lower: -1, upper: 1 };
  for (const control of [...narrower.articulation.controls, ...narrower.articulation.handles]) {
    control.min = -180 / Math.PI;
    control.max = 180 / Math.PI;
  }
  await robot.publish(narrower);
  await waitFor(() => expect(scene()).not.toBe(kept));
  expect(robot.jointField('shoulder').value).toBe('0');
  robot.client.dispose();
});


it("Preview draws a robot of its own at the opening pose; the tools view's robot keeps its pose throughout, and its values", async () => {
  const robot = await openRobot();
  const frameOf = (scene: any) => Array.from(scene.linkFrames().get('upper_arm'));
  const matrix = () => frameOf(picks.latest!.scene);
  const opening = matrix();
  robot.type('shoulder', '30');
  const posed = matrix();
  expect(posed).not.toEqual(opening);
  previewView.scene = null;
  await userEvent.setup().click(within(robot.pane).getByRole('button', { name: 'Preview' }));
  await waitFor(() => expect(previewView.scene).not.toBeNull());
  expect(previewView.scene).not.toBe(picks.latest!.scene);
  await waitFor(() => expect(frameOf(previewView.scene)).toEqual(opening));
  expect(matrix()).toEqual(posed);
  await userEvent.setup().click(screen.getByRole('button', { name: 'Exit preview', exact: true }));
  expect(matrix()).toEqual(posed);
  expect(robot.jointField('shoulder').value).toBe('30');
  robot.client.dispose();
});

it('one motion at a time on a robot: Clip turned on puts the joints back, and a joint moved takes Clip off', async () => {
  const robot = await openRobot();
  robot.type('shoulder', '25');
  await waitFor(() => expect(robot.jointField('shoulder').value).toBe('25'));
  robot.open('Clip');
  // Its row stands left of its button in the display column.
  const clip = () => screen.getByRole('slider', { name: 'Clip amount' });
  const cut = () => clip().getAttribute('aria-valuenow');
  fireEvent.keyDown(clip(), { key: 'End' });
  await waitFor(() => expect([cut(), robot.jointField('shoulder').value]).toEqual(['100', '0']));
  robot.type('shoulder', '10');
  await waitFor(() => expect([cut(), robot.jointField('shoulder').value]).toEqual(['0', '10']));
  robot.client.dispose();
});
