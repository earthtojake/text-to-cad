import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { SettingsButton } from '../../../dist/file-viewer/navigation/SettingsButton.js';
import { viewerLinks } from '../../../dist/file-viewer/navigation/links.js';
import { ViewerMobileContext } from '../../../dist/file-viewer/responsive.js';
import { ControlUsageProvider } from '../../../dist/usage/controls.js';

beforeEach(() => vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it('is the navbar\'s cog, Display\'s tile, opening Settings, counted, the focus back on it as Settings closes', async () => {
  const user = userEvent.setup({ skipHover: true });
  const reports: { control: string }[][] = [];
  render(<ControlUsageProvider report={(counts: unknown) => reports.push(counts as { control: string }[])}>
    <SettingsButton menu={{ links: viewerLinks({ version: '0.7.4' }), colorScheme: { preference: 'system', onPreferenceChange() {} } }} />
  </ControlUsageProvider>);
  const cog = screen.getByRole('button', { name: 'Settings' });
  expect([cog.getAttribute('aria-haspopup'), cog.getAttribute('aria-expanded'), cog.className.includes('size-control'), cog.className.includes('text-muted-foreground')])
    .toEqual(['dialog', 'false', true, true]);
  await user.click(cog);
  const dialog = await screen.findByRole('dialog', { name: 'Settings' });
  expect([cog.getAttribute('aria-expanded'), dialog.contains(document.activeElement)]).toEqual(['true', true]);
  await user.keyboard('{Escape}');
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  expect(document.activeElement).toBe(cog);
  cleanup();
  expect(reports.flat().map(({ control }) => control)).toEqual(['settings']);
});

it('on a phone opens Settings as the whole window', async () => {
  const user = userEvent.setup({ skipHover: true });
  render(<ViewerMobileContext.Provider value={true}><SettingsButton menu={{ language: { locale: 'en', inferred: 'en', choice: null, onChoiceChange() {} } }} /></ViewerMobileContext.Provider>);
  await user.click(screen.getByRole('button', { name: 'Settings' }));
  expect((await screen.findByRole('dialog', { name: 'Settings' })).className).toContain('h-dvh');
});
