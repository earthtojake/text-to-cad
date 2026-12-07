/** What a page reads of a document's revision, which the machine made of the document as it built it (`runs.ts`):
 * each piece by the name the page asks for it by, read-only, as every server of a page's pieces answers it
 * (`GET <route>?producer=<module>&kind=<kind>&id=<name>&id=...`, `@cad/core`'s `createDerivedClient`, held to
 * `packages/core/src/lib/xbf/derived-wire.json`). The owner reads a revision of their document
 * (`/v1/documents/<id>/pieces?revision=`), anyone a share's pinned one (`/v1/shares/<id>/pieces`).
 *
 * An answer is per name four bytes, little-endian, of the piece's length (NONE: not held; LATER: ask again), then its
 * bytes. It goes as one gzip stream made of the pieces' members as they are kept, never compressed again: a member's
 * deflate blocks end on a byte (`cad._internal.pieces.joinable`), so its blocks, cut of its header, last block and
 * trailer, follow one another in one deflate stream, the lengths between them in stored blocks, and the stream's
 * CRC-32 is the members' trailers' combined. Sent `Content-Encoding: gzip` to a client that takes it, which a
 * browser inflates as it reads; inflated here for one that does not (the MCP server's `cad_http`, which hands the
 * page the gzip as it is where the answer fits one reply). */

import { shareDown, shareGone } from "../abuse";
import { refuse } from "../http";
import { MESHER, pageModule } from "../objects/runs";
import type { PiecesIndex } from "../storage";
import type { Context } from "../worker";
import { accountOf, storageOf } from "./common";
import { PIECE_KINDS } from "./manifest";
import { readLimited, shareOf } from "./shares";
import { bytesOf, crc32, held, type PackRead } from "./zip";

/** The most names one read asks for (cad's `derived.IDS`). */
export const PIECE_IDS = 256;
/** The kinds a page asks for: the pieces kept, and its facts, which the service keeps none of (each is NONE). */
const KINDS = new Set([...Object.keys(PIECE_KINDS), "fact"]);
const NONE = 0xFFFFFFFF;
const LATER = 0xFFFFFFFE;
/** `answerBytes`: the most bytes one answer is, its lengths among them, before a piece that would pass them is left
 * for the next read with every name after it, the answer's first piece but: so that an answer fits one `cad_http`
 * reply (4 MiB) unless one piece does not. (The tests lower it.) */
export const answering = { answerBytes: 4 * 1024 * 1024 - 4 * PIECE_IDS };
const HEADER = new Uint8Array([0x1f, 0x8b, 0x08, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xff]);
const MEMBER_END = [0x00, 0x00, 0xff, 0xff, 0x03, 0x00];
// A member's header, and its last block and trailer, which its blocks are cut of.
const HEAD = 10;
const TAIL = 2 + 8;
// The last block of the stream: an empty stored one.
const LAST = new Uint8Array([0x01, 0x00, 0x00, 0xff, 0xff]);
// A revision's index is read once a minute an isolate at most: a document is read in many reads of 128 names.
const INDEX_MS = 60 * 1000;
const INDEXES = 32;
const indexes = new Map<string, { until: number; index: Promise<PiecesIndex | null> }>();

/** `GET /v1/documents/<id>/pieces?revision=&producer=&kind=&id=...`: the owner's document's pieces at `revision`
 * (its current one by default). */
export async function documentPieces(context: Context): Promise<Response> {
  const asked = askedOf(context);
  if ("refusal" in asked) return asked.refusal;
  const storage = storageOf(context);
  const account = accountOf(context);
  const row = await storage.fileById(account, context.params.id);
  if (!row || row.kind === "py") return refuse("not_found", "You have no document of this id.");
  const revision = revisionOf(context, row.revision);
  if (revision === null) return refuse("bad_request", "revision is one of the document's, 1 to its current one.");
  return answered(context, asked, await indexOf(context, account, row.id, revision), storage.packReader(account));
}

/** `GET /v1/shares/<id>/pieces?revision=&producer=&kind=&id=...` (public): the share's pieces, of its pinned revision
 * alone (`revision`, where given, must be it). */
