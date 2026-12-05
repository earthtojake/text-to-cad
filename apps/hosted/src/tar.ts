/** The tar the service and its machine's runner speak (`builder/runner.py`): POSIX ustar, a name that does not fit
 * its header's field (or is not ASCII) given in a pax header before it. Written as a stream of a length known
 * before it starts, so it goes with its Content-Length; read as it comes, a file's bytes handed on as a stream. */

const BLOCK = 512;
const UTF8 = new TextEncoder();

/** A file to write: its name, its length, and its bytes (read only when the tar reaches them). */
export interface TarFile {
  name: string;
  bytes: number;
  body: () => ReadableStream<Uint8Array> | Uint8Array;
}

function padded(bytes: number): number {
  return Math.ceil(bytes / BLOCK) * BLOCK;
}

/** Whether a name is written in the header itself: ASCII, and 100 bytes at most. */
function plain(name: string): boolean {
  return /^[\x20-\x7e]{1,100}$/.test(name);
}

/** A pax header's record `<length> path=<name>\n`, its length counting itself. */
function paxRecord(name: string): Uint8Array {
  const body = UTF8.encode(` path=${name}\n`);
  let length = body.byteLength;
  while (String(length).length + body.byteLength !== length) length = String(length).length + body.byteLength;
  return UTF8.encode(`${length} path=${name}\n`);
}

function header(name: string, bytes: number, type: "0" | "x"): Uint8Array {
  const block = new Uint8Array(BLOCK);
  const put = (at: number, text: string) => block.set(UTF8.encode(text), at);
  put(0, name);
  put(100, "0000644\0");
  put(108, "0000000\0");
  put(116, "0000000\0");
  put(124, `${bytes.toString(8).padStart(11, "0")}\0`);
  put(136, "00000000000\0");
  put(148, "        ");
  put(156, type);
  put(257, "ustar\0");
  put(263, "00");
  const sum = block.reduce((total, byte) => total + byte, 0);
  put(148, `${sum.toString(8).padStart(6, "0")}\0 `);
  return block;
}

/** The headers a file is written under: a pax header and its record where its name needs one, then its own. */
function headersOf(file: TarFile): Uint8Array[] {
  if (plain(file.name)) return [header(file.name, file.bytes, "0")];
  const record = paxRecord(file.name);
  const short = file.name.replace(/[^\x20-\x7e]/g, "_").slice(-99);
  const tail = new Uint8Array(padded(record.byteLength));
  tail.set(record);
  return [header("PaxHeader", record.byteLength, "x"), tail, header(short, file.bytes, "0")];
}

/** The tar's length, in bytes. */
export function tarLength(files: TarFile[]): number {
  let length = 2 * BLOCK;
  for (const file of files) {
    length += headersOf(file).reduce((sum, part) => sum + part.byteLength, 0) + padded(file.bytes);
  }
  return length;
}

/** The tar of `files`, as a stream of exactly `tarLength(files)` bytes (a file whose body runs short or long fails
 * it). */
export function tarStream(files: TarFile[]): ReadableStream<Uint8Array> {
  const { readable, writable } = new FixedLengthStream(tarLength(files));
  (async () => {
    const writer = writable.getWriter();
    try {
      for (const file of files) {
        for (const part of headersOf(file)) await writer.write(part);
        const body = file.body();
        let written = 0;
        if (body instanceof Uint8Array) {
          await writer.write(body);
          written = body.byteLength;
        } else {
          const reader = body.getReader();
          for (;;) {
            const { done, value } = await reader.read();
            if (done) break;
            written += value.byteLength;
            await writer.write(value);
          }
        }
        if (written !== file.bytes) throw new Error(`${file.name} held ${written} bytes, not ${file.bytes}`);
        if (padded(written) > written) await writer.write(new Uint8Array(padded(written) - written));
      }
      await writer.write(new Uint8Array(2 * BLOCK));
      await writer.close();
    } catch (error) {
      await writer.abort(error).catch(() => {});
    }
  })();
  return readable;
}

