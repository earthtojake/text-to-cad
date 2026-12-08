import { useEffect, useRef, useState } from 'react';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import FlatPanel, { FlatPanelChanged, TAB_FADE_PX, revealTab, tabStripFades, useFlatPanel, useFlatPanelMatches } from './FlatPanel.jsx';
import { DEFAULT_PANEL_WIDTH } from './sidebars.js';
import { PanelActions } from '../inspector/PanelActions.jsx';
import { AppMenuContext } from '../../../file-viewer/navbarSlots.js';
import { viewerLinks } from '../../../file-viewer/navigation/links.js';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

// A tab's list as a tree-like tab draws one: what the panel's query finds in it (all of it while nothing is typed),
// its count told to the panel.
function Hits({ items }: { items: string[] }) {
  const panel = useFlatPanel();
  const query = panel?.query.trim().toLowerCase() ?? '';
  const found = query ? items.filter(item => item.toLowerCase().includes(query)) : items;
  useFlatPanelMatches(query ? found.length : null);
  return <ul data-query={query}>{found.map(item => <li key={item}>{item}</li>)}</ul>;
}
// The panel with its tab held as a view holds it.
function Panel({ tabs, first, focusSearch = 0, onTab = () => {} }: { tabs: any[], first: string, focusSearch?: number, onTab?: (id: string) => void }) {
  const [tab, setTab] = useState(first);
  return <FlatPanel mode="docked" open onClose={() => {}} label="Panel" searchLabel="Search the board" tabs={tabs} tab={tab}
    onTabChange={(id: string) => { onTab(id); setTab(id); }} width={DEFAULT_PANEL_WIDTH} maxWidth={400} onWidthChange={() => {}} focusSearch={focusSearch} />;
}
const row = () => document.querySelector<HTMLElement>('[data-flat-panel-head]')!;
const searchIcon = () => screen.queryByRole('button', { name: 'Search the board' });
const box = () => screen.queryByRole('textbox', { name: 'Search the board' }) as HTMLInputElement | null;
const tabNames = () => screen.getAllByRole('tab').map(tab => tab.textContent!.replace(/^(\D+?)\1/, '$1'));

// The tabs are pills, as Figma's right panel draws them: the open one on the accent's subtle fill, its name the
// foreground's at medium weight, the others muted on no fill; the head one row, its rule under it: the tabs at its
// left, the search's icon at its right end, and no ⋯.
it('draws its tabs as pills, the open one filled, foreground and medium, the others muted, the search an icon at the row\'s right end', () => {
  render(<Panel tabs={[{ id: 'parts', label: 'Parts', content: <p>Parts</p> }, { id: 'nets', label: 'Nets', content: <p>Nets</p> }]} first="nets" />);
  const tabs = screen.getAllByRole('tab');
  expect(tabs.map(tab => [tab.getAttribute('aria-selected'), tab.classList.contains('bg-accent'), tab.classList.contains('text-foreground'),
    tab.classList.contains('text-muted-foreground'), Boolean(tab.querySelector('[data-flat-panel-tab-name].font-medium')), tab.classList.contains('h-control'), tab.classList.contains('px-1.5')]))
    .toEqual([['false', false, false, true, false, true, true], ['true', true, true, false, true, true, true]]);
  // 8px over and under the row; at its sides the inset (`--panel-inset`) less what its first and last boxes hang out by
  // (a pill's 6px, an icon button's: its 14px glyph centred in the control, 7px on a desktop), so a tab's name and the search's icon stand on the inset.
  expect([row().style.paddingTop, row().style.paddingBottom, row().style.paddingLeft, row().style.paddingRight])
    .toEqual(['8px', '8px', 'calc(var(--panel-inset) - 6px)', 'calc(var(--panel-inset) - calc((var(--cad-control) - 14px) / 2))']);
  expect([row().classList.contains('border-border'), row().hasAttribute('data-rule')]).toEqual([true, true]);
  // The row: the tab row (its tablist taking the room), then the search's icon, last; no ⋯, no search box.
  const line = row().firstElementChild as HTMLElement;
  expect([...line.children].map(child => child.getAttribute('data-flat-panel-tab-row') !== null ? 'tabs' : child.getAttribute('aria-label'))).toEqual(['tabs', 'Search the board']);
  expect([document.querySelector('[data-flat-panel-more]'), box(), document.querySelector('[data-flat-panel-body] [data-flat-panel-search]')]).toEqual([null, null, null]);
  expect(row().querySelector('[data-flat-panel-tab-row]')!.classList.contains('flex-1')).toBe(true);
  expect(document.querySelector('aside[data-flat-panel]')!.getAttribute('style')).toMatch(/width: 216px/);
});

