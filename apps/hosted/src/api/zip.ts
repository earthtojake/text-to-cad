/**
 * A document's files and source as one zip, made from the stored gzip members as it is sent: the share service's
 * zip, byte for byte, for the same manifest and packs (docs/design/hosted.md, "The zip"). Its documents' and shares'
 * zips both come from here; only where the packs are read from differs.
 */

import type { ManifestFile } from "../storage";

/** Resolves to a pack's bytes; rejects where the pack cannot be read. */
export type PackRead = (pack: string) => Promise<Uint8Array>;

/** The values at which a zip's 4-byte sizes and offsets, and its 2-byte count of entries, no longer hold what they
 * say: from there the field holds its most (0xFFFFFFFF, 0xFFFF), which says "see Zip64", and a Zip64 record holds the
 * value. The tests lower them, to write every Zip64 record for a small zip. */
export const ZIP64 = Object.freeze({ size: 0xFFFFFFFF, count: 0xFFFF });
export type ZipLimits = { size: number; count: number };

const UTF8 = new TextEncoder();
// A gzip member's header in the plain form (RFC 1952: ID1, ID2, CM 8, FLG 0, MTIME, XFL, OS), and its trailer
// (CRC32, ISIZE).
const GZIP_HEADER = 10;
const GZIP_TRAILER = 8;
const STORED = 0;
const DEFLATED = 8;
const UTF8_NAMES = 1 << 11;
const VERSION = 20; // 2.0: deflate, folders
const VERSION_ZIP64 = 45; // 4.5
// Every entry's time: 1980-01-01 00:00, the earliest an MS-DOS date holds, so a zip is the same each time.
const DOS_TIME = 0;
const DOS_DATE = (1 << 5) | 1;
// Made on UNIX (3), so a reader takes the modes the external attributes hold: rw-r--r-- for a file, and rwxr-xr-x for
// the folder, which also holds the MS-DOS directory bit.
const MADE_ON_UNIX = 3 << 8;
const FILE_ATTRIBUTES = 0o100644 * 0x10000;
const FOLDER_ATTRIBUTES = 0o40755 * 0x10000 + 0x10;
// The zip goes out in pieces of this many bytes, each a copy of its own.
const ZIP_CHUNK = 64 * 1024;
// A zip holds the two packs it last read, whatever the document's size.
const PACKS_HELD = 2;

/** A manifest's name as a file's and a folder's: letters, digits, `.`, `-` and `_` kept and every other character
 * `_`, no `.` at either end (so no `.` or `..` folder), at most 100 characters; `share` where nothing is left. */
export function safeName(name: string): string {
  const kept = Array.from(name, (character) => (/^[A-Za-z0-9._-]$/.test(character) ? character : "_")).join("");
  return kept.replace(/^\.+/, "").slice(0, 100).replace(/\.+$/, "") || "share";
}

/** A path as a header carries it (`Cad-Share-Document`): its UTF-8, every byte but a letter, a digit and `-._~/+`
 * written `%XX` (RFC 3986), so that any path travels; a percent-decoder reads it back. */
export function headerText(text: string): string {
  let written = "";
  for (const byte of UTF8.encode(text)) {
    const character = String.fromCharCode(byte);
    written += /^[A-Za-z0-9._~/+-]$/.test(character) ? character : `%${byte.toString(16).toUpperCase().padStart(2, "0")}`;
  }
  return written;
}

/** What a zip's answer needs of a manifest: its name, its document's file, its files and its source. */
export interface Zipped {
  name?: unknown;
  document?: unknown;
  files: Record<string, ManifestFile>;
  source?: Record<string, ManifestFile>;
}

/** The zip of a manifest's files and source as an answer: a download named for it, naming its document's file in
 * `Cad-Share-Document`, never kept; a HEAD has the headers and no body. */
export function zipAnswer(request: Request, manifest: Zipped, read: PackRead): Response {
  const folder = safeName(typeof manifest.name === "string" ? manifest.name : "");
  const headers: Record<string, string> = {
    "Content-Type": "application/zip",
    "Content-Disposition": `attachment; filename="${folder}.zip"`,
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
  };
  const document = manifest.document as { file?: unknown } | null | undefined;
  if (document && typeof document === "object" && typeof document.file === "string") {
    headers["Cad-Share-Document"] = headerText(document.file);
  }
  if (request.method === "HEAD") return new Response(null, { status: 200, headers });
  const files = [...Object.entries(manifest.files), ...Object.entries(manifest.source ?? {})];
  return new Response(zipOf(folder, files, held(read)), { status: 200, headers });
}

