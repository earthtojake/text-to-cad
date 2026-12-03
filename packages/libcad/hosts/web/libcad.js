// Browser host of the view core (libcad.wasm): an ES module, usable in a page or a Worker.
//
//   const core = await Core.load("/dist/libcad.wasm");
//   const doc = core.openXbf(new Uint8Array(await (await fetch("m.xbf")).arrayBuffer()));
//   doc.structure(); doc.mesh(0); doc.fact(0, "face", 1); doc.close();
//
// Binary results (shapeBytes, mesh, *Bytes) are Uint8Array copies that own their ArrayBuffer (transferable).
// Errors throw ViewCoreError with cad_last_error's text. The WASI shim provides exactly the wasi_snapshot_preview1
// imports the module declares (any name it does not implement answers ENOSYS), nothing else.

export class ViewCoreError extends Error {}

/**
 * Whether `error` is the module faulting (a WebAssembly trap: memory out of bounds, unreachable, the stack
 * overflowed) rather than refusing: the instance's memory and its stack pointer are left as the trap found them, so
 * it must not run again. Core.renew() starts a fresh one from the same compiled module.
 */
export function isFault(error) {
  return error instanceof WebAssembly.RuntimeError || (error instanceof RangeError && /call stack/i.test(error.message));
}

/** The C ABI this host speaks (include/libcad.h's CAD_ABI_VERSION): a module of another is refused as it loads. */
export const ABI = 4;

// The most bytes one call hands the core: its sizes are 32-bit and its memory at most 4 GiB.
const MAX_GIVEN = 2 ** 32 - 1;

// An int32 the core is given (an ordinal, a part's place): a whole number in range, never one ToInt32 would wrap.
function int32(value, what) {
  if (!Number.isInteger(value) || value < -(2 ** 31) || value >= 2 ** 31) throw new ViewCoreError(`${what} is not a 32-bit whole number: ${value}`);
  return value;
}

const KINDS = { face: 0, edge: 1, vertex: 2 };
const ERRNO = { SUCCESS: 0, BADF: 8, INVAL: 28, NOSYS: 52 };

function makeWasi(getMemory, log) {
  const mem = () => getMemory();
  const dv = () => new DataView(mem().buffer);
  const u8 = () => new Uint8Array(mem().buffer);
  const decoder = new TextDecoder();
  const lines = { 1: "", 2: "" };
  const flush = (fd, s) => {
    lines[fd] += s;
    let i;
    while ((i = lines[fd].indexOf("\n")) >= 0) {
      log(fd, lines[fd].slice(0, i));
      lines[fd] = lines[fd].slice(i + 1);
    }
  };
  const impl = {
    fd_write(fd, iovs, iovsLen, nwrittenPtr) {
      const d = dv(), m = u8();
      let n = 0;
      for (let i = 0; i < iovsLen; i++) {
        const p = d.getUint32(iovs + i * 8, true), l = d.getUint32(iovs + i * 8 + 4, true);
        if (fd === 1 || fd === 2) flush(fd, decoder.decode(m.subarray(p, p + l), { stream: true }));
        n += l;
      }
      d.setUint32(nwrittenPtr, n, true);
      return fd === 1 || fd === 2 ? ERRNO.SUCCESS : ERRNO.BADF;
    },
    fd_close: () => ERRNO.SUCCESS,
    fd_seek: () => ERRNO.NOSYS, // ESPIPE-like: not seekable; stdio never seeks
    fd_fdstat_get: () => ERRNO.BADF,
    clock_time_get(id, _precision, outPtr) {
      // 0 realtime, 1 monotonic, others (cpu time) approximated by monotonic
      const ns = id === 0 ? BigInt(Math.round(Date.now() * 1e6)) : BigInt(Math.round(performance.now() * 1e6));
      dv().setBigUint64(outPtr, ns, true);
      return ERRNO.SUCCESS;
    },
    clock_res_get(_id, outPtr) { dv().setBigUint64(outPtr, 1000n, true); return ERRNO.SUCCESS; },
    random_get(ptr, len) {
      const view = u8().subarray(ptr, ptr + len);
      for (let o = 0; o < len; o += 65536) crypto.getRandomValues(view.subarray(o, Math.min(len, o + 65536)));
      return ERRNO.SUCCESS;
    },
    environ_sizes_get(countPtr, sizePtr) { const d = dv(); d.setUint32(countPtr, 0, true); d.setUint32(sizePtr, 0, true); return 0; },
    environ_get: () => ERRNO.SUCCESS,
    args_sizes_get(countPtr, sizePtr) { const d = dv(); d.setUint32(countPtr, 0, true); d.setUint32(sizePtr, 0, true); return 0; },
    args_get: () => ERRNO.SUCCESS,
    proc_exit(code) { throw new ViewCoreError(`proc_exit(${code}) called by the core`); },
    sched_yield: () => ERRNO.SUCCESS,
  };
  return impl;
}

