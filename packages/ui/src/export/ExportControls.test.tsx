import React from 'react';
import { cleanup, render, screen, waitFor, within, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { toast } from 'sonner';
import { ExportRequestError, ViewerRequestError } from '@cad/core/client';
import { ExportControls } from '../../dist/export/ExportControls.js';
import { useExportView } from '../../dist/export/context.js';
import { I18nProvider } from '../../dist/i18n/index.js';
import { ViewerMobileContext } from '../../dist/file-viewer/responsive.js';
import { ViewerElementContext, ViewerHostContext } from '../../dist/host/context.js';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '../../dist/primitives/dropdown-menu.js';
import { CONTROLS, ControlUsageProvider } from '../../dist/usage/controls.js';

Object.assign(globalThis, { React });
// jsdom has no pointer capture, which a press on a Sonner toast takes.
if (!HTMLElement.prototype.setPointerCapture) Object.assign(HTMLElement.prototype, { setPointerCapture() {}, releasePointerCapture() {} });
beforeEach(() => { vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} }); });
afterEach(() => { toast.dismiss(); cleanup(); vi.unstubAllGlobals(); });

// The formats a document of each kind is written as, as its read says them and its exports hold them (`@cad/core`'s
// `createBackendExports`: `original` beside the one that is its own file, `own`).
const KERNEL = ['step', 'stl', 'threemf', 'glb', 'xbf', 'original'];
const PAGE_FORMATS: Record<string, { formats: string[]; own?: string }> = {
  xbf: { formats: KERNEL, own: 'xbf' }, step: { formats: KERNEL, own: 'step' },
  stl: { formats: ['threemf', 'glb'] }, threemf: { formats: ['stl', 'glb'] }, glb: { formats: ['stl', 'threemf'] },
};
/** A document's own exports, as the page writes them: each written when the test says (`write`), or refused. */
function pageExports({ formats, own = '' }: { formats: readonly string[]; own?: string }) {
  const waiting = new Map<string, { resolve(value: any): void; reject(error: unknown): void }>();
  const exports = {
    formats,
    own,
    create: vi.fn((request: any, signal?: AbortSignal) => new Promise((resolve, reject) => {
      waiting.set(request.requestId, { resolve, reject });
      signal?.addEventListener('abort', () => reject(signal.reason), { once: true });
    })),
    fileUrl: vi.fn((id: string) => `blob:page/${id}`),
  };
  const only = () => { const [id] = [...waiting.keys()]; return id; };
  const write = async (id = only()) => act(async () => waiting.get(id)!.resolve({ id, requestId: id, filename: 'export.bin', bytes: 5 }));
  const refuse = async (error: unknown, id = only()) => act(async () => waiting.get(id)!.reject(error));
  return { exports, waiting, write, refuse };
}
type Exports = ReturnType<typeof pageExports>['exports'];
const view = (file: string, exports: Exports | null) => ({ doc: 'doc', revision: 'v1', file, name: file.split('/').pop()!, ...(exports ? { exports } : {}) });
type Shown = ReturnType<typeof view>;
function Document({ view: shown }: { view: Shown }) { useExportView(shown as never); return <div>Model</div>; }
const host = { environment: { colorScheme: 'light' } } as any;
// The file's ⋯ menu as the navbar draws it: the file's own actions (Copy path stands for them), then Export's submenu
// where there is one.
function FileMenu({ children }: { children: React.ReactNode }) {
  return <DropdownMenu modal={false}>
    <DropdownMenuTrigger asChild><button type="button" aria-label="File actions">⋯</button></DropdownMenuTrigger>
    <DropdownMenuContent><DropdownMenuItem>Copy path</DropdownMenuItem>{children}</DropdownMenuContent>
  </DropdownMenu>;
}
function mount(shown: Shown, { downloads = { save: vi.fn() } as any, locale = 'en', phone = false, viewer = { current: null } as any,
  report = null as ((counts: { control: string; count: number; seconds: number }[]) => void) | null } = {}) {
  // The overlay renders inside the viewer, which says whether its width is a phone's, its colour
  // scheme, and the element its navbar is in. `report`: the host's count of the controls used, where it counts.
  return render(<ControlUsageProvider report={report}><I18nProvider locale={locale}><ExportControls downloads={downloads} file={shown.file}>{({ menu, overlay }: any) => <><nav><FileMenu>{menu}</FileMenu></nav><Document view={shown} />
    <ViewerHostContext.Provider value={host}><ViewerElementContext.Provider value={viewer}><ViewerMobileContext.Provider value={phone}>{overlay}</ViewerMobileContext.Provider></ViewerElementContext.Provider></ViewerHostContext.Provider></>}</ExportControls></I18nProvider></ControlUsageProvider>);
}
/** An `.xbf` on screen with the page's exports of it. */
function part(downloads?: any, options: Parameters<typeof mount>[1] = {}) {
  const made = pageExports(PAGE_FORMATS.xbf);
  return { ...made, ...mount(view('/part.xbf', made.exports), { ...options, ...(downloads ? { downloads } : {}) }) };
}
const menu = () => screen.queryByRole('menu', { name: 'Export' });
const fileMenuItems = () => within(screen.getByRole('menu')).getAllByRole('menuitem').map(item => item.textContent);
/** The file menu, then its Export: the submenu of formats. */
async function openExport(user: ReturnType<typeof userEvent.setup>, label = 'Export') {
  await user.click(screen.getByRole('button', { name: 'File actions' }));
  await user.click(screen.getByRole('menuitem', { name: label }));
}
async function exportOnce(user: ReturnType<typeof userEvent.setup>, format = 'STEP') {
  await openExport(user);
  await user.click(within(menu()!).getByRole('menuitem', { name: format }));
}
const toasts = () => [...document.querySelectorAll<HTMLElement>('[data-sonner-toast]')];
/** The one toast on screen: its Sonner type, its one line, whether it shows its state's icon, and its buttons. */
async function shown(type: 'loading' | 'success' | 'error', title: string) {
  await waitFor(() => expect(toasts().map(item => [item.dataset.type, item.querySelector('[data-title]')?.textContent])).toEqual([[type, title]]));
  const [item] = toasts();
  expect(item.querySelector('[data-description]')).toBeNull();
  expect(item.querySelector('[data-icon] svg')).toBeTruthy();
  return { item, buttons: [...item.querySelectorAll('button')].map(button => button.getAttribute('aria-label') || button.textContent) };
}