// One tab is a plain title in the tab's place: no pill, no fill, on the tabs' 32px row with 8px over it, and no rule and
// no gap under it (nothing to separate); several tabs add the rule and 8px under. The search's icon at the row's right end.
it('draws a single tab as a plain title on the tabs\' row with no rule under it, the search an icon at the right, and several as pills over a rule', () => {
  render(<Panel tabs={[{ id: 'model', label: 'Model', content: <p>tree</p> }]} first="model" />);
  const title = row().querySelector<HTMLElement>('[data-flat-panel-heading]')!;
  expect([screen.queryAllByRole('tab').length, screen.queryByRole('tablist'), title.textContent]).toEqual([0, null, 'Model']);
  // Its name on the inset, as a tab's is: the title pads as a pill does (6px), the row the inset less that.
  expect([title.classList.contains('font-medium'), title.classList.contains('px-1.5'), title.classList.contains('h-control')]).toEqual([true, true, true]);
  const block = () => [row().classList.contains('border-border'), row().hasAttribute('data-compact'), row().style.height === 'calc(var(--cad-control) + 4px)',
    [row().style.paddingTop, row().style.paddingBottom, row().style.paddingLeft], document.querySelector('[data-flat-panel-body]')!.className];
  const one = block();
  expect(one.slice(0, 4)).toEqual([false, false, true, ['8px', '0px', 'calc(var(--panel-inset) - 6px)']]);
  expect([...row().children].map(child => child.getAttribute('aria-label') ?? child.tagName.toLowerCase())).toEqual(['h2', 'Search the board']);
  expect(document.querySelector('[data-flat-panel-section="model"]')!.getAttribute('aria-labelledby')).toBe(title.id);
  cleanup();
  render(<Panel tabs={[{ id: 'parts', label: 'Parts', content: <p>Parts</p> }, { id: 'nets', label: 'Nets', content: <p>Nets</p> }]} first="parts" />);
  expect([screen.getAllByRole('tab').length, document.querySelector('[data-flat-panel-heading]'), block()]).toEqual([2, null, [true, false, true, ['8px', '8px', 'calc(var(--panel-inset) - 6px)'], one[4]]]);
});

// "/" puts the keyboard in the search once per press: the panel closed and opened again, or mounted
// again, leaves the focus where it is, so the next V, M or P is a tool's key and not typed in the search.
it('focuses its search once for each press of /, never again when it reopens or remounts', () => {
  const panel = (open: boolean, focusSearch: number, key = 'a') => <FlatPanel key={key} mode="docked" open={open} onClose={() => {}} label="Panel" searchLabel="Search"
    tabs={[{ id: 'parts', label: 'Parts', content: <p>Parts</p> }]} tab="parts" onTabChange={() => {}} width={216} maxWidth={400}
    onWidthChange={() => {}} focusSearch={focusSearch} />;
  const { rerender } = render(panel(true, 0));
  const search = () => document.querySelector('[data-flat-panel-search] input');
  rerender(panel(true, 1));
  expect(document.activeElement).toBe(search());
  act(() => { (document.activeElement as HTMLElement).blur(); });
  rerender(panel(false, 1));
  rerender(panel(true, 1));
  expect(document.activeElement).toBe(document.body);
  rerender(panel(true, 1, 'b'));
  expect(document.activeElement).toBe(document.body);
  rerender(panel(true, 2, 'b'));
  expect(document.activeElement).toBe(search());
});

