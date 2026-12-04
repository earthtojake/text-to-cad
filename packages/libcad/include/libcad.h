/* libcad.h: the view core's C ABI, version 4 (CAD_ABI_VERSION; prototype). A host refuses a module of another.
 *
 * The core that reads a model's .xbf, a STEP or a drawing (a DXF) and answers what the viewer reads of it, by cad's
 * own rules: built
 * into one WebAssembly module (wasm32, standalone: it imports WASI alone) and into one native
 * shared library (scripts/library.sh) that exports these functions alone. The rules are cad's Python, the reference:
 * packages/cad/src/cad/_engine/mesh.py (shape bytes, meshing, the XBM2 buffer), mesh_format.py (the buffer's layout),
 * document.py (reading an .xbf: parts, keys, names, placements), kernel/bounds.py (boxes), and, of what cad's
 * processes that read a kernel file now ask the native library, the Python it replaced, kept in bench/ (reference.py's
 * reads, facts.py's element facts and measures). It runs in a page (a Worker) and in those processes: a
 * document's reader, a command that reads a file itself.
 *
 * Memory. The host hands the core bytes in a buffer it takes with cad_alloc and gives back with cad_free. Every
 * result is a buffer the core allocated: the pointer is returned, its length written to *out_len, and the host
 * frees it with cad_free. A NULL result (or a 0 handle) is an error: cad_last_error() says why (NUL-terminated, one
 * line, the calling thread's last refused call's: a call that succeeds, cad_close and cad_free leave it as it was, so a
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

/* CAD_API marks what the native library exports (everything else in it is hidden): __declspec(dllexport) where
 * Windows builds it (CAD_BUILDING_LIBRARY), default visibility elsewhere. A module exports by its link's list. */
#if defined(__EMSCRIPTEN__) || defined(__wasm__)
#define CAD_API
#elif defined(_WIN32)
#if defined(CAD_BUILDING_LIBRARY)
#define CAD_API __declspec(dllexport)
#else
#define CAD_API __declspec(dllimport)
#endif
#else
#define CAD_API __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

#define CAD_ABI_VERSION 4u

enum { CAD_FACE = 0, CAD_EDGE = 1, CAD_VERTEX = 2 };

CAD_API uint32_t cad_abi_version(void);
/* The OCCT release linked in, e.g. "8.0.1" (static text). */
CAD_API const char *cad_occt_version(void);
CAD_API const char *cad_last_error(void);

CAD_API void *cad_alloc(uint32_t size);
CAD_API void cad_free(void *ptr);

/* The instance's memory budget: the most heap, in bytes, that everything it holds may take at once (live bytes,
 * counted at each block's usable size, not one allocation), 0 for none (the default: the module's 4 GiB). The host
 * calls it once, after instantiating and before cad_alloc of a document's bytes, with what it lets one instance use;
 * calling it again replaces the number. Each open narrows it by the read's input (README.md, "Memory": 256 MiB plus
 * 24 times an .xbf's size, 16 times a STEP's), so the budget in effect is the smaller of the host's and the largest
 * read's so far, and a small file never has the host's whole. Past it, the call answers NULL or 0 and cad_last_error()
 * starts "out of budget:" (a fixed first word, unlike every other refusal's: the document is too large for this
 * budget), the instance usable after; where the refusal meets code that may not throw, the module traps instead,
 * contained to the instance. cad_alloc past it answers NULL, its error starting the same way. */
CAD_API void cad_set_memory_budget(uint64_t bytes);
/* The instance's memory, JSON: {"budget": the bytes in effect (0 for none), "live": the heap bytes held now, "peak":
 * the most held at once since it started}. */
CAD_API uint8_t *cad_memory(uint32_t *out_len);

/* Read an .xbf (BinXCAF) from memory: a handle > 0, or 0. `stem` (UTF-8, `stem_len` bytes; NULL or empty for
 * "document") is what document.Loaded names the document by where its file does not: the file's stem, for an
 * unnamed root or a file of several roots. Its parts' keys follow the rule its writer record says (README.md, "Two
 * rules for a part's key"): "cadgen.engine xbf/10 ..." the canonical rule, every other record and none the rule
 * every document cad writes follows. A document cad wrote in any other format is refused. */
