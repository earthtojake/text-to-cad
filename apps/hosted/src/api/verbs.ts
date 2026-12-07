/** Reads of a document on the account's machine: `POST /v1/inspect`, `/v1/snapshot`, `/v1/dfm` and `/v1/export`. Each
 * takes its tool's input (the catalogue's arguments for the hosted server, `src/mcp/tools.generated.json`) and runs
 * the command with `--json` on the machine, the document placed at its name, in the account's queue and within the
 * build's cap: so its answer is the command's own. */

import { shareDown, shareGone } from "../abuse";
import catalogue from "../mcp/tools.generated.json";
import { json, readAtMost, refuse } from "../http";
import { newId } from "../ids";
import { machineLimits } from "../objects/account";
import type { ReadJob, ReadResult } from "../objects/runs";
import type { FileRow, HostedStorage } from "../storage";
import type { Context } from "../worker";
import { accountObject, once, refusedAnswer } from "./builds";
import { accountOf, storageOf } from "./common";
import { exportLink } from "./exports";
import { named } from "./names";

/** The most pictures a snapshot answers, and the largest. */
export const MAX_IMAGES = 8;
export const MAX_IMAGE_BYTES = 4 * 1024 * 1024;
/** The refusals of a command's own that pass through, as `400` with their reason. */
const PASSED = new Set(["wrong_type", "invalid_argument", "not_found", "usage"]);

interface Argument {
  name: string;
  servers: string[];
  position?: number;
  flag?: string;
  required: boolean;
  schema: { type: string; items?: { type: string }; enum?: unknown[] };
}

interface Tool {
  name: string;
  command: string;
  arguments: Argument[];
}

/** Each command's arguments as the hosted server offers them. */
const HOSTED = new Map((catalogue as { tools: Tool[] }).tools.map((tool) => [tool.command, {
  tool: tool.name, arguments: tool.arguments.filter((argument) => argument.servers.includes("hosted")),
}]));

/** Whether `value` is of the argument's schema's type. */
function typed(value: unknown, schema: Argument["schema"]): boolean {
  switch (schema.type) {
    case "string":
      return typeof value === "string" && (!schema.enum || schema.enum.includes(value));
    case "number":
      return typeof value === "number" && Number.isFinite(value);
    case "integer":
      return Number.isInteger(value);
    case "boolean":
      return typeof value === "boolean";
    case "array":
      return Array.isArray(value) && value.every((item) => (schema.items?.type === "array"
        ? Array.isArray(item) && item.every((part) => typeof part === "string" || typeof part === "number")
        : typeof item === "string"));
    default:
      return false;
  }
}

/** A document as a read places it: its owner's file at a revision, placed at `as`; and the share it was named by. */
export interface Placed {
  owner: string;
  file: string;
  revision: number;
  as: string;
  share: string | null;
}

/** A page's link of this service's form: `<origin>/p/<id>`, a share's or a document's (only the id says which). */
const PAGE_LINK = /^https?:\/\/[^/]+\/p\/([A-Za-z0-9_-]{22})$/;

/** How a caller names a document: its path in the account, or a link; what a refusal says. */
export const NAMED_BY = "its path in your account (parts/bracket.xbf) or a link (https://cad.fun/p/<id>)";

/** The caller's own file `source` names: by its path in the account (its `name`) or its page's link
 * (`<origin>/p/<id>`); null for none. */
export async function ownFile(storage: HostedStorage, account: string, source: string): Promise<FileRow | null> {
  const id = PAGE_LINK.exec(source)?.[1];
  return id !== undefined ? storage.fileById(account, id)
    : "problem" in named(source) ? null : storage.file(account, source);
}

/** The document a read places: a share's revision by its link (anyone's, for any signed-in caller), or the caller's
 * own file by its link or its path (`ownFile`). */
export async function documentOf(context: Context, source: string): Promise<Placed | Response> {
  const share = PAGE_LINK.exec(source)?.[1];
  if (share) {
    if (await shareDown(context.env, share)) return shareGone();
    const row = await context.env.DB.prepare(
      "SELECT s.account, s.file, s.revision, f.name FROM shares s JOIN files f ON f.id = s.file WHERE s.id = ?1",
    ).bind(share).first<{ account: string; file: string; revision: number; name: string }>();
    if (row) return { owner: row.account, file: row.file, revision: row.revision, as: row.name.split("/").at(-1)!, share };
  }
  const row = await ownFile(storageOf(context), accountOf(context), source);
  // A page's link of neither, a share deleted or another account's document alike: said the same, which names neither.
  if (!row && share) return refuse("not_found", "No share has this link, and no document of yours.");
  if (!row) return refuse("not_found", `You have no document ${JSON.stringify(source)}: name it by ${NAMED_BY}.`);
  if (row.kind === "py") return refuse("bad_request", `${row.name} is a module: read a document it builds.`);
  return { owner: accountOf(context), file: row.id, revision: row.revision, as: row.name, share: null };
}

/** The command's words for a read of `command` with `input`, its document placed at `placed`; or why the input is
 * not one. Each option is its flag (a repeated one once an item), each positional in its place; `--json` last. An
 * export's format is its file's suffix, and every file written goes to `.out/`, which no name of an account's is. */
