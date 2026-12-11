import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { createServer } from 'node:http';
import { build } from 'esbuild';
import { chromium, webkit } from 'playwright';

// A screenshot is made to fit its share of a report in the browser's own encoders, as a computer's and an iPhone's
// engines encode: a PNG over its share as a JPEG, a JPEG over it smaller, the editor's PNG the same way, never refused;
// three of them together within what a report holds.
test('a screenshot fits its share of a report, as a PNG where it can, else a JPEG, else a smaller JPEG; three fit the report', async t => {
  const { outputFiles } = await build({ stdin: {
    resolveDir: fileURLToPath(new URL('.', import.meta.url)), loader: 'js', contents: `
import { remadeScreenshot, screenshotData, SCREENSHOT_SHARE_BYTES, SCREENSHOTS_MAX_BYTES, SCREENSHOT_LONGEST_PX } from '../../dist/feedback/screenshots.js';
import { flattenScreenshot } from '../../dist/feedback/ScreenshotEditor.js';
// A picture of width by height: a gradient with noise of amplitude amp over it (255: noise alone), the same each time.
const picture = (width, height, amp, seed = 1) => {
  const canvas = document.createElement('canvas'); canvas.width = width; canvas.height = height;
  const context = canvas.getContext('2d'), data = context.createImageData(width, height);
  let state = seed; const random = () => (state = (state * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff;
  for (let i = 0, p = 0; i < width * height; i++, p += 4) {
    data.data[p] = ((i % width) / width) * 200 + (random() - 0.5) * amp;
    data.data[p + 1] = (((i / width) | 0) / height) * 200 + (random() - 0.5) * amp;
    data.data[p + 2] = 128 + (random() - 0.5) * amp; data.data[p + 3] = 255;
  }
  context.putImageData(data, 0, 0);
  return canvas;
};
const blob = (canvas, type, quality) => new Promise(resolve => canvas.toBlob(resolve, type, quality));
const said = async (source, shot) => { const bitmap = await createImageBitmap(shot.blob);
  const out = { given: [source.type, source.size], type: shot.type, size: shot.blob.size, width: bitmap.width, height: bitmap.height };
  bitmap.close(); return out; };
window.encode = async () => {
  const gentle = await blob(picture(2560, 1600, 16), 'image/png');
  const noise = await blob(picture(2560, 1600, 255), 'image/png');
  const photo = await blob(picture(4000, 2500, 255, 7), 'image/jpeg', 0.95);
  const small = await blob(picture(400, 300, 255, 3), 'image/png');
  const marked = await flattenScreenshot(picture(2560, 1600, 255, 5), 2560, 1600,
    { marks: [{ kind: 'box', rect: { x: 100, y: 100, width: 600, height: 400 } }], crop: null });
  const shots = {};
  for (const [name, source] of Object.entries({ gentle, noise, photo, small, marked })) shots[name] = await said(source, await remadeScreenshot(source));
  // Three of the largest together: what a report carries.
  const three = await Promise.all([noise, photo, marked].map(source => remadeScreenshot(source)));
  const data = await Promise.all(three.map(screenshotData));
  return { share: SCREENSHOT_SHARE_BYTES, total: SCREENSHOTS_MAX_BYTES, longest: SCREENSHOT_LONGEST_PX, shots,
    together: three.reduce((sum, shot) => sum + shot.blob.size, 0), base64: data.reduce((sum, shot) => sum + shot.data.length, 0) };
};
` }, bundle: true, write: false, format: 'esm', platform: 'browser' });
  const server = createServer((request, response) => {
    if (request.url === '/app.js') { response.setHeader('content-type', 'text/javascript'); response.end(outputFiles[0].contents); }
    else { response.setHeader('content-type', 'text/html'); response.end('<!doctype html><body><script type="module" src="/app.js"></script></body>'); }
  });
  const browsers = [];
  t.after(async () => { await Promise.all(browsers.map(browser => browser.close())); await new Promise(resolve => server.close(resolve)); });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  for (const engine of [chromium, webkit]) {
    const browser = await engine.launch({ headless: true });
    browsers.push(browser);
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(`http://127.0.0.1:${server.address().port}`);
    await page.waitForFunction(() => typeof window.encode === 'function');
    const { share, total, longest, shots, together, base64 } = await page.evaluate(() => window.encode());
    const name = engine.name();
    // An even share of 4 MiB each.
    assert.deepEqual([total, share], [4 * 1024 * 1024, Math.floor(4 * 1024 * 1024 / 3)]);
    for (const [which, shot] of Object.entries(shots)) assert.ok(shot.size <= share, `${name} ${which}: ${shot.size} > ${share}`);
    // A PNG over its share as a PNG, which fits as a JPEG: a JPEG, at its full size.
    assert.ok(shots.gentle.given[1] > share, `${name}: the gentle picture is no test`);
    assert.deepEqual([shots.gentle.type, shots.gentle.width, shots.gentle.height], ['image/jpeg', 2560, 1600], name);
    // Over its share as a JPEG at its full size: smaller, its proportions kept.
    for (const which of ['noise', 'marked']) {
      assert.equal(shots[which].type, 'image/jpeg', `${name} ${which}`);
      assert.ok(shots[which].width < 2560 && Math.abs(shots[which].width / shots[which].height - 1.6) < 0.01, `${name} ${which}: ${shots[which].width}x${shots[which].height}`);
    }
    // A photo larger than the ceiling: within it, and within its share.
    assert.equal(shots.photo.type, 'image/jpeg', name);
    assert.ok(Math.max(shots.photo.width, shots.photo.height) < longest, `${name} photo: ${shots.photo.width}`);
    // One that fits as it is stays a PNG, at its size.
    assert.deepEqual([shots.small.type, shots.small.width, shots.small.height], ['image/png', 400, 300], name);
    // Three together within the report's 4 MiB, and as base64 within 4/3 of it (each padded to a multiple of 4).
    assert.ok(together <= total, `${name}: ${together} > ${total}`);
    assert.ok(base64 <= 3 * 4 * Math.ceil(share / 3), `${name}: ${base64}`);
    assert.deepEqual(errors, [], name);
  }
});
