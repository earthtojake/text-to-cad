// convert.hpp: a document made of prototypes (convert.cpp), as cad's engine makes one of a build's tree
// (document._convert): what an opened STEP's .xbf is written from (xbf.cpp).
#pragma once

#include <map>
#include <memory>
#include <optional>
#include <string>
#include <vector>

#include <TDF_Label.hxx>
#include <TDocStd_Document.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS_Shape.hxx>
#include <TopoDS_TShape.hxx>

#include "core.hpp"

namespace cad {

// document.Tree as a conversion reads it: every prototype once, each after the ones it places, and the records the
// document's main label holds.
struct Conversion {
  // A material: its content key (document.material_key, the text its label records) and the record that text is.
  struct Material {
    std::string key;
    Value record;
  };
  struct Component {
    int prototype = 0;       // an index into the order
    TopLoc_Location placed;  // in its assembly's frame
    std::string name;
    std::optional<Rgba> color;  // the component's own, where it is not its part's
  };
  struct Prototype {
    bool part = false;
    std::string name;
    // A part's: its shape as its label holds it, the geometry key the label claims (none where empty), its colour,
    // material (an index into the materials, -1 for none), declarations record and the record of what made its
    // elements (each none where empty), and its elements' names, colours and materials by ordinal.
    TopoDS_Shape shape;
    std::string key;
    std::optional<Rgba> color;
    int material = -1;
    std::string declarations;
    std::string provenance;
    std::map<int, std::string> face_names, edge_names, vertex_names;
    std::map<int, Rgba> face_colors;
    std::map<int, int> face_materials;
    // An assembly's.
    std::vector<Component> components;
  };
  std::vector<Prototype> order;
  std::vector<Material> materials;
  // The main label's records, each as its text: what wrote the document (document.WRITER's grammar), and the build
  // closure, the animations and the parameters where the document holds them.
  std::string writer;
  std::optional<std::string> closure, animations, parameters;

  // The index of the material of this record, added where the conversion holds none of its key.
  int material(const Value& record);
};

// document._convert: the XCAF document of the conversion, its labels in a conversion's order: the length unit
// (millimetres), the shape, colour, material and look tools, the records on the main label, then each prototype in
// order at the tag a conversion gives it; a colour, a material and a look are each made at their first use. A part
// whose shape an earlier part's label holds is added as its own topology on the same geometry (document._apart).
// `labels`, where asked, takes each prototype's label. The caller holds XCAFDoc_ShapeTool's naming off (xbf.cpp).
occ::handle<TDocStd_Document> convert(const Conversion& conversion, std::vector<TDF_Label>* labels = nullptr);

// A conversion's document kept from one conversion of a model to the next: the next is the kept one patched, each
// prototype whose label holds what a whole conversion would make of it untouched and every other one made again at
// its tag, one past the next's order cleared and the colours, materials and looks made again where their order is
// another, so it is the document a whole conversion makes, label for label, and saves to its bytes; made whole where
// a patch cannot make that one (a record on the main label one has and the other has not). Its document and labels
// are its own: the next make changes them.
class KeptConversion {
 public:
  KeptConversion();
  ~KeptConversion();
  KeptConversion(const KeptConversion&) = delete;
  KeptConversion& operator=(const KeptConversion&) = delete;

  // The document of `conversion`, each prototype's label in `labels`; `again` false where no label was made again,
  // `remade` the number of prototypes whose labels were made (every one where the document is made whole).
  // The caller holds XCAFDoc_ShapeTool's naming off, as convert's does.
  const occ::handle<TDocStd_Document>& make(Conversion conversion, std::vector<TDF_Label>& labels, bool& again,
                                            size_t& remade);
  // What the document was last made of; whether one was made.
  const Conversion& conversion() const;
  bool made() const { return bool(state_); }

  struct State;

 private:
  std::unique_ptr<State> state_;
};

// document.unchecked: each shape's root free and every sub-shape's Checked flag cleared while it lasts, set back
// after, so what is written of a shape is one value on every path.
class Unchecked {
 public:
  explicit Unchecked(const std::vector<TopoDS_Shape>& shapes);
  ~Unchecked();
  Unchecked(const Unchecked&) = delete;
  Unchecked& operator=(const Unchecked&) = delete;

 private:
  std::vector<occ::handle<TopoDS_TShape>> cleared_, held_;
};

// document.direct: every face on a right-handed surface (ShapeCustom.DirectFaces), the shape itself where none moves.
TopoDS_Shape direct(const TopoDS_Shape& shape);

// document.material_key: a material's content key, json.dumps(record, sort_keys=True, separators=(",", ":")).
std::string material_key(const Value& material);

}  // namespace cad
