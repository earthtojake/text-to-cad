import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { CommunityButtons } from '../../../dist/file-viewer/navigation/CommunityButtons.js';
import { viewerLinks } from '../../../dist/file-viewer/navigation/links.js';
import { ViewerMobileContext } from '../../../dist/file-viewer/responsive.js';
import { ControlUsageProvider } from '../../../dist/usage/controls.js';

afterEach(cleanup);

const shown = () => [...document.querySelectorAll('[data-community]')].map(button => button.getAttribute('data-community'));

const classes = (node: Element) => node.getAttribute('class')!.split(' ');

it('draws Donate in the brand\'s fill with its words and an X that hides it, then Discord an icon; a press counted, the X counted', async () => {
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
  // Donate: the update button's fill (`--brand`), white words, the control tall, its words and the X.
  const pill = document.querySelector<HTMLElement>('[data-community="donate"]')!;
  expect([classes(pill).includes('bg-brand'), classes(pill).includes('text-white'), classes(pill).includes('h-control'), link('Donate').textContent])
    .toEqual([true, true, true, 'Donate']);
  // White in the dark theme too: no other ink for its glyph, word or X.
  expect(pill.outerHTML.includes('dark:text-')).toBe(false);
  // Discord: an icon, no words and no X, the control square.
  expect([link('Discord').textContent, classes(link('Discord')).includes('size-control'), screen.getAllByRole('button').map(b => b.getAttribute('aria-label'))])
    .toEqual(['', true, ['Hide the Donate button']]);
  fireEvent.click(link('Donate'));
  await user.click(screen.getByRole('button', { name: 'Hide the Donate button' }));
  expect([donate.mock.calls, discord.mock.calls]).toEqual([[[false]], []]);
  cleanup();
  expect(Object.fromEntries(reports.flat().map(({ control, count }) => [control, count]))).toEqual({ donate: 1, donate_hide: 1 });
});

it('draws Discord in its own colour until the person opens it once, which the host keeps; from then on a quiet icon', () => {
  const opened = vi.fn();
  const reports: { control: string; count: number }[][] = [];
  const view = (value: boolean) => <ControlUsageProvider report={(counts: unknown) => reports.push(counts as { control: string; count: number }[])}>
    <CommunityButtons links={viewerLinks({ version: '0.7.4' })}
      community={{ donate: { value: false, onChange() {} }, discord: { value: true, onChange() {} }, discordOpened: { value, onChange: opened } }} />
  </ControlUsageProvider>;
  const { rerender } = render(view(false));
  const discord = () => screen.getByRole('link', { name: 'Discord' });
  expect([shown(), classes(discord()).includes('bg-discord'), classes(discord()).includes('text-white'), discord().hasAttribute('data-discord-opened')])
    .toEqual([['discord'], true, true, false]);
  fireEvent.click(discord());
  expect(opened.mock.calls).toEqual([[true]]);
  rerender(view(true));
  expect([classes(discord()).includes('bg-discord'), classes(discord()).includes('text-muted-foreground'), discord().hasAttribute('data-discord-opened')])
    .toEqual([false, true, true]);
  // Pressed again, it opens the link and keeps nothing more.
  fireEvent.click(discord());
  expect(opened.mock.calls).toEqual([[true]]);
  cleanup();
  expect(Object.fromEntries(reports.flat().map(({ control, count }) => [control, count]))).toEqual({ discord: 2 });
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

it('on a phone each is its glyph alone, the control square, named, with no X: Donate in the brand\'s fill', () => {
  render(<ViewerMobileContext.Provider value={true}>
    <CommunityButtons links={viewerLinks({ version: '0.7.4' })} community={{ donate: { value: true, onChange() {} }, discord: { value: true, onChange() {} } }} />
  </ViewerMobileContext.Provider>);
  const links = screen.getAllByRole('link');
  expect(links.map(link => [link.getAttribute('aria-label'), link.textContent, link.className.includes('size-control')]))
    .toEqual([['Donate', '', true], ['Discord', '', true]]);
  expect(classes(links[0]).includes('bg-brand')).toBe(true);
  expect(screen.queryAllByRole('button')).toEqual([]);
});
