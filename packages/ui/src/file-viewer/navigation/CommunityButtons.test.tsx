import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { CommunityButtons } from '../../../dist/file-viewer/navigation/CommunityButtons.js';
import { viewerLinks } from '../../../dist/file-viewer/navigation/links.js';
import { ViewerMobileContext } from '../../../dist/file-viewer/responsive.js';
import { ControlUsageProvider } from '../../../dist/usage/controls.js';

afterEach(cleanup);

const shown = () => [...document.querySelectorAll('[data-community]')].map(button => button.getAttribute('data-community'));

const classes = (node: Element) => node.getAttribute('class')!.split(' ');

it('draws Donate in the brand\'s fill with its words, then Discord an icon in its own colour; neither has an X; a press counted', () => {
  const reports: { control: string; count: number }[][] = [];
  const donate = vi.fn(), discord = vi.fn();
  render(<ControlUsageProvider report={(counts: unknown) => reports.push(counts as { control: string; count: number }[])}>
    <CommunityButtons links={viewerLinks({ version: '0.7.4' })} community={{ donate: { value: true, onChange: donate }, discord: { value: true, onChange: discord } }} />
  </ControlUsageProvider>);
  expect(shown()).toEqual(['donate', 'discord']);
  const link = (name: string) => screen.getByRole('link', { name });
  expect([link('Donate').getAttribute('href'), link('Donate').getAttribute('target'), link('Discord').getAttribute('href')])
    .toEqual(['https://ko-fi.com/earthtojake', '_blank', 'https://discord.gg/5FGB9DwJYU']);
  // Donate: the update button's fill (`--brand`), white words, the control tall, its words.
  const pill = link('Donate');
  expect([classes(pill).includes('bg-brand'), classes(pill).includes('text-white'), classes(pill).includes('h-control'), pill.textContent])
    .toEqual([true, true, true, 'Donate']);
  // White in the dark theme too: no other ink for its glyph or word.
  expect(pill.outerHTML.includes('dark:text-')).toBe(false);
  // Discord: an icon, no words, the control square, Discord's fill with a white glyph.
  expect([link('Discord').textContent, classes(link('Discord')).includes('size-control'), classes(link('Discord')).includes('bg-discord'),
    classes(link('Discord')).includes('text-white')]).toEqual(['', true, true, true]);
  // No X: Settings' Community hides them.
  expect(screen.queryAllByRole('button')).toEqual([]);
  fireEvent.click(link('Donate'));
  fireEvent.click(link('Discord'));
  fireEvent.click(link('Discord'));
  expect([donate.mock.calls, discord.mock.calls]).toEqual([[], []]);
  cleanup();
  expect(Object.fromEntries(reports.flat().map(({ control, count }) => [control, count]))).toEqual({ donate: 1, discord: 2 });
});

it('shows a button only where the host links to it and the person has not hidden it', () => {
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

it('on a phone each is its glyph alone, the control square, named: Donate in the brand\'s fill', () => {
  render(<ViewerMobileContext.Provider value={true}>
    <CommunityButtons links={viewerLinks({ version: '0.7.4' })} community={{ donate: { value: true, onChange() {} }, discord: { value: true, onChange() {} } }} />
  </ViewerMobileContext.Provider>);
  const links = screen.getAllByRole('link');
  expect(links.map(link => [link.getAttribute('aria-label'), link.textContent, link.className.includes('size-control')]))
    .toEqual([['Donate', '', true], ['Discord', '', true]]);
  expect(classes(links[0]).includes('bg-brand')).toBe(true);
  expect(screen.queryAllByRole('button')).toEqual([]);
});