it("the menu is exactly the formats the document's exports make, there at once: nothing is written before a choice", async () => {
  const kinds: [string, string, string[]][] = [
    ['/bracket.step', 'step', ['STEP', 'STL', '3MF', 'GLB', 'XBF']],
    ['/part.xbf', 'xbf', ['STEP', 'STL', '3MF', 'GLB', 'XBF']],
    ['0f8e2a7c-3b1d-5e4f-9a6b-7c8d9e0f1a2b', 'xbf', ['STEP', 'STL', '3MF', 'GLB', 'XBF']],
    ['/scene.glb', 'glb', ['STL', '3MF']],
    ['/part.stl', 'stl', ['3MF', 'GLB']],
    ['/kit.3mf', 'threemf', ['STL', 'GLB']],
  ];
  for (const [file, kind, labels] of kinds) {
    const { exports } = pageExports(PAGE_FORMATS[kind]);
    const { unmount } = mount(view(file, exports));
    const user = userEvent.setup({ skipHover: true });
    await openExport(user);
    const items = within(menu()!).getAllByRole('menuitem');
    expect(items.map(item => item.textContent), file).toEqual(labels);
    // Plain items alone: no checks, no icons, no heading, no button, no select, no rule, no note.
    for (const item of items) expect(item.querySelector('svg')).toBeNull();
    expect(within(menu()!).queryByRole('button')).toBeNull();
    expect(within(menu()!).queryByRole('combobox')).toBeNull();
    expect(within(menu()!).queryByRole('separator')).toBeNull();
    // As wide as its items, shadcn's least: no width of its own.
    expect(menu()!.className).toMatch(/(?:^|\s)min-w-\[8rem\](?:\s|$)/);
    expect(menu()!.className).not.toMatch(/(?:^|\s)w-/);
    expect(exports.create).not.toHaveBeenCalled();
    unmount();
  }
});

