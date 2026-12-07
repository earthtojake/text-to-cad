import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

import { exportLink, LINK_SECONDS } from "../src/api/exports";
import { newId } from "../src/ids";
import { call, ORIGIN, pushed, refusal, sha256 } from "./hosted";
import { fresh, machine } from "./machine";
import { read } from "./main";

/** An account with a model's document, `bracket.xbf`. */
async function withModel(): Promise<{ ada: string; id: string }> {
  const ada = await fresh();
  const { entry } = await pushed(ada, "parts/bracket.xbf", [["parts/bracket.xbf", "the bracket's model"]]);
  return { ada, id: entry.id };
}

function verb(as: string, command: string, body: unknown): Promise<Response> {
  return call(`/v1/${command}`, { method: "POST", as, body });
}

describe("a read", () => {
  it("runs the command on the account's machine with its document placed, and answers its JSON", async () => {
    const { ada, id } = await withModel();
    await machine(ada).plan({ report: read({ json: { parts: 3 } }) });
    const answer = await verb(`${ada} cad:read`, "inspect", { source: "parts/bracket.xbf", ref: "#p1", verbose: true,
                                                               pose: ["open"], sweep: [["elbow", "15", "30"]] });
    expect(answer.status).toBe(200);
    expect(await answer.json()).toEqual({ parts: 3 });
    const [sent] = await machine(ada).requests();
    expect(sent.path).toBe("/verb");
    expect(sent.request.argv).toEqual(["inspect", "parts/bracket.xbf", "#p1", "--pose", "open", "--sweep", "elbow", "15",
                                       "30", "--verbose", "--json"]);
    expect(sent.files).toEqual({ "parts/bracket.xbf": "the bracket's model" });
    // By its link, the same; by a bare id, nothing: it is no path and no link, and nothing runs.
    await verb(ada, "dfm", { source: `${ORIGIN}/p/${id}`, process: "cnc" });
    const [, byLink] = await machine(ada).requests();
    expect(byLink.request.argv).toEqual(["dfm", "parts/bracket.xbf", "--process", "cnc", "--json"]);
    expect(byLink.files).toEqual(sent.files);
    expect(await refusal(await verb(ada, "dfm", { source: id }), 404, "not_found")).toMatchObject({
      hint: `You have no document ${JSON.stringify(id)}: name it by its path in your account (parts/bracket.xbf) or a `
        + "link (https://cad.fun/p/<id>)." });
    expect(await machine(ada).requests()).toHaveLength(2);
  });

  it("reads a share's revision for anyone signed in, placed at its base name", async () => {
    const { ada } = await withModel();
    const share = await (await call("/v1/shares", { method: "POST", as: ada, body: { source: "parts/bracket.xbf" } }))
      .json<{ link: string }>();
    const bob = await fresh();
    await verb(bob, "inspect", { source: share.link });
    const [sent] = await machine(bob).requests();
    expect(sent.request.argv).toEqual(["inspect", "bracket.xbf", "--json"]);
    expect(sent.files).toEqual({ "bracket.xbf": "the bracket's model" });
    // Deleted, its link is no share's and no document of his: said so, in the words her own document's link gets from
    // him, which name neither. Nothing runs.
    const shareId = share.link.split("/").at(-1)!;
    expect((await call(`/v1/shares/${shareId}`, { method: "DELETE", as: ada })).status).toBe(204);
    const gone = await refusal(await verb(bob, "inspect", { source: share.link }), 404, "not_found");
    expect(gone.hint).toBe("No share has this link, and no document of yours.");
    const { id } = await withModel();
    expect(await refusal(await verb(bob, "inspect", { source: `${ORIGIN}/p/${id}` }), 404, "not_found")).toEqual(gone);
    expect(await machine(bob).requests()).toHaveLength(1);
  });

  it("answers the command's own refusals as 400, and its failures as 422", async () => {
    const { ada } = await withModel();
    await machine(ada).plan(
      { report: read({ exit: 2, json: { ok: false, reason: "not_found", error: "no part #p9" } }) },
      { report: read({ exit: 1, json: null, stderr: "Traceback\nRuntimeError: the kernel failed\n" }) },
      { report: read({ exit: null, json: null, error: { reason: "timeout", message: "the read ran past its 300 s" } }) },
    );
    expect(await refusal(await verb(ada, "inspect", { source: "parts/bracket.xbf", ref: "#p9" }), 400, "not_found"))
      .toMatchObject({ hint: "no part #p9" });
    expect(await refusal(await verb(ada, "inspect", { source: "parts/bracket.xbf" }), 422, "failed"))
      .toMatchObject({ hint: "RuntimeError: the kernel failed" });
    expect(await refusal(await verb(ada, "inspect", { source: "parts/bracket.xbf" }), 422, "failed"))
      .toMatchObject({ reason: "timeout" });
  });

  it("is refused an input that is not its tool's, and a document that is not one", async () => {
    const { ada } = await withModel();
    await pushed(ada, "bracket.py", [["bracket.py", "print()"]]);
    await refusal(await verb(ada, "inspect", { source: "parts/bracket.xbf", colour: "red" }), 400, "bad_request");
    await refusal(await verb(ada, "inspect", { source: "parts/bracket.xbf", verbose: "yes" }), 400, "bad_request");
    await refusal(await verb(ada, "inspect", {}), 400, "bad_request");
    await refusal(await verb(ada, "inspect", ["parts/bracket.xbf"]), 400, "bad_request");
    await refusal(await verb(ada, "inspect", { source: "bracket.py" }), 400, "bad_request");
    // - is standard input, which a call has none of.
    for (const name of ["job", "annotation"]) {
      expect(await refusal(await verb(ada, "snapshot", { source: "parts/bracket.xbf", [name]: "-" }), 400, "bad_request"))
        .toMatchObject({ hint: `${name} is -: give the JSON itself or a file of it: a tool call has no standard input.` });
    }
    await refusal(await verb(ada, "inspect", { source: "other.xbf" }), 404, "not_found");
    await refusal(await verb(ada, "inspect", { source: `${ORIGIN}/p/${newId()}` }), 404, "not_found");
    // Another account's document is not found by its name, id or link.
    await refusal(await verb(await fresh(), "inspect", { source: "parts/bracket.xbf" }), 404, "not_found");
    expect(await machine(ada).requests()).toEqual([]);
  });

  it("answers a snapshot's pictures", async () => {
    const { ada } = await withModel();
    await machine(ada).plan({ report: read({ json: { ok: true, images: 1 } }), files: { "bracket.png": "PNG bytes" } });
    const answer = await verb(ada, "snapshot", { source: "parts/bracket.xbf", width: 640 });
    expect(await answer.json()).toEqual({ report: { ok: true, images: 1 }, images: [{ name: "bracket.png",
                                                                                       png: btoa("PNG bytes") }] });
    const [sent] = await machine(ada).requests();
    expect(sent.request.argv).toEqual(["snapshot", "parts/bracket.xbf", ".out/bracket.png", "--width", "640", "--json"]);
  });

  it("answers an export's signed link, which reads the file an hour", async () => {
    const { ada } = await withModel();
    await machine(ada).plan({ report: read({ stderr: "exported 1 part\n" }), files: { "bracket.step": "ISO-10303-21;" } });
    const answer = await verb(ada, "export", { source: "parts/bracket.xbf", format: "step", tolerance: 0.01 });
    expect(answer.status).toBe(200);
    const { download, said } = await answer.json<{ download: Record<string, any>; said: string[] }>();
    expect(download).toMatchObject({ name: "bracket.step", format: "step", bytes: 13, sha256: await sha256("ISO-10303-21;") });
    expect(said).toEqual(["exported 1 part"]);
    const [sent] = await machine(ada).requests();
    expect(sent.request.argv).toEqual(["export", "parts/bracket.xbf", ".out/bracket.step", "--tolerance", "0.01", "--json"]);

    const url = new URL(download.url);
    expect(url.origin).toBe(ORIGIN);
    expect(Date.parse(download.expires) - Date.now()).toBeGreaterThan((LINK_SECONDS - 60) * 1000);
    // The link is the capability: no caller.
    const file = await call(`${url.pathname}${url.search}`);
    expect(file.status).toBe(200);
    expect(file.headers.get("Content-Disposition")).toBe(`attachment; filename="bracket.step"; filename*=UTF-8''bracket.step`);
    expect(file.headers.get("Cache-Control")).toBe("private, no-store");
    expect(await file.text()).toBe("ISO-10303-21;");
  });
});