CAD_API int32_t cad_open_xbf(const uint8_t *data, uint32_t size, const char *stem, uint32_t stem_len);
/* Read a STEP (AP203/AP214/AP242, its file's bytes) as cad's engine reads the file: a handle > 0, or 0.
 * Its structure, parts (keyed step-<the file's digest>-<the part's label entry>),
 * names, colours, materials, instances and element ordinals are what the engine answers for the same file, so a
 * reference the page shows resolves in `cad inspect FILE.step REF`; a STEP naming another file is refused, and so is
 * one past 640 MB (its read takes about five times its size). `stem` as for cad_open_xbf. */
CAD_API int32_t cad_open_step(const uint8_t *data, uint32_t size, const char *stem, uint32_t stem_len);
/* A part's shape bytes (what cad_shape_bytes answers) opened by themselves, as cad's engine hands a part to a
 * process of its own: a handle > 0, or 0, of one part, index 0, whose shape bytes are the bytes as given. It answers
 * cad_shape_bytes, cad_mesh, cad_mesh_within, cad_unmeshed, cad_fact, cad_elements and cad_measure; it has no structure and no
 * exports, which it refuses. */
CAD_API int32_t cad_open_shape(const uint8_t *data, uint32_t size);
/* The canonical form of a part's shape bytes (BinTools format 4, as cad_shape_bytes answers them; README.md, "The
 * canonical form"): the same bytes (`out_len` of them, as many as were given; cad_free) but for the numbers the
 * kernel's reader makes again at every read, which differ in their last bits from one read to the next. Each
 * location's rotation, and each direction and axis system of an elementary curve, surface or 2D curve, is re-made
 * from a value snapped to a grid 2^-40 wide, by IEEE double arithmetic alone (+, -, *, / and square root, in one
 * written order, no fused multiply-add), so every machine and every build of the library answers the same bytes
 * for the same bytes; a location's translation, every point, radius, pole and knot, the shapes' table and the root
 * stay as they are. The kernel reads none of it: the bytes are walked once as bytes, every read held to their end.
 * NULL with cad_last_error() for bytes that are no shape bytes of that format, that end inside one of their tables,
 * or that hold a kind of location, curve or surface their table has none of. */
CAD_API uint8_t *cad_canonical(const uint8_t *data, uint32_t size, uint32_t *out_len);
/* Parts the library is given and keeps by geometry key, for the process and whichever documents are open.
 * cad_part_give hands over one part: its shape at the identity as its maker wrote it and nothing has read (BinTools
 * format 4, no triangulation). The library reads it once, as a document's reader reads the part out of a file, and
 * answers its geometry key (32 hexadecimal characters, `out_len` of them, cad_free): the blake2b-128 of the shape
 * bytes cad_shape_bytes answers of it. A part already held stays the one held, with what was made of it. NULL with
 * cad_last_error() for bytes that are no shape. */
CAD_API char *cad_part_give(const uint8_t *data, uint32_t size, uint32_t *out_len);
/* Which of `keys` (32 hexadecimal characters each, end to end, `keys_len` bytes) name a part the library does not
 * hold: a JSON list of them, in the order given (cad_free). NULL with cad_last_error() for text that is no keys. */
CAD_API char *cad_parts_lacking(const char *keys, uint32_t keys_len, uint32_t *out_len);
/* Lets go of every given part `keys` (as for cad_parts_lacking; none for every part) does not name, and answers how
 * many it let go of. A part an open document holds lives on, with its mesh, until that document is closed, and given
 * again before then is that one. 0 too, with cad_last_error(), for text that is no keys: nothing is let go. */
CAD_API uint32_t cad_parts_keep(const char *keys, uint32_t keys_len);
/* The same three for parts keyed by the canonical rule (README.md, "Two rules for a part's key"), which the library
 * keeps apart from the ones above: a part's key is the blake2b-128 of the canonical form (cad_canonical) of the bytes
 * its shape is written in as read, whatever read it before and however often, and everything answered of the part is
 * made of the shape read from those canonical bytes, so it is a function of the key alone.
 * cad_part_give_canonical takes any shape bytes of the part (BinTools format 4: its maker's, a document's
 * cad_shape_bytes, bytes a kernel read and wrote any number of times) and answers that key; the part kept is the
 * shape read from the canonical form, which cad_shape_bytes answers of it. A document's writer record says which
 * rule its keys follow: "cadgen.engine xbf/10 ..." this one, every other record and none the one above.
 * cad_parts_keep_canonical also lets go of each model's document kept for cad_xbf_parts whose last description named
 * a part it lets go of: the next description of that model makes its document whole. */
