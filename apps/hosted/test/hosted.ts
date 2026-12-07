/** What the storage tests share: the Worker's routes called with the tests' caller, accounts, and files packed as
 * the command packs them. */

import { createExecutionContext } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { expect } from "vitest";

import { DOCUMENT_KINDS } from "../src/api/manifest";
import { kindOf } from "../src/api/names";
import { hex } from "../src/ids";
import type { ManifestFile } from "../src/storage";
import { ROUTES, router } from "../src/worker";
import { headerAuthenticate } from "./auth";

export const ORIGIN = "https://cad.fun";
const handle = router(ROUTES, headerAuthenticate);
let addresses = 0;

export interface Call extends Omit<RequestInit, "body"> {
  /** The caller, as the tests' header names it: `<account> [<scope> ...]`. */
  as?: string;
  /** A body: JSON for an object, else as it is; its Content-Length is sent. */
  body?: unknown;
  /** The bindings, where a test changes one (a limit). */
  bindings?: typeof env;
}

/** The Worker's routes, as the Worker routes them but asking the tests' caller. Each call from its own address, so
 * no limiter of public reads counts the tests together. */
export async function call(path: string, init: Call = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (init.as) headers.set("Cad-Test-Account", init.as);
  if (!headers.has("CF-Connecting-IP")) headers.set("CF-Connecting-IP", `198.51.100.${(addresses += 1) % 250}`);
  let body: BodyInit | undefined;
  if (init.body instanceof Uint8Array || typeof init.body === "string") body = init.body as BodyInit;
  else if (init.body !== undefined) body = JSON.stringify(init.body);
  if (body !== undefined && !headers.has("Content-Length")) {
    headers.set("Content-Length", String(typeof body === "string" ? new TextEncoder().encode(body).byteLength
      : (body as Uint8Array).byteLength));
  }
  const request = new Request(`${ORIGIN}${path}`, { ...init, headers, body });
  const answer = await handle(request, init.bindings ?? env, createExecutionContext());
  expect(answer.headers.get("X-Robots-Tag"), path).toBe("noindex, nofollow");
  return answer;
}

/** A refusal: its status, its word, and a hint. */
export async function refusal(answer: Response, status: number, error: string) {
  expect(answer.status).toBe(status);
  const body = await answer.json<{ error: string; hint: string } & Record<string, unknown>>();
  expect(body.error).toBe(error);
  expect(body.hint).toMatch(/\S/);
  return body;
}

/** An account, as signing in makes one. */
export async function account(id: string): Promise<string> {
  await env.DB.prepare("INSERT OR IGNORE INTO accounts (id, email, created) VALUES (?1, ?2, ?3)")
    .bind(id, `${id}@example.com`, new Date().toISOString()).run();
  return id;
}

const UTF8 = new TextEncoder();

/** `content`'s gzip member, as the command writes one. */
export async function gzip(content: string | Uint8Array): Promise<Uint8Array> {
  const bytes = typeof content === "string" ? UTF8.encode(content) : content;
  return new Uint8Array(await new Response(new Response(bytes).body!.pipeThrough(new CompressionStream("gzip"))).arrayBuffer());
}

const CRC_TABLE = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});

