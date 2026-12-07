/** The MCP server's tools: each a route of the service called as the token's account, with its scope.
 *
 * - The verb tools, `cad_inspect`, `cad_snapshot`, `cad_export` and `cad_dfm`, are listed from the one catalogue
 *   (`tools.generated.json`, read off the commands' parsers) with the arguments it gives the hosted server, as `cad mcp`
 *   lists its own; each is its read's route (`POST /v1/<verb>`), which runs the command on the account's machine.
 * - `cad_build` (`tasks.ts`) is `POST /v1/builds`; `cad_clone` is `POST /v1/clone`; `cad_list` is `GET /v1/files`;
 *   `cad_delete` deletes a file as `DELETE /v1/files/<name>` does, and says how many shares went with it;
 *   `cad_upload` puts a file in the account as an upload does (`api/uploads.ts`): bytes in hand committed at once, any
 *   others by the upload link it answers (`POST /v1/uploads`).
 * - `cad_open` and `cad_show` show a document (`views.ts`): `cad_open` mounts the CAD app's page where the app shows
 *   MCP Apps (`app.ts`), and answers its link for one that does not; `cad_sync` and `cad_http` are the page's own
 *   calls, never an agent's. */

import catalogue from "./tools.generated.json";
import { cloneRoute } from "../api/clone";
import { accountOf, storageOf } from "../api/common";
import { listFiles } from "../api/files";
import { KINDS, named } from "../api/names";
import { newUpload, uploaded } from "../api/uploads";
import { NAMED_BY, dfmRoute, documentOf, exportRoute, inspectRoute, ownFile, snapshotRoute } from "../api/verbs";
import type { Scope } from "../auth/scopes";
import { limitsOf } from "../storage";
import type { Handler } from "../worker";
import { answered, contextOf, outcome, refused, routed, type Content, type McpCall, type Structured, type ToolResult }
  from "./calls";
import { http, launchOf, mounting } from "./app";
import { cadBuild, type Task } from "./tasks";
import { MAX_WATCHED, viewId, viewsOf, watchable, whoOpens, type Shown } from "./views";

/** A tool as the server lists it, and what it needs and does. */
export interface Tool {
  name: string;
  title: string;
  description: string;
  inputSchema: Structured;
  outputSchema?: Structured;
  annotations: Structured;
  execution?: { taskSupport: "optional" | "required" | "forbidden" };
  _meta?: Structured;
  /** Whether it mounts the CAD app's page (`app.ts`), whose resource its listing names. */
  mounts?: true;
  /** The scope a call needs. */
  scope: Scope;
  /** Whether the server checks a call's arguments against the input schema (a verb's route checks its own). */
  checked: boolean;
  run(call: McpCall, args: Structured, task: boolean): Promise<ToolResult | { task: Task }>;
}

const READ_ONLY = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };
/** The arguments a document is named by. */
const SOURCE = {
  type: "string",
  description: "The document: its path in your account (parts/bracket.xbf) or a link (https://cad.fun/p/<id>: your "
    + "own document's or a share's).",
};

function object(properties: Record<string, Structured>, required: string[] = []): Structured {
  return { type: "object", properties, ...(required.length ? { required } : {}), additionalProperties: false };
}

// ---- the verb tools, from the catalogue --------------------------------------------------------------------------

interface Entry {
  name: string;
  title: string;
  command: "inspect" | "snapshot" | "export" | "dfm";
  description: string;
  servers: string[];
  annotations: Record<string, Structured>;
  outputSchema: Structured;
  arguments: { name: string; servers: string[]; required: boolean; schema: Structured }[];
}

const ROUTES: Record<Entry["command"], Handler> = {
  inspect: inspectRoute, snapshot: snapshotRoute, export: exportRoute, dfm: dfmRoute,
};

/** The verb tools as the hosted server lists them: each its arguments here as its input schema. */
export function catalogued(): Tool[] {
  return (catalogue as { tools: Entry[] }).tools.filter((entry) => entry.servers.includes("hosted")).map((entry) => {
    const offered = entry.arguments.filter((argument) => argument.servers.includes("hosted"));
    const inputSchema = object(Object.fromEntries(offered.map((argument) => [argument.name, argument.schema])),
                               offered.filter((argument) => argument.required).map((argument) => argument.name));
    return {
      name: entry.name, title: entry.title, description: entry.description, inputSchema,
      outputSchema: entry.outputSchema, annotations: entry.annotations.hosted, scope: "cad:read", checked: false,
      run: (call, args) => verb(call, entry.command, args),
    };
  });
}

/** A read on the account's machine: the command's JSON; a snapshot's pictures as images beside its report, an
 * export's link as a link. */
