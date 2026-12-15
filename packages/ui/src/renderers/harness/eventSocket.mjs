// The server's side of a page's event socket (`GET /api/events`, upgraded to a WebSocket: `docs/wire-format.md` of
// cad's engine), as a browser suite's fixture server answers it: the opening handshake, the page's masked text
// messages (each JSON, handed to `onMessage`), a ping answered, a close echoed, and batches sent as text, one frame
// each. A suite's server hands its `upgrade` event here (`server.on('upgrade', ...)`).
import { createHash } from 'node:crypto';

const GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11';

/** One frame of the server's: never masked, whole. */
function frame(opcode, payload) {
  const length = payload.length;
  const head = length < 126 ? Buffer.from([0x80 | opcode, length])
    : length < 65536 ? Buffer.from([0x80 | opcode, 126, length >> 8, length & 0xff])
      : Buffer.concat([Buffer.from([0x80 | opcode, 127]), (() => { const size = Buffer.alloc(8); size.writeBigUInt64BE(BigInt(length)); return size; })()]);
  return Buffer.concat([head, payload]);
}

/**
 * Answer an upgrade `request` on `socket` as an event socket: null where it asks for none (the caller ends it).
 * @param {import('node:http').IncomingMessage} request
 * @param {import('node:stream').Duplex} socket
 * @param {Buffer} head what was read past the request's head
 * @param {(message: any) => void} onMessage each message the page sends, parsed
 * @returns {{ send(batch: object): void, close(): void, onClose(listener: () => void): void } | null}
 */
export function acceptEventSocket(request, socket, head, onMessage) {
  const key = request.headers['sec-websocket-key'];
  if (String(request.headers.upgrade || '').toLowerCase() !== 'websocket' || !key) return null;
  const accept = createHash('sha1').update(`${key}${GUID}`).digest('base64');
  socket.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\n\r\n`);
  let buffer = Buffer.from(head || []);
  let open = true;
  const closers = new Set();
  const end = () => { if (!open) return; open = false; for (const listener of closers) listener(); };
  const write = (data) => { if (open && !socket.destroyed) socket.write(data); };
  socket.on('data', (chunk) => {
    buffer = Buffer.concat([buffer, chunk]);
    for (;;) {
      if (buffer.length < 2) return;
      const opcode = buffer[0] & 0x0f;
      let length = buffer[1] & 0x7f;
      let at = 2;
      if (length === 126) { if (buffer.length < 4) return; length = buffer.readUInt16BE(2); at = 4; }
      else if (length === 127) { if (buffer.length < 10) return; length = Number(buffer.readBigUInt64BE(2)); at = 10; }
      if (buffer.length < at + 4 + length) return;
      const mask = buffer.subarray(at, at + 4);
      const payload = Buffer.from(buffer.subarray(at + 4, at + 4 + length).map((byte, index) => byte ^ mask[index % 4]));
      buffer = buffer.subarray(at + 4 + length);
      if (opcode === 0x8) { write(frame(0x8, payload.subarray(0, 2))); end(); socket.end(); return; }
      if (opcode === 0x9) { write(frame(0xa, payload)); continue; }
      if (opcode !== 0x1) continue;
      try { onMessage(JSON.parse(payload.toString('utf8'))); } catch { /* not JSON: the suite's own page never sends it */ }
    }
  });
  socket.on('close', end);
  socket.on('error', end);
  return {
    send(batch) { write(frame(0x1, Buffer.from(JSON.stringify(batch), 'utf8'))); },
    close() { write(frame(0x8, Buffer.from([0x03, 0xe9]))); end(); socket.end(); },
    onClose(listener) { closers.add(listener); },
  };
}
