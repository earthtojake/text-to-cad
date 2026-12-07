import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

import { MAX_MODULE_CHARACTERS } from "../src/api/clone";
import { newId } from "../src/ids";
import { at } from "../src/storage";
import { call, commit, manifestOf, ORIGIN, packed, refusal, upload } from "./hosted";
import { fresh } from "./machine";

/** An account's model, shared with its source (the module and a file its build read): the share's link. */
async function shared(code = "print('bracket')", withSource = true): Promise<{ ada: string; link: string }> {
  const ada = await fresh();
  const { packs, files } = await packed([["parts/bracket.xbf", "the bracket's model"]],
                                        [["parts/bracket.py", code], ["parts/plate.step", "plate"]]);
  await upload(ada, packs);
  const source = { "parts/bracket.py": files["parts/bracket.py"], "parts/plate.step": files["parts/plate.step"] };
  const manifest = manifestOf({ "parts/bracket.xbf": files["parts/bracket.xbf"] }, { source, name: "bracket" });
  expect((await commit(ada, "parts/bracket.xbf", manifest)).status).toBe(201);
  const share = await call("/v1/shares", { method: "POST", as: ada, body: { source: "parts/bracket.xbf", with_source: withSource } });
  return { ada, link: (await share.json<{ link: string }>()).link };
}

function clone(as: string, body: unknown): Promise<Response> {
  return call("/v1/clone", { method: "POST", as, body });
}

describe("a share cloned", () => {
  it("copies its document and its source into the caller's account under its name, packs and all", async () => {
    const { ada, link } = await shared();
    const bob = await fresh();
    const answer = await clone(bob, { link });
    expect(answer.status).toBe(201);
    const cloned = await answer.json<{ folder: string; files: { name: string; id: string; kind: string; link: string | null }[];
                                        modules: unknown[]; left_out: unknown[] }>();
    expect(cloned.folder).toBe("bracket");
    expect(cloned.files.map((file) => [file.name, file.kind])).toEqual([
      ["bracket/parts/bracket.xbf", "xbf"], ["bracket/parts/bracket.py", "py"], ["bracket/parts/plate.step", "step"]]);
    expect(cloned.files[0].link).toBe(`${ORIGIN}/p/${cloned.files[0].id}`);
    expect(cloned.modules).toEqual([{ name: "bracket/parts/bracket.py", code: "print('bracket')" }]);
    expect(cloned.left_out).toEqual([]);

    // Bob's own copy: its packs his, its document reading as the share's, its module and input files of his.
    const manifest = await (await call(`/v1/documents/${cloned.files[0].id}/manifest`, { as: bob })).json<any>();
    expect(Object.keys(manifest.source).sort()).toEqual(["parts/bracket.py", "parts/plate.step"]);
    for (const [pack] of manifest.files["parts/bracket.xbf"].at) expect(await env.FILES.head(at.pack(bob, pack))).not.toBeNull();
    expect(await (await call("/v1/files/bracket/parts/plate.step/content", { as: bob })).text()).toBe("plate");
    // A build of the clone reads its module where it is.
    expect(await (await call("/v1/files/bracket/parts/bracket.py/content", { as: bob })).text()).toBe("print('bracket')");
    // Ada's is as it was.
    expect((await (await call("/v1/files", { as: ada })).json<{ files: unknown[] }>()).files.length).toBe(1);
  });

  it("goes into the folder named, never over a file there, and holds its document alone where shared without source", async () => {
    const { link } = await shared();
    const bob = await fresh();
    expect((await clone(bob, { link, folder: "mine/" })).status).toBe(201);
    expect(await refusal(await clone(bob, { link, folder: "mine" }), 409, "conflict"))
      .toMatchObject({ name: "mine/parts/bracket.xbf" });
    const bare = await shared("print()", false);
    const alone = await (await clone(bob, { link: bare.link })).json<{ files: { name: string }[]; modules: unknown[] }>();
    expect(alone.files.map((file) => file.name)).toEqual(["bracket/parts/bracket.xbf"]);
    expect(alone.modules).toEqual([]);
  });

  it("answers a long module's text cut short, and says so", async () => {
    const { link } = await shared("#".repeat(MAX_MODULE_CHARACTERS + 5));
    const cloned = await (await clone(await fresh(), { link })).json<{ modules: { code: string; truncated?: boolean }[] }>();
    expect(cloned.modules[0].code.length).toBe(MAX_MODULE_CHARACTERS);
    expect(cloned.modules[0].truncated).toBe(true);
  });

  it("is refused what is no share of this service's, and a caller that may not build", async () => {
    const bob = await fresh();
    await refusal(await clone(bob, {}), 400, "bad_request");
    await refusal(await clone(bob, { link: 7 }), 400, "bad_request");
    await refusal(await clone(bob, { link: `${ORIGIN}/x/${newId()}` }), 400, "bad_request");
    expect((await refusal(await clone(bob, { link: `${ORIGIN}/${newId()}#key` }), 400, "bad_request")).hint)
      .toContain("cad clone");
    // A link of no share: one deleted or never made, and a document's own, the caller's or another's, alike.
    const none = await refusal(await clone(bob, { link: `${ORIGIN}/p/${newId()}` }), 404, "not_found");
    expect(none.hint).toBe("No share has this link: it was deleted, or never existed. A document of yours is copied by "
      + "building it again.");
    const { ada, link } = await shared();
    const [mine] = (await (await call("/v1/files?kind=xbf", { as: ada })).json<{ files: { link: string }[] }>()).files;
    expect(await refusal(await clone(ada, { link: mine.link }), 404, "not_found")).toEqual(none);
    expect(await refusal(await clone(bob, { link: mine.link }), 404, "not_found")).toEqual(none);
    await refusal(await clone(bob, { link, folder: "../up" }), 400, "bad_request");
    await refusal(await clone(`${bob} cad:read`, { link }), 403, "forbidden");
  });
});