// A tab's hits as a tree draws them: its rows filtered by the panel's query (its count told), a press on one a pick,
// and the arrows walking them while the panel hands it the keys (`keyed`), as `useTreeSearch` does: an arrow past its
// end answers false, Home and End put the cursor on its first and last hit.
function Walk({ items, onPick = () => {} }: { items: string[], onPick?: (item: string) => void }) {
  const panel = useFlatPanel()!;
  const query = panel.query.trim().toLowerCase();
  const found = query ? items.filter(item => item.toLowerCase().includes(query)) : items;
  useFlatPanelMatches(query ? found.length : null);
  const [cursor, setCursor] = useState(0);
  useEffect(() => setCursor(0), [query]);
  const keys = useRef<(event: { key: string }) => boolean>(() => false);
  keys.current = event => {
    if (event.key === 'Home' || event.key === 'End') { setCursor(event.key === 'Home' ? 0 : found.length - 1); return true; }
    const next = cursor + ({ ArrowDown: 1, ArrowUp: -1 } as Record<string, number>)[event.key];
    if (Number.isNaN(next) || next < 0 || next >= found.length) return false;
    setCursor(next);
    return true;
  };
  useEffect(() => panel.registerKeys((event: { key: string }) => keys.current(event)), [panel.registerKeys]);
  return <ul data-query={query}>{found.map((item, at) => <li key={item} data-cursor={panel.keyed !== false && query && at === cursor ? '' : undefined}>
    <button type="button" onClick={() => onPick(item)}>{item}</button></li>)}</ul>;
}
const section = (id: string) => document.querySelector<HTMLElement>(`[data-flat-panel-section="${id}"]`)!;
const shownSections = () => [...document.querySelectorAll<HTMLElement>('[data-flat-panel-section]')].filter(node => !node.hidden).map(node => node.getAttribute('data-flat-panel-section'));
const cursorAt = () => [...document.querySelectorAll('[data-cursor]')].map(node => node.textContent);
const headBox = () => ({ compact: row().hasAttribute('data-compact'), rule: row().classList.contains('border-border'), height: row().style.height,
  padding: [row().style.paddingTop, row().style.paddingBottom, row().style.paddingLeft, row().style.paddingRight] });