async function verb(call: McpCall, command: Entry["command"], args: Structured): Promise<ToolResult> {
  const got = await outcome(await routed(call, ROUTES[command], "POST", `/v1/${command}`, args));
  if ("refusal" in got) return got.refusal;
  if (command === "snapshot") {
    const { report, images } = got.body as { report: Structured; images: { name: string; png: string }[] };
    const pictures: Content[] = images.map((image) => ({ type: "image", data: image.png, mimeType: "image/png" }));
    return answered({ report }, JSON.stringify(report), pictures);
  }
  if (command === "export") {
    const download = got.body.download as { url: string; name: string; expires: string };
    return answered(got.body, JSON.stringify(got.body), [{ type: "resource_link", uri: download.url, name: download.name,
      mimeType: "application/octet-stream", description: `The exported file; the link works until ${download.expires}.` }]);
  }
  return answered(got.body);
}

// ---- building ----------------------------------------------------------------------------------------------------

const BUILD_RESULT = {
  type: "object",
  properties: {
    build: { type: "string" },
    state: { type: "string", enum: ["queued", "running", "done", "failed", "cancelled"] },
    name: { type: "string" },
    revision: { type: ["integer", "null"] },
    seconds: { type: ["number", "null"] },
    warm: { type: ["boolean", "null"] },
    exit: { type: ["integer", "null"] },
    models: { type: "array", items: { type: "object" } },
    files: { type: "array", items: { type: "object" } },
    left_out: { type: "array", items: { type: "object" } },
    stdout: { type: "string" },
    stderr: { type: "string" },
    error: { type: ["object", "null"] },
  },
  required: ["build", "state"],
};

const BUILD: Tool = {
  name: "cad_build",
  title: "Build",
  description: "Build CAD models on cad.fun: run one Python module of your account (build123d, with cad's model "
    + "decorators) on your account's machine, as `cad run` runs it, and keep each document it writes as a file of "
    + "your account. Send the module's whole text in code each time; with no code its current revision runs again. "
    + "Name in inputs the files of your account it reads (a STEP, a mesh): each is placed at its name beside it. "
    + "Answers each model's line and its document's link (https://cad.fun/p/<id>). A build runs 300 s at most; one "
    + "still running after 200 s answers its id: call cad_build with {\"build\": \"<id>\"} to wait for it.",
  inputSchema: object({
    name: { type: "string", description: "The module's name in your account, a .py: parts/bracket.py." },
    code: { type: "string", description: "The module's whole text (1,000,000 characters at most), kept as its next "
      + "revision before it runs. Left out, its current revision runs." },
    inputs: { type: "array", items: { type: "string" }, maxItems: 64,
              description: "Files of your account the module reads, by name (never a .py: one module is the build)." },
    build: { type: "string", description: "An earlier build's id, alone: wait for its end instead of starting one." },
  }),
  outputSchema: BUILD_RESULT,
  annotations: { readOnlyHint: false, destructiveHint: false, idempotentHint: false, openWorldHint: false },
  execution: { taskSupport: "optional" },
  scope: "cad:build",
  checked: true,
  run: cadBuild,
};

// ---- showing -----------------------------------------------------------------------------------------------------

const OPEN: Tool = {
  name: "cad_open",
  title: "Open in CAD",
  description: "Open a document to look at: where this app shows MCP Apps, a CAD view of it opens with this answer, "
    + "and follows its rebuilds; the answer is its page's link too (https://cad.fun/p/<id>), "
    + "which shows it in a browser signed in to cad.fun. Call it once; to show another document "
    + "in a view already open, call cad_show, which says whether a view took it.",
  inputSchema: object({ source: SOURCE }, ["source"]),
  outputSchema: object({ link: { type: "string" }, name: { type: "string" }, launch: { type: "object" } },
                       ["link", "name"]),
  annotations: READ_ONLY,
  mounts: true,
  scope: "cad:read",
  checked: true,
  async run(call, args) {
    const shown = await shownOf(call, String(args.source));
    if ("refusal" in shown) return shown.refusal;
    return answered({ link: shown.link, name: shown.name, launch: launchOf(shown.link, shown.kind) },
                    `Where this app shows CAD views, ${shown.name} opens in one with this answer, which follows its `
                    + "rebuilds: call nothing more to show it, and do not call cad_open again for it. To show another "
                    + `document in that view later, call cad_show. Elsewhere, give the person its link: ${shown.link} `
                    + `(${whoOpens(shown.kind)})`);
  },
};

