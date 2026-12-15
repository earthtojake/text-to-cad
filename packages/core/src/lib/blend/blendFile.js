// A .blend file as its own description says it: a list of memory blocks, and the layout ("DNA") of every
// struct in them, written into each file by the Blender that saved it. Reading a field by its name through that
// layout is what lets one reader open files of many Blender versions: nothing here knows a struct's offsets.

const GZIP = 0x8b1f;
const ZSTD = 0xfd2fb528;
const MAGIC = "BLENDER";
const ascii = new TextDecoder("latin1");
const utf8 = new TextDecoder("utf-8");

/** The file's bytes, uncompressed: Blender 3.0 and later compress with zstd, earlier ones with gzip. */
async function inflate(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (bytes.length < 12) return bytes;
  if (view.getUint16(0, true) === GZIP) {
    const { gunzipSync } = await import("three/examples/jsm/libs/fflate.module.js");
    return gunzipSync(bytes);
  }
  if (view.getUint32(0, true) === ZSTD) {
    const { ZSTDDecoder } = await import("three/examples/jsm/libs/zstddec.module.js");
    const decoder = new ZSTDDecoder();
    await decoder.init();
    return inflateZstdFrames(decoder, bytes, view);
  }
  return bytes;
}

// Blender writes one zstd frame per chunk (each states its size) and, last, a skippable frame holding their
// index. Its index is read for the frames' sizes, so each is decoded alone into its place.
function inflateZstdFrames(decoder, bytes, view) {
  const end = bytes.length;
  const seekable = end > 9 && view.getUint32(end - 4, true) === 0x8f92eab1;
  if (!seekable) return decoder.decode(bytes);
  const count = view.getUint32(end - 9, true);
  const entry = view.getUint8(end - 5) & 0x80 ? 12 : 8;
  let at = end - 9 - count * entry;
  const frames = [];
  let total = 0;
  for (let index = 0; index < count; index += 1, at += entry) {
    const frame = { packed: view.getUint32(at, true), size: view.getUint32(at + 4, true) };
    frames.push(frame);
    total += frame.size;
  }
  const out = new Uint8Array(total);
  let from = 0, to = 0;
  for (const { packed, size } of frames) {
    out.set(decoder.decode(bytes.subarray(from, from + packed), size), to);
    from += packed;
    to += size;
  }
  return out;
}

function readHeader(bytes) {
  const text = ascii.decode(bytes.subarray(0, 17));
  if (!text.startsWith(MAGIC)) throw new Error("This is not a .blend file: it doesn't start as one");
  // Blender 5.0's header states its own length: "BLENDER17-01v0500".
  const large = /^BLENDER(\d\d)-(\d\d)v(\d{4})$/.exec(text);
  if (large) {
    if (large[2] !== "01") throw new Error(`This .blend is of a file format newer than this viewer reads (${large[2]})`);
    return { size: Number(large[1]), pointerSize: 8, version: Number(large[3]), large: true };
  }
  const legacy = /^BLENDER([-_])([vV])(\d{3})/.exec(text);
  if (!legacy) throw new Error("This .blend file's header can't be read");
  if (legacy[2] === "V") throw new Error("This .blend was saved on a big-endian computer, which Blender itself no longer opens");
  return { size: 12, pointerSize: legacy[1] === "-" ? 8 : 4, version: Number(legacy[3]), large: false };
}

const align4 = value => (value + 3) & ~3;

function readDna(bytes, view, start) {
  let at = start;
  const tag = expected => {
    const found = ascii.decode(bytes.subarray(at, at + 4));
    if (found !== expected) throw new Error(`This .blend file's layout can't be read (${expected} is missing)`);
    at += 4;
  };
  const strings = () => {
    const count = view.getUint32(at, true);
    at += 4;
    const values = new Array(count);
    for (let index = 0; index < count; index += 1) {
      const stop = bytes.indexOf(0, at);
      values[index] = ascii.decode(bytes.subarray(at, stop));
      at = stop + 1;
    }
    at = start + align4(at - start);
    return values;
  };
  tag("SDNA"); tag("NAME");
  const names = strings();
  tag("TYPE");
  const types = strings();
  tag("TLEN");
  const sizes = types.map((_, index) => view.getUint16(at + index * 2, true));
  at = start + align4(at + types.length * 2 - start);
  tag("STRC");
  const structCount = view.getUint32(at, true);
  at += 4;
  return { names, types, sizes, structCount, at };
}