CAD_API char *cad_part_give_canonical(const uint8_t *data, uint32_t size, uint32_t *out_len);
CAD_API char *cad_parts_lacking_canonical(const char *keys, uint32_t keys_len, uint32_t *out_len);
CAD_API uint32_t cad_parts_keep_canonical(const char *keys, uint32_t keys_len);
/* Open a document from a description and the parts given: a handle > 0, or 0. `description` (UTF-8 JSON,
 * `description_len` bytes; README.md, "A document from parts") is what cad's engine says of a build's tree
 * (document.describe): its prototypes in order, each part named by its geometry key, its name, colours, materials,
 * element names and declarations, each assembly its components and their placements, and the records the document
 * holds. The document answers every call as the one opened from the .xbf the engine saves of the same tree answers
 * it, byte for byte, with no file made. Its parts are the ones given under the rule its writer record says
 * ("writer": the canonical rule's for "cadgen.engine xbf/10 ...", whose placements are made canonical too; the
 * others for any other): a part two documents name is one, meshed once. A document of the canonical rule is written
 * as an .xbf (cad_xbf); one of the other is not, like the file it answers for. 0 with cad_last_error() for a
 * description that does not read, and for one naming a part not given (the keys said: cad_parts_lacking lists them,
 * cad_part_give hands each over). */
CAD_API int32_t cad_open_parts(const char *description, uint32_t description_len);
/* Read a DXF (ASCII or binary, R12 to R2018) from memory and draw its modelspace: a handle > 0, or 0. The drawing is
 * made when it opens, so what refuses it refuses the open: a file whose structure does not read (no group code where
 * one must be, a section cut short, no ENTITIES section), a coordinate that is no finite number or past 1e12 drawing
 * units, a drawing past what is bounded (more than 1 000 000 entities placed, a block's members once per place, or
 * 8 000 000 coordinates, or a hatch of more than 2 000 000 pattern lines). The handle answers cad_drawing and
 * cad_close alone; every other call refuses it in one line. */
CAD_API int32_t cad_open_dxf(const uint8_t *data, uint32_t size);
CAD_API void cad_close(int32_t doc);

/* The document's structure, JSON, as document.Loaded.structure() writes it, with the build closure its file holds
 * (`closure`, null for none; serve._closed) and the tessellation every part is meshed at (`tessellation`): {"name",
 * "units", "tessellation", "prototypes": [{"index", "key", "name", "color", "faceNames", "edgeNames", "vertexNames",
 * "faceColors", "material", "faceMaterials", "frames", and what the part declares ("body", "drives", "mass",
 * "pointMasses", "free", "link"), "untextured" where its materials carry texture maps}...], "instances": [{"prototype",
 * "path", "matrix", "color"}...], "tree", "kinematics" (mechanism.block, where the document holds a mechanism),
 * "animations" and "parameters" (where it holds any), "closure"}. Not given: where the document lives ("path",
 * "version", "id": the host's). "key" is the geometry key the file holds for the part. A material is the record cad
 * wrote beside XCAF's (a file cad did not write gives none). */
CAD_API uint8_t *cad_structure(int32_t doc, uint32_t *out_len);

/* A part's shape bytes: mesh.shape_bytes(shape) (BinTools format 4, geometry only, at the
 * identity, bookkeeping flags settled). blake2b-128 of them is the part's geometry key. */
CAD_API uint8_t *cad_shape_bytes(int32_t doc, int32_t part, uint32_t *out_len);

/* A part's mesh: the XBM2 buffer of mesh_format.Mesh.to_bytes for mesh.mesh_shape(shape_bytes) at cad's
 * tessellation (DEVIATION, ANGULAR), meshed from a fresh shape read from the shape bytes, one thread. */
CAD_API uint8_t *cad_mesh(int32_t doc, int32_t part, uint32_t *out_len);

