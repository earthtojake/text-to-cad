// core.hpp: the view core's insides, shared by its parts. Each part mirrors one of cad's Python modules:
//   document.cpp  document.py (Loaded: prototypes, instances, names, colours, keys) and mesh.shape_bytes
//   mesh.cpp      mesh.py's mesh_shape, _extract, _assemble and mesh_format.Mesh.to_bytes (XBM2)
//   topology.cpp  mesh.py's Topology, measured, check, edge_class; kernel/bounds.py
#pragma once

#include <array>
#include <functional>
#include <map>
#include <memory>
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
#include <TDF_Label.hxx>
#include <TCollection_ExtendedString.hxx>
#include <Standard_Transient.hxx>
#include <TDocStd_Application.hxx>
#include <TDocStd_Document.hxx>

#include "json.hpp"
#include "text.hpp"
#include "value.hpp"
#include "mesh/scene.hpp"

// The facts' rules, version 2 (cad's mesh.FACTS_VERSION): a part's shape read once for all its facts, its box the union
// of its faces' boxes, areas, centroids and volumes integrated adaptively to VC_GPROP_EPS, and a face's checker
// verdict in the whole table only for a face its mesh left without triangles. -DVC_FACTS_V1 measures version 1's rules
// (each answer its own read, the part's own optimal box, fixed Gauss points, every face checked).
#ifndef VC_FACTS_V1
#define VC_SHARED_PART
#define VC_UNION_BOX
#ifndef VC_GPROP_EPS
#define VC_GPROP_EPS 1e-3
#endif
#define VC_CHECK_UNMESHED
#endif

namespace vc {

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
std::string shape_bytes(const TopoDS_Shape& shape);           // mesh.shape_bytes(shape, read=True)
TopoDS_Shape read_shape(const std::string& data);             // mesh.read_shape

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
  void groups(Json& out);
  // The whole table; under VC_CHECK_UNMESHED a face says its verdict only if its mesh left it without triangles.
  void elements(Json& out, const std::set<int>& unmeshed);
};

// mesh.measured; `shared` (VC_SHARED_PART) is the part's topology, read once for its facts too.
void measured(Json& out, const std::string& data, Topology* shared = nullptr);

// --- the mesh (mesh.cpp)
// mesh.mesh_shape(data, parallel=False).to_bytes(); `unmeshed`, the faces it left without triangles, and `verdicts`,
// what Mesh.unmeshed says of each: the mesher's status for the part, then the checker's on the face.
std::string mesh_bytes(const std::string& data, std::set<int>* unmeshed = nullptr,
                       std::map<int, std::string>* verdicts = nullptr);

// --- the document (document.cpp)
// The part's name, colour, material and its faces' (Looks, mesh/scene.hpp) are what the mesh writers read of it.
struct Part : Looks {
  int index = 0;
  // document._label_material (Looks): the material cad wrote on the part's label (its bd_materials record, as
  // material_json writes it), and its faces' where theirs differ. Its frames and the rest of its declarations:
  std::vector<std::pair<std::string, std::vector<double>>> frames;  // by name, sorted
  std::vector<std::pair<std::string, Value>> declared;              // document.DECLARED, in that order
  TopoDS_Shape shape;  // at the identity
  std::string key;
  std::map<int, std::string> face_names, edge_names, vertex_names;
  std::string bytes;  // shape_bytes(shape), made once on open (the key is its digest)
  std::unique_ptr<Topology> topology;  // made on the first pick (or whole-part answer)
  std::set<int> unmeshed;              // the faces its mesh left without triangles, once meshed
  std::map<int, std::string> verdicts;  // and what was said of each (Mesh.unmeshed)
  std::string mesh;                    // its XBM2 buffer, once an export or vc_mesh made it (part_mesh)
  bool meshed = false;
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
};

// `stem` names the document where its file does not (Python's path.stem): an unnamed root, several roots.
std::unique_ptr<Document> open_xbf(const uint8_t* data, size_t size, const std::string& stem);
// A part's canonical shape bytes opened by themselves, as the engine hands a part to a process of its own: one part
// (index 0) whose bytes are those given, keyed by their digest; no structure, nothing to export.
std::unique_ptr<Document> open_shape(const uint8_t* data, size_t size);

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
// allocation.cpp: the most any one allocation may take (the WebAssembly build's; none natively): what a read of a
// damaged file allocates past it is refused. A scope narrows it while it lasts.
void limit_allocations(size_t bound);
// The instance's memory budget (allocation.cpp): the host's (0 for none), a read's (the larger of those allowed so
// far), the one in effect (the smaller of the two that are set; 0 for none), and the live and peak heap bytes.
void set_host_budget(size_t bytes);
void new_call();  // each ABI call's start: the unwinding reserve closed again
bool budget_refused();  // whether this call had an allocation refused for the budget
void allow_read(size_t bytes);
size_t memory_budget();
size_t live_bytes();
size_t peak_bytes();
struct AllocationLimit {
  explicit AllocationLimit(size_t bound);
  ~AllocationLimit();
  size_t held = 0;
};

// OCCT's console messages off (document.cpp): a host prints what the module writes.
void quiet_messages();
// What a read that failed leaves (document.cpp): kept, never destroyed.
std::vector<occ::handle<Standard_Transient>>& failed_reads();

// How a document read into XCAF is walked: a STEP's names as its file means them (document.step_name), and each
// part keyed as the engine keys a STEP's (serve._read_foreign): `keyed`, then the part's label entry.
struct Reading {
  bool step = false;
  std::string keyed;
};
// document.Loaded over an XCAF document already read: its parts, instances, tree and records.
std::unique_ptr<Document> read_document(const occ::handle<TDocStd_Document>& xdoc, const std::string& stem,
                                        const Reading& reading);
// step_read.cpp: a STEP's bytes read as the engine reads the file (document._read's STEP reader) and
// serves it (serve._read_foreign, serve._read_step).
std::unique_ptr<Document> open_step(const uint8_t* data, size_t size, const std::string& stem);

// mechanism.cpp: mechanism.read then mechanism.block, as JSON; none where the document holds no mechanism.
std::optional<std::string> kinematics(const TDF_Label& main, const std::map<std::string, Occurrence>& occurrences,
                                      const std::vector<Occurrence>& instance_paths,
                                      const std::map<Occurrence, std::array<double, 16>>& worlds);
std::string utf8(const TCollection_ExtendedString& text);

// xbf.cpp: a STEP's document as the .xbf `cad export FILE.step OUT.xbf` writes (export/tree.py, document.to_xcaf,
// document.save), its writer record naming `release` (cad's; none given, 0+unknown). The BinXCAF application the
// document's reads and writes go through (document.cpp).
std::string xbf_bytes(Document& doc, const std::string& release);
occ::handle<TDocStd_Application> xbf_application();
// step.cpp: the document's STEP, as cad's export/step.py writes it.
std::string step_bytes(Document& doc);
// exports.cpp: the mesh exports, each the whole document as cad's export/*.py writes it (by mesh/writers.cpp, mesh/glb.cpp).
std::string stl_bytes(Document& doc);
std::string threemf_bytes(Document& doc);
std::string glb_bytes(Document& doc);
std::string structure(const Document& doc);

}  // namespace vc
