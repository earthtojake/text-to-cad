// core.hpp: the view core's insides, shared by its parts. Each part mirrors one of cad's Python modules:
//   document.cpp  document.py (Loaded: prototypes, instances, names, colours, keys) and mesh.shape_bytes
//   mesh.cpp      mesh.py's mesh_shape, _extract, _assemble and mesh_format.Mesh.to_bytes (XBM2)
//   topology.cpp  mesh.py's Topology, measured, check, edge_class; kernel/bounds.py
#pragma once

#include <array>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <istream>
#include <locale>
#include <regex>
#include <set>
#include <stdexcept>
#include <streambuf>
#include <string>
#include <vector>

#include <NCollection_IndexedDataMap.hxx>
#include <NCollection_IndexedMap.hxx>
#include <NCollection_List.hxx>
#include <Bnd_Box.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shape.hxx>
#include <TopLoc_Location.hxx>
#include <gp_Trsf.hxx>
#include <TDF_Label.hxx>
#include <TCollection_ExtendedString.hxx>
#include <Standard_Transient.hxx>
#include <TDocStd_Application.hxx>
#include <TDocStd_Document.hxx>

#include "../base/json.hpp"
#include "../base/text.hpp"
#include "../base/value.hpp"
#include "../mesh/scene.hpp"
#include "../base/allocation.hpp"
#include "../base/facts.hpp"

namespace cad {

// The C++ classic locale, whatever global locale a host set (std::locale::global): what a stream's << and >> of a
// number and a pattern's \s, \d and icase read by. A stream or a pattern the core makes is made in it.
template <typename Stream>
Stream& classic(Stream& stream) {
  stream.imbue(std::locale::classic());
  return stream;
}
inline std::regex classic_regex(const char* pattern, std::regex::flag_type flags = std::regex::ECMAScript) {
  std::regex made;
  made.imbue(std::locale::classic());
  made.assign(pattern, flags);
  return made;
}

using ShapeMap = NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher>;
using AncestorMap =
    NCollection_IndexedDataMap<TopoDS_Shape, NCollection_List<TopoDS_Shape>, TopTools_ShapeMapHasher>;

// mesh_format: edge classes and the tessellation.
enum { FEATURE = 1, TANGENT = 2, SEAM = 3, BOUNDARY = 5, NONMANIFOLD = 6 };
constexpr double DEVIATION = 0.25;
const double ANGULAR = 28.5 * (3.141592653589793 / 180.0);  // math.radians(28.5), as Python computes it
// mesh_format.TESSELLATION: what a structure names and every part's buffer is made at.
constexpr const char* TESSELLATION = "0.25-28.5";

// --- shapes and their bytes (document.cpp)
std::string write_shape(const TopoDS_Shape& shape);           // mesh._write
std::string shape_bytes(const TopoDS_Shape& shape);           // mesh.shape_bytes(shape)
TopoDS_Shape read_shape(const std::string& data);             // mesh.read_shape
TopoDS_Shape read_shape(const uint8_t* data, size_t size);    // the same, of bytes read where they lie

// --- the B-rep's facts (topology.cpp)
std::vector<TopoDS_Face> unique_faces(const NCollection_List<TopoDS_Shape>& owners);
int edge_class(const TopoDS_Edge& edge, const std::vector<TopoDS_Face>& faces);
std::string check(const TopoDS_Face& face);

struct Topology {
  TopoDS_Shape shape;
  ShapeMap faces, edges, vertices;
  bool encoded = false;  // edge(): regularity encoded and ancestors mapped, once
  AncestorMap ancestors;
  bool solids_mapped = false;
  ShapeMap solids;
  std::vector<std::optional<Bnd_Box>> face_boxes;  // by ordinal, as face() made them