/* A part's mesh at an export's own tolerance: the XBM2 buffer of mesh.mesh_shape(shape_bytes, tolerance=, angle=),
 * meshed at the finer of the part's own linear deflection and `tolerance` (millimetres) with the mesher held to it on
 * every face, and at the finer of ANGULAR and `angle` (degrees); 0 for either is cad's own. Made for the call alone,
 * never kept: cad_mesh, cad_unmeshed and the exports answer of the part's own mesh as before. A face it leaves without
 * triangles is a face of the buffer's table with none. */
CAD_API uint8_t *cad_mesh_within(int32_t doc, int32_t part, double tolerance, double angle, uint32_t *out_len);

/* The faces the part's mesh (cad_mesh's) leaves without triangles, JSON: mesh.mesh_shape(shape_bytes).unmeshed, each
 * face's ordinal (as text) with what is said of it, the mesher's status for the part first, then the checker's verdict
 * on the face ({"7": "BRepMesh: SelfIntersectingWire; BRepCheck: valid"}); {} for none. The part is meshed first where
 * it is not. */
CAD_API uint8_t *cad_unmeshed(int32_t doc, int32_t part, uint32_t *out_len);

/* A part's mesh given rather than made: the XBM2 buffer cad_mesh answers of it (the same part's, kept by its host
 * from an earlier answer) and the faces it leaves without triangles as cad_unmeshed answers them (JSON; empty for {}).
 * The exports (cad_stl, cad_3mf, cad_glb), cad_mesh and cad_unmeshed answer from it until the part's mesh is let go. A
 * buffer whose arrays lie outside it, an index past its nodes, or a face's range past its indices is refused by name
 * (cad_last_error), the part left as it was. 1 given, 0 refused. */
CAD_API int32_t cad_give_mesh(int32_t doc, int32_t part, const uint8_t *data, uint32_t size, const char *unmeshed,
                            uint32_t unmeshed_len);

/* One element's facts, JSON: mesh.Topology(bytes).face/edge/vertex(ordinal). What a pick asks. */
CAD_API uint8_t *cad_fact(int32_t doc, int32_t part, int32_t kind, int32_t ordinal, uint32_t *out_len);

/* A part's whole table, JSON: mesh.Topology(bytes).elements(), its faces the mesh leaves without triangles marked
 * (the part is meshed for it where it is not). What a view bundle holds; a page asks per pick. */
CAD_API uint8_t *cad_elements(int32_t doc, int32_t part, uint32_t *out_len);

/* A part measured as a whole, JSON: mesh.measured(bytes). */
CAD_API uint8_t *cad_measure(int32_t doc, int32_t part, uint32_t *out_len);

/* Exports: a file of the whole document, as `cad export FILE.xbf OUT` writes it (cad/_engine/export). */

/* The document's STEP (AP242), export/step.py's bytes: names, colours, materials and element names; a pinned time
 * stamp, so the same document writes the same bytes. */
CAD_API uint8_t *cad_step(int32_t doc, uint32_t *out_len);

/* The document's binary STL, export/stl.py's bytes: every placed triangle at cad's tessellation, in millimetres. */
CAD_API uint8_t *cad_stl(int32_t doc, uint32_t *out_len);

/* The document's 3MF, export/threemf.py's: an object per part (its vertices welded), a build item per placement, its
 * looks as base materials, in a zip deflated by zlib. */
CAD_API uint8_t *cad_3mf(int32_t doc, uint32_t *out_len);

/* The document's GLB, export/glb.py's: a mesh per part, its looks as glTF materials, the assembly as nodes, every
 * configuration sequence and animation as a glTF animation. */
CAD_API uint8_t *cad_glb(int32_t doc, uint32_t *out_len);

/* A STEP's document (cad_open_step's) as the .xbf `cad export FILE.step OUT.xbf` writes (export/tree.py,
 * document.saved_bytes): BinXCAF, a part per prototype with its name, colour, face colours, materials,
 * element names and the geometry key a build gives it (its faces made direct), an assembly per assembly node, each
 * component in its parent's frame; its creation date 01/01/2000. Its writer record names `release` (UTF-8,
 * `release_len` bytes; NULL or empty for "0+unknown"), the cad release the host is, at most 64 of [0-9A-Za-z.+-].
 * And a document opened from parts of the canonical rule (cad_open_parts of an "xbf/10" description) as the .xbf of
 * its build: the document its description made, label for label, its writer record and the keys it claims the
 * description's (`release` is not read), its shapes each part's as read from the part's canonical bytes and its
 * placements the canonical ones. The same description and keys are the same
 * bytes, whatever was asked of the document before, and the file opens (cad_open_xbf) to the document it was saved
 * from, every key it claims the key of its part.
 * A document read from an .xbf is refused: its .xbf is its own file. So is one opened from parts of the other
 * rule, whose shapes a file would be the second read of. */