// "*mat[4][4]", "(*call)()": a field's bare name, whether it is a pointer, and how many it holds.
function fieldShape(declared) {
  const pointer = declared.startsWith("*") || declared.startsWith("(");
  let count = 1;
  for (const match of declared.matchAll(/\[(\d+)\]/g)) count *= Number(match[1]);
  return { name: declared.replace(/^\(?\**/, "").replace(/[[)].*$/, ""), pointer, count };
}

function structsOf(dna, view, pointerSize) {
  let { at } = dna;
  const structs = [];
  const byName = new Map();
  for (let index = 0; index < dna.structCount; index += 1) {
    const name = dna.types[view.getUint16(at, true)];
    const size = dna.sizes[view.getUint16(at, true)];
    const fieldCount = view.getUint16(at + 2, true);
    at += 4;
    const fields = new Map();
    let offset = 0;
    for (let field = 0; field < fieldCount; field += 1, at += 4) {
      const type = view.getUint16(at, true);
      const shape = fieldShape(dna.names[view.getUint16(at + 2, true)]);
      fields.set(shape.name, { ...shape, type: dna.types[type], offset });
      offset += (shape.pointer ? pointerSize : dna.sizes[type]) * shape.count;
    }
    const struct = { name, size, fields };
    structs.push(struct);
    byName.set(name, struct);
  }
  return { structs, byName };
}

const SCALARS = {
  char: [1, (view, at) => view.getInt8(at)], uchar: [1, (view, at) => view.getUint8(at)], int8_t: [1, (view, at) => view.getInt8(at)],
  short: [2, (view, at) => view.getInt16(at, true)], ushort: [2, (view, at) => view.getUint16(at, true)],
  int: [4, (view, at) => view.getInt32(at, true)], float: [4, (view, at) => view.getFloat32(at, true)],
  double: [8, (view, at) => view.getFloat64(at, true)],
  int64_t: [8, (view, at) => Number(view.getBigInt64(at, true))], uint64_t: [8, (view, at) => Number(view.getBigUint64(at, true))]
};

/** One struct in the file, read by field name. A field this file's Blender did not have reads as undefined. */
class Struct {
  constructor(file, layout, at, owner) { this.file = file; this.layout = layout; this.at = at; this.owner = owner; }
  has(name) { return this.layout.fields.has(name); }
  /** A number, or an array of them; a struct; for a pointer use `ref`, `list` or `array`. */
  get(name) {
    const field = this.layout.fields.get(name);
    if (!field || field.pointer) return undefined;
    const at = this.at + field.offset;
    const scalar = SCALARS[field.type];
    if (!scalar) {
      const layout = this.file.byName.get(field.type);
      return layout && new Struct(this.file, layout, at, this.owner);
    }
    if (field.count === 1) return scalar[1](this.file.view, at);
    return Array.from({ length: field.count }, (_, index) => scalar[1](this.file.view, at + index * scalar[0]));
  }
  /** A fixed `char[]`, or the string a `char *` points at. */
  text(name) {
    const field = this.layout.fields.get(name);
    if (!field) return "";
    if (!field.pointer) return this.file.string(this.at + field.offset, field.count);
    const block = this.block(name);
    return block ? this.file.string(block.at, block.length) : "";
  }
  address(name, index = 0) {
    const field = this.layout.fields.get(name);
    return field?.pointer ? this.file.pointer(this.at + field.offset + index * this.file.pointerSize) : 0n;
  }
  block(name) { return this.file.find(this.address(name), this.owner); }
  /** What a pointer points at: one struct, or null. `as` names its type where the field is a `void *`. */
  ref(name, as) {
    const field = this.layout.fields.get(name);
    const block = field && this.block(name);
    return block ? this.file.structAt(block, 0, as || (field.type === "void" ? null : field.type)) : null;
  }
  /** Every struct of a pointer to an array of them. */
  array(name, count = Infinity) {
    const block = this.block(name);
    if (!block) return [];
    const type = this.layout.fields.get(name).type;
    const size = (this.file.byName.get(type) || this.file.structs[block.sdna]).size;
    const length = Math.min(count, Math.floor(block.length / size));
    return Array.from({ length }, (_, index) => this.file.structAt(block, index * size, type));
  }
  /** Every struct an array of pointers points at, null where one points at nothing. */
  refs(name, count, as) {
    const block = this.block(name);
    if (!block) return [];
    const length = Math.min(count, Math.floor(block.length / this.file.pointerSize));
    return Array.from({ length }, (_, index) => {
      const target = this.file.find(this.file.pointer(block.at + index * this.file.pointerSize), this.owner);
      return target ? this.file.structAt(target, 0, as) : null;
    });
  }
  /** The members of a `ListBase`, in order. */
  list(name, as) {
    const members = [];
    const seen = new Set();
    let address = this.get(name)?.address("first") || 0n;
    while (address && !seen.has(address)) {
      seen.add(address);
      const block = this.file.find(address, this.owner);
      if (!block) break;
      const member = this.file.structAt(block, 0, as);
      members.push(member);
      address = member.address("next");
    }
    return members;
  }
}

class BlendFile {
  constructor(bytes) {
    this.bytes = bytes;
    this.view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const header = readHeader(bytes);
    this.pointerSize = header.pointerSize;
    this.version = header.version;
    this.ids = new Map();
    this.blocks = [];
    this.readBlocks(header);
  }
  readBlocks({ size, large }) {
    const { bytes, view, pointerSize } = this;
    const head = large ? 32 : 16 + pointerSize;
    let at = size, dna = 0, owner = null;
    while (at + head <= bytes.length) {
      const code = ascii.decode(bytes.subarray(at, at + 4)).replace(/\0+$/, "");
      if (code === "ENDB") break;
      const length = large ? Number(view.getBigInt64(at + 16, true)) : view.getInt32(at + 4, true);
      const address = this.pointer(at + 8);
      const sdna = large ? view.getInt32(at + 4, true) : view.getInt32(at + 8 + pointerSize, true);
      if (!(length >= 0) || at + head + length > bytes.length) throw new Error("This .blend file is cut short: part of it is missing");
      const block = { code, address, sdna, at: at + head, length };
      if (code === "DNA1") dna = block.at;
      // A data block belongs to the datablock written before it, and an address is unique only among those of
      // one owner: Blender reuses a temporary's address from one datablock to the next.
      else if (code === "DATA") owner?.data.set(address, block);
      else {
        owner = { data: new Map() };
        block.owner = owner;
        this.blocks.push(block);
        if (address) this.ids.set(address, block);
      }
      at = block.at + length;
    }
    if (!dna) throw new Error("This .blend file is cut short: its layout is missing");
    Object.assign(this, structsOf(readDna(bytes, view, dna), view, pointerSize));
  }
  pointer(at) { return this.pointerSize === 8 ? this.view.getBigUint64(at, true) : BigInt(this.view.getUint32(at, true)); }
  string(at, limit) {
    const stop = this.bytes.indexOf(0, at);
    return utf8.decode(this.bytes.subarray(at, stop < 0 ? at + limit : Math.min(stop, at + limit)));
  }
  find(address, owner) { return address ? owner?.data.get(address) || this.ids.get(address) || null : null; }
  structAt(block, offset, as) {
    const layout = this.byName.get(as) || this.structs[block.sdna];
    return new Struct(this, layout, block.at + offset, block.owner || this.ownerOf(block));
  }
  ownerOf(block) {
    if (!block.holder) {
      for (const id of this.blocks) for (const data of id.owner.data.values()) data.holder = id.owner;
    }
    return block.holder;
  }
  /** Every datablock of a kind, by its code: "OB" objects, "ME" meshes, "MA" materials, "SC" scenes. */
  all(code) { return this.blocks.filter(block => block.code === code).map(block => this.structAt(block, 0)); }
}

/** Open a .blend file's bytes. Reads its structure alone; no script or driver in the file is ever run. */
export async function readBlendFile(buffer) {
  const bytes = buffer instanceof Uint8Array ? buffer : new Uint8Array(buffer);
  return new BlendFile(await inflate(bytes));
}