export class Core {
  /** Load from a URL (streaming compile when the server sends application/wasm), or from bytes / a Module. */
  static async load(source, opts = {}) {
    const t0 = performance.now();
    let module, fetchMs = 0, bytes = 0;
    if (source instanceof WebAssembly.Module) {
      module = source;
    } else if (source instanceof ArrayBuffer || ArrayBuffer.isView(source)) {
      module = await WebAssembly.compile(source);
    } else {
      const response = await fetch(source);
      if (!response.ok) throw new ViewCoreError(`fetch ${source}: ${response.status}`);
      const type = response.headers.get("content-type") || "";
      if (type.startsWith("application/wasm") && WebAssembly.compileStreaming) {
        module = await WebAssembly.compileStreaming(response);
      } else {
        const buf = await response.arrayBuffer();
        fetchMs = performance.now() - t0;
        bytes = buf.byteLength;
        module = await WebAssembly.compile(buf);
      }
    }
    const compileMs = performance.now() - t0; // fetch + compile (overlapped when streaming)
    const core = await Core.instantiate(module, opts);
    core.compileMs = compileMs;
    core.fetchMs = fetchMs;
    return core;
  }

  static async instantiate(module, opts = {}) {
    const t0 = performance.now();
    const log = opts.log || ((fd, line) => (fd === 2 ? console.error : console.log)("[core]", line));
    let memory = null;
    const wasi = makeWasi(() => memory, log);
    const imports = {};
    for (const { module: m, name, kind } of WebAssembly.Module.imports(module)) {
      imports[m] ??= {};
      if (m === "wasi_snapshot_preview1") {
        imports[m][name] = wasi[name] || (() => ERRNO.NOSYS);
      } else if (m === "env" && name === "emscripten_notify_memory_growth" && kind === "function") {
        imports[m][name] = () => {}; // views are re-taken on every call
      } else {
        throw new ViewCoreError(`the module imports ${m}.${name}, which the host does not provide`);
      }
    }
    const instance = await WebAssembly.instantiate(module, imports);
    memory = instance.exports.memory;
    if (instance.exports._initialize) instance.exports._initialize();
    // Its ABI first, before any call of the ABI's: a module that exports no cad_abi_version reports none, and is
    // refused as one of another, in the same one line, marked `unavailable` (a module this host runs nothing of, which
    // no document changes: the Worker says so across its boundary).
    const refused = line => Object.assign(new ViewCoreError(line), { unavailable: true });
    if (typeof instance.exports.cad_abi_version !== "function")
      throw refused(`the view core module reports no ABI; this host speaks ABI ${ABI}: rebuild the module`);
    const abi = instance.exports.cad_abi_version() >>> 0;
    if (abi !== ABI) throw refused(`the view core module speaks ABI ${abi}; this host speaks ABI ${ABI}: rebuild the module`);
    const core = new Core(instance, memory);
    core.module = module;
    core.opts = opts;
    core.instantiateMs = performance.now() - t0;
    return core;
  }

  constructor(instance, memory) {
    this.instance = instance;
    this.x = instance.exports;
    this.memory = memory;
    this.module = null;
    this.opts = {};
    this.generation = 0; // a Doc opened in another generation is gone with the instance it lived in
    this.compileMs = 0;
    this.instantiateMs = 0;
    this.lenPtr = this.x.cad_alloc(4) >>> 0; // out-length cell, reused
  }

  /**
   * A fresh instance of the same compiled module in place of this one, after a fault (isFault): its memory, its
   * documents and parts are let go, and a Doc opened before refuses from now on.
   */
  async renew() {
    const fresh = await Core.instantiate(this.module, this.opts);
    this.instance = fresh.instance;
    this.x = fresh.x;
    this.memory = fresh.memory;
    this.lenPtr = fresh.lenPtr;
    this.generation += 1;
  }

  get memoryBytes() { return this.memory.buffer.byteLength; }

  /**
   * The most memory this instance may take (bytes), set before it reads a document: the module refuses, by its own
   * error (`out of budget: …`), to hold more than the smaller of it and its own rule for each read (the module's
   * README, "Memory"). 0 for none. Returns whether a budget is set.
   */
  setBudget(bytes) {
    this.budget = Math.max(0, Math.floor(Number(bytes) || 0));
    if (!this.budget) return false;
    this.x.cad_set_memory_budget(BigInt.asUintN(64, BigInt(this.budget)));
    return true;
  }
  get occtVersion() { return this.cstr(this.x.cad_occt_version() >>> 0); }
  lastError() { return this.cstr(this.x.cad_last_error() >>> 0); }

