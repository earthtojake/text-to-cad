import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { createServer } from 'node:http';
import { build } from 'esbuild';
import { chromium } from 'playwright';

// Marking up a screenshot draws into a real canvas, which jsdom has none of: the marks and the crop are flattened into
// the picture sent, read back here pixel by pixel in a browser, with a mouse's drag and the keyboard's way alike.
test('a box drawn and a crop made are in the picture Done hands back', async t => {
  const { outputFiles } = await build({ stdin: {
    resolveDir: fileURLToPath(new URL('.', import.meta.url)), loader: 'jsx', contents: `
import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Dialog, DialogContent } from '../../dist/primitives/dialog.js';
import { ScreenshotEditor, flattenScreenshot, INK } from '../../dist/feedback/ScreenshotEditor.js';
// A white picture, 400 by 200, and what Done hands back, read as its size and a few pixels.
async function white() {
  const canvas = document.createElement('canvas'); canvas.width = 400; canvas.height = 200;
  const context = canvas.getContext('2d'); context.fillStyle = '#ffffff'; context.fillRect(0, 0, 400, 200);
  return await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
}
async function read(blob, points) {
  const bitmap = await createImageBitmap(blob);
  const canvas = document.createElement('canvas'); canvas.width = bitmap.width; canvas.height = bitmap.height;
  const context = canvas.getContext('2d'); context.drawImage(bitmap, 0, 0);
  const all = context.getImageData(0, 0, bitmap.width, bitmap.height).data;
  let reds = 0;
  for (let at = 0; at < all.length; at += 4) if (all[at] > 200 && all[at + 1] < 120 && all[at + 2] < 120) reds += 1;
  return { size: [bitmap.width, bitmap.height], reds, pixels: points.map(([x, y]) => Array.from(context.getImageData(x, y, 1, 1).data.slice(0, 3)).join(',')) };
}
window.flatten = async (drawing, points) => {
  const image = await createImageBitmap(await white());
  return read(await flattenScreenshot(image, 400, 200, drawing), points);
};
window.ink = INK;
function App({ image }) {
  const [out, setOut] = useState(null);
  return <Dialog open><DialogContent>
    {out ? <output>{out}</output> : <ScreenshotEditor image={image} onCancel={() => setOut('cancelled')}
      onDone={async blob => { window.done = blob; setOut('done'); }} />}
  </DialogContent></Dialog>;
}
window.read = read;
white().then(image => createRoot(document.getElementById('root')).render(<App image={image} />));
` }, bundle: true, write: false, format: 'esm', platform: 'browser', jsx: 'automatic' });
  const server = createServer((request, response) => {
    if (request.url === '/app.js') { response.setHeader('content-type', 'text/javascript'); response.end(outputFiles[0].contents); }
    else { response.setHeader('content-type', 'text/html'); response.end('<!doctype html><div id="root"></div><script type="module" src="/app.js"></script>'); }
  });
  let browser;
  t.after(async () => { await browser?.close(); await new Promise(resolve => server.close(resolve)); });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 900, height: 800 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`http://127.0.0.1:${server.address().port}`);
  const red = (await page.evaluate(() => window.ink)).match(/[0-9a-f]{2}/giu).map(hex => parseInt(hex, 16)).join(',');

  // Flattened: a box's edge is the ink, its inside and the rest the picture; a crop is the picture's size and corner.
  const boxed = await page.evaluate(() => window.flatten({ marks: [{ kind: 'box', rect: { x: 100, y: 50, width: 200, height: 100 } }], crop: null }, [[100, 100], [200, 100], [10, 10]]));
  assert.deepEqual({ ...boxed, reds: boxed.reds > 0 }, { size: [400, 200], reds: true, pixels: [red, '255,255,255', '255,255,255'] });
  const cropped = await page.evaluate(() => window.flatten({ marks: [{ kind: 'pen', points: [[60, 60], [140, 60]] }], crop: { x: 50, y: 50, width: 100, height: 40 } }, [[50, 10], [5, 30]]));
  assert.deepEqual({ ...cropped, reds: cropped.reds > 0 }, { size: [100, 40], reds: true, pixels: [red, '255,255,255'] });

  // The editor: a box dragged with the mouse, then Done; the picture it hands back has the box in it.
  const canvas = page.locator('[data-editor-canvas]');
  await canvas.waitFor();
  const box = await canvas.boundingBox();
  await page.mouse.move(box.x + box.width * 0.25, box.y + box.height * 0.25);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.75, box.y + box.height * 0.75, { steps: 4 });
  await page.mouse.up();
  assert.equal(await page.getByRole('button', { name: 'Undo' }).isEnabled(), true);
  await page.getByRole('button', { name: 'Done' }).click();
  await page.locator('output').waitFor();
  // Its edge in ink, near a quarter in from each side (where the mouse went down), its middle the picture's.
  const drawn = await page.evaluate(() => window.read(window.done, [[200, 100]]));
  assert.deepEqual({ ...drawn, reds: drawn.reds > 200 }, { size: [400, 200], reds: true, pixels: ['255,255,255'] }, 'the box, flattened into the picture');
  assert.deepEqual(errors, []);
});

test('from the keyboard: Crop and Enter crop to the middle, an arrow moves the crop, Undo takes a step back', async t => {
  // The same page, built again: each test its own.
  const { outputFiles } = await build({ stdin: {
    resolveDir: fileURLToPath(new URL('.', import.meta.url)), loader: 'jsx', contents: `
import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Dialog, DialogContent } from '../../dist/primitives/dialog.js';
import { ScreenshotEditor } from '../../dist/feedback/ScreenshotEditor.js';
const canvas = document.createElement('canvas'); canvas.width = 400; canvas.height = 200;
const context = canvas.getContext('2d'); context.fillStyle = '#ffffff'; context.fillRect(0, 0, 400, 200);
function App({ image }) {
  const [out, setOut] = useState(null);
  return <Dialog open><DialogContent>{out ? <output>{out}</output>
    : <ScreenshotEditor image={image} onCancel={() => setOut('cancelled')} onDone={async blob => { const bitmap = await createImageBitmap(blob); setOut(bitmap.width + 'x' + bitmap.height); }} />}
  </DialogContent></Dialog>;
}
canvas.toBlob(image => createRoot(document.getElementById('root')).render(<App image={image} />), 'image/png');
` }, bundle: true, write: false, format: 'esm', platform: 'browser', jsx: 'automatic' });
  const server = createServer((request, response) => {
    if (request.url === '/app.js') { response.setHeader('content-type', 'text/javascript'); response.end(outputFiles[0].contents); }
    else { response.setHeader('content-type', 'text/html'); response.end('<!doctype html><div id="root"></div><script type="module" src="/app.js"></script>'); }
  });
  let browser;
  t.after(async () => { await browser?.close(); await new Promise(resolve => server.close(resolve)); });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 900, height: 800 } });
  await page.goto(`http://127.0.0.1:${server.address().port}`);
  await page.locator('[data-editor-canvas]').waitFor();
  await page.getByRole('button', { name: 'Crop' }).click();
  await page.locator('[data-editor-canvas]').focus();
  await page.keyboard.press('Enter');
  await page.keyboard.press('Shift+ArrowLeft');
  await page.keyboard.press('ControlOrMeta+z');
  await page.getByRole('button', { name: 'Done' }).click();
  // 80% of each side, the shrink undone.
  assert.equal(await page.locator('output').textContent(), '320x160');
});
