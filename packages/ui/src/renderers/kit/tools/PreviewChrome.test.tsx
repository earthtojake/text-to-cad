import React from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import PreviewChrome, { backdropScheme, createPreviewIdle } from '../../../../dist/renderers/kit/tools/PreviewChrome.js';

afterEach(cleanup);
it('keeps editor controls hidden throughout Preview and restores them on exit', () => {
  const { container, rerender } = render(<PreviewChrome active><button>Tool</button></PreviewChrome>);
  const chrome = container.querySelector('[data-preview-chrome]')!;
  expect(chrome.hasAttribute('hidden')).toBe(true);
  expect(chrome.hasAttribute('inert')).toBe(true);
  fireEvent.pointerMove(document.body);
  expect(screen.queryByRole('button', { name: 'Tool' })).toBeNull();
  rerender(<PreviewChrome active={false}><button>Tool</button></PreviewChrome>);
  expect(chrome.hasAttribute('hidden')).toBe(false);
  expect(chrome.hasAttribute('inert')).toBe(false);
  expect(screen.getByRole('button', { name: 'Tool' })).toBeTruthy();
});

it("puts Preview's own bar over the view's top edge, the name at its left and its controls at its right, and its panel under it, only while it is up", () => {
  const view = render(<PreviewChrome active name="arm.step" controls={<button>Exit preview</button>} panel={<div data-testid="settings" />} panelOpen />);
  const bar = view.container.querySelector<HTMLElement>('[data-preview-bar]')!;
  expect([bar.querySelector('[data-preview-name]')!.textContent, bar.querySelector('[data-preview-name]')!.nextElementSibling!.hasAttribute('data-preview-controls')]).toEqual(['arm.step', true]);
  expect(screen.getByRole('button', { name: 'Exit preview' }).closest('[data-preview-controls]')).not.toBeNull();
  expect(screen.getByTestId('settings').closest('[data-preview-panel]')).not.toBeNull();
  view.rerender(<PreviewChrome active={false} name="arm.step" controls={<button>Exit preview</button>} panel={<div data-testid="settings" />} panelOpen />);
  expect(view.container.querySelector('[data-preview-bar]')).toBeNull();
  expect(screen.queryByRole('button', { name: 'Exit preview' })).toBeNull();
});

it("draws Preview's bar as the navbar's row with no surface, the picture under it, the file's name in the foreground", () => {
  const view = render(<PreviewChrome active name="arm.step" scheme="dark" />);
  const bar = view.container.querySelector<HTMLElement>('[data-preview-bar]')!;
  const name = view.container.querySelector<HTMLElement>('[data-preview-name]')!;
  // The navbar's row in the backdrop's scheme, with no fill and no rule (the row's border drawn transparent, so its
  // height is the navbar's); what is drawn as it stands is held by the browser spec.
  expect(['h-[calc(var(--cad-control)+12px)]', 'bg-transparent', 'border-transparent', 'border-border', 'dark'].map(name => bar.classList.contains(name)))
    .toEqual([true, true, true, false, true]);
  expect([name.classList.contains('text-foreground'), name.classList.contains('text-muted-foreground')]).toEqual([true, false]);
});

it('hides the bar at once when the pointer leaves the view or the window, unless its settings hold it, and brings it back on a move', async () => {
  const root = document.createElement('div');
  document.body.append(root);
  try {
    const idle = createPreviewIdle();
    idle.setActive(true, root);
    // Waits for the one move's events: the pointer may be passing onto a menu of the bar's.
    const settle = () => new Promise(resolve => setTimeout(resolve));
    expect(idle.shown()).toBe(true);
    fireEvent.pointerLeave(root);
    await settle();
    expect(idle.shown()).toBe(false);
    fireEvent.pointerMove(root);
    expect(idle.shown()).toBe(true);
    fireEvent(window, new Event('blur'));
    await settle();
    expect(idle.shown()).toBe(false);
    fireEvent.pointerMove(root);
    // Held by its open settings, it stays.
    idle.setHeld(true);
    fireEvent.mouseLeave(root);
    await settle();
    expect(idle.shown()).toBe(true);
    idle.setActive(false, null);
  } finally { root.remove(); }
});

it("counts the pointer's rest from the frame that shows the chrome: a long frame is never idle time", () => {
  const frames: FrameRequestCallback[] = [];
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => frames.push(callback));
  vi.stubGlobal('cancelAnimationFrame', (handle: number) => { frames[handle - 1] = () => {}; });
  const frame = () => { for (const callback of frames.splice(0)) callback(0); };
  const root = document.createElement('div');
  document.body.append(root);
  try {
    const idle = createPreviewIdle();
    idle.setActive(true, root);
    fireEvent.pointerMove(root);
    // The frame the move lands in takes ten seconds to draw (a software GPU drawing Render): still up.
    vi.advanceTimersByTime(10_000);
    expect(idle.shown()).toBe(true);
    frame();
    frame();  // drawn: the count starts
    vi.advanceTimersByTime(2_000);
    expect(idle.shown()).toBe(true);
    // The count over, it goes at the next frame; a move that frame brings first keeps it up.
    fireEvent.pointerMove(root);
    frame();
    expect(idle.shown()).toBe(true);
    frame();
    frame();
    vi.advanceTimersByTime(2_000);
    frame();
    expect(idle.shown()).toBe(false);
    fireEvent.pointerMove(root);
    expect(idle.shown()).toBe(true);
    idle.setActive(false, null);
  } finally {
    root.remove();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  }
});

// Preview's bar and playbar take the backdrop's ink, never the app's: light (dark ink) on a light backdrop, dark on a
// dark one; a see-through or absent backdrop shows the viewport's canvas, whose scheme stands.
it('draws its chrome in the backdrop\'s scheme', () => {
  expect([backdropScheme({ enabled: true, color: '#ffffff', opacity: 1 }, 'dark'), backdropScheme({ enabled: true, color: '#222222', opacity: 1 }, 'light'),
    backdropScheme({ enabled: true, color: '#ffffff', opacity: 0.2 }, 'dark'), backdropScheme(null, 'dark'), backdropScheme({ color: '#e7e7e5' }, 'dark')])
    .toEqual(['light', 'dark', 'dark', 'dark', 'light']);
});