const SHOW: Tool = {
  name: "cad_show",
  title: "Show in CAD",
  description: "Show a document in the CAD view already open, switching it if another document is showing; never "
    + "opens one. Says whether a view took it; with none open, answers the document's link: call cad_open once, or "
    + "give the person the link.",
  inputSchema: object({ source: SOURCE, view: { type: "string", description: "The view to show it in, where several "
    + "are open; the one heard from last by default." } }, ["source"]),
  outputSchema: object({ shown: { type: "boolean" }, view: { type: "string" }, link: { type: "string" } }, ["shown"]),
  annotations: READ_ONLY,
  scope: "cad:read",
  checked: true,
  async run(call, args) {
    const shown = await shownOf(call, String(args.source));
    if ("refusal" in shown) return shown.refusal;
    const view = await viewsOf(contextOf(call, "POST", "/")).showInView(shown, typeof args.view === "string" ? args.view : null);
    if (view === null) {
      return answered({ shown: false, link: shown.link },
                      `no view is open: call cad_open once, or give the person this link: ${shown.link} `
                      + `(${whoOpens(shown.kind)})`);
    }
    return answered({ shown: true, view }, `${shown.name} is shown in view ${view}`);
  },
};

const SYNC: Tool = {
  name: "cad_sync",
  title: "CAD sync",
  description: "A CAD view's own call, about once a second: it says it is open and what it shows, and is answered "
    + "what cad_show asked of it since and the current revision of each document it watches.",
  inputSchema: object({
    view: { type: "string", description: "The view's id, of its own making: 1 to 64 letters, digits, and _ . : -." },
    document: { type: "string", description: "What it shows: a document's or a share's id." },
    watch: { type: "array", items: { type: "string" }, maxItems: MAX_WATCHED,
             description: "Documents of the account whose revisions it follows, by id." },
  }, ["view"]),
  outputSchema: object({ show: { type: ["object", "null"] }, revisions: { type: "object" } }, ["show", "revisions"]),
  annotations: READ_ONLY,
  _meta: { ui: { visibility: ["app"] } },
  scope: "cad:read",
  checked: true,
  async run(call, args) {
    if (!viewId(args.view)) return refused({ error: "bad_request", hint: "view is 1 to 64 letters, digits, and _ . : -." });
    const watched = (args.watch ?? []) as string[];
    if (!watched.every(watchable)) return refused({ error: "bad_request", hint: "watch holds documents' ids." });
    const shows = typeof args.document === "string" ? args.document : null;
    const show = await viewsOf(contextOf(call, "POST", "/")).syncView(args.view, shows);
    const revisions: Record<string, number> = {};
    if (watched.length) {
      const { results } = await call.env.DB.prepare(
        "SELECT id, revision FROM files WHERE account = ?1 AND id IN (SELECT value FROM json_each(?2))",
      ).bind(call.caller.account, JSON.stringify(watched)).all<{ id: string; revision: number }>();
      for (const row of results) revisions[row.id] = row.revision;
    }
    return answered({ show, revisions });
  },
};

const HTTP: Tool = {
  name: "cad_http",
  title: "CAD HTTP request",
  description: "A CAD view's own request of one of cad.fun's reads (its app, the view core's files, a document's or a "
    + "share's manifest and packs), as the token's account; the reply is its HTTP status, headers and base64 body.",
  inputSchema: object({
    method: { type: "string" },
    url: { type: "string" },
    headers: { type: "object", additionalProperties: { type: "string" } },
    body: { type: "string", description: "Base64-encoded request body." },
  }, ["method", "url"]),
  outputSchema: object({ status: { type: "integer" }, headers: { type: "object" }, body: { type: "string" },
                         encoding: { type: "string" } }, ["status", "headers", "body"]),
  annotations: READ_ONLY,
  _meta: { ui: { visibility: ["app"] } },
  scope: "cad:read",
  checked: true,
  run: http,
};

/** The document `source` names, as a view shows it: the caller's own at its private link, or a share at its
 * public one. */
async function shownOf(call: McpCall, source: string): Promise<Shown | { refusal: ToolResult }> {
  const found = await documentOf(contextOf(call, "POST", "/"), source);
  if (found instanceof Response) {
    const got = await outcome(found);
    return { refusal: "refusal" in got ? got.refusal : refused({ error: "failed", hint: "the document was not found" }) };
  }
  const origin = call.env.ORIGIN;
  if (found.share) return { document: found.share, name: found.as, link: `${origin}/p/${found.share}`, kind: "share" };
  return { document: found.file, name: found.as, link: `${origin}/p/${found.file}`, kind: "document" };
}

// ---- the account's files -----------------------------------------------------------------------------------------

const ENTRY = { type: "object", properties: { name: { type: "string" }, kind: { type: "string" },
  link: { type: ["string", "null"] } } };