describe("an export link", () => {
  async function exported(name = "bracket.step"): Promise<string> {
    const ada = await fresh();
    const id = newId();
    await env.FILES.put(`x/${id}/${name}`, "STEP");
    await env.DB.prepare("INSERT INTO exports (id, account, name, format, bytes, sha256, created) VALUES (?1, ?2, ?3, 'step', 4, ?4, ?5)")
      .bind(id, ada, name, await sha256("STEP"), new Date().toISOString()).run();
    return id;
  }

  function path(link: string): string {
    const url = new URL(link);
    return `${url.pathname}${url.search}`;
  }

  it("holds for its own export and name, signed and within its hour", async () => {
    const id = await exported("bracket v2.step");
    const link = await exportLink(env, ORIGIN, id, "bracket v2.step");
    expect(link.url).toMatch(new RegExp(`^${ORIGIN}/x/${id}/bracket%20v2\\.step\\?e=\\d+&s=[0-9a-f]{64}$`));
    expect(await (await call(path(link.url))).text()).toBe("STEP");

    const url = new URL(link.url);
    const signature = url.searchParams.get("s")!;
    const forged = signature.replace(/^./, signature[0] === "0" ? "1" : "0");
    await refusal(await call(`${url.pathname}?e=${url.searchParams.get("e")}&s=${forged}`), 403, "forbidden");
    await refusal(await call(`${url.pathname}?e=${Number(url.searchParams.get("e")) + 3600}&s=${signature}`), 403, "forbidden");
    await refusal(await call(`/x/${id}/other.step${url.search}`), 403, "forbidden");
    await refusal(await call(`${url.pathname}`), 403, "forbidden");
    // Under another key, no link holds.
    await refusal(await call(path(link.url), { bindings: { ...env, EXPORT_KEY: "another key" } }), 403, "forbidden");
    await refusal(await call(path(link.url), { bindings: { ...env, EXPORT_KEY: undefined } }), 403, "forbidden");
  });

  it("is gone past its hour, or once its file is", async () => {
    const id = await exported();
    const old = await exportLink(env, ORIGIN, id, "bracket.step", Date.now() - (LINK_SECONDS + 1) * 1000);
    await refusal(await call(path(old.url)), 410, "gone");
    const link = await exportLink(env, ORIGIN, id, "bracket.step");
    await env.FILES.delete(`x/${id}/bracket.step`);
    await refusal(await call(path(link.url)), 410, "gone");
    const unknown = await exportLink(env, ORIGIN, newId(), "bracket.step");
    await refusal(await call(path(unknown.url)), 410, "gone");
  });

  it("is gone while its owner's account is suspended, and back once the suspension is lifted", async () => {
    const id = await exported();
    const owner = await env.DB.prepare("SELECT account FROM exports WHERE id = ?1").bind(id).first<string>("account");
    const link = await exportLink(env, ORIGIN, id, "bracket.step");
    await env.DB.prepare("UPDATE accounts SET suspended = ?1, suspended_reason = 'Spam' WHERE id = ?2")
      .bind(new Date().toISOString(), owner).run();
    await refusal(await call(path(link.url)), 410, "gone");
    await env.DB.prepare("UPDATE accounts SET suspended = NULL, suspended_reason = NULL WHERE id = ?1").bind(owner).run();
    expect(await (await call(path(link.url))).text()).toBe("STEP");
  });

  it("is not signed without the service's key", async () => {
    await expect(exportLink({ ...env, EXPORT_KEY: undefined }, ORIGIN, newId(), "a.step")).rejects.toThrow("EXPORT_KEY");
  });
});
