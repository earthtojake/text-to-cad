// xbf.cpp: an opened STEP's .xbf, as `cad export FILE.step OUT.xbf` writes it (export/tree.py's tree_of, then
// document.saved_bytes: its description saved by xbf_of_parts): the view made a document again and saved with BinXCAF's
// driver, under the canonical rule (README.md, "Two rules for a part's key").
//
// - The tree: every prototype the structure places is a part with its name, colour, face colours, materials and
//   element names; every assembly node of the tree is an assembly, each component placed in its parent's frame (the
//   placement the file gave it, document.Loaded.locals) and named as the tree names it, with its colour where it
//   differs from its part's, by the canonical placement of what a reader makes of it. A part is made direct
//   (document.direct: every face on a right-handed surface) and takes its canonical key, as a build's part does
//   (document.part_key): the canonical form of its shape bytes as read, which its label holds the shape read from, so
//   its .xbf caches like any and reads back to the keys it claims. One root part placed at the identity in no colour of
//   its own is the document's root itself.
// - The labels (convert.cpp), in document._convert's order: the length unit (millimetres), the shape, colour, material and look
//   tools, the writer record on the main label, then each prototype in the tree's order (each part before what places
//   it), at the tag a conversion gives it; a colour, a material and a look are each made at their first use.
// - The bytes: the application's stream write, every part's root free and each sub-shape's Checked flag cleared while
//   written (document.unchecked), and the info section's creation date written 01/01/2000 (document.WRITTEN_DATE).
//
// What the writer record names as the release that wrote it is the host's to say (cad's own release); none given,
// it says 0+unknown, as cad does where it finds none. A document read from an .xbf is its own file and is not written
// again here; a mechanism, animations, parameters and a build closure are none of a STEP's.
#include <algorithm>
#include <cmath>
#include <cstring>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include <PCDM_StoreStatus.hxx>
#include <TCollection_ExtendedString.hxx>
#include <TDocStd_Application.hxx>
#include <TDocStd_Document.hxx>
#include <TopLoc_Location.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <gp_Trsf.hxx>

#include "../base/blake2b.hpp"
#include "../base/canonical.hpp"
#include "convert.hpp"
#include "core.hpp"

namespace cad {

namespace {

// document.WRITER's grammar (previous.FORMAT), and the date a document is written with.
const char* WRITTEN_FORMAT = "xbf/10";
const char* WRITTEN_DATE = "01/01/2000";

// export/tree.py's tree_of: the document's parts and assemblies as the prototypes a conversion reads (convert.hpp).
gp_Trsf trsf_of(const double* m) {
  // A component's placement, always a location of its own (export/tree.py's _located): rows of the 4x4 matrix.
  gp_Trsf trsf;
  trsf.SetValues(m[0], m[4], m[8], m[12], m[1], m[5], m[9], m[13], m[2], m[6], m[10], m[14]);
  return trsf;
}

class Tree {
 public:
  explicit Tree(Document& doc) : doc_(doc) {}

  Conversion made;  // its order: each part before what places it
  std::vector<int> parts;  // the document's part of each prototype of the order, -1 for an assembly
  int root = -1;

  void make() {
    const Value& tree = doc_.tree;
    if (tree.get("children")) {
      root = assembly(tree, {});
      return;
    }
    const Instance& instance = doc_.instances.at(index_of(tree, "instance"));
    bool identity = true;
    for (int i = 0; i < 16; ++i) identity = identity && std::abs(instance.matrix[i] - (i % 5 == 0 ? 1.0 : 0.0)) <= 1e-12;
    Conversion::Component component = leaf(tree, instance.matrix);
    if (identity && !instance.color) {
      root = component.prototype;
      return;
    }
    Conversion::Prototype top;
    top.name = text_of(tree, "name");
    top.components.push_back(component);
    root = add(std::move(top), -1);
  }

 private:
  Document& doc_;
  std::map<int, int> parts_;  // the document's part to its place in the order

  int add(Conversion::Prototype&& prototype, int part) {
    made.order.push_back(std::move(prototype));
    parts.push_back(part);
    return (int)made.order.size() - 1;
  }

  static int index_of(const Value& node, const char* name) {
    const Value* found = node.get(name);
    if (!found || !found->is_number()) throw std::runtime_error("the document's tree names no " + std::string(name));
    return (int)found->number();
  }
  static std::string text_of(const Value& node, const char* name) {
    const Value* found = node.get(name);
    return found && found->kind == Value::STRING ? found->text : std::string();
  }

  int part(int index) {
    auto found = parts_.find(index);
    if (found != parts_.end()) return found->second;
    const Part& given = *doc_.parts.at(index);
    Conversion::Prototype part;
    part.part = true;
    part.name = given.name;
    // document.part_key: the canonical form of the shape written and read, as a build's part is keyed; the label holds
    // the shape read from that form, as a document of parts does.
    std::string bytes = shape_bytes(read_shape(write_shape(direct(given.geometry->shape))));
    make_canonical(bytes);
    part.key = blake2b_hex(bytes.data(), bytes.size());
    part.shape = read_shape(bytes);
    part.color = given.color;
    if (given.material) part.material = made.material(*given.material);
    part.face_names = given.face_names;
    part.edge_names = given.edge_names;
    part.vertex_names = given.vertex_names;
    part.face_colors = given.face_colors;
    for (const auto& [ordinal, material] : given.face_materials) part.face_materials[ordinal] = made.material(material);
    return parts_[index] = add(std::move(part), index);
  }