/** `bytes`' CRC-32 (gzip's). */
export function crc32(bytes: Uint8Array): number {
  let crc = 0xffffffff;
  for (const byte of bytes) crc = CRC_TABLE[(crc ^ byte) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

/** `content` as one gzip member of a piece, as the machine makes one (`cad._internal.pieces.joinable`): blocks that
 * end on a byte, flushed, then an empty last block. Its data in stored blocks, which any inflater reads. */
export function joinable(content: string | Uint8Array): Uint8Array {
  const data = typeof content === "string" ? UTF8.encode(content) : content;
  const parts: number[] = [0x1f, 0x8b, 0x08, 0, 0, 0, 0, 0, 0, 0xff];
  for (let at = 0; at < data.byteLength; at += 65535) {
    const block = data.subarray(at, at + 65535);
    parts.push(0, block.byteLength & 0xff, block.byteLength >> 8, ~block.byteLength & 0xff, (~block.byteLength >> 8) & 0xff, ...block);
  }
  const crc = crc32(data);
  const size = data.byteLength >>> 0;
  parts.push(0, 0, 0, 0xff, 0xff, 3, 0, crc & 0xff, (crc >>> 8) & 0xff, (crc >>> 16) & 0xff, crc >>> 24,
             size & 0xff, (size >>> 8) & 0xff, (size >>> 16) & 0xff, size >>> 24);
  return new Uint8Array(parts);
}

/** `member`'s bytes, inflated. */
export async function inflated(member: Uint8Array): Promise<string> {
  return new Response(new Response(member).body!.pipeThrough(new DecompressionStream("gzip"))).text();
}

export async function sha256(content: string | Uint8Array): Promise<string> {
  const bytes = typeof content === "string" ? UTF8.encode(content) : content;
  return hex(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes as BufferSource)));
}

export interface Pack {
  id: string;
  bytes: Uint8Array;
}

/** Packs, one a group of `[path, content]`: each file's gzip member back to back, and each file's entry, saying where
 * its member lies. A member given as bytes is taken as it is. */
export async function packed(...groups: [string, string | { member: Uint8Array; content: string }][][]) {
  const packs: Pack[] = [];
  const files: Record<string, ManifestFile> = {};
  for (const group of groups) {
    const members = await Promise.all(group.map(([, content]) => (typeof content === "string" ? gzip(content) : content.member)));
    const bytes = new Uint8Array(members.reduce((sum, member) => sum + member.byteLength, 0));
    let offset = 0;
    for (const member of members) {
      bytes.set(member, offset);
      offset += member.byteLength;
    }
    const id = await sha256(bytes);
    offset = 0;
    for (const [index, [path, given]] of group.entries()) {
      const content = typeof given === "string" ? given : given.content;
      files[path] = { sha256: await sha256(content), bytes: UTF8.encode(content).byteLength, at: [[id, offset, members[index].byteLength]] };
      offset += members[index].byteLength;
    }
    packs.push({ id, bytes });
  }
  return { packs, files };
}

/** A manifest of `files`, its document the first of them unless said. */
export function manifestOf(files: Record<string, ManifestFile>, { source, name = "bracket", kind, document }:
  { source?: Record<string, ManifestFile>; name?: string; kind?: string; document?: string } = {}) {
  const file = document ?? Object.keys(files)[0];
  kind ??= DOCUMENT_KINDS[kindOf(file) ?? "xbf"];
  return { format: "cad-file/1", name, document: { kind, name: file.split("/").at(-1)!, file }, files,
           ...(source ? { source } : {}) };
}

/** Each pack uploaded by `as`. */
export async function upload(as: string, packs: Pack[]): Promise<void> {
  for (const pack of packs) expect((await call(`/v1/packs/${pack.id}`, { method: "PUT", as, body: pack.bytes })).status).toBe(201);
}

/** A manifest committed as the file `name`'s next revision. */
export function commit(as: string, name: string, manifest: unknown, headers: HeadersInit = {}): Promise<Response> {
  return call(`/v1/files/${name.split("/").map(encodeURIComponent).join("/")}`,
              { method: "PUT", as, body: manifest, headers: { "Content-Type": "application/json", ...headers } });
}

/** A file pushed as the command pushes one: its packs, then its manifest. Its entry. */
export async function pushed(as: string, name: string, ...groups: [string, string][][]) {
  const { packs, files } = await packed(...groups);
  await upload(as, packs);
  const answer = await commit(as, name, manifestOf(files));
  expect(answer.status, await answer.clone().text()).toBeLessThan(300);
  return { packs, files, entry: await answer.json<{ id: string; revision: number; share: unknown }>() };
}

/** A zip's bytes. */
export async function bytesOf(answer: Response): Promise<Uint8Array> {
  return new Uint8Array(await answer.arrayBuffer());
}
