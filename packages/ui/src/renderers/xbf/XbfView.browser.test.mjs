import assert from 'node:assert/strict';
import { test } from 'node:test';
import { serveXbfHarness } from '../harness/xbfScenario.mjs';

// An engine document reopens as it was left, as a STEP did: the Model tree's open rows, the parts
// hidden and the node isolated come back when the view is mounted again over the same tab's record
// (a reload), over core's bracket (a plate and two pegs, one prototype: the pegs fold into one row).
// And what is picked in it reaches the agent as a STEP's did, and Export is handed the document.

test('an engine document reopens with its tree as it was left, and its selection reaches the agent', async (t) => {
  const harness = await serveXbfHarness(t);
  const { page, pane, errors } = await harness.open();
  const loaded = () => page.waitForFunction(() => {
    try { return window.cadHarness.a.controller?.readState().loading === false; } catch { return false; }
  });
  // Every control of the tree's rows, by name: a row's disclosure says whether it is open, its eye
  // whether it is hidden, its Isolate whether it is isolated.
  const rows = () => pane.locator('[aria-label="Modeling tree"] button[aria-label]').evaluateAll(buttons => buttons.map(button => button.getAttribute('aria-label')));
  await loaded();
  // The Model is the view's panel's first tab (its only one, with no tab row, where nothing has a Position), the panel
  // opened from its pill (the 800px view starts it collapsed).
  const openTree = async () => {
    await pane.locator('[data-navbar-panel="left"]').first().waitFor();
    if (await pane.locator('[data-navbar-panel="left"][aria-expanded="false"]').count()) await pane.getByRole('button', { name: 'Show panel', exact: true }).click();
    const tab = pane.locator('[data-flat-panel]').getByRole('tab', { name: 'Model', exact: true });
    if (await tab.count()) await tab.click();
  };
  await openTree();
  await pane.getByRole('button', { name: 'Expand peg (2)', exact: true }).click();
  await pane.getByRole('button', { name: 'Hide plate', exact: true }).click();
  await pane.getByRole('button', { name: 'Isolate peg', exact: true }).first().click();
  const left = await rows();
  for (const control of ['Collapse peg (2)', 'Reveal plate', 'Exit isolate peg']) assert.ok(left.includes(control), `${control} in ${left}`);

  // The view goes and comes back over the same record: the tree is as it was left. It has gone before
  // it comes back: a busy React can take the two calls in one render, and a view that never went keeps
  // its panel as it was.
  await page.evaluate(() => window.cadHarness.mounted(false));
  await pane.locator('[data-flat-panel]').waitFor({ state: 'detached' });
  await page.evaluate(() => window.cadHarness.mounted(true));
  await loaded();
  await openTree();
  await pane.getByRole('button', { name: 'Collapse peg (2)', exact: true }).waitFor();
  assert.deepEqual(await rows(), left);

  // What is selected is what an agent reads of the view (`cad_view`), and what a capture sent to the
  // chat names: the part's reference, as Copy Prompt copies it.
  const published = await page.evaluate(() => window.cadHarness.exportViews.length);
  await pane.getByRole('button', { name: 'Select peg', exact: true }).first().click();
  await page.waitForFunction(() => window.cadHarness.a.controller.readState().selection.length === 1);
  const selection = await page.evaluate(() => window.cadHarness.a.controller.readState().selection);
  assert.deepEqual(selection.map(reference => [reference.resource.path, reference.target.selectors]), [['/models/bracket.xbf', ['bracket/peg.1']]]);
  await page.evaluate(() => window.cadHarness.capture());
  await page.waitForFunction(() => window.cadHarness.captures.length === 1);
  assert.deepEqual(await page.evaluate(() => window.cadHarness.captures[0].references), selection);

  // The view hands Export the displayed document and revision, the menu's whole source: nothing of
  // the selection or the pose, so picking a part publishes nothing new (`ExportControls`).
  // An external reference command follows the same path as a browser CAD link.
  // A hidden part is revealed and the isolation is left, rather than selecting a hidden object.
  const selectReference = async (ref) => {
    await page.evaluate(ref => window.cadHarness.selectReference(ref), ref);
    await page.waitForFunction(() => !window.cadHarness.a.commands.getSnapshot().selectReference);
  };
  const picked = () => page.evaluate(() => window.cadHarness.a.controller.readState().selection.flatMap(reference => reference.target.selectors));
  await selectReference('plate');
  await page.waitForFunction(() => window.cadHarness.a.controller.readState().selection.some(reference => reference.target.selectors.includes('plate')));
  assert.deepEqual(await picked(), ['plate']);
  await pane.getByRole('button', { name: 'Hide plate', exact: true }).waitFor();
  await selectReference('bracket/peg.2');
  await page.waitForFunction(() => window.cadHarness.a.controller.readState().selection.some(reference => reference.target.selectors.includes('bracket/peg.2')));
  assert.deepEqual(await picked(), ['bracket/peg.2']);
  await selectReference('peg');
  assert.deepEqual(await picked(), ['bracket/peg.2'], 'an ambiguous reference never selects another part');
  await selectReference('removed-part');
  assert.deepEqual(await picked(), ['bracket/peg.2'], 'a missing reference never changes the selection');
  const views = await page.evaluate(() => window.cadHarness.exportViews);
  assert.equal(views.length, published, 'a selection is not an export source');
  const shown = views.at(-1);
  assert.ok(shown, 'the view handed Export no document');
  assert.deepEqual(Object.keys(shown).sort(), ['doc', 'file', 'name', 'planar', 'revision']);
  assert.ok(shown.doc && shown.revision, JSON.stringify(shown));
  // A bracket is a solid: the scene it draws is not flat, so its menu has no DXF.
  assert.deepEqual([shown.file, shown.name, shown.planar], ['/models/bracket.xbf', 'bracket.xbf', false]);
  assert.deepEqual(errors, []);
});

