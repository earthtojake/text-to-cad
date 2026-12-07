import { describe, expect, it, vi } from 'vitest';
import { encodeBase64 } from '@cad/core/client';
import { createServer } from './server';
import { createTunnelClient, createTunnelDerived, createTunnelFetch, TUNNEL_REPLY_MAX_BYTES } from './tunnel';

const made = vi.hoisted(() => ({ options: [] as Record<string, unknown>[] }));
vi.mock('@cad/core/client', async (original) => {
  const actual = await original<typeof import('@cad/core/client')>();
  return { ...actual, createCadClient: (options: Record<string, unknown>) => {
    made.options.push(options);
    return actual.createCadClient(options);
  } };
});

const NONE = 0xFFFFFFFF;
const LATER = 0xFFFFFFFE;
const MODULE = 'ab'.repeat(32);

/** An answer as `/api/derived` frames it: per name four bytes of its length (or NONE, LATER), then its bytes. */
function framed(pieces: (Uint8Array | undefined | typeof LATER)[]): Uint8Array {
  const parts: Uint8Array[] = [];
  for (const piece of pieces) {
    const head = new Uint8Array(4);
    new DataView(head.buffer).setUint32(0, piece === undefined ? NONE : piece === LATER ? LATER : piece.byteLength, true);
    parts.push(head);
    if (piece instanceof Uint8Array) parts.push(piece);
  }
  const out = new Uint8Array(parts.reduce((sum, part) => sum + part.byteLength, 0));
  let at = 0;
  for (const part of parts) { out.set(part, at); at += part.byteLength; }
  return out;
}

/** A piece's bytes, `length` of them, of its own pattern. */
function piece(length: number, seed: number): Uint8Array {
  const bytes = new Uint8Array(length);
  for (let at = 0; at < length; at += 1) bytes[at] = (at * 31 + seed * 17) & 0xFF;
  return bytes;
}

/**
 * The computer's viewer as the CAD app reaches its `/api/derived` through `cad_http` (`cad/_mcp/tunnel.py`): each
 * read's answer one reply at most (`derived.ANSWER_HEADER`), a first piece longer than one reply alone, every long
 * answer a range at a time, its etag the answer's digest. `held` by name; `answer(ids)` in place of the store's own
 * where given. `asked`: each call's method, path and headers.
 */
function viewer(held: Record<string, Uint8Array>, { answer, fail }: {
  answer?: (ids: string[], call: number) => Uint8Array; fail?: (call: number) => unknown } = {}) {
  const asked: { method: string; path: string; ids: string[]; range?: string; ifRange?: string }[] = [];
  const server = createServer({
    callTool: async (_name, args: any) => {
      const url = new URL(args.url);
      asked.push({ method: args.method, path: url.pathname, ids: url.searchParams.getAll('id'), range: args.headers.range,
        ifRange: args.headers['if-range'] });
      const failed = fail?.(asked.length);
      if (failed instanceof Error) throw failed;
      if (typeof failed === 'number') {
        return { structuredContent: { status: failed, headers: { 'content-type': 'application/json' },
          body: encodeBase64(new TextEncoder().encode('{"error":"refused","hint":"reload the page"}')) } };
      }
      const ids = url.searchParams.getAll('id');
      let bytes: Uint8Array;
      if (answer) bytes = answer(ids, asked.length);
      else {
        let size = 0;
        let pieces = 0;
        let later = false;
        bytes = framed(ids.map((id) => {
          const found = held[id];
          later ||= found !== undefined && pieces > 0 && size + 4 + found.byteLength > TUNNEL_REPLY_MAX_BYTES - 1024;
          if (later) return LATER;
          size += 4 + (found?.byteLength ?? 0);
          if (found) pieces += 1;
          return found;
        }));
      }
      const etag = `"${bytes.byteLength}-${bytes[bytes.byteLength - 1] ?? 0}"`;
      const [, first, last] = (/^bytes=(\d+)-(\d+)$/.exec(args.headers.range) || []).map(Number);
      const end = Math.min(bytes.byteLength - 1, last);
      if (first === 0 && end === bytes.byteLength - 1) {
        return { structuredContent: { status: 200, body: encodeBase64(bytes), headers: { 'content-length': String(bytes.byteLength) } } };
      }
      return { structuredContent: { status: 206, body: encodeBase64(bytes.slice(first, end + 1)), headers: {
        'content-range': `bytes ${first}-${end}/${bytes.byteLength}`, 'content-length': String(end - first + 1), etag } } };
    },
  }, 'app-capability');
  return { fetch: createTunnelFetch(server), asked };
}

