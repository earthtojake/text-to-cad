#!/usr/bin/env node
/**
 * The KiCad reader's golden payloads, made again by the reader itself (`@cad/core`'s `lib/kicad`, from its source):
 *
 * | File | Made of |
 * | --- | --- |
 * | `packages/core/src/lib/kicad/harness/fixtures/<name>/*.plot.json` | each case of `fixtures/index.json`, its files beside it |
 * | `packages/ui/src/renderers/board/__fixtures__/board.plot.json` | the case `blinky`, indented |
 * | `packages/ui/src/renderers/schematic/__fixtures__/schematic.plot.json` | the case `divider` (every sheet and the index), indented |
 *
 *     node scripts/generated/kicad-goldens.mjs           # each golden the reader makes otherwise now, written
 *     node scripts/generated/kicad-goldens.mjs --check   # nothing written: exit 1 naming each stale one
 *
 * A golden is what the reader made when it was last written, so a change to the reader that changes a payload fails
 * the harness's parity tests (`board.parity.test.js`, `schematic.parity.test.js`) and this check until the goldens are
 * written again, their diff the change's to argue. `--check` also names a `.plot.json` under `fixtures/` that is no
 * case's (a run removes it). `scripts/test/test-js.sh` runs `--check` with @cad/core's suite.
 */
import { readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { plotBoard } from '../../packages/core/src/lib/kicad/board.js';
import { plotSchematic } from '../../packages/core/src/lib/kicad/schematic.js';
import { FIXTURES, parityCases } from '../../packages/core/src/lib/kicad/harness/fixtures.js';

const REPO = new URL('../../', import.meta.url);
// The renderers' fixtures, each a case's payload as the views' tests read it.
const UI = [
  ['packages/ui/src/renderers/board/__fixtures__/board.plot.json', 'blinky'],
  ['packages/ui/src/renderers/schematic/__fixtures__/schematic.plot.json', 'divider'],
];

const shown = url => fileURLToPath(url).slice(fileURLToPath(REPO).length).split('\\').join('/');

/** Every golden, by its URL: the text the reader makes of it now. */
export function goldens() {
  const made = new Map();
  const byName = new Map();
  for (const item of parityCases()) {
    const payload = item.kind === 'board' ? plotBoard(item.input) : plotSchematic(item.input);
    byName.set(item.name, payload);
    made.set(item.expected.href, `${JSON.stringify(payload)}\n`);
  }
  for (const [path, name] of UI) {
    if (!byName.has(name)) throw new Error(`fixtures/index.json has no case ${name}, which ${path} is`);
    made.set(new URL(path, REPO).href, `${JSON.stringify(byName.get(name), null, 1)}\n`);
  }
  return made;
}

/** The `.plot.json` files under `fixtures/` no case names. */
export function leftOver(made) {
  return readdirSync(FIXTURES, { withFileTypes: true }).filter(entry => entry.isDirectory())
    .flatMap(entry => readdirSync(new URL(`${entry.name}/`, FIXTURES)).filter(name => name.endsWith('.plot.json'))
      .map(name => new URL(`${entry.name}/${name}`, FIXTURES).href))
    .filter(href => !made.has(href));
}

function read(href) {
  try { return readFileSync(new URL(href), 'utf8').replace(/\r\n/g, '\n'); } catch { return null; }
}

/** Write (or, with `check`, name) every golden that is not what the reader makes: the exit code. */
export function main(argv = process.argv.slice(2)) {
  const unknown = argv.filter(arg => arg !== '--check');
  if (unknown.length) {
    console.error(`kicad-goldens.mjs: unknown argument ${unknown[0]}; usage: kicad-goldens.mjs [--check]`);
    return 2;
  }
  const check = argv.includes('--check');
  const made = goldens();
  let stale = 0;
  for (const [href, text] of made) {
    if (read(href) === text) continue;
    stale += 1;
    if (check) console.log(`stale: ${shown(new URL(href))}`);
    else { writeFileSync(new URL(href), text); console.log(`written ${shown(new URL(href))}`); }
  }
  for (const href of leftOver(made)) {
    stale += 1;
    if (check) console.log(`no case's: ${shown(new URL(href))}`);
    else { rmSync(new URL(href)); console.log(`removed ${shown(new URL(href))}`); }
  }
  if (check && stale) console.log('write them again, and read the diff: node scripts/generated/kicad-goldens.mjs');
  return check && stale ? 1 : 0;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) process.exitCode = main();