// The search's icon (or /) makes the head's row the search box: the same row, its padding, height and rule as they
// were, no tabs; an empty box changes nothing in the body. A query shows results alone: where several tabs are
// searched, ONE list, a group per tab that finds something, in the tabs' order, under its name and count; the arrows
// walk the groups in order; a press on a hit is its pick. Nothing found, one line. Closed, the tab that was open.
it('turns the head\'s row into the search box, results grouped by tab across the tree-like tabs, the arrows walking them in order; closed, the tab that was open', () => {
  const onTab = vi.fn(), onPick = vi.fn();
  const tabs = [{ id: 'parts', label: 'Parts', content: <Walk items={['R1', 'R2', 'C1']} onPick={onPick} /> }, { id: 'nets', label: 'Nets', content: <Walk items={['GND', 'R_NET']} onPick={onPick} /> },
    { id: 'layers', label: 'Layers', content: <Walk items={['B.Cu', 'F.Cu']} /> }, { id: 'notes', label: 'Notes', search: false, content: <Walk items={['R notes']} /> }];
  render(<Panel tabs={tabs} first="notes" onTab={onTab} />);
  const head = headBox();
  fireEvent.click(searchIcon()!);
  // One row: the box, the X in the icon's place; no tabs; the row's box as it was; the body as it was (Notes).
  expect([document.activeElement === box(), screen.queryByRole('tablist'), screen.getByRole('button', { name: 'Close search' }) !== null, headBox(), shownSections()])
    .toEqual([true, null, true, head, ['notes']]);
  fireEvent.change(box()!, { target: { value: 'r' } });
  // Parts 2 and Nets 1, each under its name and count; the Layers find none (no group); Notes is not searched.
  expect([shownSections(), [...document.querySelectorAll('[data-flat-panel-group-heading]')].map(heading => heading.textContent)])
    .toEqual([['parts', 'nets'], ['Parts2', 'Nets1']]);
  expect([section('notes').querySelector('ul')!.getAttribute('data-query'), section('parts').getAttribute('role')]).toEqual(['', null]);
  // The arrows: Parts' hits, then on past their end into the Nets', and back up into the Parts' last.
  expect(cursorAt()).toEqual(['R1']);
  fireEvent.keyDown(box()!, { key: 'ArrowDown' });
  fireEvent.keyDown(box()!, { key: 'ArrowDown' });
  expect(cursorAt()).toEqual(['R_NET']);
  fireEvent.keyDown(box()!, { key: 'ArrowUp' });
  expect(cursorAt()).toEqual(['R2']);
  // A hit is its tab's: a press picks it, no tab chosen for it.
  fireEvent.click(within(section('nets')).getByRole('button', { name: 'R_NET' }));
  expect([onPick.mock.calls, onTab.mock.calls]).toEqual([[['R_NET']], []]);
  // Nothing found anywhere: one line.
  fireEvent.change(box()!, { target: { value: 'zzz' } });
  expect([shownSections(), document.querySelectorAll('[data-flat-panel-empty]').length]).toEqual([[], 1]);
  // Escape closes it: the tabs again, on Notes, as before; nothing chose a tab meanwhile.
  fireEvent.keyDown(box()!, { key: 'Escape' });
  expect([box(), screen.getByRole('tab', { selected: true }).querySelector('[data-flat-panel-tab-name]')!.textContent, shownSections(), headBox(), onTab.mock.calls]).toEqual([null, 'Notes', ['notes'], head, []]);
});

// One tree-like tab (a model's Model beside its Joints): a query shows that tree's hits, whatever tab was open, and
// clearing it shows that tab again; a single tab's title row becomes the box as it is, the head's one block.
it('searches the one tree from any tab and gives the open tab back as the query clears; a lone title\'s row is the box\'s, unchanged', () => {
  const onTab = vi.fn();
  render(<Panel tabs={[{ id: 'tree', label: 'Model', content: <Walk items={['base', 'arm']} /> }, { id: 'joints', label: 'Joints', search: false, content: <p>pose</p> }]}
    first="joints" onTab={onTab} />);
  fireEvent.click(searchIcon()!);
  expect(shownSections()).toEqual(['joints']);
  fireEvent.change(box()!, { target: { value: 'ar' } });
  expect([shownSections(), section('tree').querySelectorAll('li').length, document.querySelector('[data-flat-panel-group-heading]')]).toEqual([['tree'], 1, null]);
  fireEvent.change(box()!, { target: { value: '' } });
  expect(shownSections()).toEqual(['joints']);
  fireEvent.click(screen.getByRole('button', { name: 'Close search' }));
  expect([box(), screen.getByRole('tab', { selected: true }).querySelector('[data-flat-panel-tab-name]')!.textContent, onTab.mock.calls]).toEqual([null, 'Joints', []]);
  cleanup();
  render(<Panel tabs={[{ id: 'layers', label: 'Layers', content: <Walk items={['CUT', 'BEND']} /> }]} first="layers" />);
  const title = headBox();
  fireEvent.click(searchIcon()!);
  expect([title.compact, title.rule, title.height, headBox(), row().querySelector('[data-flat-panel-heading]')]).toEqual([false, false, 'calc(var(--cad-control) + 4px)', title, null]);
});

// Where no tab is searchable (Parameters, Joints and Animation alone), there is no search icon, and / opens nothing.
it('has no search icon where no tab is searchable', () => {
  render(<Panel tabs={[{ id: 'parameters', label: 'Params', search: false, content: <p>p</p> }, { id: 'animation', label: 'Animation', search: false, content: <p>a</p> }]}
    first="parameters" focusSearch={0} />);
  expect([searchIcon(), document.querySelector('[data-flat-panel-search-open]')]).toEqual([null, null]);
});

