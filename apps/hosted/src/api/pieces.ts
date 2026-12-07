/** What a page reads of a document's revision, which the machine made of the document as it built it (`runs.ts`):
 * each piece by the name the page asks for it by, read-only, as every server of a page's pieces answers it
 * (`GET <route>?producer=<module>&kind=<kind>&id=<name>&id=...`, `@cad/core`'s `createDerivedClient`, held to
 * `packages/core/src/lib/xbf/derived-wire.json`). The owner reads a revision of their document
 * (`/v1/documents/<id>/pieces?revision=`), anyone a share's pinned one (`/v1/shares/<id>/pieces`, counted in a limit
 * of its own beside the share's other reads).
 *
 * An answer is per name four bytes, little-endian, of the piece's length (NONE: not held; LATER: ask again), then its
 * bytes. It goes as one gzip stream made of the pieces' members as they are kept, never compressed again: a member's
 * deflate blocks end on a byte (`cad._internal.pieces.joinable`), so its blocks, cut of its header, last block and
 * trailer, follow one another in one deflate stream, the lengths between them in stored blocks, and the stream's
 * CRC-32 is the members' trailers' combined. Sent `Content-Encoding: gzip` to a client that takes it, which a
 * browser inflates as it reads; inflated here for one that does not, never past what the answer says it holds.
 *
 * A piece is the account's claim about its own document (docs/design/hosted.md, **Files**), so nothing here relies on
 * its bytes: a member is read a range at a time and never held whole; one longer than deflate makes of what it says
 * (`memberMost`), shorter than a member, past its kind's most, or whose header, last block or size (ISIZE) is not as
 * said is answered NONE; and an answer for `cad_http` (`oneReply`) is one reply long at most, a piece longer than that
 * alone NONE, which the page derives. A name asked twice in one read is answered once, NONE the second time. */

import { shareDown, shareGone } from "../abuse";
import { refuse } from "../http";
import { MESHER, pageModule, STRUCTURER } from "../objects/runs";
import type { ManifestFile, PiecesIndex } from "../storage";
import type { Context } from "../worker";
import { accountOf, storageOf } from "./common";
import { MEMBER_LEAST, memberMost, PIECE_KINDS } from "./manifest";
import { readLimited, shareOf } from "./shares";
import { crc32 } from "./zip";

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
// What an answer's gzip holds beside its members: its header, its last block and trailer, and the stored blocks of
// its lengths (each up to its read's names, a block's 5 bytes before each).
const FRAME_BYTES = HEADER.byteLength + LAST.byteLength + 8 + PIECE_IDS * (4 + 5);
// A short range of a pack is read with what follows it, up to this, held for the next range there (the members of a
// build lie back to back); a member is read in ranges of at most SPAN, so a read holds a few of them at once.
const WINDOW = 256 * 1024;
const SPAN = 1024 * 1024;
// A revision's index is read once a minute an isolate at most: a document is read in many reads of 128 names. The
// indexes held, together, are at most INDEX_BYTES as kept (the one read last whatever its length).
const INDEX_MS = 60 * 1000;
const INDEX_BYTES = 8 * 1024 * 1024;
const indexes = new Map<string, { until: number; bytes: number; index: Promise<PiecesIndex | null> }>();

/** A range of a pack the account holds, read alone (`HostedStorage.rangeReader`). */
type RangeRead = (pack: string, offset: number, length: number) => Promise<Uint8Array>;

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
  return answered(context, asked, await indexOf(context, account, row.id, revision), storage.rangeReader(account));
}

/** `GET /v1/shares/<id>/pieces?revision=&producer=&kind=&id=...` (public): the share's pieces, of its pinned revision
 * alone (`revision`, where given, must be it). Counted in a limit of its own (`readLimited`'s "pieces"), so a page's
 * reads of pieces never leave its reads of the share's manifest and packs waiting. */
export async function sharePieces(context: Context): Promise<Response> {
  const { id } = context.params;
  if (await shareDown(context.env, id)) return shareGone();
  const asked = askedOf(context);
  if ("refusal" in asked) return asked.refusal;
  const share = await shareOf(context, id);
  if (!share) return refuse("not_found", "No share has this id: it was deleted, or never existed.");
  const slow = await readLimited(context, "pieces");
  if (slow) return slow;
  if (revisionOf(context, share.revision, share.revision) === null) {
    return refuse("not_found", "This share is of another revision now: read the share again.");
  }
  return answered(context, asked, await indexOf(context, share.account, share.file, share.revision),
                  storageOf(context).rangeReader(share.account));
}

interface Asked { producer: string; kind: string; ids: string[] }