/** A file as a tool answers it: by its path in the account (`name`) and its link, never its bare id; its share by
 * its link too, never the share's id. */
function entryOf(file: Record<string, unknown>): Record<string, unknown> {
  const { id: _id, share, ...said } = file;
  if (share === undefined) return said;
  if (share === null || typeof share !== "object") return { ...said, share };
  const { id: _share, ...linked } = share as Record<string, unknown>;
  return { ...said, share: linked };
}

const LIST: Tool = {
  name: "cad_list",
  title: "List files",
  description: "List your account's files by name, 200 at a time: documents (.xbf, .step, .stl, .3mf, .glb, .dxf) "
    + "and modules (.py), each with its revision, link and share. Pass next as cursor for the page after.",
  inputSchema: object({
    prefix: { type: "string", description: "Only names that start with it: parts/." },
    kind: { type: "string", enum: Object.keys(KINDS), description: "Only files of this kind." },
    cursor: { type: "string", description: "A list's own next." },
  }),
  outputSchema: object({ files: { type: "array", items: ENTRY }, next: { type: ["string", "null"] } }, ["files", "next"]),
  annotations: READ_ONLY,
  scope: "cad:read",
  checked: true,
  async run(call, args) {
    const query = new URLSearchParams();
    for (const name of ["prefix", "kind", "cursor"]) if (typeof args[name] === "string") query.set(name, args[name] as string);
    const got = await outcome(await routed(call, listFiles, "GET", `/v1/files?${query}`));
    if ("refusal" in got) return got.refusal;
    const listed = got.body as { files: Record<string, unknown>[] };
    return answered({ ...listed, files: listed.files.map(entryOf) });
  },
};

const DELETE: Tool = {
  name: "cad_delete",
  title: "Delete a file",
  description: "Delete a file of your account, by its path or its link: every revision of it, and its share, whose "
    + "link stops working. It cannot be undone.",
  inputSchema: object({ source: { type: "string", description: "A file of your account: its path in your account "
    + "(parts/bracket.xbf) or its link (https://cad.fun/p/<id>)." } }, ["source"]),
  outputSchema: object({ deleted: { type: "string" }, shares: { type: "integer" } }, ["deleted", "shares"]),
  annotations: { readOnlyHint: false, destructiveHint: true, idempotentHint: true, openWorldHint: false },
  scope: "cad:build",
  checked: true,
  async run(call, args) {
    const context = contextOf(call, "DELETE", "/");
    const storage = storageOf(context);
    const account = accountOf(context);
    const source = String(args.source);
    const row = await ownFile(storage, account, source);
    if (!row) return refused({ error: "not_found", hint: `This account has no file ${JSON.stringify(source)}: name it by `
      + `${NAMED_BY}.` });
    const shares = await storage.deleteFile(account, row.id);
    return answered({ deleted: row.name, shares }, `deleted ${row.name}${shares ? ` and its share` : ""}`);
  },
};

/** The most bytes `cad_upload` takes in its call: past it, the app PUTs the file to the upload link it answers. */
export const INLINE_BYTES = 4 * 1024 * 1024;
/** The most bytes one message to the MCP server carries, refused unread past it (`server.ts`): room for the largest
 * honest call, `cad_upload` with `INLINE_BYTES` as base64 (about 5.6 MiB) and its envelope. */
export const MESSAGE_BYTES = 8 * 1024 * 1024;