  cstr(ptr) {
    if (!ptr) return "";
    const m = new Uint8Array(this.memory.buffer);
    let e = ptr;
    while (m[e] !== 0) e++;
    return new TextDecoder().decode(m.subarray(ptr, e));
  }

  fail(what) { throw new ViewCoreError(`${what}: ${this.lastError() || "unknown error"}`); }

  /**
   * Run `call` in the instance, unless it trapped before: an instance a trap left (`trapped`) is never entered again,
   * not even to free what it was given; its memory and stack are as the trap found them.
   */
  enter(call) {
    if (this.trapped) throw new ViewCoreError("this view core instance faulted before: it runs nothing more");
    try {
      return call();
    } catch (error) {
      if (isFault(error)) this.trapped = true;
      throw error;
    }
  }

  /** Call a cad_* function that returns a core buffer (args, then the out-length pointer); copy it out and free it. */
  result(name, ...args) {
    return this.enter(() => {
      const ptr = this.x[name](...args, this.lenPtr) >>> 0;
      if (!ptr) this.fail(name);
      const n = new DataView(this.memory.buffer).getUint32(this.lenPtr, true);
      const out = new Uint8Array(this.memory.buffer, ptr, n).slice(); // own buffer
      this.x.cad_free(ptr);
      return out;
    });
  }

  /** Open an .xbf's bytes; `stem` names the document where its file does not (the file's stem). */
  openXbf(data, stem = "") { return this.open("cad_open_xbf", data, stem); }

  /** Open a STEP's bytes, as cad's engine reads the file. */
  openStep(data, stem = "") {
    return this.open("cad_open_step", data, stem);
  }

  /** Open a DXF's bytes: a drawing, read and drawn now, which answers `drawing` alone. */
  openDxf(data) {
    const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
    const n = bytes.length;
    if (n > MAX_GIVEN) throw new ViewCoreError(`the drawing is ${n} bytes, more than the core can be given`);
    const h = this.enter(() => {
      const ptr = this.x.cad_alloc(n) >>> 0;
      if (!ptr && n) this.fail("cad_alloc");
      new Uint8Array(this.memory.buffer, ptr, n).set(bytes);
      const opened = this.x.cad_open_dxf(ptr, n);
      this.x.cad_free(ptr);
      return opened;
    });
    if (!h) this.fail("cad_open_dxf");
    return new Doc(this, h);
  }

  /** Open a part's shape bytes by themselves: a document of that one part, index 0, with no structure. */
  openShape(data) {
    const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
    const n = bytes.length;
    if (n > MAX_GIVEN) throw new ViewCoreError(`the shape is ${n} bytes, more than the core can be given`);
    const h = this.enter(() => {
      const ptr = this.x.cad_alloc(n) >>> 0;
      if (!ptr && n) this.fail("cad_alloc");
      new Uint8Array(this.memory.buffer, ptr, n).set(bytes);
      const opened = this.x.cad_open_shape(ptr, n);
      this.x.cad_free(ptr);
      return opened;
    });
    if (!h) this.fail("cad_open_shape");
    return new Doc(this, h);
  }

  /**
   * The canonical form of a part's shape bytes (include/libcad.h, cad_canonical): the same bytes but for the numbers
   * the kernel's reader makes again at every read. Bytes that are no shape bytes are refused, by the core's line.
   */
  canonical(data) {
    const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
    const n = bytes.length;
    if (n > MAX_GIVEN) throw new ViewCoreError(`the shape is ${n} bytes, more than the core can be given`);
    return this.enter(() => {
      const ptr = this.x.cad_alloc(n) >>> 0;
      if (!ptr && n) this.fail("cad_alloc");
      new Uint8Array(this.memory.buffer, ptr, n).set(bytes);
      const made = this.x.cad_canonical(ptr, n, this.lenPtr) >>> 0;
      this.x.cad_free(ptr);
      if (!made) this.fail("cad_canonical");
      const size = new DataView(this.memory.buffer).getUint32(this.lenPtr, true);
      const out = new Uint8Array(this.memory.buffer, made, size).slice(); // own buffer
      this.x.cad_free(made);
      return out;
    });
  }

