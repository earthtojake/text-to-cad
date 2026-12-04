// After `next build`: every page of the documentation as Markdown, which the build writes under out/docs-md/
// (src/app/docs-md), moved to its address beside the page, out/docs/<page>.md. A route cannot be
// /docs/<page>.md itself, beside the pages' own route.
import { readdir, rename, rm, mkdir } from 'node:fs/promises';
import path from 'node:path';

const out = path.join(import.meta.dirname, '..', 'out');
const from = path.join(out, 'docs-md');
const to = path.join(out, 'docs');
let moved = 0;
for (const entry of await readdir(from, { recursive: true, withFileTypes: true })) {
  if (!entry.isFile() || !entry.name.endsWith('.md')) continue;
  const relative = path.relative(from, path.join(entry.parentPath, entry.name));
  await mkdir(path.dirname(path.join(to, relative)), { recursive: true });
  await rename(path.join(from, relative), path.join(to, relative));
  moved += 1;
}
await rm(from, { recursive: true });
console.log(`Moved ${moved} pages' Markdown to out/docs/<page>.md.`);
