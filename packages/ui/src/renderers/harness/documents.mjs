// The engine's document routes as a browser suite's fixture server answers them (`docs/wire-format.md` of cad's
// engine, "The document routes and the event socket"), for the documents it holds: a document's read by its path or
// its id (`GET /api/documents?path=`, `GET /api/documents/<id>`), its file's bytes at their version
// (`GET /api/documents/<id>/file?name=`, `x-cad-version`), and the page's event socket (`GET /api/events`, upgraded:
// `upgrade`, which the suite's server hands its `upgrade` event), whose first batch for what the page says it watches
// is each document's state and which says each document's new version as the suite writes one (`changed`), and what
// the viewer makes of a document's version (`GET /api/derived?kind=&doc=&version=&id=...`): of a stand-in `.xbf` or
// `.dxf` (`@cad/core`'s `lib/xbf/__fixtures__/served.js`), its structure, its parts' meshes (`partOf`) and tables, and
// its drawing, as a local viewer's reader makes them; and of a GSL model, its field (by the document's version) and
// each texture it names (`<version>/<name>`), as the suite says them: a 422 in its words where its `field` refuses.
// A route under any prefix (a pane's `/one`) is answered alike.
import { madePieces } from '@cad/core/lib/xbf/__fixtures__/served.js';
import { acceptEventSocket } from './eventSocket.mjs';

// What a backend's read says a page may ask of a document of each kind, as its type says it (`cad._documents`): the
// kinds of piece made of it (`artifacts`; `whole`, of the version of the document whole and not of its own file's) and
// the formats it is written as, with the one that is its own file (`exports`).
const KERNEL = Object.freeze({ artifacts: ['structure', 'mesh', 'elements'], formats: ['step', 'stl', 'threemf', 'glb', 'xbf'] });
const ASKED = Object.freeze({
  xbf: { ...KERNEL, own: 'xbf' }, step: { ...KERNEL, own: 'step' }, dxf: { artifacts: ['drawing'] },
  gsl: { artifacts: ['field', 'texture'], whole: true },
  glb: { formats: ['stl', 'threemf'] }, stl: { formats: ['threemf', 'glb'] }, '3mf': { formats: ['stl', 'glb'] },
});

/**
 * @param {{ path: string, id: string, kind?: string, version?: () => string, bytes?: () => Buffer | Promise<Buffer>, size?: () => number,
 *   files?: () => { name: string, version: string, bytes: () => Buffer | Promise<Buffer>, size?: number }[], facts?: () => object,
 *   parameters?: () => object[], field?: () => { status: number, body: object } | Promise<{ status: number, body: object }>,
 *   texture?: (name: string) => Buffer | Promise<Buffer> }[]} documents
 *   Each document the server holds: its file's absolute path, its id, its kind (its suffix's where none), its version
 *   now, its bytes now (a promise a suite may hold back), and the rows of its parameters where a live build holds them;
 *   or, for a document of several files (a GLB's buffers beside it, a robot's descriptions and meshes), each file now
 *   (`files`: its name, its own first, its version and its bytes) and what its reader needs beside them (`facts`); and,
 *   for a GSL model, its field's answer now (`field`: 200 and the field, or a refusal's status and words) and each
 *   texture's bytes (`texture`).
 * @param {{ partOf?: (key: string) => Buffer | undefined }} [options]  `partOf`: a kernel document's part's mesh by its
 *   geometry key (an `.xbm` of the suite's fixtures).
 */
