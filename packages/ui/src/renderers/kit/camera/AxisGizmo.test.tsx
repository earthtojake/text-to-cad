import React from 'react';
import { act, cleanup, fireEvent, render, renderHook, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import AxisGizmo from '../../../../dist/renderers/kit/camera/AxisGizmo.js';
import { useNavigationGizmo, useShowGrid } from '../../../../dist/renderers/kit/camera/useNavigationGizmo.js';
import { displaySections, navigationGroup, viewGroups3d } from '../../../../dist/renderers/kit/shell/DisplaySettings.js';
import { ViewerMobileContext } from '../../../../dist/file-viewer/responsive.js';
import { createViewPlaneOrientationStore } from './viewportCameraKit.js';

beforeEach(() => vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const TOP = { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] };
const ISO = { x: [0.8, -0.3, 0.52], y: [0.6, 0.4, -0.69], z: [0, 0.87, 0.5] };

function gizmo(orientation = ISO, mobile = false) {
  const calls = { activate: vi.fn(), turn: vi.fn(), orbit: vi.fn(), home: vi.fn(), parent: vi.fn() };
  const store = createViewPlaneOrientationStore(orientation);
  const view = render(<ViewerMobileContext.Provider value={mobile}><div onPointerDown={calls.parent}>
    <AxisGizmo orientation={store} offsetRight={8} offsetTop="8px" activateViewPlaneFace={calls.activate} turnViewTo={calls.turn}
      orbitViewCube={calls.orbit} goHome={calls.home} />
  </div></ViewerMobileContext.Provider>);
  return { ...view, ...calls, store };
}
const click = (element: Element, detail = 1) => fireEvent.click(element, { detail });

it('every ball and button is a button with its view\'s name, in the Tab order Home, Flip, X, Y, Z, -X, -Y, -Z', () => {
  gizmo();
  expect(screen.getByRole('group', { name: 'Axis balls' })).toBeTruthy();
  expect(screen.getAllByRole('button').map(button => button.getAttribute('aria-label'))).toEqual([
    'Home view', 'Flip to the other side', 'Jump to right view', 'Jump to back view', 'Jump to top view',
    'Jump to left view', 'Jump to front view', 'Jump to bottom view']);
  // A ball in front of another takes the press where they meet.
  const z = (id: string) => Number((document.querySelector(`[data-gizmo-ball-button="${id}"]`) as HTMLElement).style.zIndex);
  expect(z('x')).toBeGreaterThan(z('xNeg'));
});

it('a ball turns the view down its axis, the axis already looked down from the other side, by pointer or keyboard', () => {
  const { activate, parent, store } = gizmo();
  click(screen.getByRole('button', { name: 'Jump to top view' }));
  expect(activate).toHaveBeenLastCalledWith('z');
  click(screen.getByRole('button', { name: 'Jump to left view' }), 0);
  expect(activate).toHaveBeenLastCalledWith('xNeg');
  act(() => store.set(TOP));
  click(screen.getByRole('button', { name: 'Jump to top view' }));
  expect(activate).toHaveBeenLastCalledWith('zNeg');
  // The canvas under it hears nothing of a press on it.
  fireEvent.pointerDown(screen.getByRole('button', { name: 'Jump to top view' }), { button: 0, clientX: 0, clientY: 0, pointerType: 'mouse' });
  fireEvent.pointerUp(window);
  expect(parent).not.toHaveBeenCalled();
});

it('Home, the centre ball, frames the opening view, and Flip, on the rim, turns the view to the other side of the model', () => {
  const { activate, turn, home, store } = gizmo(TOP);
  click(screen.getByRole('button', { name: 'Home view' }));
  expect(home).toHaveBeenCalledTimes(1);
  click(screen.getByRole('button', { name: 'Flip to the other side' }));
  expect(activate).toHaveBeenLastCalledWith('zNeg');
  act(() => store.set(ISO));
  click(screen.getByRole('button', { name: 'Flip to the other side' }), 0);
  const eye = [ISO.x[2], ISO.y[2], ISO.z[2]];
  const [direction] = turn.mock.calls[0];
  direction.forEach((value: number, axis: number) => expect(value).toBeCloseTo(-eye[axis] / Math.hypot(...eye)));
});

it('a drag on it orbits the camera, and the click that ends the drag picks nothing', () => {
  const { activate, orbit } = gizmo();
  const ball = screen.getByRole('button', { name: 'Jump to top view' });
  fireEvent.pointerDown(ball, { button: 0, clientX: 50, clientY: 50, pointerType: 'mouse' });
  fireEvent.pointerMove(window, { clientX: 51, clientY: 50 });
  expect(orbit).not.toHaveBeenCalled();
  fireEvent.pointerMove(window, { clientX: 60, clientY: 54 });
  fireEvent.pointerMove(window, { clientX: 70, clientY: 54 });
  expect(orbit.mock.calls).toEqual([[10, 4, true], [10, 0, false]]);
  fireEvent.pointerUp(window);
  click(ball);
  expect(activate).not.toHaveBeenCalled();
  // The keyboard is never a drag's.
  click(ball, 0);
  expect(activate).toHaveBeenLastCalledWith('z');
});

it('a pointer over a ball lights it with a ring', () => {
  gizmo(TOP, true);
  const x = screen.getByRole('button', { name: 'Jump to right view' });
  fireEvent.pointerEnter(x, { pointerType: 'mouse' });
  expect(document.querySelector('[data-gizmo-ball="x"] [data-gizmo-hover]')).toBeTruthy();
  fireEvent.pointerLeave(x, { pointerType: 'mouse' });
  expect(document.querySelector('[data-gizmo-hover]')).toBeNull();
});

it('a tap on the disc near a ball picks it; far from every ball, nothing', () => {
  const { activate } = gizmo(TOP, true);
  const root = screen.getByRole('group', { name: 'Axis balls' });
  root.getBoundingClientRect = () => ({ left: 0, top: 0, width: 128, height: 128, right: 128, bottom: 128, x: 0, y: 0, toJSON() {} });
  // X stands at 81% across, mid-height: 14px right of its edge is within a finger's 22px of its centre.
  fireEvent.pointerDown(root, { button: 0, clientX: 118, clientY: 64, pointerType: 'touch' });
  fireEvent.pointerUp(window);
  fireEvent.click(root, { clientX: 118, clientY: 64, detail: 1 });
  expect(activate).toHaveBeenLastCalledWith('x');
  fireEvent.pointerDown(root, { button: 0, clientX: 20, clientY: 110, pointerType: 'touch' });
  fireEvent.pointerUp(window);
  fireEvent.click(root, { clientX: 20, clientY: 110, detail: 1 });
  expect(activate).toHaveBeenCalledTimes(1);
});

it('the setting: the axis balls until the person\'s settings say otherwise, a change shown at once and kept', async () => {
  // The client's live store (`@cad/core/client/personSetting.js`), as `CadViewer` hands it.
  let value = 'axes';
  const listeners = new Set<() => void>();
  const publish = (next: string) => { value = next; for (const listener of listeners) listener(); };
  const navigation = {
    getSnapshot: () => value,
    subscribe: (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; },
    update: vi.fn((next: string) => publish(next)),
  };
  const { result } = renderHook(() => useNavigationGizmo(navigation));
  expect(result.current?.value).toBe('axes');
  // The settings answer (or another view changed it, read as the person comes back): the store says so.
  act(() => publish('cube'));
  expect(result.current?.value).toBe('cube');
  act(() => result.current!.onChange('axes'));
  expect([result.current?.value, navigation.update.mock.calls.at(-1)]).toEqual(['axes', ['axes']]);
  // Anything else is the axis balls, and with no store there is no setting to change.
  act(() => publish('sphere'));
  expect(result.current?.value).toBe('axes');
  expect(renderHook(() => useNavigationGizmo(null)).result.current).toBeNull();
});

it('Display\'s Navigation: the camera\'s row after Projection, Axis balls then View cube, the person\'s and so never Reset\'s', () => {
  const onChange = vi.fn();
  const group = navigationGroup({ value: 'cube', onChange });
  expect([group.label, group.value, group.options.map((option: { label: string }) => option.label), group.reset]).toEqual(['Navigation', 'cube', ['Axis balls', 'View cube'], undefined]);
  group.onChange('cube');
  group.onChange('axes');
  expect(onChange.mock.calls).toEqual([['axes']]);
  expect(navigationGroup(null)).toBeNull();
  const ids = viewGroups3d({ projection: { value: 'orthographic', onChange() {} }, navigation: { value: 'axes', onChange }, grid: { value: false, onChange() {} } })
    .map((entry: { id: string }) => entry.id);
  expect(ids).toEqual(['projection', 'navigation', 'grid']);
});

it('Display\'s two sections: the file\'s own (Projection, Style) over the person\'s (Background, Navigation, Show grid)', () => {
  const groups = viewGroups3d({ projection: { value: 'orthographic', onChange() {} }, mode: { value: 'solid', options: [{ value: 'solid' }], onChange() {} },
    background: { value: 'light', onChange() {} }, navigation: { value: 'axes', onChange() {} }, grid: { value: true, onChange() {} } });
  expect(displaySections(groups).map((section: { id: string }[]) => section.map(row => row.id))).toEqual([['projection', 'display'], ['background', 'navigation', 'grid']]);
  // Navigation's choices carry their glyphs.
  expect(navigationGroup({ value: 'axes', onChange() {} }).options.every((option: { Icon?: unknown }) => typeof option.Icon === 'function')).toBe(true);
});

it('the grid: off until the person\'s settings say otherwise, a change shown at once and kept', () => {
  let value = false;
  const listeners = new Set<() => void>();
  const publish = (next: boolean) => { value = next; for (const listener of listeners) listener(); };
  const grid = {
    getSnapshot: () => value,
    subscribe: (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; },
    update: vi.fn((next: boolean) => publish(next)),
  };
  const { result } = renderHook(() => useShowGrid(grid));
  expect(result.current?.value).toBe(false);
  act(() => publish(true));
  expect(result.current?.value).toBe(true);
  act(() => result.current!.onChange(false));
  expect([result.current?.value, grid.update.mock.calls.at(-1)]).toEqual([false, [false]]);
  expect(renderHook(() => useShowGrid(undefined)).result.current).toBeNull();
});
  const { result } = renderHook(() => useShowGrid(grid));
  expect(result.current?.value).toBe(false);
  await waitFor(() => expect(result.current?.value).toBe(true));
  act(() => result.current!.onChange(false));
  expect(result.current?.value).toBe(false);
  await waitFor(() => expect(grid).toHaveBeenLastCalledWith(false));
  expect(kept).toBe(false);
  kept = true;
  act(() => { window.dispatchEvent(new Event('focus')); });
  await waitFor(() => expect(result.current?.value).toBe(true));
  expect(renderHook(() => useShowGrid(undefined)).result.current).toBeNull();
});