/** `read`, holding the two packs last asked for, so a zip holds two packs at most, whatever the document's size. */
export function held(read: PackRead): PackRead {
  const kept = new Map<string, Promise<Uint8Array>>();
  return (pack) => {
    let opened = kept.get(pack);
    if (opened) kept.delete(pack);
    else opened = read(pack);
    kept.set(pack, opened);
    while (kept.size > PACKS_HELD) kept.delete(kept.keys().next().value!);
    return opened;
  };
}

/** The zip of `files` (a manifest's `[path, entry]`s) under one folder, `folder`: the folder's entry, then each
 * file's, sorted by path (by its UTF-8 bytes), each named in UTF-8 and dated 1980-01-01 00:00; then the central
 * directory. A file's gzip member is the zip's data as it is, never compressed again: its deflate stream, with the
 * CRC-32 and size of its trailer (method 8); a member not of the plain form the command writes is inflated and stored
 * (method 0) with its CRC-32 computed. Zip64 where a size, an offset or the count needs it. A stream of the zip's
 * bytes, made as it is read; it fails where a pack cannot be read or a member does not inflate. */
export function zipOf(folder: string, files: [string, ManifestFile][], read: PackRead,
                      limits: ZipLimits = ZIP64): ReadableStream<Uint8Array> {
  const chunks = zipChunks(folder, files, read, limits);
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

interface ZipFile {
  name: Uint8Array;
  method: number;
  crc: number;
  compressed: number;
  size: number;
  folder?: boolean;
}

interface Written extends ZipFile {
  offset: number;
}

async function* zipChunks(folder: string, files: [string, ManifestFile][], read: PackRead,
                          limits: ZipLimits): AsyncGenerator<Uint8Array> {
  const out = new Chunks();
  const written: Written[] = [];
  let offset = 0;
  // The local header of `file`, its offset and sizes kept for the central directory.
  const begin = (file: ZipFile) => {
    const header = localHeader({ ...file, offset }, limits);
    written.push({ ...file, offset });
    offset += header.byteLength + file.compressed;
    return header;
  };

  // (Each chunk is yielded from a plain loop: in an async generator, `yield*` and `for await` over what is at hand
  // would cost a promise a step, and a zip may hold 200,000 files.)
  const folderEntry = { name: UTF8.encode(`${folder}/`), method: STORED, crc: 0, compressed: 0, size: 0, folder: true };
  for (const chunk of out.add(begin(folderEntry))) yield chunk;
  const sorted = files.map(([path, entry]) => ({ name: UTF8.encode(`${folder}/${path}`), entry })).sort(byName);
  for (const { name, entry } of sorted) {
    const length = entry.at.reduce((sum, [, , bytes]) => sum + bytes, 0);
    // A member in one range, as nearly every one is, is a view of its pack, read once; one split over packs is read
    // range by range, so that no more than its two last packs are held.
    const member = entry.at.length === 1 ? await rangeOf(entry.at[0], read) : null;
    const ranges = (from: number, to: number) =>
      (member ? single(member.subarray(from, to)) : rangesOf(entry.at, from, to, read));
    let plain: { crc: number; compressed: number; size: number } | null = null;
    if (length >= GZIP_HEADER + GZIP_TRAILER) {
      const head = member ? member.subarray(0, GZIP_HEADER) : await bytesOf(entry.at, 0, GZIP_HEADER, read);
      if (isPlain(head)) {
        const tail = member ? member.subarray(length - GZIP_TRAILER)
          : await bytesOf(entry.at, length - GZIP_TRAILER, length, read);
        plain = trailerOf(tail, length, entry.bytes);
      }
    }
    if (plain) {
      for (const chunk of out.add(begin({ name, method: DEFLATED, ...plain }))) yield chunk;
      if (member) {
        for (const chunk of out.add(member.subarray(GZIP_HEADER, length - GZIP_TRAILER))) yield chunk;
      } else {
        for await (const piece of ranges(GZIP_HEADER, length - GZIP_TRAILER)) {
          for (const chunk of out.add(piece)) yield chunk;
        }
      }
      continue;
    }
    // Inflated twice rather than held: once for its CRC-32 and size, which its header goes before, then again for
    // its bytes.
    let crc = 0;
    let size = 0;
    for await (const piece of inflated(ranges(0, length))) {
      crc = crc32(piece, crc);
      size += piece.byteLength;
    }
    for (const chunk of out.add(begin({ name, method: STORED, crc, compressed: size, size }))) yield chunk;
    let again = 0;
    for await (const piece of inflated(ranges(0, length))) {
      again += piece.byteLength;
      for (const chunk of out.add(piece)) yield chunk;
    }
    if (again !== size) throw new Error("A member inflated to another size the second time.");
  }

  const start = offset;
  for (const file of written) {
    const record = centralHeader(file, limits);
    offset += record.byteLength;
    for (const chunk of out.add(record)) yield chunk;
  }
  for (const chunk of out.add(endRecords(written.length, offset - start, start, limits))) yield chunk;
  for (const chunk of out.rest()) yield chunk;
}

async function* single(bytes: Uint8Array): AsyncGenerator<Uint8Array> {
  yield bytes;
}

/** A file's own bytes, its gzip member inflated as it is read from its packs: what `GET /v1/files/<name>/content`
 * sends. */
export function contentOf(entry: ManifestFile, read: PackRead): ReadableStream<Uint8Array> {
  const length = entry.at.reduce((sum, [, , bytes]) => sum + bytes, 0);
  const pieces = inflated(rangesOf(entry.at, 0, length, held(read)));
  return new ReadableStream<Uint8Array>({
    async pull(controller) {
      const { done, value } = await pieces.next();
      if (done) controller.close();
      else controller.enqueue(value);
    },
    async cancel() {
      await pieces.return(undefined);
    },
  }, { highWaterMark: 0 });
}

/** Whether a gzip member's first bytes are the plain form the command writes (RFC 1952: ID1, ID2, CM 8, and FLG 0:
 * no extra, no name, no comment, no header CRC), so that its deflate stream is its bytes but the 10 of its header and
 * the 8 of its trailer. */
function isPlain(head: Uint8Array): boolean {
  return head[0] === 0x1f && head[1] === 0x8b && head[2] === DEFLATED && head[3] === 0;
}

/** A plain member's CRC-32 and sizes, from its trailer: its CRC-32, and ISIZE, its size modulo 2^32, whose entry's
 * own size is taken where they agree (a file of 4 GiB or more). */
function trailerOf(tail: Uint8Array, length: number, bytes: number) {
  const view = new DataView(tail.buffer, tail.byteOffset, GZIP_TRAILER);
  const isize = view.getUint32(4, true);
  return {
    crc: view.getUint32(0, true),
    compressed: length - GZIP_HEADER - GZIP_TRAILER,
    size: bytes % 2 ** 32 === isize ? bytes : isize,
  };
}

/** The bytes of one range, `[pack, offset, length]`: a view of its pack. */
async function rangeOf([pack, offset, length]: [string, number, number], read: PackRead): Promise<Uint8Array> {
  const bytes = await read(pack);
  if (offset + length > bytes.byteLength) throw new Error("A range runs past the end of its pack.");
  return bytes.subarray(offset, offset + length);
}

/** The bytes `from` to `to` of the member that `at`'s ranges hold, joined in order: pieces of its packs. */
async function* rangesOf(at: ManifestFile["at"], from: number, to: number, read: PackRead): AsyncGenerator<Uint8Array> {
  let start = 0;
  for (const range of at) {
    const end = start + range[2];
    if (range[2] > 0 && end > from && start < to) {
      yield (await rangeOf(range, read)).subarray(Math.max(from, start) - start, Math.min(to, end) - start);
    }
    start = end;
    if (start >= to) return;
  }
}

/** The bytes `from` to `to` of the member that `at`'s ranges hold, as one array. */
export async function bytesOf(at: ManifestFile["at"], from: number, to: number, read: PackRead): Promise<Uint8Array> {
  const bytes = new Uint8Array(to - from);
  let filled = 0;
  for await (const piece of rangesOf(at, from, to, read)) {
    bytes.set(piece, filled);
    filled += piece.byteLength;
  }
  return bytes;
}

/** Pieces of a gzip member, inflated as they come. */
async function* inflated(pieces: AsyncIterable<Uint8Array>): AsyncGenerator<Uint8Array> {
  const inflating = new DecompressionStream("gzip");
  const writer = inflating.writable.getWriter();
  const reader = inflating.readable.getReader();
  const fed = (async () => {
    try {
      for await (const piece of pieces) await writer.write(piece);
      await writer.close();
    } catch (error) {
      // The readable side fails with it, so that the read below does.
      await writer.abort(error).catch(() => {});
    }
  })();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      yield value;
    }
  } finally {
    await reader.cancel().catch(() => {});
    await fed;
  }
}