export async function sharePieces(context: Context): Promise<Response> {
  const { id } = context.params;
  if (await shareDown(context.env, id)) return shareGone();
  const asked = askedOf(context);
  if ("refusal" in asked) return asked.refusal;
  const share = await shareOf(context, id);
  if (!share) return refuse("not_found", "No share has this id: it was deleted, or never existed.");
  const slow = await readLimited(context);
  if (slow) return slow;
  if (revisionOf(context, share.revision, share.revision) === null) {
    return refuse("not_found", "This share is of another revision now: read the share again.");
  }
  return answered(context, asked, await indexOf(context, share.account, share.file, share.revision),
                  storageOf(context).packReader(share.account));
}

interface Asked { producer: string; kind: string; ids: string[] }

/** What a read asks: its module, its kind and its names; or why it is refused. */
function askedOf(context: Context): Asked | { refusal: Response } {
  const query = context.url.searchParams;
  const ids = query.getAll("id");
  if (ids.length > PIECE_IDS) return { refusal: refuse("bad_request", `A read of pieces names up to ${PIECE_IDS} of them.`) };
  const kind = query.get("kind") ?? "";
  if (!KINDS.has(kind)) return { refusal: refuse("bad_request", `A piece is one of ${[...KINDS].join(", ")}.`) };
  return { producer: query.get("producer") ?? "", kind, ids };
}

/** The read's revision: `?revision=`, a whole number from 1 to `most` (`only`, where given, the one it may be), or
 * `most` where it names none; null where it names another. */
function revisionOf(context: Context, most: number, only?: number): number | null {
  const text = context.url.searchParams.get("revision");
  if (text === null || text === "") return most;
  const revision = Number(text);
  if (!/^[1-9][0-9]*$/.test(text) || revision > most || (only !== undefined && revision !== only)) return null;
  return revision;
}

/** A revision's pieces' index, read once a minute an isolate at most. */
function indexOf(context: Context, account: string, file: string, revision: number): Promise<PiecesIndex | null> {
  const key = `${account}/${file}/${revision}`;
  const now = Date.now();
  const kept = indexes.get(key);
  if (kept && kept.until > now) return kept.index;
  const index = storageOf(context).readPieces(account, file, revision).catch(() => null);
  indexes.delete(key);
  indexes.set(key, { until: now + INDEX_MS, index });
  while (indexes.size > INDEXES) indexes.delete(indexes.keys().next().value!);
  return index;
}

/** The answer of `asked` of `index`'s pieces, its members read with `read`: for this release's page alone, its
 * structure where made for its module, its meshes where made as this release's machine makes them (`MESHER`),
 * whatever module they were made beside. */
async function answered(context: Context, asked: Asked, index: PiecesIndex | null, read: PackRead): Promise<Response> {
  if (asked.producer !== await pageModule(context.env)) {
    return refuse("conflict", "These pieces are for this release's page: reload the page.");
  }
  const structures = index?.producer === asked.producer;
  const meshes = index?.mesher === MESHER;
  if (!index || (!structures && !meshes)) {
    return refuse("not_found", "This revision has no pieces this page reads: the page derives them itself.");
  }
  const readable = asked.kind === "structure" ? structures : asked.kind === "mesh" && meshes;
  const pieces = (readable && (index.pieces as Record<string, PiecesIndex["pieces"]["mesh"]>)[asked.kind]) || {};
  const stream = streamOf(gzipOf(asked.ids, pieces, held(read)));
  const headers: Record<string, string> = {
    "Content-Type": "application/octet-stream",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    Vary: "Accept-Encoding",
  };
  const gzip = (context.request.headers.get("Accept-Encoding") ?? "").split(",")
    .some((coding) => /^(gzip|\*)(;|$)/i.test(coding.trim()) && !/;\s*q=0(\.0*)?\s*$/i.test(coding));
  if (!gzip) return new Response(stream.pipeThrough(new DecompressionStream("gzip")), { status: 200, headers });
  return new Response(stream, { status: 200, headers: { ...headers, "Content-Encoding": "gzip" }, encodeBody: "manual" });
}