CAD_API uint8_t *cad_xbf(int32_t doc, const char *release, uint32_t release_len, uint32_t *out_len);
/* A description of the canonical rule saved as the .xbf of its build, with no document opened: the bytes cad_xbf
 * answers of the document cad_open_parts opens of `description` (UTF-8 JSON, `description_len` bytes), the same
 * bytes, for a host that saves a build's file and reads nothing of it (cad_free). Every part it names must have been
 * given under that rule. The document a description makes is kept, by the stem it names, for the next description
 * of that stem (eight stems at most, the one saved longest ago let go): the next is that document patched, each
 * prototype the next describes as the last did untouched, and saves to the same bytes. `out_remade`, where not NULL,
 * is told how many prototypes' labels the save made: every one where the document was made whole, the changed ones
 * where the kept one was patched. NULL with cad_last_error()
 * for a description that does not read, one naming a part not given, and one of the other rule, whose file would
 * hold shapes a reader reads a second time. */
CAD_API uint8_t *cad_xbf_parts(const char *description, uint32_t description_len, uint32_t *out_len,
                               uint32_t *out_remade);

/* A mesh file written as another, no document opened and no kernel used: `data` (`from`: "stl", "3mf" or "glb") as
 * `to` (another of the three), the bytes `cad export` writes of it -- its parts, names, placements, units (made
 * millimetres), colours and display materials, as export/stl.py, export/threemf.py and export/glb.py write them.
 * `name` is the file's name: a refusal says it, and its stem names the document. A GLB's textures and animations
 * are not carried. A file written as its own kind, one that does not read as `from`, or one that holds no triangle
 * is refused by name (cad_last_error). */
CAD_API uint8_t *cad_convert_mesh(const uint8_t *data, uint32_t size, const char *from, const char *to,
                                const char *name, uint32_t name_len, uint32_t *out_len);

/* Named texts packed in a zip as the core's 3MF is (each deflated by the core's zlib at its default level, dated
 * 1980-01-01, as Python's zipfile.writestr lays one out): what cad's 3MF writer (export/threemf.py) writes its parts
 * with, so its bytes are the core's on every machine, whatever zlib the host's Python carries. `entries` is each entry
 * end to end: its name's length (u32, little-endian), its name (UTF-8), its text's length, its text. A name that is
 * empty, an entry cut short, or no entry at all is refused. */
