import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { AppMenu } from '../../../dist/file-viewer/navigation/AppMenu.js';
import { viewerLinks } from '../../../dist/file-viewer/navigation/links.js';
import { ViewerMobileContext } from '../../../dist/file-viewer/responsive.js';
import { ControlUsageProvider } from '../../../dist/usage/controls.js';

beforeEach(() => vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it('opens Settings from its Settings item, counted, the menu gone and the focus back on the logo as Settings closes', async () => {
  const user = userEvent.setup({ skipHover: true });
  const reports: { control: string }[][] = [];
  const home = vi.fn();
  render(<ControlUsageProvider report={(counts: unknown) => reports.push(counts as { control: string }[])}>
    <AppMenu trigger={<button type="button">Menu</button>} onHome={home} links={viewerLinks({ version: '0.7.4' })}
      colorScheme={{ preference: 'system', onPreferenceChange() {} }} />
  </ControlUsageProvider>);
  const logo = screen.getByRole('button', { name: 'Menu' });
  await user.click(logo);
  // Where to go, Settings, then the links out: nothing that is a setting itself, and no footer.
  const menu = document.querySelector<HTMLElement>('[data-app-menu]')!;
  expect([within(menu).getAllByRole('menuitem').map(item => item.textContent), menu.querySelector('[data-menu-footer]')])
    .toEqual([['Back to home', 'Settings', 'Send feedback', 'GitHub', 'Discord'], null]);
  await user.click(within(menu).getByRole('menuitem', { name: 'Settings' }));
  const dialog = await screen.findByRole('dialog', { name: 'Settings' });
  expect([document.querySelector('[data-app-menu]'), dialog.contains(document.activeElement)]).toEqual([null, true]);
  await user.keyboard('{Escape}');
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  expect(document.activeElement).toBe(logo);
  cleanup();
  expect(reports.flat().map(({ control }) => control)).toContain('settings');
});

it('on a phone it is the same menu, and Settings the whole window', async () => {
  const user = userEvent.setup({ skipHover: true });
  render(<ViewerMobileContext.Provider value={true}>
    <AppMenu trigger={<button type="button">Menu</button>} language={{ locale: 'en', inferred: 'en', choice: null, onChoiceChange() {} }} />
  </ViewerMobileContext.Provider>);
  await user.click(screen.getByRole('button', { name: 'Menu' }));
  expect(screen.getAllByRole('menuitem').map(item => item.textContent)).toEqual(['Settings']);
  await user.click(screen.getByRole('menuitem', { name: 'Settings' }));
  expect((await screen.findByRole('dialog', { name: 'Settings' })).className).toContain('h-dvh');
});
