import assert from "node:assert/strict";
import test from "node:test";

import { createHttpCadResourceProvider } from "../../client/resources.js";
import { loadRobotMeshes, robotMeshUrls } from "./loadRobot.js";
import { resolveCadAssetMeshUrl, resolveLocalAssetFileRef } from "./meshAssetUrl.js";

const SOURCE = "/api/v1/local/files?path=%2Fw%2Fso101_description%2Furdf%2Fso101.urdf&v=7";
const fileOf = url => new URL(url, "http://cad.local/").searchParams.get("path");

test("a package:// mesh is the file under the folder named for its package above the description", () => {
  const url = resolveCadAssetMeshUrl("package://so101_description/meshes/base.stl", SOURCE);
  assert.equal(fileOf(url), "/w/so101_description/meshes/base.stl");
  assert.equal(new URL(url, "http://cad.local/").searchParams.get("v"), "7");
  // The nearest folder of that name, and never above it.
  assert.equal(resolveLocalAssetFileRef("/w/arm/src/arm/urdf/a.urdf", "package://arm/meshes/x.stl"), "/w/arm/src/arm/meshes/x.stl");
  assert.equal(resolveLocalAssetFileRef("/w/arm/urdf/a.urdf", "package://arm/../secrets/x.stl"), "");
  assert.equal(resolveLocalAssetFileRef("C:\\robots\\arm\\urdf\\a.urdf", "package://arm/meshes/x.stl"), "C:/robots/arm/meshes/x.stl");
});

test("a package:// mesh with no folder of its package's name above the description says so", () => {
  // Resolved against the server's root, it fetched the page and failed as a corrupt mesh.
  assert.throws(() => resolveCadAssetMeshUrl("package://other_description/meshes/base.stl", SOURCE),
    /package:\/\/other_description\/meshes\/base\.stl: no folder named “other_description” holds \/w\/so101_description\/urdf\/so101\.urdf/);
  // A description that is not served from the asset route keeps its host's own rule.
  assert.equal(resolveCadAssetMeshUrl("package://other/meshes/base.stl", "/robots/arm.urdf"), "");
});

test("a file:// mesh is its absolute path", () => {
  assert.equal(fileOf(resolveCadAssetMeshUrl("file:///w/so101_description/meshes/base%20link.stl", SOURCE)),
    "/w/so101_description/meshes/base link.stl");
  assert.equal(resolveLocalAssetFileRef("C:/r/a.urdf", "file:///C:/r/meshes/x.stl"), "C:/r/meshes/x.stl");
});

test("a link mesh that fails to load names its link, the mesh as written, and the server's reason", async () => {
  // The payload cadgen resolved: a link's facts carry the filename as written, its visual the URL minted for it.
  const meshUrl = "/api/v1/local/files?path=%2Fw%2Fso101_description%2Fmeshes%2Fupper_arm.stl&v=7";
  const robot = {
    links: [
      { name: "base", visuals: [] },
      { name: "upper_arm", visuals: [{ type: "box", filename: "" }, { type: "mesh", filename: "../meshes/upper_arm.stl" }] }
    ],
    visuals: [
      { id: "upper_arm:v1", link: "upper_arm", label: "box", mesh: { format: "glb", url: "/api/v1/documents/urdf/r1/parts/box" } },
      { id: "upper_arm:v2", link: "upper_arm", label: "upper_arm.stl", mesh: { format: "stl", url: meshUrl } }
    ]
  };
  const reason = "No file at /w/so101_description/meshes/upper_arm.stl";
  const resources = createHttpCadResourceProvider({
    origin: "http://cad.local",
    fetch: async () => new Response(JSON.stringify({ error: reason }), { status: 404 })
  });
  // Only the failing mesh is loaded; the box before it is still its link's first visual.
  const urls = new Map([...robotMeshUrls(robot)].filter(([url]) => url === meshUrl));
  await assert.rejects(loadRobotMeshes(urls, { robot, resources }), (error) => {
    assert.equal(error.message, `Link “upper_arm” mesh “../meshes/upper_arm.stl”: ${reason}`);
    assert.equal(error.status, 404);
    return true;
  });
});

test("a robot's file an engine sends by its name names the files beside it by the same route, never out of its folder", () => {
  const glb = '/api/v1/documents/urdf/d1/source?name=..%2Fmeshes%2Fhand.glb&version=1-2';
  assert.equal(resolveCadAssetMeshUrl('hand.bin', glb), `/api/v1/documents/urdf/d1/source?name=${encodeURIComponent('../meshes/hand.bin')}`);
  assert.equal(resolveCadAssetMeshUrl('textures/skin%20one.png', `http://127.0.0.1:4178${glb}`),
    `http://127.0.0.1:4178/api/v1/documents/urdf/d1/source?name=${encodeURIComponent('../meshes/textures/skin one.png')}`);
  for (const outside of ['../secret.bin', '/etc/x.bin', 'https://elsewhere.test/x.bin']) assert.equal(resolveCadAssetMeshUrl(outside, glb), '', outside);
  assert.equal(resolveCadAssetMeshUrl('a.bin', '/api/v1/documents/urdf/d1/source?name=hand.glb'), '/api/v1/documents/urdf/d1/source?name=a.bin');
  assert.equal(resolveCadAssetMeshUrl('../a.bin', '/api/v1/documents/urdf/d1/source?name=hand.glb'), '');
});