  explicit Topology(const std::string& data);
  void encode();
  const ShapeMap& solid_map();
  const Bnd_Box& face_box(int ordinal);
  void face(Json& out, int ordinal, bool checked = true);  // a pick's face says its checker's verdict
  void edge(Json& out, int ordinal);
  void vertex(Json& out, int ordinal);
  // The whole table; under CAD_CHECK_UNMESHED a face says its verdict only if its mesh left it without triangles.
  void elements(Json& out, const std::set<int>& unmeshed);
};

// mesh.measured; `shared` (CAD_SHARED_PART) is the part's topology, read once for its facts too.
void measured(Json& out, const std::string& data, Topology* shared = nullptr);

// --- the mesh (mesh.cpp)
// mesh.mesh_shape(data, parallel=False).to_bytes(); `unmeshed`, the faces it left without triangles, and `verdicts`,
// what Mesh.unmeshed says of each: the mesher's status for the part, then the checker's on the face. `tolerance` and
// `angle` are an export's own ceilings, mesh_shape's (millimetres, degrees; 0 for none, cad's tessellation).
std::string mesh_bytes(const std::string& data, std::set<int>* unmeshed = nullptr,
                       std::map<int, std::string>* verdicts = nullptr, double tolerance = 0, double angle = 0);

// --- the document (document.cpp)
// What is a function of a part's geometry alone, whichever documents place it and whatever they name or paint it: its
// shape, its shape bytes and what is made of them. Parts hold one together (std::shared_ptr), each document its
// own unless its parts were given by key; its lock is taken by a call that reads or makes what it holds, after the
// document's (abi.cpp), so calls on two documents holding one take turns on it.
struct Geometry {
  std::mutex lock;
  // Which rule keys it (README.md, "Two rules for a part's key"). Read once: the bytes are shape_bytes(shape), of
  // the shape read once from what its maker wrote. Canonical: the bytes are the canonical form (base/canonical.hpp)
  // of the shape bytes of the shape as read, and what is made of the part is made of the shape read from them.
  bool canonical = false;
  // At the identity. Under the canonical rule the shape read from the bytes, but for a part of a document read from
  // a file, which holds its file's shape until the document is settled (settle, below).
  TopoDS_Shape shape;
  std::string bytes;   // the part's shape bytes by its rule, made once (the key is their digest)
  std::string key;     // blake2b-128 of the bytes, whatever key a document's file claims for its part
  std::unique_ptr<Topology> topology;  // made on the first pick (or whole-part answer)
  // Its XBM2 buffer, once an export or cad_mesh made it (part_mesh), held by whoever reads it while it is let go
  // here; the faces it left without triangles, and what was said of each (Mesh.unmeshed).
  std::shared_ptr<const std::string> mesh;
  std::set<int> unmeshed;
  std::map<int, std::string> verdicts;
  // The shape again, each a topology of its own over the same geometry whose shape bytes are these bytes: what
  // a document's second, third... part of this geometry holds, since a document's shape tool gives one shape one
  // label (description.cpp). Those a document that opened made are kept for the next one, KEPT_AGAIN at most (a
  // document naming the geometry more often makes the further ones for itself), and are let go with the mesh and the
  // topology. Their own lock, held for a look or a push alone, never while one is made: an open does not wait for a
  // call that is in the geometry.
  static constexpr size_t KEPT_AGAIN = 8;
  std::mutex copying;
  std::vector<TopoDS_Shape> again;
};

// A document's assembly as it is walked: a sub-assembly shared by several components is walked once for each of
// them, so a few kilobytes can name an exponential tree. A read refuses past either (document.MAX_OCCURRENCES,
// document.MAX_ASSEMBLY_DEPTH), and a description before its document is made.
constexpr int MAX_OCCURRENCES = 250000;
constexpr int MAX_ASSEMBLY_DEPTH = 64;

// The part's name, colour, material and its faces' (Looks, mesh/scene.hpp) are what the mesh writers read of it.
struct Part : Looks {
  int index = 0;
  // document._label_material (Looks): the material cad wrote on the part's label (its bd_materials record, as
  // material_json writes it), and its faces' where theirs differ. Its frames and the rest of its declarations:
  std::vector<std::pair<std::string, std::vector<double>>> frames;  // by name, sorted
  std::vector<std::pair<std::string, Value>> declared;              // document.DECLARED, in that order
  std::string key;  // the geometry's, or the one checked_keys settles for what the file claims
  std::map<int, std::string> face_names, edge_names, vertex_names;
  std::shared_ptr<Geometry> geometry;
  TDF_Label label;  // the label of the document read that holds its shape
};

// The document's name, tree, placements, mechanism, animations record and each occurrence's local placement
// (Assembly, mesh/scene.hpp) are what the mesh writers read of it: the name is the tree root's (one root), else the
// name the host gave (the file's stem); the mechanism is mechanism.block's JSON, where the document has one.
struct Document : Assembly {
  bool loose = false;                  // one part's shape bytes opened by themselves (open_shape): no file around it
  occ::handle<TDocStd_Document> xcaf;  // the document as read: what an export writes from
  std::vector<std::unique_ptr<Part>> parts;
  std::vector<std::pair<std::string, double>> animations;  // document._animations_listed: name, duration
  Value parameters;                                         // parameters.recorded: a list
  std::optional<Value> closure;                             // the build closure the file holds, if any
  bool foreign = false;  // read from a STEP (step_read.cpp), not from an .xbf cad wrote
  // Its parts are keyed by the canonical rule, and its placements are canonical ones (canonical_placement). `settled`
  // once the XCAF document holds what the structure says: each part's shape the one read from its canonical bytes
  // and each placement the canonical one. A document opened from parts is made so; one read from a file is settled
  // at the first call that writes from the XCAF document (settle), since every other answer is made of the bytes.
  bool canonical = false, settled = false;
  bool described = false;  // opened from a description and the parts given (description.cpp), with no file
};

// `stem` names the document where its file does not (Python's path.stem): an unnamed root, several roots.
std::unique_ptr<Document> open_xbf(const uint8_t* data, size_t size, const std::string& stem);
// description.cpp: a document made of a description and the parts given by the keys it names (cad_open_parts), with
// no file: the document a conversion of the description makes (convert.cpp), read as an .xbf's is. Text that is no
// description, and one naming a part not given, are refused by what they are.
std::unique_ptr<Document> open_parts(const char* description, size_t size);
// The .xbf cad_xbf saves of the document open_parts opens of a description of the canonical rule, the same bytes,
// saved of the document the description's conversion makes with no document read of it (cad_xbf_parts): the one
// kept from the last description of its stem, patched (KeptConversion, convert.hpp). A description of the other rule
// is refused, as cad_xbf refuses its document. `remade`, where given, is told how many prototypes' labels the save
// made: every one where the document was made whole, the changed ones where the kept one was patched.
std::string xbf_of_parts(const char* description, size_t size, size_t* remade = nullptr);
// Lets go of every model's kept document (xbf_of_parts) whose last description named a part `keys` does not: what
// cad_parts_keep_canonical lets go of, a model's document made of it goes with.
void let_go_kept(const std::vector<std::string>& keys);
// A part's shape bytes opened by themselves, as the engine hands a part to a process of its own: one part
// (index 0) whose bytes are those given, keyed by their digest; no structure, nothing to export.
std::unique_ptr<Document> open_shape(const uint8_t* data, size_t size);

// --- parts given by key (parts.cpp)
// The geometries the library was given (cad_part_give) and keeps for the documents cad_open_parts opens, by geometry
// key, across documents and for the process: a part given stays until cad_parts_keep lets it go, and one a document
// still holds then lives on, with its mesh, while that document does, the one a later give of it finds again.
// The parts of each rule are kept apart: one key can name a part under both, whose shapes are not the same reads.
// Read once: a part's shape as its maker wrote it and nothing has read, read once here: its geometry key. Canonical:
// any shape bytes of the part, whatever has read them and however often: the key of their canonical form, and the
// part kept is the one read from that form. One already held stays.
std::string give_part(const uint8_t* data, size_t size, bool canonical);
// Keys end to end, 32 hexadecimal characters each: the list of them; text that is none is refused.
std::vector<std::string> keys_of(const char* text, size_t size);
// Which of `keys` name no part given and kept under the rule, in the order given.
std::vector<std::string> parts_lacking(const std::vector<std::string>& keys, bool canonical);
// Lets go of every part given under the rule that `keys` does not name: how many.
size_t keep_parts(const std::vector<std::string>& keys, bool canonical);
// The part given under `key` and the rule, or none.
std::shared_ptr<Geometry> given_part(const std::string& key, bool canonical);
// What the given parts hold that can be made again (a mesh buffer, a topology, the shape made again), let go where
// no call is in one: how many.
size_t let_go_given();
// The geometry's shapes made again (Geometry::again) let go: 1 where it kept any, else 0.
size_t let_go_again(Geometry& geometry);

// The file's bytes as a stream, read where they lie: a document is not copied again for its reader.
struct Bytes : std::streambuf {
  Bytes(const char* data, size_t size) { char* at = const_cast<char*>(data); setg(at, at, at + size); }
 protected:
  pos_type seekoff(off_type off, std::ios_base::seekdir dir, std::ios_base::openmode) override {
    char* to = dir == std::ios_base::beg ? eback() + off : dir == std::ios_base::cur ? gptr() + off : egptr() + off;
    if (to < eback() || to > egptr()) return pos_type(off_type(-1));
    setg(eback(), to, egptr());
    return pos_type(to - eback());
  }
  pos_type seekpos(pos_type at, std::ios_base::openmode mode) override { return seekoff(off_type(at), std::ios_base::beg, mode); }
};

// OCCT's console messages off (document.cpp): a host prints what the module writes.
void quiet_messages();
// What a read that failed leaves (document.cpp): kept, never destroyed.
std::vector<occ::handle<Standard_Transient>>& failed_reads();

// How a document read into XCAF is walked: a STEP's names as its file means them (document.step_name), and each
// part keyed by the file: `keyed` (step-<the file's digest>-), then the part's label entry.
struct Reading {
  bool step = false;
  std::string keyed;
  // An .xbf whose writer record says its keys follow the canonical rule (canonical_writer): each part is keyed by
  // the canonical form of its shape bytes, which are its bytes, and each placement read is made the canonical one.
  bool canonical = false;
  // A document made of parts given by key (description.cpp): the geometry kept for the shape each part's label
  // holds, which the part takes as it is in place of one made of the label's shape.
  std::map<const TopoDS_TShape*, std::shared_ptr<Geometry>> pooled;
};
// Whether a writer record ("cadgen.engine xbf/<format> (cadgen <release>)", document.WRITER's grammar) says its
// document's keys follow the canonical rule: the format is CANONICAL_FORMAT. Every other record, and none, says the
// rule cad's documents have had: read once.
constexpr int CANONICAL_FORMAT = 10;
bool canonical_writer(const std::string& record);
// The placement a document of the canonical rule holds for one a reader made of twelve numbers: its numbers as the
// kernel writes a location's datum, made canonical (base/canonical.hpp), and made a placement again as a reader
// makes one, then read again from the numbers the kernel writes of it until they are the ones it was read from, at
// most eight times: so the kernel's own reader makes of a file the placement this one holds wherever the reads come
// to rest. Some never do (each read moves a last bit back and forth), and of a file holding one the kernel's reader
// makes another placement than this; a document's exports are libcad's for that (cad's export._by_libcad). The same
// for a datum of a file and one of a description, so both place a part by the same bits.
gp_Trsf canonical_placement(const gp_Trsf& read);
// A location made again of the canonical placements of its datums, composed as a reader composes them (the next ones
// times the first to its power); each datum made once, so locations that share one still do.
class CanonicalPlacements {
 public:
  TopLoc_Location of(const TopLoc_Location& read);

