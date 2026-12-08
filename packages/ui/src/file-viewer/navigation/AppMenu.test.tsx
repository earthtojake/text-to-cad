import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { AppMenu } from '../../../dist/file-viewer/navigation/AppMenu.js';
import { viewerLinks } from '../../../dist/file-viewer/navigation/links.js';

beforeEach(() => vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it('holds where to go and nothing else: Back to home, then the links out; no setting and no footer', async () => {
  const user = userEvent.setup({ skipHover: true });
  const home = vi.fn();
  render(<AppMenu trigger={<button type="button">Menu</button>} onHome={home} links={viewerLinks({ version: '0.7.4' })} />);
  await user.click(screen.getByRole('button', { name: 'Menu' }));
  const menu = document.querySelector<HTMLElement>('[data-app-menu]')!;
  expect([within(menu).getAllByRole('menuitem').map(item => item.textContent), menu.querySelector('[data-menu-footer]'), menu.querySelectorAll('[role="separator"]').length])
    .toEqual([['Back to home', 'Send feedback', 'GitHub', 'Discord'], null, 1]);
  await user.click(within(menu).getByRole('menuitem', { name: 'Back to home' }));
  expect(home).toHaveBeenCalledOnce();
});

it('with nowhere to go, is its trigger alone', () => {
  render(<AppMenu trigger={<button type="button">Menu</button>} />);
  expect([screen.getByRole('button', { name: 'Menu' }).getAttribute('aria-haspopup'), document.querySelector('[data-app-menu]')]).toEqual([null, null]);
});
