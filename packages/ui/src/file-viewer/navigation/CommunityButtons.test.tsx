import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { CommunityButtons } from '../../../dist/file-viewer/navigation/CommunityButtons.js';
import { viewerLinks } from '../../../dist/file-viewer/navigation/links.js';
import { ViewerMobileContext } from '../../../dist/file-viewer/responsive.js';
import { ControlUsageProvider } from '../../../dist/usage/controls.js';

afterEach(cleanup);

const shown = () => [...document.querySelectorAll('[data-community]')].map(button => button.getAttribute('data-community'));

it('draws Donate then Discord, each a filled link in its mark\'s colour with its words and an X that hides it; a press counted, the X counted', async () => {
  const user = userEvent.setup({ skipHover: true });
  const reports: { control: string; count: number }[][] = [];
  const donate = vi.fn(), discord = vi.fn();
  render(<ControlUsageProvider report={(counts: unknown) => reports.push(counts as { control: string; count: number }[])}>
    <CommunityButtons links={viewerLinks({ version: '0.7.4' })} community={{ donate: { value: true, onChange: donate }, discord: { value: true, onChange: discord } }} />
  </ControlUsageProvider>);
  expect(shown()).toEqual(['donate', 'discord']);
  const link = (name: string) => screen.getByRole('link', { name });
  expect([link('Donate').getAttribute('href'), link('Donate').getAttribute('target'), link('Discord').getAttribute('href')])
    .toEqual(['https://ko-fi.com/earthtojake', '_blank', 'https://discord.gg/5FGB9DwJYU']);
  // The marks' own fills (`--donate`, `--discord`), white words, the control tall.
  const pill = (id: string) => document.querySelector<HTMLElement>(`[data-community="${id}"]`)!;
  expect([pill('donate').className.split(' ').includes('bg-donate'), pill('discord').className.split(' ').includes('bg-discord'),
    pill('donate').className.includes('h-control'), link('Donate').className.includes('text-white')]).toEqual([true, true, true, true]);
  fireEvent.click(link('Donate'));
  await user.click(screen.getByRole('button', { name: 'Hide the Discord button' }));
  expect([donate.mock.calls, discord.mock.calls]).toEqual([[], [[false]]]);
  cleanup();
  expect(Object.fromEntries(reports.flat().map(({ control, count }) => [control, count]))).toEqual({ donate: 1, discord_hide: 1 });
});

it('shows a button only where the host links to it and the person has not hidden it; with no choice kept, no X', () => {
  const links = viewerLinks({ version: '0.7.4' });
  const { rerender } = render(<CommunityButtons links={links} community={{ donate: { value: false, onChange() {} }, discord: { value: true, onChange() {} } }} />);
  expect(shown()).toEqual(['discord']);
  rerender(<CommunityButtons links={{ ...links, donate: '' }} community={null} />);
  expect([shown(), screen.queryAllByRole('button')]).toEqual([['discord'], []]);
  rerender(<CommunityButtons links={null} community={null} />);
  expect(document.querySelector('[data-navbar-community]')).toBeNull();
});

it('follows a link the host\'s way where the page cannot open one itself', async () => {
  const opened: string[] = [];
  render(<CommunityButtons links={viewerLinks({ version: '0.7.4', open: async (url: string) => { opened.push(url); } })} />);
  expect(fireEvent.click(screen.getByRole('link', { name: 'Donate' }))).toBe(false);
  await waitFor(() => expect(opened).toEqual(['https://ko-fi.com/earthtojake']));
});

it('on a phone each is its glyph alone, the control square, named, with no X', () => {
  render(<ViewerMobileContext.Provider value={true}>
    <CommunityButtons links={viewerLinks({ version: '0.7.4' })} community={{ donate: { value: true, onChange() {} }, discord: { value: true, onChange() {} } }} />
  </ViewerMobileContext.Provider>);
  const links = screen.getAllByRole('link');
  expect(links.map(link => [link.getAttribute('aria-label'), link.textContent, link.className.includes('size-control')]))
    .toEqual([['Donate', '', true], ['Discord', '', true]]);
  expect(screen.queryAllByRole('button')).toEqual([]);
});