/** The zip's bytes gathered into chunks of ZIP_CHUNK bytes, each a copy of its own: no chunk is a view of a pack the
 * reader keeps, or of one it drops. */
class Chunks {
  #chunk = new Uint8Array(ZIP_CHUNK);
  #used = 0;

  /** `bytes` gathered: each chunk they fill, as it fills (one copied at a time, however long they are). */
  *add(bytes: Uint8Array): Generator<Uint8Array> {
    for (let at = 0; at < bytes.byteLength;) {
      const taken = Math.min(bytes.byteLength - at, ZIP_CHUNK - this.#used);
      this.#chunk.set(bytes.subarray(at, at + taken), this.#used);
      this.#used += taken;
      at += taken;
      if (this.#used === ZIP_CHUNK) {
        const filled = this.#chunk;
        this.#chunk = new Uint8Array(ZIP_CHUNK);
        this.#used = 0;
        yield filled;
      }
    }
  }

  /** What is gathered and not yet given, as the last chunk. */
  *rest(): Generator<Uint8Array> {
    if (this.#used > 0) yield this.#chunk.subarray(0, this.#used);
  }
}

/** Whether an entry needs Zip64 anywhere (its sizes in its local header and the central directory, its offset
 * there), and so says version 4.5. */
function zip64Of({ compressed, size, offset }: Written, limits: ZipLimits) {
  const sizes = compressed >= limits.size || size >= limits.size;
  return { sizes, any: sizes || offset >= limits.size };
}

/** A local file header (APPNOTE 4.3.7); with Zip64, an extra field of both sizes, uncompressed first (4.5.3). */
function localHeader(file: Written, limits: ZipLimits): Uint8Array {
  const { name, method, crc, compressed, size } = file;
  const zip64 = zip64Of(file, limits);
  const header = new Uint8Array(30 + name.byteLength + (zip64.sizes ? 20 : 0));
  const view = new DataView(header.buffer);
  view.setUint32(0, 0x04034b50, true);
  view.setUint16(4, zip64.any ? VERSION_ZIP64 : VERSION, true);
  view.setUint16(6, UTF8_NAMES, true);
  view.setUint16(8, method, true);
  view.setUint16(10, DOS_TIME, true);
  view.setUint16(12, DOS_DATE, true);
  view.setUint32(14, crc, true);
  view.setUint32(18, zip64.sizes ? 0xFFFFFFFF : compressed, true);
  view.setUint32(22, zip64.sizes ? 0xFFFFFFFF : size, true);
  view.setUint16(26, name.byteLength, true);
  view.setUint16(28, zip64.sizes ? 20 : 0, true);
  header.set(name, 30);
  if (zip64.sizes) {
    const at = 30 + name.byteLength;
    view.setUint16(at, 0x0001, true);
    view.setUint16(at + 2, 16, true);
    setUint64(view, at + 4, size);
    setUint64(view, at + 12, compressed);
  }
  return header;
}

/** A central directory header (APPNOTE 4.3.12); with Zip64, an extra field of each value its field cannot hold, in
 * the order uncompressed size, compressed size, offset (4.5.3). */
function centralHeader(file: Written, limits: ZipLimits): Uint8Array {
  const { name, method, crc, compressed, size, offset, folder } = file;
  const zip64 = zip64Of(file, limits);
  const big = [size, compressed, offset].map((value) => value >= limits.size);
  const values = [size, compressed, offset].filter((_, index) => big[index]);
  const extra = values.length ? 4 + 8 * values.length : 0;
  const record = new Uint8Array(46 + name.byteLength + extra);
  const view = new DataView(record.buffer);
  const version = zip64.any ? VERSION_ZIP64 : VERSION;
  view.setUint32(0, 0x02014b50, true);
  view.setUint16(4, MADE_ON_UNIX | version, true);
  view.setUint16(6, version, true);
  view.setUint16(8, UTF8_NAMES, true);
  view.setUint16(10, method, true);
  view.setUint16(12, DOS_TIME, true);
  view.setUint16(14, DOS_DATE, true);
  view.setUint32(16, crc, true);
  view.setUint32(20, big[1] ? 0xFFFFFFFF : compressed, true);
  view.setUint32(24, big[0] ? 0xFFFFFFFF : size, true);
  view.setUint16(28, name.byteLength, true);
  view.setUint16(30, extra, true);
  // A comment's length, the disk the file starts on and the internal attributes: none.
  view.setUint32(38, folder ? FOLDER_ATTRIBUTES : FILE_ATTRIBUTES, true);
  view.setUint32(42, big[2] ? 0xFFFFFFFF : offset, true);
  record.set(name, 46);
  if (extra) {
    const at = 46 + name.byteLength;
    view.setUint16(at, 0x0001, true);
    view.setUint16(at + 2, extra - 4, true);
    values.forEach((value, index) => setUint64(view, at + 4 + 8 * index, value));
  }
  return record;
}

/** The end of central directory record (APPNOTE 4.3.16), after the Zip64 end of central directory record and its
 * locator (4.3.14, 4.3.15) where the count, the directory's size or its offset needs them. */
function endRecords(count: number, size: number, offset: number, limits: ZipLimits): Uint8Array {
  const zip64 = count >= limits.count || size >= limits.size || offset >= limits.size;
  const records = new Uint8Array((zip64 ? 56 + 20 : 0) + 22);
  const view = new DataView(records.buffer);
  let at = 0;
  if (zip64) {
    view.setUint32(0, 0x06064b50, true);
    setUint64(view, 4, 56 - 12);
    view.setUint16(12, MADE_ON_UNIX | VERSION_ZIP64, true);
    view.setUint16(14, VERSION_ZIP64, true);
    // This disk, and the disk the directory starts on: the first, 0.
    setUint64(view, 24, count);
    setUint64(view, 32, count);
    setUint64(view, 40, size);
    setUint64(view, 48, offset);
    view.setUint32(56, 0x07064b50, true);
    setUint64(view, 64, offset + size); // where the Zip64 record starts: right after the directory
    view.setUint32(72, 1, true); // one disk in all
    at = 76;
  }
  view.setUint32(at, 0x06054b50, true);
  view.setUint16(at + 8, count >= limits.count ? 0xFFFF : count, true);
  view.setUint16(at + 10, count >= limits.count ? 0xFFFF : count, true);
  view.setUint32(at + 12, size >= limits.size ? 0xFFFFFFFF : size, true);
  view.setUint32(at + 16, offset >= limits.size ? 0xFFFFFFFF : offset, true);
  return records;
}

function setUint64(view: DataView, at: number, value: number): void {
  view.setUint32(at, value % 2 ** 32, true);
  view.setUint32(at + 4, Math.floor(value / 2 ** 32), true);
}

/** Entries in the order of their names' bytes. */
function byName(a: { name: Uint8Array }, b: { name: Uint8Array }): number {
  const length = Math.min(a.name.byteLength, b.name.byteLength);
  for (let index = 0; index < length; index += 1) {
    if (a.name[index] !== b.name[index]) return a.name[index] - b.name[index];
  }
  return a.name.byteLength - b.name.byteLength;
}

// CRC-32 as zip and gzip compute it: the reflected polynomial 0xEDB88320.
const CRC_TABLE = Uint32Array.from({ length: 256 }, (_, byte) => {
  let crc = byte;
  for (let bit = 0; bit < 8; bit += 1) crc = crc & 1 ? 0xEDB88320 ^ (crc >>> 1) : crc >>> 1;
  return crc;
});

/** The CRC-32 of `bytes` following bytes whose CRC-32 is `crc`. */
export function crc32(bytes: Uint8Array, crc = 0): number {
  let value = ~crc;
  for (let index = 0; index < bytes.byteLength; index += 1) value = CRC_TABLE[(value ^ bytes[index]) & 0xFF] ^ (value >>> 8);
  return ~value >>> 0;
}