// Where the tabs do not all fit, the row scrolls: an edge fades only while there are tabs past it, and a tab chosen is
// scrolled whole into view, clear of the fades, moving as little as it can.
it('fades an edge only while there are tabs past it, and scrolls a tab whole into view clear of the fades', () => {
  expect(TAB_FADE_PX).toBe(24);
  expect(tabStripFades({ scrollLeft: 0, scrollWidth: 200, clientWidth: 200 })).toEqual({ start: false, end: false });
  expect(tabStripFades({ scrollLeft: 0, scrollWidth: 260, clientWidth: 160 })).toEqual({ start: false, end: true });
  expect(tabStripFades({ scrollLeft: 50, scrollWidth: 260, clientWidth: 160 })).toEqual({ start: true, end: true });
  expect(tabStripFades({ scrollLeft: 100, scrollWidth: 260, clientWidth: 160 })).toEqual({ start: true, end: false });
  // A zoomed page's fractional scroll at an end is that end.
  expect(tabStripFades({ scrollLeft: 99.6, scrollWidth: 260, clientWidth: 160 })).toEqual({ start: true, end: false });
  const strip = { scrollWidth: 260, clientWidth: 160 };
  // In view and clear of the fades: nothing moves.
  expect(revealTab({ ...strip, left: 60, right: 100, scrollLeft: 20 })).toBe(20);
  // Past the right edge: scrolled so its right end stands the fade's width in.
  expect(revealTab({ ...strip, left: 180, right: 230, scrollLeft: 0 })).toBe(230 + 24 - 160);
  // Past the left edge: its left end the fade's width in.
  expect(revealTab({ ...strip, left: 60, right: 100, scrollLeft: 80 })).toBe(36);
  // The first and last tabs go to the strip's ends, where there is no fade.
  expect([revealTab({ ...strip, left: 2, right: 50, scrollLeft: 100 }), revealTab({ ...strip, left: 200, right: 258, scrollLeft: 0 })]).toEqual([0, 100]);
});

// Every tab is in the row, in order, none in a menu; the row (a scroller with no bar) takes the room before the
// search's icon. Scrolled, its edges say where there is more, and a mouse's wheel scrolls it sideways.
it('keeps every tab in one row that scrolls sideways under a fade, with no ⋯, its wheel scrolling it', () => {
  const tabs = [['tree', 'Model'], ['parameters', 'Params'], ['position', 'Joints'], ['animation', 'Animation']]
    .map(([id, label]) => ({ id, label, search: id === 'tree', content: <p>{label}</p> }));
  render(<Panel tabs={tabs} first="tree" />);
  expect(tabNames()).toEqual(['Model', 'Params', 'Joints', 'Animation']);
  expect([document.querySelector('[data-flat-panel-more]'), screen.queryByRole('button', { name: /more/i }), screen.queryByRole('menu')]).toEqual([null, null, null]);
  const strip = row().querySelector<HTMLElement>('[data-flat-panel-tab-row]')!;
  const line = strip.parentElement!;
  expect([...line.children].map(child => (child === strip ? 'tabs' : child.getAttribute('aria-label')))).toEqual(['tabs', 'Search the board']);
  expect(strip.getAttribute('data-slot')).toBe('scroll-area');
  const viewport = strip.querySelector<HTMLElement>('[data-slot="scroll-area-viewport"]')!;
  expect(viewport.contains(screen.getByRole('tablist'))).toBe(true);
  // 260px of tabs in 160px: the scroller's measures as a browser gives them.
  let left = 0;
  Object.defineProperties(viewport, {
    scrollWidth: { configurable: true, get: () => 260 }, clientWidth: { configurable: true, get: () => 160 },
    scrollLeft: { configurable: true, get: () => left, set: value => { left = value; } },
  });
  const fades = () => [strip.hasAttribute('data-fade-start'), strip.hasAttribute('data-fade-end'), viewport.style.maskImage];
  fireEvent.scroll(viewport);
  expect(fades()).toEqual([false, true, 'linear-gradient(to right, rgb(0, 0, 0), rgb(0, 0, 0) calc(100% - 24px), transparent)']);
  // A wheel's turn down scrolls it right, and is the strip's (the page does not scroll for it).
  const wheel = new WheelEvent('wheel', { deltaY: 40, bubbles: true, cancelable: true });
  viewport.dispatchEvent(wheel);
  expect([left, wheel.defaultPrevented]).toEqual([40, true]);
  fireEvent.scroll(viewport);
  expect(fades()).toEqual([true, true, 'linear-gradient(to right, transparent, rgb(0, 0, 0) 24px, rgb(0, 0, 0) calc(100% - 24px), transparent)']);
  // Past the end it stops there; at the end a further turn is not the strip's.
  viewport.dispatchEvent(new WheelEvent('wheel', { deltaY: 400, bubbles: true, cancelable: true }));
  const spent = new WheelEvent('wheel', { deltaY: 40, bubbles: true, cancelable: true });
  viewport.dispatchEvent(spent);
  expect([left, spent.defaultPrevented]).toEqual([100, false]);
  fireEvent.scroll(viewport);
  expect(fades()).toEqual([true, false, 'linear-gradient(to right, transparent, rgb(0, 0, 0) 24px, rgb(0, 0, 0))']);
  // A sideways swipe (a trackpad's) is the browser's own.
  const swipe = new WheelEvent('wheel', { deltaX: -30, deltaY: 2, bubbles: true, cancelable: true });
  viewport.dispatchEvent(swipe);
  expect([left, swipe.defaultPrevented]).toEqual([100, false]);
});

