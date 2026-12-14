import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { createServer } from 'node:http';
import { build } from 'esbuild';
import { chromium } from 'playwright';

// A page's picture in a browser: the chrome as the page draws it, the WebGL view (which a rasteriser reads as blank)
// from the view's own capture, and an open dialog left out.
test('the page\'s picture holds its chrome and its WebGL view, and not the dialog over them', async t => {
  const { outputFiles } = await build({ stdin: {
    resolveDir: fileURLToPath(new URL('.', import.meta.url)), loader: 'js', contents: `
import { takePageShot } from '../../dist/feedback/pageShot.js';
document.body.style.margin = '0';
document.body.innerHTML = '<header style="height:40px;background:rgb(0,0,255)"></header>'
  + '<div style="position:relative;height:300px"><canvas data-cad-view style="width:400px;height:300px;display:block"></canvas>'
  + '<div style="position:absolute;left:10px;top:10px;width:50px;height:50px;background:rgb(0,255,0)"></div></div>'
  + '<div data-slot="dialog-overlay" style="position:fixed;inset:0;background:rgba(0,0,0,0.5)"></div>'
  + '<div data-slot="dialog-content" style="position:fixed;left:200px;top:200px;width:100px;height:60px;background:rgb(255,255,0)"></div>';
const view = document.querySelector('canvas');
view.width = 400; view.height = 300;
// WebGL with no preserved buffer: its pixels are gone once the frame is shown.
const gl = view.getContext('webgl', { preserveDrawingBuffer: false });
gl.clearColor(1, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT);
// The view's own capture: what a renderer draws again on demand.
const capture = async () => { const c = document.createElement('canvas'); c.width = 400; c.height = 300; const x = c.getContext('2d'); x.fillStyle = 'rgb(255,0,0)'; x.fillRect(0, 0, 400, 300); return await new Promise(r => c.toBlob(r, 'image/png')); };
window.shoot = async () => {
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  const blob = await takePageShot({ view: capture }).picture;
  const bitmap = await createImageBitmap(blob);
  const c = document.createElement('canvas'); c.width = bitmap.width; c.height = bitmap.height;
  const x = c.getContext('2d'); x.drawImage(bitmap, 0, 0);
  const at = (px, py) => Array.from(x.getImageData(px * devicePixelRatio, py * devicePixelRatio, 1, 1).data.slice(0, 3)).join(',');
  return { size: [bitmap.width, bitmap.height], header: at(100, 20), view: at(300, 150), over: at(30, 70), dialog: at(250, 230) };
};
` }, bundle: true, write: false, format: 'esm', platform: 'browser' });
  const server = createServer((request, response) => {
    if (request.url === '/app.js') { response.setHeader('content-type', 'text/javascript'); response.end(outputFiles[0].contents); }
    else { response.setHeader('content-type', 'text/html'); response.end('<!doctype html><body><script type="module" src="/app.js"></script></body>'); }
  });
  let browser;
  t.after(async () => { await browser?.close(); await new Promise(resolve => server.close(resolve)); });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 400, height: 340 }, deviceScaleFactor: 2 });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`http://127.0.0.1:${server.address().port}`);
  await page.waitForFunction(() => typeof window.shoot === 'function');
  const shot = await page.evaluate(() => window.shoot());
  // The window's size at its pixel ratio; the header's blue, the view's red (its capture), the green element over the view
  // drawn over it; where the dialog stood, the view, not the dialog's yellow nor its overlay's dimming.
  assert.deepEqual(shot, { size: [800, 680], header: '0,0,255', view: '255,0,0', over: '0,255,0', dialog: '255,0,0' });
  assert.deepEqual(errors, []);
});
