import { readFileSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { createServer } from 'node:http';
import { harnessBundle } from './bundle.mjs';
import { chromium } from 'playwright';

// An engine document the harness can open: core's bracket (`lib/xbf/__fixtures__/bracket`, a
// served document's structure and its two part buffers, as `cad serve` answers them: a
// filleted plate and two instances of one peg), or another of core's served documents (`fixture`:
// `pmi_plate/v1`, a plate carrying PMI, whose next builds are `v2` and `v3`), served as the engine's API serves it under each
// pane's origin (`cad_server/viewer/http_app.py`): `GET /api/v1/documents?path=` its envelope, `POST
// /api/v1/documents` where the page reads the document, and its kind's reads under
// `/api/v1/documents/xbf/<its name>` -- the structure, a buffer per part -- with the version a page
// waits on, the look (`look.json`) with an environment image of one texel, and Quick Edit's packet.
const FIXTURES = join(dirname(createRequire(import.meta.url).resolve('@cad/core/lib/xbf/xbfDocument.js')), '__fixtures__');
const LOOK = readFileSync(join(FIXTURES, 'look.json'));
// 1 x 1, radiance 1 (RGBE 255, 255, 255, e 128), as `xbf.test.js` serves it.
const ENVIRONMENT = Buffer.concat([Buffer.from('#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 1 +X 1\n'), Buffer.from([255, 255, 255, 128])]);

/**
 * The page a spec opens, and so the viewer: it fills the page. Small, because a software renderer
 * (CI's SwiftShader) pays for every pixel of every frame.
 */
export const VIEWPORT = Object.freeze({ width: 800, height: 600 });

/**
 * Serve the harness over the bracket and hand back an `open`.
 *
 * @param {{ after: (cleanup: () => unknown) => void }} lifetime — a test context, or any object
 *   with its `after`, so one server and one browser can span a whole file.
 * @param {{ fixture?: string, edit?: (structure: object) => object, transmission?: boolean }} [options]
 *   `fixture`: the served document's folder under core's fixtures (`bracket`, `pmi_plate/v1`),
 *   opened as `<its first segment>.xbf`; `edit`: what the served structure is made of the
 *   fixture's; `transmission`: its first prototype made glass, kept across `update`s of it.
 */
export async function serveXbfHarness(t, { fixture = 'bracket', edit = structure => structure, transmission = false } = {}) {
  const STRUCTURE = readFileSync(join(FIXTURES, fixture, 'structure.json'));
  const VERSION = JSON.parse(STRUCTURE).version;
  const name = fixture.split('/')[0];
  const FILE = `${name}.xbf`;
  const DOC = `/api/v1/documents/xbf/${name}`;
  let server, browser;
  t.after(async () => {
    await browser?.close();
    if (server) await new Promise(resolve => server.close(resolve));
  });
  const { bundle, css: bundledCss } = await harnessBundle();
  // The document as it is served now: its version moves with each `update` of an open page.
  const structure = edit(JSON.parse(STRUCTURE));
  if (transmission) structure.prototypes[0].material = { pbr: { values: { transmission: 0.9, roughness: 0.1, ior: 1.5 }, textures: {} } };
  const initial = Buffer.from(JSON.stringify(structure));
  // The bracket's plate alone, as a part file's structure is: one prototype, one instance, one node.
  const plate = Buffer.from(JSON.stringify({ ...structure, prototypes: structure.prototypes.slice(0, 1), instances: structure.instances.slice(0, 1),
    tree: { ...structure.tree, children: structure.tree.children.slice(0, 1) } }));
  let served = { version: VERSION, structure: initial, parts: fixture };
  let updates = 0;
  // The structure's answers held back while a page opened with `hold` waits (its `release()` lets them go).
  let held = null;
  const css = await readFile(new URL('../../../dist/styles.css', import.meta.url));
  const json = (response, body) => { response.setHeader('Content-Type', 'application/json'); response.end(typeof body === 'string' || Buffer.isBuffer(body) ? body : JSON.stringify(body)); };
  const binary = (response, bytes) => { response.setHeader('Content-Type', 'application/octet-stream'); response.end(bytes); };
  const notFound = (response) => { response.statusCode = 404; json(response, { error: 'not found' }); };

  server = createServer((request, response) => {
    const url = new URL(request.url, 'http://test');
    const path = url.pathname;
    if (path === '/harness.js') { response.setHeader('Content-Type', 'text/javascript'); response.end(bundle); return; }
    if (path === '/styles.css') { response.setHeader('Content-Type', 'text/css'); response.end(css); return; }
    if (path === '/harness.css') { response.setHeader('Content-Type', 'text/css'); response.end(bundledCss); return; }
    // The API under each pane's origin (`/one/api/v1/...`).
    const at = path.indexOf('/api/v1/');
    if (at >= 0) {
      const rest = path.slice(at);
      // The file's envelope, by its absolute path under the `/models` the harness opens a bare `?file=` in.
      const envelope = { id: name, kind: 'xbf', api: DOC, held: true, revision: VERSION,
        entry: { file: `/models/${FILE}`, kind: 'xbf', hash: VERSION, bytes: STRUCTURE.length } };
      if (rest === '/api/v1/documents' && request.method === 'GET') {
        json(response, { documents: url.searchParams.get('path') === `/models/${FILE}` ? [envelope] : [] });
        return;
      }
      if (rest === '/api/v1/documents' && request.method === 'POST') {
        let body = '';
        request.on('data', chunk => { body += chunk; });
        request.on('end', () => {
          if (JSON.parse(body || '{}').path !== `/models/${FILE}`) { notFound(response); return; }
          response.statusCode = 201;
          json(response, { id: name, kind: 'xbf', api: DOC });
        });
        return;
      }
      // Quick Edit's packet, as the viewer answers one small enough to travel inline.
      if (rest === '/api/v1/local/prompt-files' && request.method === 'POST') {
        const chunks = [];
        request.on('data', chunk => chunks.push(chunk));
        request.on('end', () => {
          const { acceptInline, ...packet } = JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}');
          json(response, { ok: true, inline: JSON.stringify(packet) });
        });
        return;
      }
      if (rest === '/api/v1/server') { json(response, { app: 'cad-viewer' }); return; }
      if (rest === '/api/v1/look') { json(response, LOOK); return; }
      if (rest === '/api/v1/look/environment') { binary(response, ENVIRONMENT); return; }
      if (rest === `${DOC}/structure`) {
        const answer = () => json(response, served.structure);
        if (held) held.push(answer); else answer();
        return;
      }
      // The engine answers a version wait at once with the version it holds: the page paces its next ask.
      if (rest === `/api/v1/documents/${name}/version`) { json(response, { version: served.version, patch: null }); return; }
      const part = /^\/parts\/([0-9a-f]+)$/.exec(rest.slice(DOC.length));
      if (rest.startsWith(DOC) && part) {
        try { binary(response, readFileSync(join(FIXTURES, served.parts, `${part[1]}.xbm`))); } catch { notFound(response); }
        return;
      }
      if (rest.startsWith(DOC) && /^\/parts\/[0-9a-f]+\/groups$/.test(rest.slice(DOC.length))) { json(response, { faces: {}, edges: {} }); return; }
      const fact = /^\/parts\/[0-9a-f]+\/(faces|edges|vertices)\/(\d+)$/.exec(rest.slice(DOC.length));
      if (rest.startsWith(DOC) && fact) {
        json(response, { kind: { faces: 'face', edges: 'edge', vertices: 'vertex' }[fact[1]], ordinal: Number(fact[2]) });
        return;
      }
      notFound(response);
      return;
    }
    if (/\.(woff2|ttf)$/.test(path)) { notFound(response); return; }
    response.setHeader('Content-Type', 'text/html');
    response.end('<!doctype html><html><head><title>Host title</title><link rel="stylesheet" href="/styles.css"><link rel="stylesheet" href="/harness.css"><style>body { margin: 0 } #root > div { width: 100vw !important; height: 100vh !important }</style></head><body><div id="root"></div><script type="module" src="/harness.js"></script></body></html>');
  });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', resolve); });
  browser = await chromium.launch({ headless: true, args: (process.platform === 'darwin' && process.env.CAD_TEST_SWIFTSHADER !== '1')
    ? ['--use-angle=metal'] : ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });

  /**
   * One page over the bracket. `deviceScaleFactor: 1` keeps a screenshot's pixels the viewport's.
   * Its `update()` serves a new version of the document, as a build that changed none of its parts
   * writes one, and settles once the page shows it. `part`: the plate alone, a part file. `hold`: the
   * structure held back until its `release()`, the view as it is before the file arrives. `width`: the page's.
   * makes of the one served before, or `update('pmi_plate/v2')` the next build a fixture holds,
   * its structure and its parts, as the engine served them after an edit of the model (`edit`:
   * what is served is made of that structure, its parts the fixture's).
   */
  const open = async ({ timeout = 30000, part = false, hold = false, width = VIEWPORT.width } = {}) => {
    if (part || served.structure === plate) served = { version: VERSION, structure: part ? plate : initial };
    if (hold) held = [];
    const page = await browser.newPage({ viewport: { ...VIEWPORT, width }, deviceScaleFactor: 1 });
    t.after(() => page.close().catch(() => {}));
    page.setDefaultTimeout(timeout);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    // No Worker: what a worker would build is built on the main thread, as for a host without one.
    await page.addInitScript(() => { window.Worker = undefined; });
    await page.goto(`http://127.0.0.1:${server.address().port}/?file=${FILE}`);
    const update = async (change = structure => structure, edit = structure => structure) => {
      const built = typeof change === 'string';
      const next = built ? edit(JSON.parse(readFileSync(join(FIXTURES, change, 'structure.json')))) : change(JSON.parse(served.structure));
      if (!built) next.version = `${VERSION}-${(updates += 1)}`;
      served = { version: next.version, structure: Buffer.from(JSON.stringify(next)), parts: built ? change : served.parts };
      // The page hears it on its next wait (about a second), reads it and puts it on screen.
      await page.waitForFunction(version => window.__cadViewerLoad?.complete && window.__cadViewerLoad.modelKey.endsWith(`:${version}`), next.version);
    };
    const release = () => { const waiting = held || []; held = null; for (const answer of waiting) answer(); };
    return { page, errors, pane: page.getByTestId('one'), update, release };
  };
  return { open };
}