// A tab whose state is off its default carries a dot on its name, from the state its Reset is on by
// (`FlatPanelChanged`), its name saying ", changed": every tab is in the row, so every dot is.
it('marks a changed tab with a dot and ", changed" on its name in the row', () => {
  function Changing({ on }: { on: boolean }) { return <><button type="button" disabled={!on}>Reset</button><FlatPanelChanged on={on} /></>; }
  const tabs = (params: boolean, motion: boolean) => [{ id: 'tree', label: 'Model', content: <p>tree</p> },
    { id: 'parameters', label: 'Params', search: false, content: <Changing on={params} /> }, { id: 'animation', label: 'Animation', search: false, content: <Changing on={motion} /> }];
  const view = (params: boolean, motion: boolean) => <FlatPanel mode="docked" open onClose={() => {}} label="Panel" searchLabel="Search the board" tabs={tabs(params, motion)}
    tab="tree" onTabChange={() => {}} width={DEFAULT_PANEL_WIDTH} maxWidth={400} onWidthChange={() => {}} focusSearch={0} />;
  const { rerender } = render(view(false, false));
  expect([screen.getAllByRole('tab').map(tab => tab.getAttribute('data-flat-panel-tab')), document.querySelector('[data-tool-changed]')]).toEqual([['tree', 'parameters', 'animation'], null]);
  rerender(view(true, false));
  const params = screen.getByRole('tab', { name: 'Params, changed' });
  expect([params.hasAttribute('data-changed'), Boolean(params.querySelector('[data-tool-changed]'))]).toEqual([true, true]);
  rerender(view(false, true));
  const motion = screen.getByRole('tab', { name: 'Animation, changed' });
  expect([screen.queryByRole('tab', { name: 'Params, changed' }), Boolean(motion.querySelector('[data-tool-changed]'))]).toEqual([null, true]);
});

