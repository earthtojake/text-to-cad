# Robot renderer fixtures

The descriptions the robot renderer's tests open: `arm.urdf` (a URDF of primitives
with a fixed frame root, a prismatic mimic pair, a named visual, and one link mesh
file, `meshes/head.glb`, carrying two named objects), the `arm.srdf` paired with it
(a `home` state, a named pose, an end effector), `chain.urdf` (a 29-joint chain,
for what a pose step costs), `linkage.urdf` (a crank-rocker four-bar whose crank `tcad:four_bar`
derives from the rocker, for a linkage that closes on screen), and two descriptions the page's
resolver refuses: `gone.urdf`, whose link mesh is missing, and `lonely.srdf`, with no URDF
beside it.

The browser test (`RobotRenderer.browser.test.mjs`) serves the descriptions and the link mesh as
an engine serves a robot's files, and the page resolves them. Beside each is what the page's
resolver (`@cad/core`'s `lib/urdf/robotDescription.js`) resolves it to, for the unit tests that
read a robot without resolving one: `<name>.<kind>.robot.json` is the payload, with every
visual's mesh named by the URL the tests' servers answer; `primitives/` holds the meshes the
resolver made for the shapes (one GLB per shape and size, named by the sha256 of its bytes);
`refusals.json` holds the sentence the resolver refuses the two refused descriptions with.
`robotFixtures.test.ts` holds these files to the resolver.

Regenerate after changing a description or the resolver, from the repository root, once the
packages are built (`npm run build:packages`):

    node packages/ui/src/renderers/robot/__tests__/make_fixtures.mjs
