/* viewcore.h: the view core's C ABI, version 4 (VC_ABI_VERSION; prototype). A host refuses a module of another.
 *
 * The core that reads a model's .xbf, a STEP or a drawing (a DXF) and answers what the viewer reads of it, by cad's
 * own rules: built
 * into one WebAssembly module (wasm32, standalone: it imports WASI alone) and into one native
 * shared library (scripts/library.sh) that exports these functions alone. The rules are cad's Python, the reference:
 * packages/cad/src/cad/engine/mesh.py (shape bytes, meshing, the XBM2 buffer), mesh_format.py (the buffer's layout),
 * document.py (reading an .xbf: parts, keys, names, placements), kernel/bounds.py (boxes), and, of what cad's server
 * now asks the native library in its pools' processes, the Python it replaced, kept in bench/ (reference.py's reads,
 * facts.py's element facts, groups and measures). It runs in a page (a Worker) and in cad's server.
 *
 * Memory. The host hands the core bytes in a buffer it takes with vc_alloc and gives back with vc_free. Every
 * result is a buffer the core allocated: the pointer is returned, its length written to *out_len, and the host
 * frees it with vc_free. A NULL result (or a 0 handle) is an error: vc_last_error() says why (NUL-terminated, one
 * line, the calling thread's last refused call's: a call that succeeds, vc_close and vc_free leave it as it was, so a
 * close between a refusal and its read loses nothing; valid until that thread's next refused call). Threads: calls on different documents may run at once;
 * calls on one document run one after another. JSON is UTF-8, compact, numbers as the shortest text that reads back as the same
 * double.
 *
 * Parts and ordinals. A part is a prototype of the document, numbered as document.Loaded.prototypes numbers them
 * (0-based "index"). An element ordinal is 1-based: the part's TopExp::MapShapes ordinal of that kind, as cad's.
 */
#ifndef VIEWCORE_H
#define VIEWCORE_H

#include <stdint.h>

/* VC_API marks what the native library exports (everything else in it is hidden): __declspec(dllexport) where
 * Windows builds it (VC_BUILDING_LIBRARY), default visibility elsewhere. A module exports by its link's list. */
#if defined(__EMSCRIPTEN__) || defined(__wasm__)
#define VC_API
#elif defined(_WIN32)
#if defined(VC_BUILDING_LIBRARY)
#define VC_API __declspec(dllexport)
#else
#define VC_API __declspec(dllimport)
#endif
#else
#define VC_API __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

#define VC_ABI_VERSION 4u

enum { VC_FACE = 0, VC_EDGE = 1, VC_VERTEX = 2 };

VC_API uint32_t vc_abi_version(void);
/* The OCCT release linked in, e.g. "8.0.1" (static text). */
VC_API const char *vc_occt_version(void);
VC_API const char *vc_last_error(void);

VC_API void *vc_alloc(uint32_t size);
VC_API void vc_free(void *ptr);

/* The instance's memory budget: the most heap, in bytes, that everything it holds may take at once (live bytes,
 * counted at each block's usable size, not one allocation), 0 for none (the default: the module's 4 GiB). The host
 * calls it once, after instantiating and before vc_alloc of a document's bytes, with what it lets one instance use;
 * calling it again replaces the number. Each open narrows it by the read's input (README.md, "Memory": 256 MiB plus
 * 24 times an .xbf's size, 16 times a STEP's), so the budget in effect is the smaller of the host's and the largest
 * read's so far, and a small file never has the host's whole. Past it, the call answers NULL or 0 and vc_last_error()
 * starts "out of budget:" (a fixed first word, unlike every other refusal's: the document is too large for this
 * budget), the instance usable after; where the refusal meets code that may not throw, the module traps instead,
 * contained to the instance. vc_alloc past it answers NULL, its error starting the same way. */
VC_API void vc_set_memory_budget(uint64_t bytes);
/* The instance's memory, JSON: {"budget": the bytes in effect (0 for none), "live": the heap bytes held now, "peak":
 * the most held at once since it started}. */
VC_API uint8_t *vc_memory(uint32_t *out_len);

/* Read an .xbf (BinXCAF) from memory: a handle > 0, or 0. `stem` (UTF-8, `stem_len` bytes; NULL or empty for
 * "document") is what document.Loaded names the document by where its file does not: the file's stem, for an
 * unnamed root or a file of several roots. */
VC_API int32_t vc_open_xbf(const uint8_t *data, uint32_t size, const char *stem, uint32_t stem_len);
/* Read a STEP (AP203/AP214/AP242, its file's bytes) as cad's engine reads and serves the file: a handle > 0, or 0.
 * Its structure, parts (keyed step-<the file's digest>-<the part's label entry>, as serve._read_foreign keys them),
 * names, colours, materials, instances and element ordinals are what the engine answers for the same file, so a
 * reference the page shows resolves in `cad inspect FILE.step REF`; a STEP naming another file is refused, and so is
 * one past 640 MB (its read takes about five times its size). `stem` as for vc_open_xbf. */