// The panel's foot (`file-viewer/PanelFoot.jsx`): the app's links and Settings, the one the home's sidebar ends in,
// under the panel's one scroller in every form, where the file viewer hands Settings and the links (a host with a home).
it("ends in the panel's foot where the host has a home, pinned, peeking or a phone's page: under its scroller and a full-width rule, a tab's sticky actions row in the scroller directly over it; none without", async () => {
  const menu = { links: viewerLinks({ version: '0.7.4' }), colorScheme: { preference: 'system', onPreferenceChange() {} }, platform: 'darwin' };
  const tabs = [{ id: 'parameters', label: 'Params', search: false, content: <><p>arm_length</p><PanelActions><button type="button">Reset</button></PanelActions></> },
    { id: 'tree', label: 'Model', content: <p>tree</p> }];
  const panel = (extra: object) => <FlatPanel mode="docked" open onClose={() => {}} label="Panel" searchLabel="Search" tabs={tabs} tab="parameters" onTabChange={() => {}}
    width={DEFAULT_PANEL_WIDTH} maxWidth={400} onWidthChange={() => {}} focusSearch={0} {...extra} />;
  const foot = () => document.querySelector<HTMLElement>('aside[data-flat-panel] [data-app-foot]');
  const view = render(<AppMenuContext.Provider value={menu as any}>{panel({})}</AppMenuContext.Provider>);
  const placed = () => {
    const aside = document.querySelector<HTMLElement>('aside[data-flat-panel]')!;
    const scroller = aside.querySelector<HTMLElement>('[data-flat-panel-scroller]')!, sticky = aside.querySelector<HTMLElement>('[data-panel-foot]')!;
    return {
      // After the one scroller, never in it; its rule the panel's full width (it pads itself, under no padded parent).
      after: foot()!.previousElementSibling?.getAttribute('data-slot'), scrolled: scroller.contains(foot()!), ruled: foot()!.className.split(' ').includes('border-t'),
      padded: foot()!.parentElement!.className.includes('px-'),
      // The tab's own actions stay in the scroller, sticky at its bottom edge, the body's last thing (no padding under them).
      sticky: [scroller.contains(sticky), sticky.className.includes('sticky bottom-0'), aside.querySelector('[data-flat-panel-body]')!.className.includes('[&:has(>section:not([hidden])_[data-panel-foot])]:pb-0')],
      links: [...foot()!.querySelectorAll('[data-app-foot-links] a')].map(link => link.getAttribute('aria-label')),
      cog: within(foot()!).getByRole('button', { name: 'Settings' }).getAttribute('aria-haspopup'),
    };
  };
  const whole = { after: 'scroll-area', scrolled: false, ruled: true, padded: false, sticky: [true, true, true], links: ['GitHub', 'Discord', 'Send feedback'], cog: 'dialog' };
  expect(placed()).toEqual(whole);
  // Docked, it is the panel's last block before its grip; in a peek, inside the card's clipped content, with no grip.
  expect(foot()!.nextElementSibling?.hasAttribute('data-panel-grip')).toBe(true);
  view.rerender(<AppMenuContext.Provider value={menu as any}>{panel({ peek: true })}</AppMenuContext.Provider>);
  expect([placed(), foot()!.parentElement!.style.clipPath !== '', document.querySelector('[data-panel-grip]')]).toEqual([whole, true, null]);
  // A phone's page: the same foot at the sheet's bottom.
  view.rerender(<AppMenuContext.Provider value={menu as any}>{panel({ mode: 'page' })}</AppMenuContext.Provider>);
  expect([placed(), document.querySelector('aside[data-flat-panel]')!.getAttribute('data-panel-surface')]).toEqual([whole, 'page']);
  // Its cog opens Settings: the person's settings and the version; the links are the foot's, not About's.
  await act(async () => { fireEvent.click(within(foot()!).getByRole('button', { name: 'Settings' })); });
  const settings = await screen.findByRole('dialog', { name: 'Settings' });
  await act(async () => { fireEvent.click(within(settings).getByRole('tab', { name: 'About' })); });
  expect([...settings.querySelectorAll('[data-setting]')].map(row => [row.getAttribute('data-setting'), row.firstElementChild!.lastElementChild!.textContent]))
    .toEqual([['version', 'v0.7.4']]);
  cleanup();
  // A host with no home hands no menu (its logo opens Settings), and a panel outside a file viewer has none: no foot.
  render(panel({}));
  expect([foot(), document.querySelector('[data-panel-foot]') !== null]).toEqual([null, true]);
});
