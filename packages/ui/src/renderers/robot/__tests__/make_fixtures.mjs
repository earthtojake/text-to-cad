// Write the robot renderer's fixtures (`../__fixtures__`): what the page's resolver (`@cad/core`'s `lib/urdf/robotDescription.js`) resolves
// each description here to, and the primitive meshes it makes for them. The descriptions are committed as they are
// (`arm.urdf`, the `arm.srdf` paired with it, `chain.urdf`, `linkage.urdf`, a four-bar linkage closed through
// `tcad:four_bar`, and two the resolver refuses: `gone.urdf`, whose link mesh is missing, and `lonely.srdf`, with no
// URDF beside it). This writes, beside them:
//
// - `<name>.<kind>.robot.json` (`arm.urdf.robot.json`): the payload, every visual's mesh named by the URL the tests'
//   servers answer for it (`/meshes/<file>` for a link mesh file, `/primitives/<sha256>.glb` for a primitive), a
//   link's facts naming its mesh file under `/models/`, where the tests' catalog has the descriptions;
// - `primitives/<sha256>.glb`: those meshes, named by the sha256 of their bytes as the payload names them;
// - `refusals.json`: the sentence the resolver refuses each refused description with.
//
// So a unit test reads a robot without resolving one; `robotFixtures.test.ts` holds these files to the resolver.
// Regenerate after changing a description or the resolver, from the repository root, once the packages are built
// (`npm run build:packages`):
//
//     node packages/ui/src/renderers/robot/__tests__/make_fixtures.mjs

import { readdirSync, readFileSync, rmSync, mkdirSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { locateRobotPayload, resolveRobotDescription, robotFileSet, RobotReadError } from '@cad/core/lib/urdf/robotDescription.js';

const HERE = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '__fixtures__');
export const DESCRIPTIONS = ['arm.urdf', 'arm.srdf', 'chain.urdf', 'linkage.urdf', 'gone.urdf', 'lonely.srdf'];

/** This folder's descriptions and link meshes, by their paths in it. */
function folderFiles(here) {
  const files = new Map(readdirSync(here).filter(name => /\.(urdf|srdf)$/.test(name)).map(name => [name, readFileSync(path.join(here, name))]));
  for (const name of readdirSync(path.join(here, 'meshes'))) files.set(`meshes/${name}`, readFileSync(path.join(here, 'meshes', name)));
  return files;
}

/** Every fixture as the resolver resolves it: `{ payloads, refusals, primitives }`, each payload located as the tests
 * serve it. `DOMParser`: the XML reader (the page's, or jsdom's under Node). */
export async function fixtureRecords({ DOMParser, here = HERE } = {}) {
  const files = robotFileSet({ files: folderFiles(here), DOMParser });
  const payloads = {}, refusals = {}, primitives = new Map();
  for (const name of DESCRIPTIONS) {
    let resolved;
    try {
      resolved = await resolveRobotDescription(files, name);
    } catch (error) {
      if (!(error instanceof RobotReadError)) throw error;
      refusals[name] = error.message.replace(' in . declares', ' in /models declares');
      continue;
    }
    for (const [digest, bytes] of resolved.primitives) primitives.set(digest, bytes);
    const located = locateRobotPayload(resolved.payload, { fileUrl: file => `/${file}`, objectUrl: digest => `/primitives/${digest}.glb` });
    for (const link of located.links) for (const fact of [...link.visuals, ...link.collisions]) if (fact.path) fact.path = `/models/${fact.path}`;
    payloads[name] = located;
  }
  return { payloads, refusals, primitives };
}

/** A fixture's payload file's name: `arm.urdf.robot.json`. */
export const payloadName = name => `${name}.robot.json`;

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  const { JSDOM } = createRequire(import.meta.url)('jsdom');
  const { payloads, refusals, primitives } = await fixtureRecords({ DOMParser: new JSDOM().window.DOMParser });
  rmSync(path.join(HERE, 'primitives'), { recursive: true, force: true });
  mkdirSync(path.join(HERE, 'primitives'));
  for (const [digest, bytes] of primitives) writeFileSync(path.join(HERE, 'primitives', `${digest}.glb`), bytes);
  for (const [name, payload] of Object.entries(payloads)) writeFileSync(path.join(HERE, payloadName(name)), `${JSON.stringify(payload, null, 1)}\n`);
  writeFileSync(path.join(HERE, 'refusals.json'), `${JSON.stringify(refusals, null, 1)}\n`);
  for (const [name, payload] of Object.entries(payloads)) console.log(`${name}: ${payload.articulation.controls.length} controls, ${payload.visuals.length} visuals`);
  console.log(`${primitives.size} primitive meshes, ${Object.keys(refusals).length} refusals`);
}
