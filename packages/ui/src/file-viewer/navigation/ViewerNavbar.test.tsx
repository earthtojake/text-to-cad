import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createRef } from 'react';
import { ViewerElementContext, ViewerHostContext } from '../../../dist/host/context.js';
import { ViewerMobileContext } from '../../../dist/file-viewer/responsive.js';
import { ViewerNavbar } from '../../../dist/file-viewer/navigation/ViewerNavbar.js';
import { ControlUsageProvider } from '../../../dist/usage/controls.js';
import { DropdownMenuItem } from '../../../dist/primitives/dropdown-menu.js';
import { NavbarViewRowsContext } from '../../../dist/file-viewer/navbarSlots.js';
import NavbarViewControls from '../../../dist/renderers/kit/shell/NavbarViewControls.js';

beforeEach(() => vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const FILE = '/home/me/models/a.step';
const MODEL = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
const name = () => document.querySelector('[data-file-name]')!;
const fileMenu = (extra = {}) => ({ platform: 'darwin' as const, capabilities: new Set(['copy-path'] as const), onAction: vi.fn(), ...extra });

// The ⋯ menu, opened as a press opens it.
async function openMenu() {
  await act(async () => { fireEvent.pointerDown(screen.getByTestId('file-actions'), { button: 0, ctrlKey: false, pointerType: 'mouse' }); });
  return screen.findByRole('menu');
}

const logo = () => document.querySelector<HTMLElement>('[data-navbar-logo]');
const menu = { colorScheme: { preference: 'system' as const, onPreferenceChange() {} } };

it('shows the name alone, plain text with no glyph and no menu of its own: moving to another document is the search\'s', () => {
  const { rerender } = render(<ViewerNavbar file={FILE} />);
  expect([name().tagName, name().textContent, name().querySelector('svg'), name().closest('button')]).toEqual(['SPAN', 'a.step', null, null]);
  // A model's document is named by its name, never by its id; until the name is known, its place is empty.
  rerender(<ViewerNavbar file={MODEL} name="bracket" />);
  expect(name().textContent).toBe('bracket');
  rerender(<ViewerNavbar file={MODEL} />);
  expect(name().textContent).toBe('');
  expect([document.querySelector('[data-navbar-project]'), document.querySelector('[data-file-explorer], [data-name-menu]')]).toEqual([null, null]);
});

it('names an .xbf by its name without the extension, from its name or its path; any other file keeps its whole name', () => {
  const { rerender } = render(<ViewerNavbar file="/home/me/models/bracket.xbf" />);
  expect(name().textContent).toBe('bracket');
  rerender(<ViewerNavbar file={MODEL} name="Bracket.XBF" />);
  expect(name().textContent).toBe('Bracket');
  rerender(<ViewerNavbar file="/home/me/models/bracket.step" />);
  expect(name().textContent).toBe('bracket.step');
  rerender(<ViewerNavbar file="/home/me/models/.xbf" />);
  expect(name().textContent).toBe('.xbf');
});

it("puts the project's name and a slash before the document's, muted, a button where it has no address: a press goes to the home at it, counted", () => {
  const reports: { control: string; count: number }[][] = [];
  const onOpen = vi.fn();
  const view = render(<ControlUsageProvider report={counts => reports.push(counts)}>
    <ViewerNavbar file={FILE} project={{ name: 'heart-tag', onOpen }} /></ControlUsageProvider>);
  const crumb = document.querySelector('[data-navbar-project]')!;
  // Named by the project's name, as the text it shows.
  const button = within(crumb as HTMLElement).getByRole('button', { name: 'heart-tag' });
  expect([button.tagName, button.textContent, button.className.includes('text-muted-foreground'), within(crumb as HTMLElement).queryByRole('link')])
    .toEqual(['BUTTON', 'heart-tag', true, null]);
  // Before the name, in the row's order; the project's name gives way first, then the name (as drawn: the browser
  // spec of FileViewer, "a long name gives way").
  expect(crumb.compareDocumentPosition(name()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect([crumb.className.includes('shrink-[1000]'), name().className.includes('shrink-0'), name().className.includes('max-w-[65%]')]).toEqual([true, false, true]);
  fireEvent.click(button);
  expect(onOpen).toHaveBeenCalledTimes(1);
  view.unmount();
  expect(reports.flat()).toEqual([{ control: 'project_crumb', count: 1, seconds: 0 }]);
});

it("is a real link where the host gives the project's page an address: a plain click shows it here, a modified or middle click is the browser's", () => {
  const onOpen = vi.fn();
  render(<ViewerNavbar file={FILE} project={{ name: 'heart-tag', href: '/projects/p1', onOpen }} />);
  const link = screen.getByRole('link', { name: 'heart-tag' });
  expect(link.getAttribute('href')).toBe('/projects/p1');
  // A plain click: this view, the link's own navigation held back.
  expect(fireEvent.click(link)).toBe(false);
  expect(onOpen).toHaveBeenCalledTimes(1);
  // ⌘ or Ctrl and a click, Shift, a middle click: the browser's (a new tab or window), left alone.
  for (const modifier of [{ metaKey: true }, { ctrlKey: true }, { shiftKey: true }, { button: 1 }]) expect(fireEvent.click(link, modifier)).toBe(true);
  expect(onOpen).toHaveBeenCalledTimes(1);
});

it("on a phone the project's name is a control-sized folder tile, named by the project, the slash after it and the document's name whole", async () => {
  const { ViewerMobileContext } = await import('../../../dist/file-viewer/responsive.js');
  const onOpen = vi.fn();
  render(<ViewerMobileContext.Provider value={true}><ViewerNavbar file={FILE} project={{ name: 'heart-tag', href: '/projects/p1', onOpen }} /></ViewerMobileContext.Provider>);
  const tile = screen.getByRole('link', { name: 'heart-tag' });
  expect([tile.hasAttribute('data-project-tile'), tile.textContent, Boolean(tile.querySelector('svg')), tile.className.includes('w-control')]).toEqual([true, '', true, true]);
  expect(document.querySelector('[data-navbar-project]')!.textContent).toBe('/');
  expect(name().textContent).toBe('a.step');
  fireEvent.click(tile);
  expect(onOpen).toHaveBeenCalledTimes(1);
});

it("ends a document's ⋯ in Import its folder as a project where the host can, after the rest, disabled while its source is gone, counted", async () => {
  const reports: { control: string; count: number }[][] = [];
  const onImportFolder = vi.fn();
  const view = render(<ControlUsageProvider report={counts => reports.push(counts)}>
    <ViewerNavbar file={FILE} fileMenu={fileMenu({ onImportFolder })} /></ControlUsageProvider>);
  const menu = await openMenu();
  expect(within(menu).getAllByRole('menuitem').map(item => item.textContent)).toEqual(['Copy path', 'Import its folder as a project…']);
  expect(within(menu).getAllByRole('separator')).toHaveLength(1);
  await act(async () => { fireEvent.click(within(menu).getByRole('menuitem', { name: 'Import its folder as a project…' })); });
  expect(onImportFolder).toHaveBeenCalledTimes(1);
  view.unmount();
  expect(reports.flat()).toEqual([{ control: 'file_import_folder', count: 1, seconds: 0 }]);
  // A ⋯ with it alone, and with no separator.
  render(<ViewerNavbar file={FILE} fileMenu={fileMenu({ capabilities: new Set(), onImportFolder })} />);
  const alone = await openMenu();
  expect(within(alone).queryByRole('separator')).toBeNull();
  expect(within(alone).getByRole('menuitem', { name: 'Import its folder as a project…' }).getAttribute('data-disabled')).toBeNull();
});

it("puts Open in new tab with the places it opens in, and Previous and Next in project last, their keys at the right, each disabled at its end, counted by the host's own", async () => {
  const beside = { label: 'Open in new tab', onSelect: vi.fn() };
  const previous = vi.fn();
  const { rerender } = render(<ViewerNavbar file={FILE} fileMenu={fileMenu({ capabilities: new Set(['copy-path', 'copy-link']), beside,
    neighbours: { previous, next: null }, items: <DropdownMenuItem>Export</DropdownMenuItem> })} />);
  let menu = await openMenu();
  // From the document itself outwards: copying it, where it opens, what is made of it, then its project.
  expect(within(menu).getAllByRole('menuitem').map(item => item.firstChild?.textContent)).toEqual(['Copy path', 'Copy link', 'Open in new tab', 'Export', 'Previous in project', 'Next in project']);
  expect(within(menu).getAllByRole('separator')).toHaveLength(1);
  const item = (label: string) => within(menu).getByRole('menuitem', { name: new RegExp(label) });
  expect([item('Previous').querySelector('[data-slot="dropdown-menu-shortcut"]')?.textContent, item('Next').querySelector('[data-slot="dropdown-menu-shortcut"]')?.textContent])
    .toEqual(['[', ']']);
  // At the project's end, Next is there and off.
  expect([item('Previous').hasAttribute('data-disabled'), item('Next').hasAttribute('data-disabled')]).toEqual([false, true]);
  await act(async () => { fireEvent.click(item('Previous')); });
  expect(previous).toHaveBeenCalledTimes(1);
  // Open in new tab: the host's.
  rerender(<ViewerNavbar file={FILE} fileMenu={fileMenu({ capabilities: new Set(), beside })} />);
  menu = await openMenu();
  expect(within(menu).getAllByRole('menuitem').map(entry => entry.textContent)).toEqual(['Open in new tab']);
  await act(async () => { fireEvent.click(within(menu).getByRole('menuitem', { name: 'Open in new tab' })); });
  expect(beside.onSelect).toHaveBeenCalledTimes(1);
});

it("over the home too the logo is Home and the row's first control, the sidebar's toggle after it", () => {
  const onHome = vi.fn();
  const toggle = { open: true, label: 'Hide panel', shortcut: '⌘\\', toggle: vi.fn() };
  render(<ViewerNavbar onHome={onHome} menu={menu} panels={{ left: toggle }} homeSlots={{ right() {} }} />);
  expect([logo()!.tagName, logo()!.getAttribute('type'), logo()!.getAttribute('aria-label'), logo()!.getAttribute('aria-haspopup')]).toEqual(['BUTTON', 'button', 'Home', null]);
  fireEvent.click(logo()!);
  expect([onHome.mock.calls.length, screen.queryByRole('menu')]).toEqual([1, null]);
  const lead = document.querySelector('nav')!;
  const second = lead.children[1]!.querySelector<HTMLElement>('[data-navbar-panel="left"]')!;
  expect([lead.firstElementChild === logo(), second.getAttribute('aria-expanded'), second.getAttribute('aria-label')]).toEqual([true, 'true', 'Hide panel']);
  fireEvent.click(second);
  expect(toggle.toggle).toHaveBeenCalledTimes(1);
});

it("draws the host's own mark in the logo's place where it hands one, the logo doing all it did, and the C where it hands none", () => {
  const onHome = vi.fn();
  const { rerender } = render(<ViewerNavbar file={FILE} onHome={onHome} homeHref="/home" />);
  const own = logo()!.querySelector('img')!.getAttribute('src');
  rerender(<ViewerNavbar file={FILE} onHome={onHome} homeHref="/home" mark="/brand/mark.svg" />);
  const img = logo()!.querySelector('img')!;
  expect([own === '/brand/mark.svg', img.getAttribute('src'), img.getAttribute('alt'), img.className]).toEqual([false, '/brand/mark.svg', '', 'cad-navbar-mark']);
  expect([logo()!.tagName, logo()!.getAttribute('href'), logo()!.getAttribute('aria-label')]).toEqual(['A', '/home', 'Home']);
  expect(fireEvent.click(logo()!)).toBe(false);
  expect(onHome).toHaveBeenCalledTimes(1);
  rerender(<ViewerNavbar file={FILE} menu={{ colorScheme: { preference: 'system' as const, onPreferenceChange() {} } }} mark="/brand/mark.svg" />);
  expect([logo()!.getAttribute('data-navbar-logo'), logo()!.querySelector('img')!.getAttribute('src')]).toEqual(['settings', '/brand/mark.svg']);
  rerender(<ViewerNavbar file={FILE} onHome={onHome} homeHref="/home" />);
  expect(logo()!.querySelector('img')!.getAttribute('src')).toBe(own);
});

it("leads the ⋯'s last group with Search documents and its key, before Previous and Next in project, and alone where there is nothing else", async () => {
  const onSelect = vi.fn();
  const { rerender } = render(<ViewerNavbar file={FILE} fileMenu={fileMenu({ search: { onSelect, shortcut: '⌘K' }, neighbours: { previous: null, next: vi.fn() } })} />);
  let menu = await openMenu();
  expect(within(menu).getAllByRole('menuitem').map(item => item.textContent)).toEqual(['Copy path', 'Search documents⌘K', 'Previous in project[', 'Next in project]']);
  expect(within(menu).getAllByRole('separator')).toHaveLength(1);
  const search = within(menu).getByRole('menuitem', { name: /Search documents/ });
  expect([search.hasAttribute('data-menu-search'), search.querySelector('svg') !== null, search.previousElementSibling?.getAttribute('role')]).toEqual([true, true, 'separator']);
  await act(async () => { fireEvent.click(search); });
  expect(onSelect).toHaveBeenCalledTimes(1);
  rerender(<ViewerNavbar file={FILE} fileMenu={fileMenu({ capabilities: new Set(), search: { onSelect } })} />);
  menu = await openMenu();
  expect([within(menu).getAllByRole('menuitem').map(item => item.textContent), within(menu).queryByRole('separator')]).toEqual([['Search documents'], null]);
});

it('draws the logo as Home where the host has one: a link where the home has an address, a button without, and no menu', () => {
  const onHome = vi.fn();
  const { rerender } = render(<ViewerNavbar file={FILE} onHome={onHome} homeHref="/" menu={menu} />);
  expect([logo()!.tagName, logo()!.getAttribute('href'), logo()!.getAttribute('aria-label'), logo()!.getAttribute('data-navbar-logo'),
    logo()!.getAttribute('aria-haspopup'), logo()!.querySelectorAll('img').length]).toEqual(['A', '/', 'Home', 'home', null, 1]);
  // A plain click goes home in this view; a modified or a middle click is the browser's (a new tab).
  expect(fireEvent.click(logo()!)).toBe(false);
  expect(fireEvent.click(logo()!, { ctrlKey: true })).toBe(true);
  expect(fireEvent.click(logo()!, { metaKey: true })).toBe(true);
  expect(fireEvent.click(logo()!, { button: 1 })).toBe(true);
  expect(onHome).toHaveBeenCalledTimes(1);
  // No address: a button, Home all the same.
  rerender(<ViewerNavbar file={FILE} onHome={onHome} menu={menu} />);
  expect([logo()!.tagName, logo()!.getAttribute('type'), logo()!.getAttribute('aria-label')]).toEqual(['BUTTON', 'button', 'Home']);
  fireEvent.click(logo()!);
  expect([onHome.mock.calls.length, screen.queryByRole('menu')]).toEqual([2, null]);
});

it("hints Home under the logo, and Settings where it opens Settings", () => {
  vi.useFakeTimers();
  try {
    const hint = () => {
      fireEvent.pointerMove(logo()!, { pointerType: 'mouse' });
      act(() => { vi.advanceTimersByTime(450); });
      return screen.getByRole('tooltip').textContent;
    };
    render(<ViewerNavbar file={FILE} onHome={() => {}} homeHref="/" />);
    expect(hint()).toBe('Home');
    cleanup();
    render(<ViewerNavbar file={FILE} menu={menu} />);
    expect(hint()).toBe('Settings');
  } finally { vi.useRealTimers(); }
});

it.each([
  { platform: 'darwin', file: undefined, home: () => {}, modifier: 'metaKey', aria: 'Meta+,' },
  { platform: 'linux', file: FILE, home: () => {}, modifier: 'ctrlKey', aria: 'Control+,' },
  { platform: 'win32', file: FILE, home: undefined, modifier: 'ctrlKey', aria: 'Control+,' },
])('opens Settings with the $platform shortcut and returns focus to the cog', async ({ platform, file, home, modifier, aria }) => {
  render(<ViewerNavbar file={file} onHome={home} menu={{ ...menu, platform }} />);
  const cog = document.querySelector<HTMLButtonElement>('[data-navbar-settings]')!;
  expect(cog.getAttribute('aria-keyshortcuts')).toBe(aria);
  const key = (target: Element, modifiers: object) => fireEvent.keyDown(target, { key: ',', ...modifiers });
  const chord = { [modifier]: true };
  expect(key(document.body, { [modifier === 'ctrlKey' ? 'metaKey' : 'ctrlKey']: true })).toBe(true);
  expect(key(document.body, { ...chord, shiftKey: true })).toBe(true);
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(key(document.body, chord)).toBe(false);
  const dialog = await screen.findByRole('dialog', { name: 'Settings' });
  expect(key(dialog, chord)).toBe(true);
  expect(cog.getAttribute('aria-expanded')).toBe('true');
  fireEvent.keyDown(dialog, { key: 'Escape' });
  await waitFor(() => expect(document.activeElement).toBe(cog));
});

it('routes the shortcut to the focused viewer and leaves editors and other panes alone', async () => {
  const first = createRef<HTMLDivElement>(), second = createRef<HTMLDivElement>();
  const pane = (ref: typeof first) => <ViewerElementContext.Provider value={ref}>
    <div className="text-to-cad-file-viewer" ref={ref} tabIndex={-1}>
      <ViewerNavbar menu={{ ...menu, platform: 'linux' }} /><input /><div contentEditable />
    </div>
  </ViewerElementContext.Provider>;
  render(<>{pane(first)}{pane(second)}<button>Host action</button></>);
  const press = (target: Element) => fireEvent.keyDown(target, { key: ',', ctrlKey: true });
  for (const target of [document.body, screen.getByRole('button', { name: 'Host action' }), first.current!.querySelector('input')!, second.current!.querySelector('[contenteditable]')!]) {
    expect(press(target)).toBe(true);
  }
  expect(screen.queryByRole('dialog')).toBeNull();
  second.current!.focus();
  expect(press(second.current!)).toBe(false);
  await screen.findByRole('dialog', { name: 'Settings' });
  expect([first, second].map(ref => ref.current!.querySelector('[data-navbar-settings]')!.getAttribute('aria-expanded'))).toEqual(['false', 'true']);
});

it('routes a framed viewer’s background chord only after a press inside it', () => {
  const frame = document.createElement('iframe');
  document.body.append(frame);
  const doc = frame.contentDocument!;
  const root = createRef<HTMLDivElement>();
  const mount = doc.body.appendChild(doc.createElement('div'));
  const { unmount } = render(<ViewerElementContext.Provider value={root}>
    <div ref={root} className="text-to-cad-file-viewer"><ViewerNavbar menu={{ ...menu, platform: 'linux' }} /><canvas /></div>
  </ViewerElementContext.Provider>, { container: mount });
  try {
    const press = () => fireEvent.keyDown(doc.body, { key: ',', ctrlKey: true });
    expect(press()).toBe(true);
    fireEvent.pointerDown(root.current!.querySelector('canvas')!);
    expect(press()).toBe(false);
    expect(root.current!.querySelector('[data-navbar-settings]')!.getAttribute('aria-expanded')).toBe('true');
  } finally {
    unmount();
    frame.remove();
  }
});

it("opens Settings from the logo where the host has no home, and has no logo with neither a home nor Settings", async () => {
  const reports: { control: string; count: number }[][] = [];
  const { rerender } = render(<ControlUsageProvider report={counts => reports.push(counts)}><ViewerNavbar file={FILE} menu={menu} /></ControlUsageProvider>);
  expect([logo()!.tagName, logo()!.getAttribute('aria-label'), logo()!.getAttribute('data-navbar-logo'), logo()!.getAttribute('aria-haspopup')])
    .toEqual(['BUTTON', 'Settings', 'settings', 'dialog']);
  await act(async () => { fireEvent.click(logo()!); });
  expect((await screen.findByRole('dialog', { name: 'Settings' })).querySelector('[data-setting="theme"]')).not.toBeNull();
  expect(logo()!.getAttribute('aria-expanded')).toBe('true');
  rerender(<ControlUsageProvider report={counts => reports.push(counts)}><ViewerNavbar file={FILE} /></ControlUsageProvider>);
  expect(logo()).toBeNull();
  cleanup();
  expect(Object.fromEntries(reports.flat().map(({ control, count }) => [control, count]))).toEqual({ settings: 1 });
});

it("leads with the logo over a file and over the home, the panel's toggle after it, then Back and Forward, the name and its ⋯", () => {
  const toggle = { open: true, label: 'Hide panel', shortcut: '⌘\\', toggle: vi.fn() };
  const history = { canGoBack: true, canGoForward: false, back: vi.fn(), forward: vi.fn() };
  const fileMenu = { platform: 'darwin' as const, capabilities: new Set(['copy-path'] as const), onAction: vi.fn() };
  const { rerender } = render(<ViewerNavbar file={FILE} onHome={() => {}} history={history} panels={{ left: toggle }} fileMenu={fileMenu} />);
  const order = () => [...document.querySelectorAll('nav [data-navbar-logo], nav [data-navbar-panel], nav [data-navbar-history] button, nav [data-file-name], nav [data-testid="file-actions"]')]
    .map(node => node.getAttribute('data-navbar-logo') ? 'logo' : node.getAttribute('data-navbar-panel') ? 'toggle' : node.hasAttribute('data-file-name') ? 'name'
      : node.getAttribute('aria-label'));
  expect(order()).toEqual(['logo', 'toggle', 'Back', 'Forward', 'name', 'File actions']);
  expect(document.querySelector('nav')!.firstElementChild).toBe(logo());
  fireEvent.click(document.querySelector<HTMLElement>('[data-navbar-panel="left"]')!);
  expect(toggle.toggle).toHaveBeenCalledTimes(1);
  // Over the home: the logo first, then the home's own controls; no toggle and no name.
  rerender(<ViewerNavbar onHome={() => {}} history={history} homeSlots={{ right() {} }} />);
  expect(order()).toEqual(['logo', 'Back', 'Forward']);
});

it('counts a press of Home, and of Back and Forward', () => {
  const reports: { control: string; count: number }[][] = [];
  const history = { canGoBack: true, canGoForward: true, back: vi.fn(), forward: vi.fn() };
  const view = render(<ControlUsageProvider report={counts => reports.push(counts)}>
    <ViewerNavbar file={FILE} onHome={() => {}} homeHref="/" history={history} /></ControlUsageProvider>);
  fireEvent.click(logo()!);
  fireEvent.click(logo()!, { metaKey: true });
  fireEvent.click(screen.getByRole('button', { name: 'Back' }));
  fireEvent.click(screen.getByRole('button', { name: 'Forward' }));
  view.unmount();
  expect(Object.fromEntries(reports.flat().map(({ control, count }) => [control, count]))).toEqual({ home: 1, navbar_back: 1, navbar_forward: 1 });
});

describe('a phone\'s row', () => {
  const LINKS = { donate: 'https://donate.example/', discord: 'https://discord.example/' };
  const HIDDEN = { donate: { value: false, onChange() {} }, discord: { value: false, onChange() {} } };
  const sending = { feedback: { send: async () => ({ id: '3f2a9c1e' }) } };
  const fileMenu = { platform: 'darwin' as const, capabilities: new Set(['copy-path'] as const), onAction: vi.fn() };
  function show({ mobile = true, file = FILE as string | null, report = (_: unknown) => {}, viewRows = undefined as unknown[] | undefined,
    host = sending as object } = {}) {
    return render(<ControlUsageProvider report={report}><ViewerHostContext.Provider value={host as never}><ViewerMobileContext.Provider value={mobile}>
      <ViewerNavbar file={file} onHome={() => {}} menu={{ ...menu, links: LINKS, community: HIDDEN }} fileMenu={file ? fileMenu : null} viewRows={viewRows as never}
        panels={file ? { left: { open: false, label: 'Show panel', toggle() {} } } : null} homeSlots={{ left() {}, right() {} }}
        actions={<button type="button" aria-label="Full size" />} />
    </ViewerMobileContext.Provider></ViewerHostContext.Provider></ControlUsageProvider>);
  }
  const right = () => [...document.querySelector('[data-viewer-navbar]')!.lastElementChild!.querySelectorAll('button, a')]
    .map(node => node.getAttribute('aria-label') ?? node.textContent);
  const openMore = async () => {
    await act(async () => { fireEvent.pointerDown(screen.getByRole('button', { name: 'More' }), { button: 0, ctrlKey: false, pointerType: 'mouse' }); });
    return screen.getByRole('menu');
  };
  const rows = (list: HTMLElement) => [...list.querySelectorAll('[role="menuitem"], [role="separator"]')]
    .map(node => node.getAttribute('role') === 'separator' ? '—' : node.textContent);

  it('keeps the toggle and the name at its left, and at its right one ⋯, last, which holds the file\'s actions, then Feedback, Settings, Discord and Donate', async () => {
    show();
    expect(document.querySelector('nav [data-testid="file-actions"]')).toBeNull();
    expect(document.querySelectorAll('[data-testid="file-actions"]').length).toBe(1);
    expect(right()).toEqual(['Full size', 'More']);
    expect(document.querySelector('[data-navbar-feedback], [data-navbar-settings], [data-navbar-community]')).toBeNull();
    // Discord and Donate are rows even where the person put their buttons away: that only clears the row.
    expect(rows(await openMore())).toEqual(['Copy path', '—', 'Feedback', 'Settings', 'Discord', 'Donate']);
    expect([...document.querySelectorAll('[data-more-row] svg')].length).toBe(4);
    expect(document.querySelector('[data-more-row="discord"]')!.getAttribute('href')).toBe(LINKS.discord);
  });

  it('has no Feedback row where the host sends no reports, and a computer\'s screen no Feedback button', async () => {
    show({ host: {} });
    expect(rows(await openMore())).toEqual(['Copy path', '—', 'Settings', 'Discord', 'Donate']);
    cleanup();
    show({ mobile: false, host: {} });
    expect(document.querySelector('[data-navbar-feedback]')).toBeNull();
    cleanup();
    show({ mobile: false });
    expect(document.querySelector('[data-navbar-feedback]')).not.toBeNull();
  });

  it('opens Feedback and Settings from its rows, each counted, and gives the focus back to the ⋯', async () => {
    const reports: { control: string; count: number }[][] = [];
    show({ report: counts => reports.push(counts as { control: string; count: number }[]) });
    await openMore();
    await act(async () => { fireEvent.click(screen.getByRole('menuitem', { name: 'Feedback' })); });
    expect(await screen.findByRole('dialog', { name: 'Send feedback' })).toBeTruthy();
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    await openMore();
    await act(async () => { fireEvent.click(screen.getByRole('menuitem', { name: 'Settings' })); });
    expect(await screen.findByRole('dialog', { name: 'Settings' })).toBeTruthy();
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('button', { name: 'More' })));
    cleanup();
    expect(Object.fromEntries(reports.flat().map(({ control, count }) => [control, count]))).toEqual({ feedback: 1, settings: 1 });
  });

  it('has the view\'s Preview as the ⋯\'s first row, with its icon, where the view has it, and does what its button does', async () => {
    const enter = vi.fn();
    show({ viewRows: [{ id: 'preview', label: 'Preview', icon: <svg data-preview-icon="" />, onSelect: enter }] });
    expect(right()).toEqual(['Full size', 'More']);
    expect(rows(await openMore())).toEqual(['Preview', '—', 'Copy path', '—', 'Feedback', 'Settings', 'Discord', 'Donate']);
    expect(document.querySelector('[data-more-row="preview"] [data-preview-icon]')).toBeTruthy();
    await act(async () => { fireEvent.click(screen.getByRole('menuitem', { name: 'Preview' })); });
    expect(enter).toHaveBeenCalledOnce();
    cleanup();
    // Where Preview cannot be had now, its row says so.
    show({ viewRows: [{ id: 'preview', label: 'Preview', icon: null, onSelect: enter, disabled: true }] });
    await openMore();
    expect(screen.getByRole('menuitem', { name: 'Preview' }).getAttribute('aria-disabled')).toBe('true');
  });

  it('is where a phone\'s view hands its controls as rows, for as long as it is on screen, its buttons drawn nowhere', () => {
    const handed: unknown[][] = [];
    const enter = vi.fn();
    const view = (mobile: boolean) => <ViewerMobileContext.Provider value={mobile}><NavbarViewRowsContext.Provider value={(rows: unknown[]) => handed.push(rows)}>
      <NavbarViewControls rows={[{ id: 'preview', label: 'Preview', icon: null, onSelect: enter }]}><button type="button">Preview button</button></NavbarViewControls>
    </NavbarViewRowsContext.Provider></ViewerMobileContext.Provider>;
    const shown = render(view(true));
    expect(screen.queryByRole('button', { name: 'Preview button' })).toBeNull();
    expect(handed.at(-1)!.map(row => (row as { label: string }).label)).toEqual(['Preview']);
    (handed.at(-1)![0] as { onSelect(): void }).onSelect();
    expect(enter).toHaveBeenCalledOnce();
    shown.unmount();
    expect(handed.at(-1)).toEqual([]);
  });

  it('over the home has the ⋯ with those rows alone; a desktop\'s row keeps its buttons and the file\'s ⋯ beside the name', async () => {
    show({ file: null });
    expect(rows(await openMore())).toEqual(['Feedback', 'Settings', 'Discord', 'Donate']);
    cleanup();
    show({ mobile: false });
    expect(screen.queryByRole('button', { name: 'More' })).toBeNull();
    expect(document.querySelector('nav [data-testid="file-actions"]')!.getAttribute('aria-label')).toBe('File actions');
    expect(right()).toEqual(['Feedback', 'Settings', 'Full size']);
  });
});