export function documentRoutes(documents, { partOf = () => undefined } = {}) {
  // The page's event sockets open, each with the documents it last said it watches.
  const streams = new Set();
  const kindOf = document => document.kind || document.path.split('.').pop().toLowerCase().replace('stp', 'step');
  const nameOf = document => document.path.split('/').pop();
  // Its files now: its one file -- its version another than the document's, as an engine's file stamp is another than
  // the version of the document it is read as -- or each it lists.
  const filesOf = document => (document.files ? document.files()
    : [{ name: nameOf(document), version: `file-${document.version()}`, bytes: document.bytes, size: document.size?.() ?? 0 }]);
  const versionOf = document => (document.files ? filesOf(document).map(file => `${file.name}:${file.version}`).join('|') : document.version());
  const askedOf = (document) => {
    const { artifacts, whole, formats, own } = ASKED[kindOf(document)] || {};
    return { ...(artifacts ? { artifacts: { kinds: artifacts, version: whole ? versionOf(document) : filesOf(document)[0].version } } : {}),
      ...(formats ? { exports: { formats, ...(own ? { own } : {}) } } : {}) };
  };
  const read = document => ({ id: document.id, kind: kindOf(document), name: nameOf(document), version: versionOf(document),
    files: filesOf(document).map(file => ({ name: file.name, size: file.size ?? 0, version: file.version })), ...askedOf(document),
    ...(document.facts ? { facts: document.facts() } : {}),
    ...(document.parameters ? { parameters: document.parameters() } : {}),
    // What a computer's viewer knows of it, which every read of its says: its path.
    local: { path: document.path, project: null } });
  const json = (response, status, body) => { response.statusCode = status; response.setHeader('Content-Type', 'application/json'); response.end(JSON.stringify(body)); };
  const eventOf = document => ({ event: 'document', data: { id: document.id, version: versionOf(document), files: read(document).files } });
  let said = 0;
  const say = (socket, events) => socket.send({ events, cursor: `c${++said}` });
  const arrayBuffer = bytes => (bytes ? bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) : undefined);
  // One read of what the viewer makes of a document's version, framed as the viewer frames it: each piece its length
  // and its bytes, in the order asked, none (a length of 0xFFFFFFFF) for one it does not make, or of another version.
  async function derived(url) {
    const document = documents.find(each => each.id === url.searchParams.get('doc'));
    if (document?.field) return fieldPieces(document, url);
    const own = document ? filesOf(document)[0] : null;
    const current = own && own.version === url.searchParams.get('version');
    const pieces = current ? madePieces(await own.bytes(), { name: own.name, version: own.version, partOf: key => arrayBuffer(partOf(key)) }) : new Map();
    const kind = url.searchParams.get('kind');
    const found = await Promise.all(url.searchParams.getAll('id').map(async (id) => {
      const piece = pieces.get(`${kind}/${id}`);
      const bytes = piece ? await piece() : undefined;
      return bytes ? Buffer.from(bytes) : null;
    }));
    return framed(found);
  }
  const framed = found => Buffer.concat(found.flatMap((bytes) => {
    const length = Buffer.alloc(4);
    length.writeUInt32LE(bytes ? bytes.length : 0xFFFFFFFF);
    return bytes ? [length, bytes] : [length];
  }));
  // A GSL model's pieces, of the version of the document whole: its field, and each texture by `<version>/<name>`;
  // none of another version; its refusal (`{ status, body }`) where its field refuses.
  async function fieldPieces(document, url) {
    const version = versionOf(document);
    const kind = url.searchParams.get('kind');
    const ids = url.searchParams.getAll('id');
    if (version !== url.searchParams.get('version')) return framed(ids.map(() => null));
    const { status, body } = await document.field();
    if (status !== 200) return { status, body };
    return framed(await Promise.all(ids.map(async (id) => {
      if (kind === 'field') return id === version ? Buffer.from(JSON.stringify(body)) : null;
      const name = kind === 'texture' && id.startsWith(`${version}/`) ? id.slice(version.length + 1) : '';
      const bytes = name && (body.textures || []).some(each => each.name === name) ? await document.texture?.(name) : null;
      return bytes ? Buffer.from(bytes) : null;
    })));
  }
  return {
    /** Whether the request was one of these routes, answered. */
    answer(request, response, url) {
      const at = url.pathname.indexOf('/api/');
      if (at < 0 || request.method !== 'GET') return false;
      const rest = url.pathname.slice(at);
      if (rest === '/api/events') {
        json(response, 426, { error: "the viewer's events are a WebSocket: GET /api/events, upgraded", hint: 'open it as a WebSocket' });
        return true;
      }
      if (rest === '/api/documents') {
        const document = documents.find(each => each.path === url.searchParams.get('path'));
        if (!document) json(response, 404, { error: `no CAD file at ${url.searchParams.get('path')}`, hint: 'name a file that exists' });
        else json(response, 200, read(document));
        return true;
      }
      if (rest === '/api/derived') {
        void derived(url).then((answer) => {
          if (!Buffer.isBuffer(answer)) { json(response, answer.status, answer.body); return; }
          response.setHeader('Content-Type', 'application/octet-stream');
          response.end(answer);
        });
        return true;
      }
      const [, , , id, tail, ...more] = rest.split('/');
      if (rest.startsWith('/api/documents/') && !more.length && (tail === undefined || tail === 'file')) {
        const document = documents.find(each => each.id === decodeURIComponent(id));
        if (!document) { json(response, 404, { error: `no document ${id} is here`, hint: 'open the file from where it is now' }); return true; }
        if (tail === undefined) { json(response, 200, read(document)); return true; }
        const file = filesOf(document).find(each => each.name === url.searchParams.get('name'));
        if (!file) { json(response, 404, { error: 'no such file', hint: 'read the files its read lists' }); return true; }
        const { version } = file;
        void Promise.resolve(file.bytes()).then((bytes) => {
          response.setHeader('Content-Type', 'application/octet-stream');
          response.setHeader('x-cad-version', version);
          response.setHeader('ETag', `"${version}"`);
          response.end(bytes);
        });
        return true;
      }
      return false;
    },
    /** A page's event socket (the server's `upgrade` event): each watch it says answered with what it names now. */
    upgrade(request, socket, head) {
      const url = new URL(request.url, 'http://test');
      if (!url.pathname.endsWith('/api/events')) { socket.destroy(); return; }
      const stream = { socket: null, watched: [] };
      stream.socket = acceptEventSocket(request, socket, head, (message) => {
        if (message?.keepalive) { say(stream.socket, []); return; }
        stream.watched = [...(message?.watch?.documents ?? [])];
        say(stream.socket, documents.filter(document => stream.watched.includes(document.id)).map(eventOf));
      });
      if (!stream.socket) { socket.destroy(); return; }
      streams.add(stream);
      stream.socket.onClose(() => streams.delete(stream));
    },
    /** Say a document's version now to every socket that watches it (a build wrote it again). */
    changed(id) {
      const document = documents.find(each => each.id === id);
      if (!document) return;
      for (const stream of streams) if (stream.watched.includes(id)) say(stream.socket, [eventOf(document)]);
    },
    /** Every socket closed (the server closing). */
    close() { for (const stream of streams) stream.socket.close(); streams.clear(); },
  };
}
