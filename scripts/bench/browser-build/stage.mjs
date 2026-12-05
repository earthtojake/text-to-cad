#!/usr/bin/env node
// The experimental in-browser build's kernel, staged beside a built viewer (`packages/core/src/client/browserBuild/`):
// a copy of the viewer's build (apps/web/dist) with `browser-build/` in it, which the share service run locally
// (`apps/share/serve.mjs --assets OUT`) serves at the page's own origin.
//
//   node scripts/bench/browser-build/stage.mjs --packages DIR --out DIR [--viewer apps/web/dist]
//
// --packages  the pinned kernel, downloaded (lock.mjs: Pyodide's core under pyodide/, one wheel per package under
//             wheels/); each file is checked against its pin's sha256 (a slim wheel against `<file>.sha256` beside it)
// --out       the folder to write: the viewer's build, and browser-build/ (kernel.json, pyodide/, wheels/, cad's source)
// --viewer    the viewer's build to copy (default apps/web/dist; `scripts/bundle/bundle.sh` makes it)
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "../../..");
const { values: options } = parseArgs({ options: { packages: { type: "string" }, out: { type: "string" },
  viewer: { type: "string", default: path.join(ROOT, "apps/web/dist") }, help: { type: "boolean", short: "h" } } });
if (options.help || !options.packages || !options.out) {
  console.log("usage: node scripts/bench/browser-build/stage.mjs --packages DIR --out DIR [--viewer apps/web/dist]");
  process.exit(options.help ? 0 : 2);
}

const { default: lock } = await import("./lock.mjs");
const sha256 = (bytes) => createHash("sha256").update(bytes).digest("hex");
function checked(file, pin) {
  const bytes = fs.readFileSync(file);
  const want = pin.slim ? fs.readFileSync(`${file}.sha256`, "utf8").trim() : pin.sha256;
  if (sha256(bytes) !== want) throw new Error(`${file} is not the pinned ${pin.file}`);
  return bytes;
}

// The zip of cad's library: its `cad/` package, as `cad/**`, stored (the page's fetch is compressed by the server).
const CRC = new Uint32Array(256).map((_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
const crc32 = (data) => { let crc = 0xffffffff; for (const byte of data) crc = CRC[(crc ^ byte) & 255] ^ (crc >>> 8); return (crc ^ 0xffffffff) >>> 0; };
function zipOf(entries) {
  const encoder = new TextEncoder();
  const parts = [], central = [];
  let offset = 0;
  for (const { name: text, data } of entries) {
    const name = encoder.encode(text), crc = crc32(data);
    const head = new DataView(new ArrayBuffer(30));
    head.setUint32(0, 0x04034b50, true); head.setUint16(4, 20, true); head.setUint16(12, 33, true);
    head.setUint32(14, crc, true); head.setUint32(18, data.length, true); head.setUint32(22, data.length, true); head.setUint16(26, name.length, true);
    const row = new DataView(new ArrayBuffer(46));
    row.setUint32(0, 0x02014b50, true); row.setUint16(4, 20, true); row.setUint16(6, 20, true); row.setUint16(14, 33, true);
    row.setUint32(16, crc, true); row.setUint32(20, data.length, true); row.setUint32(24, data.length, true);
    row.setUint16(28, name.length, true); row.setUint32(42, offset, true);
    parts.push(new Uint8Array(head.buffer), name, data);
    central.push(new Uint8Array(row.buffer), name);
    offset += 30 + name.length + data.length;
  }
  const size = central.reduce((sum, part) => sum + part.length, 0);
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true); end.setUint16(8, entries.length, true); end.setUint16(10, entries.length, true);
  end.setUint32(12, size, true); end.setUint32(16, offset, true);
  return Buffer.concat([...parts, ...central, new Uint8Array(end.buffer)]);
}
function sourceZip(folder) {
  const entries = [];
  const walk = (dir) => {
    for (const item of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => (a.name < b.name ? -1 : 1))) {
      const full = path.join(dir, item.name);
      if (item.isDirectory()) { if (item.name !== "__pycache__") walk(full); continue; }
      if (item.name.endsWith(".pyc") || item.name.endsWith(".md")) continue;
      entries.push({ name: path.relative(folder, full).split(path.sep).join("/"), data: fs.readFileSync(full) });
    }
  };
  walk(path.join(folder, "cad"));
  return zipOf(entries);
}

const out = path.resolve(options.out);
fs.rmSync(out, { recursive: true, force: true });
fs.cpSync(path.resolve(options.viewer), out, { recursive: true });
const base = path.join(out, "browser-build");
fs.mkdirSync(path.join(base, "pyodide"), { recursive: true });
fs.mkdirSync(path.join(base, "wheels"), { recursive: true });
let pyodideBytes = 0;
for (const pin of lock.core) {
  const bytes = checked(path.join(options.packages, "pyodide", pin.file), pin);
  fs.writeFileSync(path.join(base, "pyodide", pin.file), bytes);
  if (pin.file !== "pyodide.mjs" && pin.file !== "pyodide-lock.json") pyodideBytes += bytes.length;
}
const packages = lock.packages.map((pin) => {
  const bytes = checked(path.join(options.packages, "wheels", pin.file), pin);
  fs.writeFileSync(path.join(base, "wheels", pin.file), bytes);
  return { name: pin.name, file: pin.file, bytes: bytes.length };
});
const zip = sourceZip(path.join(ROOT, "packages/cad/src"));
const cad = { file: `cad-src.${sha256(zip).slice(0, 16)}.zip`, bytes: zip.length };
fs.writeFileSync(path.join(base, cad.file), zip);
// The kernel's version, which names the page's Cache Storage of its files: its pins and cad's source.
const version = sha256(JSON.stringify({ core: lock.core.map((pin) => pin.sha256), packages: packages.map((entry) => entry.file), cad: cad.file })).slice(0, 16);
fs.writeFileSync(path.join(base, "kernel.json"), JSON.stringify({ version, pyodide: "pyodide/", pyodideBytes, packages, cad }, null, 1));
// As the share service's deploy writes them (apps/share/build.mjs), and the kernel's files kept by the browser for
// good: each is named by its version, or by its digest (cad's source). kernel.json is not, and is asked again.
fs.writeFileSync(path.join(out, "_headers"), "/*\n  X-Robots-Tag: noindex, nofollow\n/cad-occt/*.wasm\n  Cache-Control: public, max-age=31536000, immutable\n"
  + "/browser-build/wheels/*\n  Cache-Control: public, max-age=31536000, immutable\n/browser-build/pyodide/*\n  Cache-Control: public, max-age=31536000, immutable\n"
  + "/browser-build/cad-src.*\n  Cache-Control: public, max-age=31536000, immutable\n");
const total = pyodideBytes + cad.bytes + packages.reduce((sum, entry) => sum + entry.bytes, 0);
console.log(`${out}: the viewer, and browser-build/ (${packages.length} wheels, cad's source ${(cad.bytes / 1048576).toFixed(1)} MB; ${(total / 1048576).toFixed(1)} MB in all)`);