/** What a read asks: its module, its kind and its names; or why it is refused. */
function askedOf(context: Context): Asked | { refusal: Response } {
  const query = context.url.searchParams;
  const ids = query.getAll("id");
  if (ids.length > PIECE_IDS) return { refusal: refuse("bad_request", `A read of the artifacts the viewer needs to draw the document names up to ${PIECE_IDS} of them.`) };
  const kind = query.get("kind") ?? "";
  if (!KINDS.has(kind)) return { refusal: refuse("bad_request", `An artifact the viewer needs to draw the document is one of ${[...KINDS].join(", ")}.`) };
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

/** A revision's pieces' index, read once a minute an isolate at most; those held at most INDEX_BYTES together. */
async function indexOf(context: Context, account: string, file: string, revision: number): Promise<PiecesIndex | null> {
  const key = `${account}/${file}/${revision}`;
  const now = Date.now();
  const kept = indexes.get(key);
  if (kept && kept.until > now) return kept.index;
  indexes.delete(key);
  const read = storageOf(context).readPiecesSized(account, file, revision).catch(() => null);
  const held = { until: now + INDEX_MS, bytes: 0, index: read.then((found) => found?.index ?? null) };
  indexes.set(key, held);
  held.bytes = (await read)?.bytes ?? 0;
  let total = 0;
  for (const each of indexes.values()) total += each.bytes;
  for (const [other, each] of indexes) {
    if (total <= INDEX_BYTES) break;
    if (other === key) continue;
    indexes.delete(other);
    total -= each.bytes;
  }
  return held.index;
}

/** The answer of `asked` of `index`'s pieces, its members read with `read`: for this release's page alone (the module
 * the page names, which the Worker knows the numbers of only for its own), its structure and its meshes where made as
 * this release's machine makes them (`STRUCTURER`, `MESHER`: as its page's module makes them), whatever module they
 * were made beside. */
async function answered(context: Context, asked: Asked, index: PiecesIndex | null, read: RangeRead): Promise<Response> {
  if (asked.producer !== await pageModule(context.env)) {
    return refuse("conflict", "The artifacts the viewer needs to draw the document here are for this release's page: reload the page.");
  }
  const structures = index?.structurer === STRUCTURER;
  const meshes = index?.mesher === MESHER;
  if (!index || (!structures && !meshes)) {
    return refuse("not_found", "This revision keeps none of the artifacts the viewer needs to draw the document: the page derives them itself.");
  }
  const readable = asked.kind === "structure" ? structures : asked.kind === "mesh" && meshes;
  const pieces = (readable && (index.pieces as Record<string, Record<string, ManifestFile>>)[asked.kind]) || {};
  const kind = asked.kind as keyof typeof PIECE_KINDS;
  const told = { inflated: 0 };
  const stream = streamOf(gzipOf(asked.ids, pieces, PIECE_KINDS[kind] ?? 0, windowed(read, asked.ids, pieces),
                                 told, context.oneReply));
  const headers: Record<string, string> = {
    "Content-Type": "application/octet-stream",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    Vary: "Accept-Encoding",
  };
  const gzip = (context.request.headers.get("Accept-Encoding") ?? "").split(",")
    .some((coding) => /^(gzip|\*)(;|$)/i.test(coding.trim()) && !/;\s*q=0(\.0*)?\s*$/i.test(coding));
  if (!gzip) {
    return new Response(stream.pipeThrough(new DecompressionStream("gzip")).pipeThrough(heldTo(told)),
                        { status: 200, headers });
  }
  return new Response(stream, { status: 200, headers: { ...headers, "Content-Encoding": "gzip" }, encodeBody: "manual" });
}

/** The inflated answer, as it comes, stopped once it is longer than the answer said so far (`told`): a member that
 * inflates to more than it says ends the answer there, as a broken one. */
function heldTo(told: { inflated: number }): TransformStream<Uint8Array, Uint8Array> {
  let seen = 0;
  return new TransformStream({
    transform(chunk, controller) {
      seen += chunk.byteLength;
      if (seen > told.inflated) controller.error(new Error("An artifact the viewer needs to draw the document inflates to more than it says."));
      else controller.enqueue(chunk);
    },
  });
}

/** `read`, a short range read with what follows it in its pack up to WINDOW (no further than the furthest range of
 * the asked pieces there, which the pack holds), the last two such held: the members a build packed back to back are
 * read a few at a time. A range of WINDOW or more is read as it is, never held. */
function windowed(read: RangeRead, ids: string[], pieces: Record<string, ManifestFile>): RangeRead {
  const ends = new Map<string, number>();
  for (const id of ids) {
    if (!Object.hasOwn(pieces, id)) continue;
    for (const [pack, offset, length] of pieces[id].at) ends.set(pack, Math.max(ends.get(pack) ?? 0, offset + length));
  }
  const held: { pack: string; from: number; bytes: Uint8Array }[] = [];
  return async (pack, offset, length) => {
    for (const window of held) {
      if (window.pack === pack && offset >= window.from && offset + length <= window.from + window.bytes.byteLength) {
        return window.bytes.subarray(offset - window.from, offset - window.from + length);
      }
    }
    if (length >= WINDOW) return read(pack, offset, length);
    const end = Math.max(offset + length, Math.min(offset + WINDOW, ends.get(pack) ?? 0));
    const bytes = await read(pack, offset, end - offset);
    held.push({ pack, from: offset, bytes });
    if (held.length > 2) held.shift();
    return bytes.subarray(0, length);
  };
}

/** The bytes `from` to `to` of the member that `at`'s ranges hold, a range of at most SPAN at a time. */
async function* spansOf(at: ManifestFile["at"], from: number, to: number, read: RangeRead): AsyncGenerator<Uint8Array> {
  let start = 0;
  for (const [pack, offset, size] of at) {
    const end = start + size;
    if (size > 0 && end > from && start < to) {
      const last = Math.min(to, end) - start;
      for (let first = Math.max(from, start) - start; first < last; first += SPAN) {
        yield await read(pack, offset + first, Math.min(SPAN, last - first));
      }
    }
    start = end;
    if (start >= to) return;
  }
}

/** The bytes `from` to `to` of a member, as one array (a few bytes: its header, its end). */
async function bytesOf(at: ManifestFile["at"], from: number, to: number, read: RangeRead): Promise<Uint8Array> {
  const bytes = new Uint8Array(to - from);
  let filled = 0;
  for await (const piece of spansOf(at, from, to, read)) {
    bytes.set(piece, filled);
    filled += piece.byteLength;
  }
  return bytes;
}

/** The answer's gzip stream, a piece at a time (see the module): `told.inflated`, what it says it inflates to so far.
 * A member not of its form, past `most` bytes, or (for `cad_http`, `oneReply`) longer than one reply alone is
 * answered NONE; one that would take the answer past its length is left for the next read (LATER), with every name
 * after it. */
async function* gzipOf(ids: string[], pieces: Record<string, ManifestFile>, most: number, read: RangeRead,
                       told: { inflated: number }, oneReply?: number): AsyncGenerator<Uint8Array> {
  yield HEADER;
  // The most the answer inflates to, and (for one reply) the most its gzip is: the first piece is answered whatever
  // its length but where the answer is one reply.
  const inflatedMost = oneReply === undefined ? answering.answerBytes : Math.min(answering.answerBytes, oneReply - 4 * PIECE_IDS);
  const storedMost = oneReply === undefined ? Infinity : oneReply - FRAME_BYTES;
  let crc = 0;
  let size = 0;
  let answer = 0;
  let stored = 0;
  let any = false;
  let later = false;
  let lengths: number[] = [];
  const asked = new Set<string>();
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
    told.inflated += data.byteLength;
    return storedBlock(data);
  };
  for (const id of ids) {
    const again = asked.has(id);
    asked.add(id);
    const entry = later || again ? undefined : Object.hasOwn(pieces, id) ? pieces[id] : undefined;
    if (later || !entry) {
      said(later ? LATER : NONE);
      continue;
    }
    const length = entry.at.reduce((sum, [, , bytes]) => sum + bytes, 0);
    if (entry.bytes > most || length < MEMBER_LEAST || length > memberMost(entry.bytes)
        || (oneReply !== undefined && (4 + entry.bytes > inflatedMost || length > storedMost))) {
      said(NONE);
      continue;
    }
    if ((any || oneReply !== undefined) && (answer + 4 + entry.bytes > inflatedMost || stored + length > storedMost)) {
      later = true;
      said(LATER);
      continue;
    }
    const head = await bytesOf(entry.at, 0, HEAD, read);
    const end = await bytesOf(entry.at, length - 14, length, read);
    const trailer = new DataView(end.buffer, end.byteOffset + 6, 8);
    if (HEADER.some((byte, at) => head[at] !== byte) || MEMBER_END.some((byte, at) => end[at] !== byte)
        || trailer.getUint32(4, true) !== entry.bytes % 2 ** 32) {
      said(NONE);
      continue;
    }
    said(entry.bytes);
    yield flushed();
    told.inflated += entry.bytes;
    yield* spansOf(entry.at, HEAD, length - TAIL, read);
    crc = crc32Combine(crc, trailer.getUint32(0, true), entry.bytes);
    size += entry.bytes;
    answer += entry.bytes;
    stored += length;
    any = true;
  }
  if (lengths.length) yield flushed();
  const close = new Uint8Array(LAST.byteLength + 8);
  close.set(LAST);
  const view = new DataView(close.buffer);
  view.setUint32(LAST.byteLength, crc, true);
  view.setUint32(LAST.byteLength + 4, size % 2 ** 32, true);
  yield close;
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