 private:
  std::map<const Standard_Transient*, TopLoc_Location> datums_;
  std::vector<occ::handle<Standard_Transient>> held_;  // the datums the map names, kept alive
};
// A document of the canonical rule that was read from a file, settled: each part's label holds the shape read from
// the part's canonical bytes (its named elements' labels the same elements of it), each component its canonical
// placement, each assembly the compound of its components made again. Nothing where it is settled already.
void settle(Document& doc);
// document.Loaded over an XCAF document already read: its parts, instances, tree and records.
std::unique_ptr<Document> read_document(const occ::handle<TDocStd_Document>& xdoc, const std::string& stem,
                                        const Reading& reading);
// step_read.cpp: a STEP's bytes read as the engine reads the file (document._read's STEP reader).
std::unique_ptr<Document> open_step(const uint8_t* data, size_t size, const std::string& stem);

// mechanism.cpp: mechanism.read then mechanism.block, as JSON; none where the document holds no mechanism.
std::optional<std::string> kinematics(const TDF_Label& main, const std::map<std::string, Occurrence>& occurrences,
                                      const std::vector<Occurrence>& instance_paths,
                                      const std::map<Occurrence, std::array<double, 16>>& worlds);
std::string utf8(const TCollection_ExtendedString& text);
// mechanism.cpp: a description's mechanism written as the subtree mechanism.read reads (mechanism.described: every
// label's name, entity, numbers and references, in its labels' order). `occurrence` is an occurrence's labels, the
// root's then each component's down to it, by its component places from the root.
void write_mechanism(const occ::handle<TDocStd_Document>& xdoc, const Value& mechanism,
                     const std::function<std::vector<TDF_Label>(const std::vector<int>&)>& occurrence);
// The mechanism a document holds, written by write_mechanism, gone from it: its subtree's attributes forgotten.
void forget_mechanism(const occ::handle<TDocStd_Document>& xdoc);

// xbf.cpp: a STEP's document as the .xbf `cad export FILE.step OUT.xbf` writes (export/tree.py,
// document.saved_bytes), its writer record naming `release` (cad's; none given, 0+unknown). The BinXCAF application the
// document's reads and writes go through (document.cpp).
std::string xbf_bytes(Document& doc, const std::string& release);
// The bytes an XCAF document is saved as: the application's stream write, `shapes` (its parts') written each the one
// way (Unchecked, convert.hpp), the creation date 01/01/2000. The document is closed after.
std::string saved_xbf(const occ::handle<TDocStd_Document>& xdoc, const std::vector<TopoDS_Shape>& shapes);
occ::handle<TDocStd_Application> xbf_application();
// step.cpp: the document's STEP, as cad's export/step.py writes it.
std::string step_bytes(Document& doc);
// exports.cpp: the mesh exports, each the whole document as cad's export/*.py writes it (by mesh/writers.cpp, mesh/glb.cpp).
std::string stl_bytes(Document& doc);
std::string threemf_bytes(Document& doc);
std::string glb_bytes(Document& doc);
std::string structure(const Document& doc);

}  // namespace cad