  open(fn, data, stem) {
    const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
    const name = new TextEncoder().encode(String(stem || ""));
    const n = bytes.length;
    if (n + name.length > MAX_GIVEN) throw new ViewCoreError(`the document is ${n} bytes, more than the core can be given`);
    const h = this.enter(() => {
      const ptr = this.x.cad_alloc(n + name.length) >>> 0;
      if (!ptr && n) this.fail("cad_alloc");
      const into = new Uint8Array(this.memory.buffer, ptr, n + name.length);
      into.set(bytes);
      into.set(name, n);
      // Freed only where the read returned: a trap inside it leaves the instance as it is (`enter`).
      const opened = this.x[fn](ptr, n, ptr + n, name.length);
      this.x.cad_free(ptr);
      return opened;
    });
    if (!h) this.fail(fn);
    return new Doc(this, h);
  }
}

const json = (u8) => JSON.parse(new TextDecoder().decode(u8));

/** The exports the core writes, by the viewer's format name, each its cad_* function. */
export const EXPORTS = Object.freeze({ step: "cad_step", stl: "cad_stl", threemf: "cad_3mf", glb: "cad_glb" });

export class Doc {
  constructor(core, handle) { this.core = core; this.handle = handle; this.generation = core.generation; }
  /** The handle, where the document still lives (not closed, not let go with a faulted instance). */
  get h() {
    if (!this.handle) throw new ViewCoreError("the document is closed");
    if (this.generation !== this.core.generation) throw new ViewCoreError("the document was let go when the core faulted: open it again");
    return this.handle;
  }
  structureBytes() { return this.core.result("cad_structure", this.h); }
  structure() { return json(this.structureBytes()); }
  shapeBytes(part) { return this.core.result("cad_shape_bytes", this.h, int32(part, "a part")); }
  mesh(part) { return this.core.result("cad_mesh", this.h, int32(part, "a part")); }
  /** The faces the part's mesh leaves without triangles: each ordinal (as text) with what is said of it. */
  unmeshedBytes(part) { return this.core.result("cad_unmeshed", this.h, int32(part, "a part")); }
  unmeshed(part) { return json(this.unmeshedBytes(part)); }
  factBytes(part, kind, ordinal) {
    const code = typeof kind === "string" ? KINDS[kind] : kind;
    if (code !== 0 && code !== 1 && code !== 2) throw new ViewCoreError(`no kind ${kind}: face, edge or vertex`);
    return this.core.result("cad_fact", this.h, int32(part, "a part"), code, int32(ordinal, "an ordinal"));
  }
  fact(part, kind, ordinal) { return json(this.factBytes(part, kind, ordinal)); }
  groupsBytes(part) { return this.core.result("cad_groups", this.h, int32(part, "a part")); }
  groups(part) { return json(this.groupsBytes(part)); }
  elementsBytes(part) { return this.core.result("cad_elements", this.h, int32(part, "a part")); }
  elements(part) { return json(this.elementsBytes(part)); }
  measureBytes(part) { return this.core.result("cad_measure", this.h, int32(part, "a part")); }
  measure(part) { return json(this.measureBytes(part)); }
  /** A DXF's drawing (include/libcad.h, cad_drawing: schema 4), its JSON's bytes and parsed. */
  drawingBytes() { return this.core.result("cad_drawing", this.h); }
  drawing() { return json(this.drawingBytes()); }
  /**
   * The whole document as a file, as `cad export` writes it: `format` one of EXPORTS' keys, or "xbf" for a STEP's
   * document (`xbfBytes`, its writer record naming `release`).
   */
  exportBytes(format, release = "") {
    if (format === "xbf") return this.xbfBytes(release);
    const fn = EXPORTS[format];
    if (!fn) throw new ViewCoreError(`the core exports no ${format}`);
    return this.core.result(fn, this.h);
  }
  /**
   * A STEP's document as the .xbf `cad export FILE.step OUT.xbf` writes (cad_xbf): its writer record names `release`,
   * the cad release the host is ("" for 0+unknown). A document read from an .xbf refuses it.
   */
  xbfBytes(release = "") {
    const core = this.core, h = this.h;
    const said = new TextEncoder().encode(String(release || ""));
    if (said.length > 64) throw new ViewCoreError("the release an .xbf's writer record names is at most 64 characters");
    const at = said.length ? core.enter(() => {
      const ptr = core.x.cad_alloc(said.length) >>> 0;
      if (!ptr) core.fail("cad_alloc");
      new Uint8Array(core.memory.buffer, ptr, said.length).set(said);
      return ptr;
    }) : 0;
    try {
      return core.result("cad_xbf", h, at, said.length);
    } finally {
      // Freed only where the call returned: an instance a trap left is entered no more (`enter`).
      if (at && !core.trapped) core.x.cad_free(at);
    }
  }
  close() {
    if (this.handle && this.generation === this.core.generation) this.core.x.cad_close(this.handle);
    this.handle = 0;
  }
}