const ids = (count: number) => Array.from({ length: count }, (_, at) => `${at.toString(16).padStart(32, '0')}@0.25-28.5`);

describe("the computer's store of what its pages derived, read by the CAD app", () => {
  it('reads a batch many replies long whole and equal, a read a reply, a longer piece alone in parts', async () => {
    // As the hypercar's meshes: the largest over one reply, the rest summing to many replies.
    const names = ids(40);
    const held = Object.fromEntries(names.slice(0, 39).map((id, at) => [id, piece(at === 0 ? 4_245_844 : [20_000, 70_000, 150_000, 600_000][at % 4], at)]));
    const { fetch, asked } = viewer(held);
    const store = createTunnelDerived(fetch);
    expect(store.name).toBe('disk');
    expect(store.write).toBeUndefined();
    const found = await store.read(MODULE, 'mesh', names);
    expect(found.map((bytes) => bytes && new Uint8Array(bytes))).toEqual([...names.slice(0, 39).map((id) => held[id]), undefined]);
    // Reads only, of the store's route, each first asked a reply long, the long piece's rest naming its first part.
    expect(new Set(asked.map((call) => `${call.method} ${call.path}`))).toEqual(new Set(['GET /api/derived']));
    const parts = asked.filter((call) => call.range !== `bytes=0-${TUNNEL_REPLY_MAX_BYTES - 1}`);
    expect(parts).toHaveLength(1);
    // (Its answer: the piece and its length, and the 39 names after it left for later.)
    const length = 4 + 4_245_844 + 39 * 4;
    expect(parts[0]).toMatchObject({ range: `bytes=${TUNNEL_REPLY_MAX_BYTES}-${length - 1}`, ifRange: `"${length}-255"` });
    expect(asked.length).toBeGreaterThan(Object.values(held).reduce((sum, bytes) => sum + bytes.byteLength, 0) / TUNNEL_REPLY_MAX_BYTES);
  });

  it('answers nothing, and the frame derives, where the store fails, refuses, or its answer changes between parts', async () => {
    const names = ids(3);
    const held = Object.fromEntries(names.map((id, at) => [id, piece(1000, at)]));
    // The host's call fails: none, and asked again at the next read.
    const failing = viewer(held, { fail: (call) => (call === 1 ? new Error('the call failed') : undefined) });
    const store = createTunnelDerived(failing.fetch);
    expect(await store.read(MODULE, 'mesh', names)).toEqual([undefined, undefined, undefined]);
    expect((await store.read(MODULE, 'mesh', names)).every(Boolean)).toBe(true);
    // A viewer of another release's page (409): none, and never asked again.
    const refusing = viewer(held, { fail: () => 409 });
    const refused = createTunnelDerived(refusing.fetch);
    expect(await refused.read(MODULE, 'mesh', names)).toEqual([undefined, undefined, undefined]);
    expect(await refused.read(MODULE, 'mesh', names)).toEqual([undefined, undefined, undefined]);
    expect(refusing.asked).toHaveLength(1);
    // A long answer whose second part is of another answer (a piece written meanwhile): none of it, never a failed read.
    const long = piece(TUNNEL_REPLY_MAX_BYTES + 10, 7);
    const changing = viewer({}, { answer: (_ids, call) => framed([long, call === 1 ? undefined : piece(5, 1)]) });
    expect(await createTunnelDerived(changing.fetch).read(MODULE, 'mesh', names.slice(0, 2))).toEqual([undefined, undefined]);
  });

  it("is the store of the CAD app's client", () => {
    const { fetch } = viewer({});
    made.options.length = 0;
    createTunnelClient(fetch).dispose();
    const [options] = made.options;
    expect(options.derived).toMatchObject({ name: 'disk' });
    expect((options.derived as { write?: unknown }).write).toBeUndefined();
  });
});