CAD_API uint8_t *cad_zip(const uint8_t *entries, uint32_t size, uint32_t *out_len);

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
 * written whole, no -0. Schema 4 is schema 3 (cad._engine.drawing_payload's) with "skipped" added and the text
 * metrics the core's; a later field is added, never changed. */
CAD_API uint8_t *cad_drawing(int32_t doc, uint32_t *out_len);

/* STILLS. A picture drawn in software (src/render/render.cpp): what cad's OpenGL renderer draws from the same inputs, opening
 * no document and meshing nothing. `scene` is JSON (UTF-8, `scene_len` bytes, not NUL-terminated); `blob` is its
 * payloads end to end, `blob_len` bytes, which the scene's "payloads" cuts by their lengths and names by their place
 * (0-based). The scene, each member optional unless said:
 *
 *   "width", "height"   the picture in pixels, 1 to 16384 each (required)
 *   "samples"           1, 2, 4 or 8 a pixel (8), OpenGL's standard positions; width x height x samples at most 2^26
 *   "format"            "rgba" (width x height x 4 bytes, sRGB, opaque, the top row first), "png" (a PNG of the same
 *                       RGB, deflated at level 6), "depth" (a float32 a pixel, 0 at the near plane to 1 at the far
 *                       and where nothing is drawn) or "environment" (no picture: the light's environment as another
 *                       process reads it back, its "kept" below, with each specular texel baked so far; nothing where
 *                       it would be "unless" bytes long), or "release" (no picture, and nothing else of the scene
 *                       read: what is kept from one still for the next -- the environments' cube maps and baked
 *                       texels, the shadow map, the asking thread's samples -- given back; no bytes) ("rgba")
 *   "threads"           how many threads draw it natively, 0 for one a processor (0); WebAssembly draws with one. The
 *                       bytes are the same at any number
 *   "background"        [r, g, b] linear, 0..1, behind everything ([1, 1, 1])
 *   "backdrop"          {"payload", "width", "height"}: RGB bytes, sRGB, stretched over the frame behind everything
 *   "payloads"          [length...] of the blob's parts, in order
 *   "meshes"            [payload...]: a part's XBM2 buffer each (cad_mesh's; cad's mesh_format.py)
 *   "matrices"          payload: 16 float64 a matrix, column-major, which an item's "matrix" may name by its place
 *   "clip"              [a, b, c, d]: the plane a x + b y + c z + d, what lies where it is negative not drawn
 *   "camera"            {"projection": "orthographic" | "perspective", "eye", "target", "up" (each [x, y, z]),
 *                       "height" (orthographic: the frame's height in model units) | "fov" (perspective: the vertical
 *                       field in degrees, over 0 and under 180), "near", "far" (the planes along the view; fitted to
 *                       what is drawn where not given)} (required)
 *   "light"             {"lights": [{"direction" [x, y, z] the light travels, "intensity" (1), "shadow":
 *                       {"resolution" (16 to 4096; 4096), "bias" (0.002)}: the first light with one casts it}...],
 *                       "environment": {"payload": float32 RGB a pixel, an equirectangular image, "width", "height",
 *                       "intensity" (1), "specularSize" (a power of two, 1 to 9; 9), "specularSamples" (1 to 4096;
 *                       256)}, or in place of its image {"kept": payload, an "environment" answer for the same
 *                       "specularSize" and "specularSamples", "name": what it was made of, which a process holds it
 *                       by}: the same pictures, with nothing decoded or baked again}: OCCT's PBR lighting
 *     or "phong"        {"ambient", "specular", "shininess" (0..1 of 128), "lights": as "light"'s}: OCCT's Phong
 *   "draw"              [item...], drawn in order: the opaque of the model's layer first, then each layer's
 *                       see-through items over them, blended in this order
 *
 * An item is one of these, each with "matrix" (16 numbers column-major, or a place in "matrices"; the identity) and
 * "layer" ("default", "top" (over the model, its own depth) or "topmost" (over both, the depth cleared); "default"):
 *   {"faces": mesh, "ranges": [[first index, index count]...] (all), "shading": "pbr" | "phong" | "unlit" ("pbr";
 *    "pbr" asks for "light", "phong" for "phong"), "color": [r, g, b] linear, "alpha" (1: under 1, blended),
 *    "metallic" (0), "roughness" (0.5), "ior" (1.5), "emission" [r, g, b], "offset": [factor, units] (glPolygonOffset's),
 *    "texture": {"payload": RGBA bytes, sRGB, "width", "height"} with "texels": payload of 2 float32 a node (repeated)}
 *   {"edges": mesh, "classes": [edge class...] (all), "color", "width" (pixels, over 0 and at most 64; 1)}
 *   {"lines": {"positions": payload of float32 [x, y, z], "counts": payload of uint32 points a polyline}, "color",
 *    "width", "clip" (false: not cut by the plane; true)}
 *   {"cap": mesh, "color"}: where the clip plane cuts the part, the plane drawn flat in this colour
 *   {"triangles": {"positions", "indices": payload of uint32 triples, "texels"?: payload, "colors"?: payload of RGBA
 *    bytes a point}, "color": [r, g, b, a] linear ([1, 1, 1, 1]), "texture"? (clamped), "blend" (false; true where
 *    alpha is under 1 or colours are given), "offset", "clip" (true), "infinite" (false: fitted to as its centre alone)}
 *    unlit
 *
 * The same scene gives the same bytes wherever it is drawn and however many threads draw it. A scene that asks for
 * what is out of range, or names a payload it has not, is refused by what it asks (cad_last_error). */
CAD_API uint8_t *cad_render(const char *scene, uint32_t scene_len, const uint8_t *blob, uint32_t blob_len,
                          uint32_t *out_len);

#ifdef __cplusplus
}
#endif

#endif
