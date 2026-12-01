// The engine's document routes as a browser suite's fixture server answers them (`docs/wire-format.md` of cad's
// engine, "The document routes and the event stream"), for the documents it holds: a document's read by its path or
// its id (`GET /api/documents?path=`, `GET /api/documents/<id>`), its file's bytes at their version
// (`GET /api/documents/<id>/file?name=`, `x-cad-version`), and the page's event stream (`GET /api/events?doc=`), whose
// first events are each document's state and which says each document's new version as the suite writes one
// (`changed`). A route under any prefix (a pane's `/one`) is answered alike.

const EXPORTS = Object.freeze({ xbf: ['step', 'stl', 'threemf', 'glb', 'dxf', 'original'], step: ['step', 'stl', 'threemf', 'glb', 'dxf', 'xbf'], dxf: [],
  kicad_pcb: ['gerbers', 'drill', 'pos', 'bom', 'step', 'glb', 'odb', 'ipc2581', 'pdf', 'dxf'], kicad_sch: ['pdf', 'svg', 'netlist', 'bom'] });

/**
 * @param {{ path: string, id: string, kind?: string, version: () => string, bytes: () => Buffer | Promise<Buffer>, size?: () => number,
 *   parameters?: () => object[] }[]} documents
 *   Each document the server holds: its file's absolute path, its id, its kind (its suffix's where none), its version
 *   now, its bytes now (a promise a suite may hold back), and the rows of its parameters where a live build holds them.
 */
export function documentRoutes(documents) {
  const streams = new Set();
  const kindOf = document => document.kind || document.path.split('.').pop().toLowerCase().replace('stp', 'step');
  const nameOf = document => document.path.split('/').pop();
  const read = document => ({ id: document.id, kind: kindOf(document), name: nameOf(document), version: document.version(),
    files: [{ name: nameOf(document), size: document.size?.() ?? 0, version: document.version() }], exports: EXPORTS[kindOf(document)] || [],
    ...(document.parameters ? { parameters: document.parameters() } : {}) });
  const json = (response, status, body) => { response.statusCode = status; response.setHeader('Content-Type', 'application/json'); response.end(JSON.stringify(body)); };
  const say = (response, document) => response.write(`event: document\ndata: ${JSON.stringify({ id: document.id, version: document.version(), files: read(document).files })}\n\n`);
  return {
    /** Whether the request was one of these routes, answered. */
    answer(request, response, url) {
      const at = url.pathname.indexOf('/api/');
      if (at < 0 || request.method !== 'GET') return false;
      const rest = url.pathname.slice(at);
      if (rest === '/api/events') {
        const watched = url.searchParams.getAll('doc');
        response.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store' });
        const stream = { response, watched };
        streams.add(stream);
        request.on('close', () => streams.delete(stream));
        for (const document of documents) if (watched.includes(document.id)) say(response, document);
        return true;
      }
      if (rest === '/api/documents') {
        const document = documents.find(each => each.path === url.searchParams.get('path'));
        if (!document) json(response, 404, { error: `no CAD file at ${url.searchParams.get('path')}`, hint: 'name a file that exists' });
        else json(response, 200, read(document));
        return true;
      }
      const [, , , id, tail, ...more] = rest.split('/');
      if (rest.startsWith('/api/documents/') && !more.length && (tail === undefined || tail === 'file')) {
        const document = documents.find(each => each.id === decodeURIComponent(id));
        if (!document) { json(response, 404, { error: `no document ${id} is here`, hint: 'open the file from where it is now' }); return true; }
        if (tail === undefined) { json(response, 200, read(document)); return true; }
        if (url.searchParams.get('name') !== nameOf(document)) { json(response, 404, { error: 'no such file', hint: 'read the files its read lists' }); return true; }
        const version = document.version();
        void Promise.resolve(document.bytes()).then((bytes) => {
          response.setHeader('Content-Type', 'application/octet-stream');
          response.setHeader('x-cad-version', version);
          response.setHeader('ETag', `"${version}"`);
          response.end(bytes);
        });
        return true;
      }
      return false;
    },
    /** Say a document's version now to every stream that watches it (a build wrote it again). */
    changed(id) {
      for (const { response, watched } of streams) {
        if (!watched.includes(id)) continue;
        const document = documents.find(each => each.id === id);
        if (document) say(response, document);
      }
    },
    /** Every stream ended (the server closing). */
    close() { for (const { response } of streams) response.end(); streams.clear(); },
  };
}
