import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import SubToolbar, { SubToolbarSeparator } from '../../../../dist/renderers/kit/tools/SubToolbar.js';
import { StripTouchProvider } from '../../../../dist/renderers/kit/tools/stripTouch.js';

afterEach(cleanup);

it.each([false, true])('keeps the tools and their separator together on a scrolling row (touch=%s)', touch => {
  render(<StripTouchProvider value={touch}>
    <SubToolbar label="Tools"><button>First</button><SubToolbarSeparator /><button>Last</button></SubToolbar>
  </StripTouchProvider>);
  const row = screen.getByRole('toolbar', { name: 'Tools' });
  expect(row.hasAttribute('data-touch')).toBe(touch);
  expect(row.className.split(/\s+/)).toEqual(expect.arrayContaining(['flex-nowrap', 'overflow-x-auto', 'max-w-full']));
  expect(screen.getByRole('separator').getAttribute('aria-orientation')).toBe('vertical');
});