// While the file loads, a structure tab with no row shows the panel's placeholder rows, its tabpanel busy.
const loadingRows = scope => scope.locator('aside[data-flat-panel] [role="tabpanel"][aria-busy="true"] [data-tree-row-placeholder]');

// Every file has its panel from the first frame: a STEP's Model tab is there while its structure is on its way, its
// rows once it is in — an assembly's, a part file's one — and the panel open then as it is once the file is in.
test('an engine document (a STEP\'s renderer) has its Model tab from the first frame, open as it stays once the file is in: an assembly\'s rows, a part\'s one', async (t) => {
  const harness = await serveXbfHarness(t);
  // Wide enough that the panel starts open (640px of the view stay clear beside it).
  for (const [part, rows] of [[false, ['plate', 'peg (2)']], [true, ['plate']]]) {
    const { page, pane, errors, release } = await harness.open({ part, hold: true, width: 1000 });
    const panel = pane.locator('aside[data-flat-panel]');
    await panel.locator('[data-flat-panel-heading]').filter({ hasText: 'Model' }).waitFor();
    const toggle = pane.locator('[data-viewer-navbar] [data-navbar-panel]');
    const first = await toggle.getAttribute('aria-expanded');
    const names = () => panel.locator('[aria-label="Modeling tree"] [data-tree-row-name]').allInnerTexts();
    assert.deepEqual([first, await pane.locator('[aria-busy="true"]').count() > 0, await names(), await loadingRows(pane).count()], ['true', true, [], 6],
      'open, the file still loading, its placeholder rows');
    release();
    await page.waitForFunction(() => { try { return window.cadHarness.a.controller?.readState().loading === false; } catch { return false; } });
    assert.deepEqual([await names(), await loadingRows(pane).count()], [rows, 0]);
    assert.equal(await toggle.getAttribute('aria-expanded'), first, 'the panel as it was at the first frame');
    assert.deepEqual(errors, []);
  }
});

// A part picked in an assembly gets a bar just above it (`SelectionActionBar.jsx`): Isolate and Hide. Isolate keeps the
// pick, its button pressed, and a second press leaves isolation; Hide takes the part away. A desktop has no row under
// the strip for it: its panel says what is hidden.
const opened = page => page.waitForFunction(() => {
  try { return window.cadHarness.a.controller?.readState().loading === false; } catch { return false; }
});
const barControls = bar => bar.locator('button, [role=separator]').evaluateAll(elements => elements
  .map(element => (element.getAttribute('role') === 'separator' ? '|' : element.getAttribute('aria-label'))));

