import assert from 'node:assert/strict';
import { test, after } from 'node:test';
import { build } from 'esbuild';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
const directory = await mkdtemp(join(tmpdir(), 'cad-downloads-test-'));
after(() => rm(directory, { recursive: true, force: true }));
const output = join(directory, 'downloads.mjs');
await build({ entryPoints: [fileURLToPath(new URL('./downloads.ts', import.meta.url))], bundle: true, platform: 'node', format: 'esm', outfile: output });
const { createBrowserDownloads } = await import(pathToFileURL(output));

function page() {
  const clicked = [], body = new Set();
  return { clicked, body, document: {
    body: { append: link => body.add(link) },
    createElement: () => { const link = { click() { clicked.push({ href: link.href, download: link.download, rel: link.rel, attached: body.has(link) }); }, remove() { body.delete(link); } }; return link; },
  } };
}

test('a written file is one plain download link, clicked once and removed', () => {
  const { clicked, body, document } = page();
  const port = createBrowserDownloads({ document });
  port.save('blob:http://127.0.0.1:4178/0b1c', 'bracket.step');
  assert.deepEqual(clicked, [{ href: 'blob:http://127.0.0.1:4178/0b1c', download: 'bracket.step', rel: 'noopener', attached: true }]);
  assert.equal(body.size, 0);
});