it("a board, a schematic, a drawing or a robot has no Export: the file menu holds the file's own actions alone", async () => {
  // The page writes none of them (`cad export` writes a board's and a schematic's KiCad files), so their documents have
  // no exports; nor has one whose exports name no format.
  const files: [string, Exports | null][] = [['/blinky.kicad_pcb', null], ['/divider.kicad_sch', null], ['/plan.dxf', null], ['/arm.urdf', null],
    ['/blinky.kicad_pcb', pageExports({ formats: [] }).exports]];
  for (const [file, exports] of files) {
    const { unmount } = mount(view(file, exports));
    const user = userEvent.setup({ skipHover: true });
    await user.click(screen.getByRole('button', { name: 'File actions' }));
    expect(fileMenuItems(), file).toEqual(['Copy path']);
    expect(document.querySelector('[data-export-menu]')).toBeNull();
    unmount();
  }
  // Nor with no downloads to hand a file to (a host whose page makes none).
  const { exports } = pageExports(PAGE_FORMATS.step);
  mount(view('/bracket.step', exports), { downloads: null });
  await userEvent.setup({ skipHover: true }).click(screen.getByRole('button', { name: 'File actions' }));
  expect(fileMenuItems()).toEqual(['Copy path']);
});

it("a document's formats are the menu's, whatever its file is named: no other is offered, and one that is no type's is not", async () => {
  for (const file of ['/part.xbf', '/blinky.kicad_pcb', '/new.thing']) {
    const { exports } = pageExports({ formats: ['step', 'stl', 'gerbers'] });
    const { unmount } = mount(view(file, exports));
    const user = userEvent.setup({ skipHover: true });
    await openExport(user);
    expect(within(menu()!).getAllByRole('menuitem').map(item => item.textContent), file).toEqual(['STEP', 'STL']);
    unmount();
  }
});

it("the format that is the document's own file is offered as the file itself, a STEP's as an .xbf's", async () => {
  const { exports } = pageExports(PAGE_FORMATS.step);
  mount(view('/bracket.step', exports));
  const user = userEvent.setup({ skipHover: true });
  await openExport(user);
  // Each item is named by the format its file is written as, the document's own too.
  expect([...menu()!.querySelectorAll<HTMLElement>('[data-export-format]')].map(item => item.dataset.exportFormat))
    .toEqual(['step', 'stl', 'threemf', 'glb', 'xbf']);
  await user.click(within(menu()!).getByRole('menuitem', { name: 'STEP' }));
  await waitFor(() => expect(exports.create).toHaveBeenCalledTimes(1));
  expect(exports.create.mock.calls[0][0].format).toBe('original');
  await waitFor(() => expect(toasts().map(item => item.querySelector('[data-title]')?.textContent)).toEqual(['Preparing bracket.step…']));
});

it("an item's use is counted by the name the released viewer counted it by: the format its file is written as, and an .xbf's own file as the original", async () => {
  // Every item of every document's menu, with the name 0.11.24 counted its use by: the same act is counted by the
  // same name, so a count reads against an earlier release's.
  const released: [string, string, [string, string][]][] = [
    ['/bracket.step', 'step', [['STEP', 'export_step'], ['STL', 'export_stl'], ['3MF', 'export_threemf'], ['GLB', 'export_glb'], ['XBF', 'export_xbf']]],
    ['/part.xbf', 'xbf', [['STEP', 'export_step'], ['STL', 'export_stl'], ['3MF', 'export_threemf'], ['GLB', 'export_glb'], ['XBF', 'export_original']]],
    ['/part.stl', 'stl', [['3MF', 'export_threemf'], ['GLB', 'export_glb']]],
    ['/kit.3mf', 'threemf', [['STL', 'export_stl'], ['GLB', 'export_glb']]],
    ['/scene.glb', 'glb', [['STL', 'export_stl'], ['3MF', 'export_threemf']]],
  ];
  expect(Object.keys(PAGE_FORMATS).sort()).toEqual(released.map(([, kind]) => kind).sort());
  for (const [file, kind, items] of released) {
    const counted: { control: string; count: number; seconds: number }[] = [];
    const { exports } = pageExports(PAGE_FORMATS[kind]);
    const { unmount } = mount(view(file, exports), { report: counts => counted.push(...counts) });
    const user = userEvent.setup({ skipHover: true });
    await openExport(user);
    expect(within(menu()!).getAllByRole('menuitem').map(item => item.textContent), file).toEqual(items.map(([label]) => label));
    await user.keyboard('{Escape}{Escape}');
    for (const [label] of items) {
      await exportOnce(user, label);
      await waitFor(() => expect(menu()).toBeNull());
    }
    // The view gone, what it counted is reported: each item once, by its name, in the order pressed.
    unmount();
    expect(counted.map(each => [each.control, each.count]), file).toEqual(items.map(([, control]) => [control, 1]));
    toast.dismiss();
  }
  // Each is a name the page, cad and the receiver know (`CONTROLS`): one they do not is never counted.
  for (const [, , items] of released) for (const [, control] of items) expect(CONTROLS).toContain(control);
});

