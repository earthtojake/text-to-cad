import { readFileSync, readdirSync } from 'node:fs';
import { expect, it } from 'vitest';
// @ts-expect-error -- a plain module of the fixtures' own, with no types
import { fixtureRecords, payloadName } from './__tests__/make_fixtures.mjs';
import { fixtureBytes } from './__tests__/robotFixtures.js';

// The robot renderer's fixtures are what the page's resolver makes of their descriptions now: each payload, each
// primitive's GLB and each refusal, so a unit test that reads one reads the robot the page draws. A change of the
// resolver or of a description changes them with it (`make_fixtures.mjs` writes them).
it('the fixtures are the payloads, primitives and refusals the page resolves their descriptions to', async () => {
  const { payloads, refusals, primitives } = await fixtureRecords({ DOMParser: window.DOMParser, here: fixturesFolder() });
  for (const [name, payload] of Object.entries(payloads)) {
    expect(JSON.parse(fixtureBytes(payloadName(name)).toString('utf8')), `${name}: regenerate with make_fixtures.mjs`).toEqual(payload);
  }
  expect(JSON.parse(fixtureBytes('refusals.json').toString('utf8'))).toEqual(refusals);
  const held = readdirSync(`${fixturesFolder()}/primitives`).sort();
  expect(held).toEqual([...(primitives as Map<string, Uint8Array>).keys()].map(digest => `${digest}.glb`).sort());
  for (const [digest, bytes] of primitives as Map<string, Uint8Array>) {
    expect(new Uint8Array(readFileSync(`${fixturesFolder()}/primitives/${digest}.glb`))).toEqual(bytes);
  }
});

/** The fixtures' folder on disk, as the fixture helpers find it. */
function fixturesFolder() {
  return fixtureBytes.folder as string;
}