VC_API int32_t vc_open_step(const uint8_t *data, uint32_t size, const char *stem, uint32_t stem_len);
/* A part's canonical shape bytes (what vc_shape_bytes answers) opened by themselves, as cad's engine hands a part to a
 * process of its own: a handle > 0, or 0, of one part, index 0, whose shape bytes are the bytes as given. It answers
 * vc_shape_bytes, vc_mesh, vc_unmeshed, vc_fact, vc_groups, vc_elements and vc_measure; it has no structure and no
 * exports, which it refuses. */
VC_API int32_t vc_open_shape(const uint8_t *data, uint32_t size);
/* Read a DXF (ASCII or binary, R12 to R2018) from memory and draw its modelspace: a handle > 0, or 0. The drawing is
 * made when it opens, so what refuses it refuses the open: a file whose structure does not read (no group code where
 * one must be, a section cut short, no ENTITIES section), a coordinate that is no finite number or past 1e12 drawing
 * units, a drawing past what is bounded (more than 1 000 000 entities placed, a block's members once per place, or
 * 8 000 000 coordinates, or a hatch of more than 2 000 000 pattern lines). The handle answers vc_drawing and
 * vc_close alone; every other call refuses it in one line. */
VC_API int32_t vc_open_dxf(const uint8_t *data, uint32_t size);
VC_API void vc_close(int32_t doc);

/* The document's structure, JSON, as document.Loaded.structure() writes it, with the build closure its file holds
 * (`closure`, null for none; serve._closed) and the tessellation every part is meshed at (`tessellation`): {"name",
 * "units", "tessellation", "prototypes": [{"index", "key", "name", "color", "faceNames", "edgeNames", "vertexNames",
 * "faceColors", "material", "faceMaterials", "frames", and what the part declares ("body", "drives", "mass",
 * "pointMasses", "free", "link"), "untextured" where its materials carry texture maps}...], "instances": [{"prototype",
 * "path", "matrix", "color"}...], "tree", "kinematics" (mechanism.block, where the document holds a mechanism),
 * "animations" and "parameters" (where it holds any), "closure"}. Not given: where the document lives ("path",
 * "version", "id": the host's). "key" is the geometry key the file holds for the part. A material is the record cad
 * wrote beside XCAF's (a file cad did not write gives none). */
VC_API uint8_t *vc_structure(int32_t doc, uint32_t *out_len);

/* A part's canonical shape bytes: mesh.shape_bytes(shape, read=True) (BinTools format 4, geometry only, at the
 * identity, bookkeeping flags settled). blake2b-128 of them is the part's geometry key. */
VC_API uint8_t *vc_shape_bytes(int32_t doc, int32_t part, uint32_t *out_len);

/* A part's mesh: the XBM2 buffer of mesh_format.Mesh.to_bytes for mesh.mesh_shape(shape_bytes) at cad's
 * tessellation (DEVIATION, ANGULAR), meshed from a fresh shape read from the canonical bytes, one thread. */
VC_API uint8_t *vc_mesh(int32_t doc, int32_t part, uint32_t *out_len);

/* The faces the part's mesh (vc_mesh's) leaves without triangles, JSON: mesh.mesh_shape(shape_bytes).unmeshed, each
 * face's ordinal (as text) with what is said of it, the mesher's status for the part first, then the checker's verdict
 * on the face ({"7": "BRepMesh: SelfIntersectingWire; BRepCheck: valid"}); {} for none. The part is meshed first where
 * it is not. */
VC_API uint8_t *vc_unmeshed(int32_t doc, int32_t part, uint32_t *out_len);

/* One element's facts, JSON: mesh.Topology(bytes).face/edge/vertex(ordinal). What a pick asks. */
VC_API uint8_t *vc_fact(int32_t doc, int32_t part, int32_t kind, int32_t ordinal, uint32_t *out_len);

/* A part's groups, JSON: mesh.Topology(bytes).groups() (each face's tangent group, each edge's chain). */
VC_API uint8_t *vc_groups(int32_t doc, int32_t part, uint32_t *out_len);

/* A part's whole table, JSON: mesh.Topology(bytes).elements(), its faces the mesh leaves without triangles marked
 * (the part is meshed for it where it is not). What a view bundle holds; a page asks per pick. */
VC_API uint8_t *vc_elements(int32_t doc, int32_t part, uint32_t *out_len);

/* A part measured as a whole, JSON: mesh.measured(bytes). */
VC_API uint8_t *vc_measure(int32_t doc, int32_t part, uint32_t *out_len);