/** The answer's gzip stream, a piece at a time (see the module). A member not of its form is answered NONE. */
async function* gzipOf(ids: string[], pieces: NonNullable<PiecesIndex["pieces"]["mesh"]>, read: PackRead):
  AsyncGenerator<Uint8Array> {
  yield HEADER;
  let crc = 0;
  let size = 0;
  let answer = 0;
  let any = false;
  let later = false;
  let lengths: number[] = [];
  const said = (length: number) => {
    lengths.push(length & 0xff, (length >>> 8) & 0xff, (length >>> 16) & 0xff, length >>> 24);
    answer += 4;
  };
  // The lengths said since the last member, as one stored block, which ends on a byte as a member's blocks do.
  const flushed = () => {
    const data = new Uint8Array(lengths);
    lengths = [];
    crc = crc32(data, crc);
    size += data.byteLength;
    return storedBlock(data);
  };
  for (const id of ids) {
    const entry = later ? undefined : Object.hasOwn(pieces, id) ? pieces[id] : undefined;
    if (later || !entry) {
      said(later ? LATER : NONE);
      continue;
    }
    if (any && answer + 4 + entry.bytes > answering.answerBytes) {
      later = true;
      said(LATER);
      continue;
    }
    const length = entry.at.reduce((sum, [, , bytes]) => sum + bytes, 0);
    const member = length >= HEAD + 4 + TAIL ? await bytesOf(entry.at, 0, length, read) : null;
    const trailer = member && new DataView(member.buffer, member.byteOffset + length - 8, 8);
    if (!member || !trailer || HEADER.some((byte, at) => member[at] !== byte)
        || MEMBER_END.some((byte, at) => member[length - 14 + at] !== byte)
        || trailer.getUint32(4, true) !== entry.bytes % 2 ** 32) {
      said(NONE);
      continue;
    }
    said(entry.bytes);
    yield flushed();
    yield member.subarray(HEAD, length - TAIL);
    crc = crc32Combine(crc, trailer.getUint32(0, true), entry.bytes);
    size += entry.bytes;
    answer += entry.bytes;
    any = true;
  }
  if (lengths.length) yield flushed();
  const end = new Uint8Array(LAST.byteLength + 8);
  end.set(LAST);
  const view = new DataView(end.buffer);
  view.setUint32(LAST.byteLength, crc, true);
  view.setUint32(LAST.byteLength + 4, size % 2 ** 32, true);
  yield end;
}

/** `data` as stored deflate blocks, none the last (RFC 1951, 3.2.4). */
function storedBlock(data: Uint8Array): Uint8Array {
  const blocks = Math.max(1, Math.ceil(data.byteLength / 0xffff));
  const out = new Uint8Array(data.byteLength + 5 * blocks);
  let at = 0;
  for (let from = 0; from < data.byteLength || at === 0; from += 0xffff) {
    const part = data.subarray(from, from + 0xffff);
    out.set([0x00, part.byteLength & 0xff, part.byteLength >>> 8, ~part.byteLength & 0xff, (~part.byteLength >>> 8) & 0xff], at);
    out.set(part, at + 5);
    at += 5 + part.byteLength;
  }
  return out;
}

const POLY = 0xedb88320;

/** a(x) b(x) modulo p(x), CRC-32's polynomial, bits reflected (zlib's `multmodp`). */
function multmodp(a: number, b: number): number {
  let m = 0x80000000;
  let p = 0;
  for (;;) {
    if (a & m) {
      p ^= b;
      if ((a & (m - 1)) === 0) break;
    }
    m >>>= 1;
    b = b & 1 ? (b >>> 1) ^ POLY : b >>> 1;
  }
  return p >>> 0;
}

/** x^(2^k) modulo p(x), for k from 0 to 31 (zlib's `x2n_table`). */
const X2N = (() => {
  const table: number[] = [];
  let p = 0x40000000; // x^1
  table.push(p);
  for (let n = 1; n < 32; n += 1) table.push(p = multmodp(p, p));
  return table;
})();

/** x^(n 2^k) modulo p(x) (zlib's `x2nmodp`). */
function x2nmodp(n: number, k: number): number {
  let p = 0x80000000; // x^0
  while (n > 0) {
    if (n % 2) p = multmodp(X2N[k & 31], p);
    n = Math.floor(n / 2);
    k += 1;
  }
  return p;
}

/** The CRC-32 of bytes whose first part's is `first` and whose second part, `length` bytes, is `second` (zlib's
 * `crc32_combine`). */
export function crc32Combine(first: number, second: number, length: number): number {
  return (multmodp(x2nmodp(length, 3), first) ^ second) >>> 0;
}

function streamOf(chunks: AsyncGenerator<Uint8Array>): ReadableStream<Uint8Array> {
  return new ReadableStream<Uint8Array>({
    async pull(controller) {
      const { done, value } = await chunks.next();
      if (done) controller.close();
      else controller.enqueue(value);
    },
    async cancel() {
      await chunks.return(undefined);
    },
  }, { highWaterMark: 0 });
}