function argvOf(command: string, input: Record<string, unknown>, placed: string | null): string[] | string {
  const offered = HOSTED.get(command)!.arguments;
  const known = new Set(offered.map((argument) => argument.name));
  const unknown = Object.keys(input).find((name) => !known.has(name));
  if (unknown !== undefined) return `cad_${command} takes no argument ${JSON.stringify(unknown)}.`;
  const positional: string[] = [];
  const flags: string[] = [];
  for (const argument of offered) {
    const value = input[argument.name];
    if (value === undefined || value === null) {
      if (argument.required) return `cad_${command} needs ${argument.name}.`;
      continue;
    }
    if (!typed(value, argument.schema)) return `${argument.name} is not of its type (${argument.schema.type}).`;
    if ((argument.name === "job" || argument.name === "annotation") && value === "-") {
      // - is the command's standard input, which the machine's run has none of.
      return `${argument.name} is -: give the JSON itself or a file of it: a tool call has no standard input.`;
    }
    if (argument.name === "source") continue;
    if (command === "export" && argument.name === "format") continue;
    if (argument.position !== undefined) {
      positional[argument.position] = String(value);
    } else if (argument.flag) {
      if (argument.schema.type === "boolean") {
        if (value) flags.push(argument.flag);
      } else if (Array.isArray(value)) {
        for (const item of value) flags.push(argument.flag, ...(Array.isArray(item) ? item.map(String) : [String(item)]));
      } else {
        flags.push(argument.flag, String(value));
      }
    }
  }
  const stem = placed ? placed.split("/").at(-1)!.replace(/\.[^.]+$/, "") : "snapshot";
  const words = [command, ...(placed ? [placed] : []), ...positional.slice(1).filter((word) => word !== undefined)];
  if (command === "snapshot") words.push(...(input.job !== undefined ? ["--out", ".out/"] : [`.out/${stem}.png`]));
  if (command === "export") words.push(`.out/${stem}.${input.format as string}`);
  return [...words, ...flags, "--json"];
}

/** The machine's answer to a read as the route answers it: the command's refusal (`400`), the work's failure
 * (`422`), or `null` for a read that ran. */
function failedAnswer(result: ReadResult): Response | null {
  if (result.error) {
    return json(422, { error: "failed", hint: `The read did not finish: ${result.error.message}.`, reason: result.error.reason });
  }
  if (result.exit === 0) return null;
  const said = (result.json ?? {}) as { reason?: unknown; error?: unknown };
  const hint = typeof said.error === "string" ? said.error : result.stderr.trim().split("\n").at(-1) || "the command failed";
  if (typeof said.reason === "string" && PASSED.has(said.reason)) return json(400, { error: said.reason, hint });
  return json(422, { error: "failed", hint, ...(typeof said.reason === "string" ? { reason: said.reason } : {}) });
}

/** A read's route: `POST /v1/<command>` with its tool's input. */
function verb(command: "inspect" | "snapshot" | "dfm" | "export") {
  return async (context: Context): Promise<Response> => {
    const { env, request, url } = context;
    const raw = await readAtMost(request, 1 << 20, 1 << 20);
    let input: unknown = null;
    try {
      input = raw ? JSON.parse(new TextDecoder("utf-8", { fatal: true, ignoreBOM: false }).decode(raw)) : null;
    } catch {
      input = null;
    }
    if (!input || typeof input !== "object" || Array.isArray(input)) {
      return refuse("bad_request", `The body is cad_${command}'s input, a JSON object of its arguments.`);
    }
    const given = input as Record<string, unknown>;
    let place: ReadJob["place"] = null;
    if (given.source !== undefined) {
      if (typeof given.source !== "string") return refuse("bad_request", `source is ${NAMED_BY}.`);
      const found = await documentOf(context, given.source);
      if (found instanceof Response) return found;
      place = { owner: found.owner, file: found.file, revision: found.revision, as: found.as };
    }
    const argv = argvOf(command, given, place?.as ?? null);
    if (typeof argv === "string") return refuse("bad_request", argv);

    const account = accountOf(context);
    const id = newId();
    let keep: ReadJob["keep"] = { inline: { files: MAX_IMAGES, bytes: MAX_IMAGE_BYTES } };
    if (command === "export") {
      const stem = place!.as.split("/").at(-1)!.replace(/\.[^.]+$/, "");
      keep = { export: { id, name: `${stem}.${given.format as string}`, format: given.format as string } };
    }
    const job: ReadJob = { kind: "read", id, account, argv, place, keep, seconds: machineLimits(env).buildSeconds };
    const object = accountObject(env, account);
    const result = await once(() => object.read(job));
    if ("refused" in result) return refusedAnswer(result);
    const failed = failedAnswer(result);
    if (failed) return failed;

    switch (command) {
      case "snapshot": {
        const images = result.files.filter((file) => file.name.endsWith(".png"))
          .map((file) => ({ name: file.name.split("/").at(-1)!, png: base64(file.data!) }));
        return json(200, { report: result.json, images });
      }
      case "export": {
        const [file] = result.files;
        if (!file || !("export" in keep)) return json(422, { error: "failed", hint: "The export wrote no file." });
        const link = await exportLink(env, url.origin, id, keep.export.name);
        return json(200, {
          download: { url: link.url, expires: link.expires, name: keep.export.name, format: keep.export.format,
                      bytes: file.bytes, sha256: file.sha256 },
          said: result.stderr.split("\n").filter((line) => line.trim()),
        });
      }
      default:
        return json(200, result.json);
    }
  };
}

function base64(bytes: Uint8Array): string {
  let text = "";
  for (let at = 0; at < bytes.byteLength; at += 0x8000) {
    text += String.fromCharCode(...bytes.subarray(at, at + 0x8000));
  }
  return btoa(text);
}

export const inspectRoute = verb("inspect");
export const snapshotRoute = verb("snapshot");
export const dfmRoute = verb("dfm");
export const exportRoute = verb("export");
