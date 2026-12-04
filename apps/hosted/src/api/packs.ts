/** An account's packs: which it lacks, and one uploaded (`/v1/packs`). A pack is gzip members back to back, named
 * by its bytes' SHA-256, and held once by an account whatever names it. */

import { json, lengthOf, readAtMost, refuse } from "../http";
import { limitsOf } from "../storage";
import type { Context } from "../worker";
import { accountOf, storageOf } from "./common";
import { MAX_PACKS } from "./manifest";

const HEX_SHA256 = /^[0-9a-f]{64}$/;

/** `POST /v1/packs/missing {"packs": [...]}`: the ones the account holds no copy of, each once, sorted. */
export async function missingPacks(context: Context): Promise<Response> {
  const length = lengthOf(context.request);
  const most = MAX_PACKS * 70 + 1024;
  if (length !== null && length > most) return refuse("too_large", `Ask after at most ${MAX_PACKS} packs at once.`);
  const body = await readAtMost(context.request, length ?? most, most);
  if (body === null) return refuse("too_large", `Ask after at most ${MAX_PACKS} packs at once.`);
  let packs: unknown;
  try {
    packs = (JSON.parse(new TextDecoder().decode(body)) as { packs?: unknown })?.packs;
  } catch {
    packs = undefined;
  }
  if (!Array.isArray(packs) || packs.length > MAX_PACKS || !packs.every((pack) => typeof pack === "string" && HEX_SHA256.test(pack))) {
    return refuse("bad_request", `The body is {"packs": [...]}: at most ${MAX_PACKS} pack ids, each the lowercase hex SHA-256 of a pack's bytes.`);
  }
  return json(200, { missing: await storageOf(context).missingPacks(accountOf(context), packs) });
}

/** `PUT /v1/packs/<pack id>`: a pack, its `Content-Length` given; `201 {"pack", "bytes"}`. */
export async function putPack(context: Context): Promise<Response> {
  const { request } = context;
  const pack = context.params.pack;
  if (!HEX_SHA256.test(pack)) return refuse("bad_request", "A pack id is the lowercase hex SHA-256 of the pack's bytes.");
  const most = limitsOf(context.env).packBytes;
  const length = lengthOf(request);
  if (length === null) return refuse("length_required", "Send Content-Length.");
  if (length > most) return refuse("too_large", `A pack is at most ${most} bytes.`);
  // Packs are counted against the stored bytes when a commit names them; held and named by none, at most one
  // commit's worth more than that is taken, until the sweep.
  const storage = storageOf(context);
  const account = accountOf(context);
  const limits = limitsOf(context.env);
  const holding = await storage.heldBytes(account);
  if (holding + length > limits.storedBytes + limits.commitBytes) {
    return refuse("quota_exceeded", `This account holds ${holding} bytes of packs, past its ${limits.storedBytes} `
      + "and one commit's more: commit what is uploaded, or delete files you no longer need.",
                  { used: await storage.storedBytes(account), limit: limits.storedBytes });
  }
  const body = await readAtMost(request, length, most);
  if (body === null) return refuse("too_large", `A pack is at most ${most} bytes.`);
  const data = body.byteLength === body.buffer.byteLength ? body.buffer as ArrayBuffer : body.slice().buffer;
  const kept = await storage.putPack(account, pack, data, body.byteLength);
  if (!kept) return refuse("bad_pack", "The body's SHA-256 is not its pack id.");
  return json(201, kept);
}