test('a part picked in an assembly has a bar over it: Isolate keeps it and toggles, Hide takes it away; a desktop has no row', async (t) => {
  const harness = await serveXbfHarness(t);
  const { page, pane, errors } = await harness.open();
  await opened(page);
  await pane.locator('[data-navbar-panel="left"]').first().waitFor();
  if (await pane.locator('[data-navbar-panel="left"][aria-expanded="false"]').count()) await pane.getByRole('button', { name: 'Show panel', exact: true }).click();
  const bar = pane.getByRole('toolbar', { name: 'Selection actions', exact: true });
  assert.equal(await bar.count(), 0, 'no bar while nothing is picked');
  await pane.getByRole('button', { name: 'Select plate', exact: true }).click();
  await bar.waitFor();
  assert.deepEqual(await barControls(bar), ['Isolate', 'Hide']);
  // Above the part, inside the view, clear of the strip.
  const [placed, canvas, strip] = await Promise.all([bar.boundingBox(), pane.locator('[data-cad-canvas] canvas').first().boundingBox(),
    pane.locator('[data-cad-toolbar="tools"]').first().boundingBox()]);
  assert.ok(placed.y >= strip.y + strip.height && placed.y + placed.height <= canvas.y + canvas.height, JSON.stringify({ placed, canvas, strip }));

  await bar.getByRole('button', { name: 'Isolate', exact: true }).click();
  await bar.getByRole('button', { name: 'Exit isolate', exact: true }).click();
  await bar.getByRole('button', { name: 'Isolate', exact: true }).waitFor();
  await bar.getByRole('button', { name: 'Hide', exact: true }).click();
  await bar.waitFor({ state: 'detached' });
  assert.ok((await pane.locator('[aria-label="Modeling tree"] button[aria-label]').evaluateAll(buttons => buttons.map(button => button.getAttribute('aria-label'))))
    .includes('Reveal plate'), 'the tree says it is hidden');
  assert.equal(await pane.locator('[data-visibility-row]').count(), 0, 'no row under the strip on a desktop');
  assert.deepEqual(errors, []);
});

// On a phone the panel is a sheet over the model, so Select's row under the strip says what is hidden or isolated and
// brings it back: "1 hidden" with Undo (the part back, picked again, its bar with it) and Show all; Exit isolate.
test('on a phone, Select\'s row under the strip says what the bar hid, with Undo, and isolation with its exit', async (t) => {
  const harness = await serveXbfHarness(t);
  const { page, pane, errors } = await harness.open({ width: 390 });
  await opened(page);
  const toggle = pane.locator('[data-navbar-panel="left"]').first();
  const bar = pane.getByRole('toolbar', { name: 'Selection actions', exact: true });
  const row = pane.locator('[data-visibility-row]');
  // Picked from the sheet, which stays open for more picks; shut, the model and its bar are in sight.
  await toggle.click();
  await page.locator('[data-panel-sheet]').getByRole('button', { name: 'Select plate', exact: true }).click();
  await toggle.click();
  await page.locator('[data-panel-sheet]').waitFor({ state: 'detached' });
  await bar.waitFor();
  assert.equal(await row.count(), 0, 'no row while nothing is hidden');

  await bar.getByRole('button', { name: 'Hide', exact: true }).click();
  await bar.waitFor({ state: 'detached' });
  await row.waitFor();
  assert.match(await row.textContent(), /1 hidden/);
  assert.deepEqual(await row.locator('button').evaluateAll(buttons => buttons.map(button => button.textContent)), ['Undo', 'Show all']);
  await row.getByRole('button', { name: 'Undo', exact: true }).click();
  await row.waitFor({ state: 'detached' });
  await bar.waitFor();

  await bar.getByRole('button', { name: 'Isolate', exact: true }).click();
  await row.getByRole('button', { name: 'Exit isolate', exact: true }).click();
  await row.waitFor({ state: 'detached' });
  await bar.getByRole('button', { name: 'Isolate', exact: true }).waitFor();
  assert.deepEqual(errors, []);
});