  Conversion::Component leaf(const Value& node, const double* placed) {
    const Instance& instance = doc_.instances.at(index_of(node, "instance"));
    Conversion::Component component{part(index_of(node, "prototype")), TopLoc_Location(canonical_placement(trsf_of(placed))),
                                    text_of(node, "name"), std::nullopt};
    const Part& given = *doc_.parts.at(instance.prototype);
    if (instance.color && instance.color != given.color) component.color = instance.color;
    return component;
  }

  // The placement of the occurrence in its assembly's frame: the file's own (Loaded.locals); a root's child of a
  // file of several roots is placed in the document's frame, an assembly at its label's (none), a part at its own.
  const double* local(const Occurrence& occurrence, const Value& child) {
    auto found = doc_.locals.find(occurrence);
    if (found != doc_.locals.end()) return found->second.data();
    if (child.get("children")) return IDENTITY;
    return doc_.instances.at(index_of(child, "instance")).matrix;
  }

  int assembly(const Value& node, const Occurrence& occurrence) {
    Conversion::Prototype group;
    group.name = text_of(node, "name");
    const Value* children = node.get("children");
    for (size_t at = 0; at < children->items.size(); ++at) {
      const Value& child = children->items[at];
      Occurrence below = occurrence;
      below.push_back((int)at);
      const double* placed = local(below, child);
      if (child.get("children")) {
        int inner = assembly(child, below);
        group.components.push_back({inner, TopLoc_Location(canonical_placement(trsf_of(placed))), text_of(child, "name"), std::nullopt});
      } else {
        group.components.push_back(leaf(child, placed));
      }
    }
    return add(std::move(group), -1);
  }

  static constexpr double IDENTITY[16] = {1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1};
};

}  // namespace

// document.to_bytes: the document's bytes by the application's stream write, its parts' shapes written as a save
// writes them (document.unchecked), under the written date.
std::string saved_xbf(const occ::handle<TDocStd_Document>& xdoc, const std::vector<TopoDS_Shape>& shapes) {
  occ::handle<TDocStd_Application> app = xbf_application();
  std::ostringstream stream(std::ios::out | std::ios::binary);
  classic(stream);
  PCDM_StoreStatus status;
  {
    Unchecked flags(shapes);
    if (!xdoc->IsOpened()) xdoc->Open(app);
    status = app->SaveAs(xdoc, stream);
  }
  app->Close(xdoc);
  if (status != PCDM_SS_OK) throw std::runtime_error("could not write the .xbf: PCDM_SS status " + std::to_string((int)status));
  std::string data = stream.str();
  // document.WRITTEN_DATE over the info section's creation date (ten bytes after their little-endian length).
  const size_t within = std::min<size_t>(data.size(), 1024);
  bool dated = false;
  for (size_t at = 0; at + 14 <= within; ++at) {
    if (std::memcmp(data.data() + at, "\x0a\x00\x00\x00", 4) != 0) continue;
    const char* d = data.data() + at + 4;
    auto digit = [](char c) { return c >= '0' && c <= '9'; };
    if (digit(d[0]) && digit(d[1]) && d[2] == '/' && digit(d[3]) && digit(d[4]) && d[5] == '/' && digit(d[6]) &&
        digit(d[7]) && digit(d[8]) && digit(d[9])) {
      std::memcpy(data.data() + at + 4, WRITTEN_DATE, 10);
      dated = true;
      break;
    }
  }
  if (!dated) throw std::runtime_error("the written .xbf has no creation date in its info section");
  return data;
}

std::string xbf_bytes(Document& doc, const std::string& given_release) {
  if (doc.loose || doc.xcaf.IsNull()) throw std::runtime_error("the document holds nothing to write as an .xbf");
  if (doc.described && doc.canonical) {
    // A document opened from parts of the canonical rule: the document made of its description is the one the
    // engine converts the same tree into, label for label, its writer record and the keys it claims the
    // description's; its shapes are each part's read from the part's canonical bytes and its placements canonical
    // ones, so the file is a function of the description and the keys, and reads back to the keys it claims.
    std::vector<TopoDS_Shape> shapes;
    for (const auto& part : doc.parts) {
      TopoDS_Shape held;
      if (!part->label.IsNull() && XCAFDoc_ShapeTool::GetShape(part->label, held) && !held.IsNull()) shapes.push_back(held);
    }
    return saved_xbf(doc.xcaf, shapes);
  }
  if (!doc.foreign)
    throw std::runtime_error("the document is an .xbf already: its .xbf is its own file, which is not written again");
  // document._writer's release: [0-9A-Za-z.+-], at most 64 characters, as cad's reader reads the record.
  std::string release = given_release.empty() ? "0+unknown" : given_release;
  if (release.size() > 64 || release.find_first_not_of("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz.+-") != std::string::npos)
    throw std::invalid_argument("the release the .xbf's writer record names is not a release (at most 64 of 0-9, A-Z, a-z, '.', '+', '-')");
  quiet_messages();
  // document.to_xcaf: the shape tool names no label itself (XCAFDoc_ShapeTool.SetAutoNaming(False)) while it converts.
  const bool naming = XCAFDoc_ShapeTool::AutoNaming();
  XCAFDoc_ShapeTool::SetAutoNaming(false);
  struct Restore { bool naming; ~Restore() { XCAFDoc_ShapeTool::SetAutoNaming(naming); } } restore{naming};
  Tree tree(doc);
  tree.make();
  tree.made.writer = std::string("cadgen.engine ") + WRITTEN_FORMAT + " (cadgen " + release + ")";
  occ::handle<TDocStd_Document> xdoc = convert(tree.made);
  std::vector<TopoDS_Shape> shapes;
  for (const Conversion::Prototype& prototype : tree.made.order)
    if (prototype.part) shapes.push_back(prototype.shape);
  return saved_xbf(xdoc, shapes);
}

}  // namespace cad