/* Exports: a file of the whole document, as `cad export FILE.xbf OUT` writes it (cad/engine/export). */

/* The document's STEP (AP242), export/step.py's bytes: names, colours, materials and element names; a pinned time
 * stamp, so the same document writes the same bytes. */
VC_API uint8_t *vc_step(int32_t doc, uint32_t *out_len);

/* The document's binary STL, export/stl.py's bytes: every placed triangle at cad's tessellation, in millimetres. */
VC_API uint8_t *vc_stl(int32_t doc, uint32_t *out_len);

/* The document's 3MF, export/threemf.py's: an object per part (its vertices welded), a build item per placement, its
 * looks as base materials, in a zip deflated by zlib. */
VC_API uint8_t *vc_3mf(int32_t doc, uint32_t *out_len);

/* The document's GLB, export/glb.py's: a mesh per part, its looks as glTF materials, the assembly as nodes, every
 * configuration sequence and animation as a glTF animation. */
VC_API uint8_t *vc_glb(int32_t doc, uint32_t *out_len);

/* DRAWING. A DXF's modelspace flattened for a 2D view, JSON (schema 4): what the viewer's DXF pane and cad's stills
 * draw, the same on every machine. A handle of any other document refuses it.
 *
 *   {"schemaVersion": 4,
 *    "units": {"insunits": $INSUNITS, "name": its name ("Millimeters"), "toMillimetres": millimetres a unit, null
 *              for none (unitless, or no length)},
 *    "bounds": [minX, minY, maxX, maxY] of every number below as written (a curve's controls and a string's box
 *              included), null for a drawing that draws nothing,
 *    "layers": [{"name", "color", "entities"}...]: each layer something drew on, in the order first drawn on; its
 *              own colour; how many entities drew on it,
 *    "entities": [{"handle", "type", "layer", "block"?, "center"?, "radius"?}...]: each entity that drew, in the
 *              order first drawn: its handle (the file's id for it), its kind, its own layer, an INSERT's block, a
 *              CIRCLE's or an ARC's centre ([x, y]) and radius,
 *    "fonts": [{"family", "weight", "italic"}...]: the faces strings are set in,
 *    "primitives": [...]: what is drawn, in order,
 *    "skipped": {what: count}: what the drawing holds and is not drawn, by what it is (an entity kind, or what of
 *              it: "MULTILEADER of a block the file does not define"), and each entity whose codes do not read
 *              ("LINE (unreadable: ...)"): nothing is left out unsaid}
 *
 * A primitive is {"type", "layer", "color", "entity", ...}: the layer it draws on (an entity of a block on layer 0
 * draws on its insert's), its colour ("#rrggbb", or null for the default pen, ACI 7: whatever contrasts with the
 * paper), the handle of the modelspace entity that drew it (an INSERT's for all its block draws, a DIMENSION's for
 * its picture; a modelspace insert's attribute its own). Its geometry, in drawing units, y up:
 *   "point"           "geometry": [x, y], a point drawn as a dot
 *   "lines"           "geometry": [[x0, y0, x1, y1]...], segments (a dashed line's dashes; a hatch's pattern lines;
 *                     a clipped stroke's pieces); a segment of no length is a dot
 *   "path"            "geometry": [["M", x, y], ["L", x, y], ["C", x1, y1, x2, y2, x, y], ["Z"]...], stroked
 *   "filled-paths"    "geometry": [path...], rings filled together, even-odd
 *   "filled-polygon"  "geometry": [[x, y]...], one ring filled
 *   "text"            "text", "font" (an index into "fonts"), "height" (its cap height), "width" (its advance at
 *                     that height, by the metrics the core carries), "transform" [a, b, c, d, e, f]: from the
 *                     string's own space (its baseline's left end at the origin, y up, x along it) to the drawing:
 *                     x' = a x + c y + e, y' = b x + d y + f (width factor, oblique, rotation, mirroring and
 *                     placement in it). A string is one line, no line breaks. Its box is x from 0 to width, y from
 *                     -0.2853 of the height (DejaVu Sans's descender) to the height.
 * Who draws a string sets it in its font at its cap height and stretches it along its baseline to its `width`, so
 * the layout made here holds in any face. Strokes are hairlines (a DXF's lineweights are not drawn); fills go under
 * strings and strokes. Numbers are rounded: coordinates to 4 decimals, a transform's a to d to 6, a whole number
 * written whole, no -0. Schema 4 is schema 3 (cad.engine.drawing_payload's) with "skipped" added and the text
 * metrics the core's; a later field is added, never changed. */
VC_API uint8_t *vc_drawing(int32_t doc, uint32_t *out_len);

#ifdef __cplusplus
}
#endif

#endif