/** Bytes read from a stream exactly as asked. */
class Bytes {
  private reader: ReadableStreamDefaultReader<Uint8Array>;
  private held: Uint8Array = new Uint8Array(0);

  constructor(stream: ReadableStream<Uint8Array>) {
    this.reader = stream.getReader();
  }

  /** At most `most` bytes, at least one; null at the end. */
  async some(most: number): Promise<Uint8Array | null> {
    if (!this.held.byteLength) {
      const { done, value } = await this.reader.read();
      if (done) return null;
      this.held = value;
    }
    const taken = this.held.subarray(0, most);
    this.held = this.held.subarray(taken.byteLength);
    return taken;
  }

  /** Exactly `count` bytes; null where the stream ends before them. */
  async exactly(count: number): Promise<Uint8Array | null> {
    const out = new Uint8Array(count);
    for (let at = 0; at < count;) {
      const part = await this.some(count - at);
      if (!part) return null;
      out.set(part, at);
      at += part.byteLength;
    }
    return out;
  }

  async skip(count: number): Promise<boolean> {
    for (let left = count; left > 0;) {
      const part = await this.some(Math.min(left, 1 << 20));
      if (!part) return false;
      left -= part.byteLength;
    }
    return true;
  }

  cancel(): Promise<void> {
    return this.reader.cancel();
  }
}

/** A file read from a tar: its name, its length, and its bytes, which are read before the next file is. */
export interface TarRead {
  name: string;
  bytes: number;
  body: ReadableStream<Uint8Array>;
}

function text(block: Uint8Array, at: number, length: number): string {
  const field = block.subarray(at, at + length);
  const end = field.indexOf(0);
  return new TextDecoder().decode(end === -1 ? field : field.subarray(0, end));
}

/** Each regular file of a tar as it comes. A file's body not read whole is skipped. A tar that ends mid-file or
 * holds a header whose checksum fails throws. */
export async function* readTar(stream: ReadableStream<Uint8Array>): AsyncGenerator<TarRead> {
  const bytes = new Bytes(stream);
  let pax: string | null = null;
  try {
    for (;;) {
      const block = await bytes.exactly(BLOCK);
      if (!block || block.every((byte) => byte === 0)) return;
      const stored = parseInt(text(block, 148, 8).trim(), 8);
      const sum = block.reduce((total, byte, index) => total + (index >= 148 && index < 156 ? 32 : byte), 0);
      if (stored !== sum) throw new Error("A tar header's checksum does not hold.");
      const size = parseInt(text(block, 124, 12).trim() || "0", 8);
      const type = String.fromCharCode(block[156] || 48);
      const prefix = text(block, 345, 155);
      let name = (prefix ? `${prefix}/` : "") + text(block, 0, 100);
      if (type === "x") {
        const records = await bytes.exactly(size);
        if (!records || !(await bytes.skip(padded(size) - size))) throw new Error("A tar ends inside a header.");
        for (const line of new TextDecoder().decode(records).split("\n")) {
          const found = /^\d+ path=(.*)$/s.exec(line);
          if (found) pax = found[1];
        }
        continue;
      }
      if (pax !== null) name = pax;
      pax = null;
      if (type !== "0") {
        if (!(await bytes.skip(padded(size)))) throw new Error("A tar ends inside a file.");
        continue;
      }
      let left = size;
      let failed: Error | null = null;
      const body = new ReadableStream<Uint8Array>({
        async pull(controller) {
          if (left === 0) {
            controller.close();
            return;
          }
          const part = await bytes.some(Math.min(left, 1 << 20));
          if (!part) {
            failed = new Error("A tar ends inside a file.");
            controller.error(failed);
            return;
          }
          left -= part.byteLength;
          controller.enqueue(part.slice());
          if (left === 0) controller.close();
        },
      }, { highWaterMark: 0 });
      yield { name, bytes: size, body };
      if (failed) throw failed;
      if (!(await bytes.skip(left + padded(size) - size))) throw new Error("A tar ends inside a file.");
    }
  } finally {
    await bytes.cancel().catch(() => {});
  }
}