it('a choice writes its export at once under a spinning toast, and the written file is handed to the browser by the name the page gives it, the toast gone that moment', async () => {
  const seen: (string | undefined)[] = [];
  // What the toast says at the moment the browser is handed the file: still that it is being prepared.
  const downloads = { save: vi.fn(() => { seen.push(toasts()[0]?.dataset.type); }) };
  const { exports, write } = part(downloads);
  const user = userEvent.setup({ skipHover: true });
  await exportOnce(user, 'GLB');
  await waitFor(() => expect(menu()).toBeNull());
  await waitFor(() => expect(exports.create).toHaveBeenCalledTimes(1));
  const [request, signal] = exports.create.mock.calls[0];
  expect(request).toEqual({ requestId: expect.any(String), source: { doc: 'doc', revision: 'v1' }, format: 'glb' });
  expect(signal).toBeInstanceOf(AbortSignal);
  // The page's name for the file while it is written, in a spinner's single line with no buttons.
  const { item, buttons } = await shown('loading', 'Preparing part.glb…');
  expect(item.querySelector('[data-icon] svg.animate-spin')).toBeTruthy();
  expect(buttons).toEqual([]);
  await write(request.requestId);
  await waitFor(() => expect(toasts()).toEqual([]));
  // There is no success toast: the browser's own download says it.
  expect(downloads.save.mock.calls).toEqual([[`blob:page/${request.requestId}`, 'part.glb']]);
  expect(seen).toEqual(['loading']);
});

it("an .xbf's XBF is its own file; a second choice is another export, under its own toast", async () => {
  const { exports } = part();
  const user = userEvent.setup({ skipHover: true });
  await exportOnce(user, 'STL');
  await openExport(user);
  await user.click(within(menu()!).getByRole('menuitem', { name: 'XBF' }));
  await waitFor(() => expect(exports.create).toHaveBeenCalledTimes(2));
  expect(exports.create.mock.calls.map(([request]) => request.format)).toEqual(['stl', 'original']);
  await waitFor(() => expect(toasts().map(item => item.querySelector('[data-title]')?.textContent).sort()).toEqual(['Preparing part.stl…', 'Preparing part.xbf…']));
});

it('starts distinct exports on HTTP without crypto.randomUUID', async () => {
  const getRandomValues = crypto.getRandomValues.bind(crypto);
  vi.stubGlobal('crypto', { getRandomValues });
  const { exports } = part();
  const user = userEvent.setup({ skipHover: true });
  await exportOnce(user, 'GLB');
  await exportOnce(user, 'GLB');
  await waitFor(() => expect(exports.create).toHaveBeenCalledTimes(2));
  const [first, second] = exports.create.mock.calls.map(([request]) => request.requestId);
  expect(first).toMatch(/^[\w-]{16,100}$/);
  expect(second).toMatch(/^[\w-]{16,100}$/);
  expect(first).not.toBe(second);
});

