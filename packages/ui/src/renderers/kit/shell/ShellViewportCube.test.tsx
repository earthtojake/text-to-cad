import React from 'react';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

// Which of the viewport's own controls are drawn (`ShellViewport.jsx`), with the WebGL runtime hook
// replaced by a no-op: the corner's control (the axis balls, or the view cube) is the editor's; Preview's view asks for none.
vi.mock('../../../../dist/renderers/kit/viewport/useViewerRuntime.js', () => ({ useViewerRuntime: () => {} }));
import ShellViewport from '../../../../dist/renderers/kit/shell/ShellViewport.js';
import { ViewerMobileContext } from '../../../../dist/file-viewer/responsive.js';

beforeEach(() => {
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const scene = { object3D: { isObject3D: true }, bounds: { min: [0, 0, 0], max: [1, 1, 1] }, dispose() {} };
it('the corner\'s control is drawn in the editor, the axis balls unless the view cube is asked for, and never while the model loads or where the view asks for none; nor are orbit buttons or camera controls', () => {
  const viewport = (mobile: boolean, isLoading = false, navigationGizmo?: string) => <ViewerMobileContext.Provider value={mobile}>
    <ShellViewport modelKey="part" scene={scene} isLoading={isLoading} navigationGizmo={navigationGizmo} /></ViewerMobileContext.Provider>;
  const shown = () => [screen.queryAllByRole('group', { name: 'Axis balls' }).length, screen.queryAllByLabelText('View cube').length];
  const { rerender } = render(viewport(false));
  expect(shown()).toEqual([1, 0]);
  const extras = () => [screen.queryAllByRole('button', { name: /^Orbit (?:left|right|up|down)$/ }).length, document.querySelectorAll('[data-cad-camera-controls]').length];
  expect(extras()).toEqual([0, 0]);
  rerender(viewport(false, false, 'cube'));
  expect(shown()).toEqual([0, 1]);
  rerender(viewport(true, false, 'something else'));
  expect(shown()).toEqual([1, 0]);
  expect(extras()).toEqual([0, 0]);
  rerender(viewport(false, true));
  expect(shown()).toEqual([0, 0]);
  rerender(<ShellViewport modelKey="part" scene={scene} viewCube={false} />);
  expect(shown()).toEqual([0, 0]);
});