const UPLOAD: Tool = {
  name: "cad_upload",
  title: "Upload a file",
  description: "Put a file in your account at a name, as cad push does: a document (.xbf, .step or .stp, .stl, .3mf, "
    + ".glb, .dxf) or a module (.py); a name taken gets its next revision. Send its bytes in the call, 4 MiB at most: "
    + "as text for a text file (a STEP, a DXF, a module), else as content, base64. Answers its path and link "
    + "(https://cad.fun/p/<id>; a module has none). With neither, or for a larger file, answers an upload link instead: PUT the file's raw "
    + "bytes to it once, within 15 minutes (curl -T FILE URL), and that answers the same.",
  inputSchema: object({
    name: { type: "string", description: "Its name in your account, with its kind's suffix: parts/motor.step." },
    text: { type: "string", description: "The file's text, as UTF-8 (4 MiB at most)." },
    content: { type: "string", description: "The file's bytes, base64 (4 MiB at most before encoding)." },
  }, ["name"]),
  outputSchema: object({
    ...(ENTRY.properties as Record<string, Structured>),
    revision: { type: "integer" }, bytes: { type: "integer" },
    upload: object({ url: { type: "string" }, expires: { type: "string" }, max_bytes: { type: "integer" } },
                   ["url", "expires", "max_bytes"]),
  }),
  annotations: { readOnlyHint: false, destructiveHint: false, idempotentHint: false, openWorldHint: false },
  scope: "cad:build",
  checked: true,
  async run(call, args) {
    const name = String(args.name);
    const given = named(name);
    if ("problem" in given) return refused({ error: "bad_request", hint: given.problem });
    if (args.text !== undefined && args.content !== undefined) {
      return refused({ error: "bad_request", hint: "cad_upload takes the file as text or as content, not both." });
    }
    const context = contextOf(call, "POST", "/v1/uploads", { name: given.name });
    if (typeof args.text !== "string" && typeof args.content !== "string") {
      const got = await outcome(await newUpload(context));
      if ("refusal" in got) return got.refusal;
      const upload = got.body as { url: string; expires: string; max_bytes: number };
      return answered({ name: given.name, upload }, `PUT the bytes of ${given.name} to ${upload.url} once, before `
        + `${upload.expires} (curl -T FILE '${upload.url}'): it answers the file's path and link.`);
    }
    const most = limitsOf(call.env).commitBytes;
    const inline = Math.min(INLINE_BYTES, most);
    const tooLarge = () => refused(most <= INLINE_BYTES
      ? { error: "too_large", hint: `A file is at most ${most} bytes.` }
      : { error: "too_large", hint: `cad_upload carries ${INLINE_BYTES} bytes at most: call it with the name alone `
          + "for an upload link, and PUT the file to it." });
    let bytes: Uint8Array;
    if (typeof args.text === "string") {
      if (args.text.length > inline) return tooLarge();
      bytes = new TextEncoder().encode(args.text);
    } else {
      const content = String(args.content).replace(/\s+/g, "");
      if (content.length > Math.ceil(inline / 3) * 4) return tooLarge();
      try {
        bytes = Uint8Array.from(atob(content), (character) => character.charCodeAt(0));
      } catch {
        return refused({ error: "bad_request", hint: "content is the file's bytes in base64." });
      }
    }
    if (bytes.byteLength > inline) return tooLarge();
    const got = await outcome(await uploaded(storageOf(context), accountOf(context), given.name,
                                             new Blob([bytes]).stream(), bytes.byteLength, most));
    if ("refusal" in got) return got.refusal;
    const entry = got.body as { name: string; revision: number; link: string | null };
    return answered(entryOf(got.body as Record<string, unknown>), entry.link
      ? `${entry.name} is in your account, revision ${entry.revision}: ${entry.link} (${whoOpens("document")})`
      : `${entry.name} is in your account, revision ${entry.revision}: build it with cad_build.`);
  },
};

const CLONE: Tool = {
  name: "cad_clone",
  title: "Clone a share",
  description: "Copy a share (https://cad.fun/p/<id>) into your account: its document, and its source where it was "
    + "shared with it (the module and the files its build read), under one folder, the share's name by default. "
    + "Answers the files made and each module's text, to edit and build with cad_build.",
  inputSchema: object({
    link: { type: "string", description: "The share's link: https://cad.fun/p/<id>." },
    folder: { type: "string", description: "The folder of your account it goes in: none of its names may be taken." },
  }, ["link"]),
  outputSchema: object({
    folder: { type: "string" }, files: { type: "array", items: ENTRY },
    modules: { type: "array", items: { type: "object", properties: { name: { type: "string" }, code: { type: "string" } } } },
    left_out: { type: "array", items: { type: "object" } },
  }, ["folder", "files", "modules"]),
  annotations: { readOnlyHint: false, destructiveHint: false, idempotentHint: false, openWorldHint: false },
  scope: "cad:build",
  checked: true,
  async run(call, args) {
    const got = await outcome(await routed(call, cloneRoute, "POST", "/v1/clone", args));
    if ("refusal" in got) return got.refusal;
    const cloned = got.body as { files: Record<string, unknown>[] };
    return answered({ ...cloned, files: cloned.files.map(entryOf) });
  },
};

/** Every tool, as `tools/list` answers them. */
export function tools(): Tool[] {
  return [BUILD, ...catalogued(), OPEN, SHOW, LIST, UPLOAD, DELETE, CLONE, SYNC, HTTP];
}

/** A tool as `tools/list` says it; one that mounts the CAD app's page names its resource, `uri`. */
export function listed(tool: Tool, uri: string): Structured {
  const { scope: _scope, checked: _checked, run: _run, mounts, ...said } = tool;
  return mounts ? { ...said, _meta: { ...said._meta, ...mounting(uri) } } : said;
}