it("an export the page refuses is an error toast with the refusal's one line and a dismiss alone; another choice is asked afresh", async () => {
  const downloads = { save: vi.fn() };
  const { exports, refuse } = part(downloads);
  const user = userEvent.setup({ skipHover: true });
  await exportOnce(user, 'STL');
  await shown('loading', 'Preparing part.stl…');
  await refuse(new ExportRequestError('part.xbf holds no solid, so it has no STL.', 422));
  const refused = await shown('error', 'part.xbf holds no solid, so it has no STL.');
  expect(refused.buttons).toEqual(['Dismiss export status']);
  await user.click(within(refused.item).getByRole('button', { name: 'Dismiss export status' }));
  await waitFor(() => expect(toasts()).toEqual([]));
  await exportOnce(user, 'STEP');
  await shown('loading', 'Preparing part.step…');
  expect(exports.create).toHaveBeenCalledTimes(2);
  expect(downloads.save).not.toHaveBeenCalled();
});

it("an export whose file nothing answers for says at once that it needs CAD, and is not asked again", async () => {
  const downloads = { save: vi.fn() };
  const { exports, refuse } = part(downloads);
  const user = userEvent.setup({ skipHover: true });
  await exportOnce(user);
  await refuse(new ViewerRequestError({ operation: 'document', url: '/api/documents/doc/file', method: 'GET', kind: 'network', detail: 'Failed to fetch' }));
  expect((await shown('error', 'This needs CAD, which this page can’t reach right now.')).buttons).toEqual(['Dismiss export status']);
  expect([exports.create.mock.calls.length, downloads.save.mock.calls.length]).toEqual([1, 0]);
});

it('an export under way when the view goes is let go: nothing is handed to the browser', async () => {
  const downloads = { save: vi.fn() };
  const { exports, unmount } = part(downloads);
  const user = userEvent.setup({ skipHover: true });
  await exportOnce(user);
  await waitFor(() => expect(exports.create).toHaveBeenCalledTimes(1));
  const signal = exports.create.mock.calls[0][1] as AbortSignal;
  unmount();
  expect(signal.aborted).toBe(true);
  expect(downloads.save).not.toHaveBeenCalled();
});

it('the keyboard opens the file menu, enters Export, walks it and chooses', async () => {
  const { exports } = part();
  const user = userEvent.setup({ skipHover: true });
  await user.tab();
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'File actions' }));
  await user.keyboard('{Enter}');
  await waitFor(() => expect(document.activeElement?.textContent).toBe('Copy path'));
  await user.keyboard('{ArrowDown}');
  await waitFor(() => expect(document.activeElement?.textContent).toBe('Export'));
  await user.keyboard('{ArrowRight}');
  await waitFor(() => expect(document.activeElement?.textContent).toBe('STEP'));
  await user.keyboard('{ArrowDown}');
  expect(document.activeElement?.textContent).toBe('STL');
  await user.keyboard('{Enter}');
  await waitFor(() => expect(exports.create).toHaveBeenCalledTimes(1));
  expect(exports.create.mock.calls[0][0].format).toBe('stl');
  await openExport(user);
  await user.keyboard('{Escape}');
  await waitFor(() => expect(menu()).toBeNull());
});

it('the menu and the toast speak the page language', async () => {
  part(undefined, { locale: 'ja' });
  const user = userEvent.setup({ skipHover: true });
  await openExport(user, 'エクスポート');
  await user.click(screen.getByRole('menuitem', { name: 'STEP' }));
  await shown('loading', 'part.step を準備中…');
});

it('the toasts stand at the top right under the viewer\'s navbar, by its 16px gutter, at every width', async () => {
  for (const phone of [false, true]) {
    // The viewer's element and its navbar, which ends 48px down.
    const viewer = document.createElement('div');
    const bar = Object.assign(document.createElement('header'), { getBoundingClientRect: () => ({ top: 0, bottom: 48 }) });
    bar.setAttribute('data-viewer-navbar', '');
    viewer.append(bar);
    const { unmount } = part(undefined, { phone, viewer: { current: viewer } });
    const user = userEvent.setup({ skipHover: true });
    await exportOnce(user);
    await shown('loading', 'Preparing part.step…');
    const list = document.querySelector<HTMLElement>('[data-sonner-toaster]')!;
    expect([list.dataset.yPosition, list.dataset.xPosition]).toEqual(['top', 'right']);
    await waitFor(() => expect(['--offset-top', '--offset-right', '--mobile-offset-top', '--mobile-offset-right'].map(name => list.style.getPropertyValue(name)))
      .toEqual(['64px', '16px', '64px', '16px']));
    toast.dismiss();
    unmount();
  }
});
