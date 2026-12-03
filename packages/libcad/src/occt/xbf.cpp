// xbf.cpp: an opened STEP's .xbf, as `cad export FILE.step OUT.xbf` writes it (export/tree.py's tree_of, then
// document.to_xcaf and document.save): the view made a document again and saved with BinXCAF's driver.
//
// - The tree: every prototype the structure places is a part with its name, colour, face colours, materials and
//   element names; every assembly node of the tree is an assembly, each component placed in its parent's frame (the
//   placement the file gave it, document.Loaded.locals) and named as the tree names it, with its colour where it
//   differs from its part's. A part is made direct (document.direct: every face on a right-handed surface) and takes
//   the geometry key a build would give it (document.geometry_key), so its .xbf caches like any. One root part placed
//   at the identity in no colour of its own is the document's root itself.
// - The labels, in document._convert's order: the length unit (millimetres), the shape, colour, material and look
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
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include <BRepBuilderAPI_Copy.hxx>
#include <Graphic3d_AlphaMode.hxx>
#include <PCDM_StoreStatus.hxx>
#include <Quantity_Color.hxx>
#include <Quantity_ColorRGBA.hxx>
#include <ShapeCustom.hxx>
#include <Standard_GUID.hxx>
#include <TCollection_AsciiString.hxx>
#include <TCollection_ExtendedString.hxx>
#include <TCollection_HAsciiString.hxx>
#include <TDataStd_AsciiString.hxx>
#include <TDataStd_Name.hxx>
#include <TDataStd_NamedData.hxx>
#include <TDocStd_Application.hxx>
#include <TDocStd_Document.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS_TShape.hxx>
#include <UnitsMethods_LengthUnit.hxx>
#include <XCAFDoc_ColorTool.hxx>
#include <XCAFDoc_ColorType.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_MaterialTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <XCAFDoc_VisMaterial.hxx>
#include <XCAFDoc_VisMaterialCommon.hxx>
#include <XCAFDoc_VisMaterialPBR.hxx>
#include <XCAFDoc_VisMaterialTool.hxx>
#include <gp_Trsf.hxx>

#include "../base/blake2b.hpp"
#include "core.hpp"

namespace cad {

namespace {

// document.KEY_GUID and document.WRITER_GUID; document.WRITER's grammar (previous.FORMAT).
const char* KEY = "c8f2d4a6-1b3e-4f5a-9c7d-2e8b6a4f0d13";
const char* WRITER = "c49e4620-5730-422f-808f-c1e84d7bd163";
const char* WRITTEN_FORMAT = "xbf/9";
const char* WRITTEN_DATE = "01/01/2000";

// document.unchecked: each shape's root free and every sub-shape's Checked flag cleared while it lasts, set back
// after, so what is written of a shape is one value on every path.
class Unchecked {
 public:
  explicit Unchecked(const std::vector<TopoDS_Shape>& shapes) {
    for (const TopoDS_Shape& shape : shapes) {
      const occ::handle<TopoDS_TShape>& root = shape.TShape();
      if (!root->Free()) {
        root->Free(true);
        held_.push_back(root);
      }
      ShapeMap mapped;
      TopExp::MapShapes(shape, mapped);
      for (int at = 1; at <= mapped.Extent(); ++at) {
        const occ::handle<TopoDS_TShape>& t = mapped.FindKey(at).TShape();
        if (t->Checked()) {
          t->Checked(false);
          cleared_.push_back(t);
        }
      }
    }
  }
  ~Unchecked() {
    for (const auto& t : cleared_) t->Checked(true);
    for (const auto& t : held_) t->Free(false);
  }

 private:
  std::vector<occ::handle<TopoDS_TShape>> cleared_, held_;
};

// document.direct: every face on a right-handed surface (ShapeCustom.DirectFaces), the shape itself where none moves.
TopoDS_Shape direct(const TopoDS_Shape& shape) {
  Unchecked flags({shape});
  TopoDS_Shape found = ShapeCustom::DirectFaces(shape);
  return found.IsNull() ? shape : found;
}

// document._apart: the topology made again over the same geometry, every Checked flag cleared.
TopoDS_Shape apart(const TopoDS_Shape& shape) {
  TopoDS_Shape made = BRepBuilderAPI_Copy(shape, false, false).Shape();
  ShapeMap mapped;
  TopExp::MapShapes(made, mapped);
  for (int at = 1; at <= mapped.Extent(); ++at) mapped.FindKey(at).TShape()->Checked(false);
  return made;
}

// json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False), ASCII as json.dumps writes it by default:
// document.material_key, a material's content key.
void sorted_ascii(const Value& value, std::string& out) {
  switch (value.kind) {
    case Value::NUL: out += "null"; return;
    case Value::BOOL: out += value.flag ? "true" : "false"; return;
    case Value::INT: out += value.text; return;
    case Value::REAL: {
      if (!std::isfinite(value.real)) throw std::runtime_error("a material holds a number that is not finite");
      append_double(out, value.real);
      return;
    }
    case Value::STRING: {
      out += '"';
      const std::string& s = value.text;
      for (size_t i = 0; i < s.size();) {
        unsigned char c = (unsigned char)s[i];
        uint32_t code = c;
        size_t length = 1;
        if (c >= 0xF0 && i + 3 < s.size()) {
          code = ((c & 7u) << 18) | ((s[i + 1] & 63u) << 12) | ((s[i + 2] & 63u) << 6) | (s[i + 3] & 63u), length = 4;
        } else if (c >= 0xE0 && i + 2 < s.size()) {
          code = ((c & 15u) << 12) | ((s[i + 1] & 63u) << 6) | (s[i + 2] & 63u), length = 3;
        } else if (c >= 0xC0 && i + 1 < s.size()) {
          code = ((c & 31u) << 6) | (s[i + 1] & 63u), length = 2;
        }
        i += length;
        char escaped[16];
        switch (code) {
          case '"': out += "\\\""; continue;
          case '\\': out += "\\\\"; continue;
          case '\n': out += "\\n"; continue;
          case '\r': out += "\\r"; continue;
          case '\t': out += "\\t"; continue;
          case '\b': out += "\\b"; continue;
          case '\f': out += "\\f"; continue;
          default: break;
        }
        if (code < 0x20 || code > 0x7e) {
          if (code >= 0x10000) {
            uint32_t v = code - 0x10000;
            std::snprintf(escaped, sizeof escaped, "\\u%04x\\u%04x", 0xD800 + (v >> 10), 0xDC00 + (v & 0x3FF));
          } else {
            std::snprintf(escaped, sizeof escaped, "\\u%04x", code);
          }
          out += escaped;
        } else {
          out += (char)code;
        }
      }
      out += '"';
      return;
    }
    case Value::LIST:
      out += '[';
      for (size_t i = 0; i < value.items.size(); ++i) {
        if (i) out += ',';
        sorted_ascii(value.items[i], out);
      }
      out += ']';
      return;
    case Value::OBJECT: {
      std::vector<const std::pair<std::string, Value>*> keys;
      for (const auto& entry : value.keys) keys.push_back(&entry);
      // Python sorts str keys by code point: UTF-8's bytes sort the same.
      std::stable_sort(keys.begin(), keys.end(), [](auto* a, auto* b) { return a->first < b->first; });
      out += '{';
      for (size_t i = 0; i < keys.size(); ++i) {
        if (i) out += ',';
        Value key;
        key.kind = Value::STRING;
        key.text = keys[i]->first;
        sorted_ascii(key, out);
        out += ':';
        sorted_ascii(keys[i]->second, out);
      }
      out += '}';
      return;
    }
  }
}

std::string material_key(const Value& material) {
  std::string out;
  sorted_ascii(material, out);
  return out;
}

const Value* field(const Value& record, const char* group, const char* name) {
  const Value* held = record.get(group);
  return held && held->kind == Value::OBJECT ? held->get(name) : nullptr;
}

std::string material_name(const Value& record) {
  const Value* name = field(record, "material", "name");
  return name && name->kind == Value::STRING ? name->text : std::string();
}

// A number of a material's PBR values (PbrProperties.values), else `otherwise`.
double pbr_value(const Value& record, const char* name, double otherwise) {
  const Value* values = field(record, "pbr", "values");
  const Value* found = values && values->kind == Value::OBJECT ? values->get(name) : nullptr;
  return found && found->is_number() ? found->number() : otherwise;
}

Quantity_ColorRGBA quantity(const Rgba& rgba) {
  // Linear RGB, as build123d's Color holds it.
  return Quantity_ColorRGBA(Quantity_Color(rgba[0], rgba[1], rgba[2], Quantity_TOC_RGB), (float)rgba[3]);
}

void name(const TDF_Label& label, const std::string& text) {
  TDataStd_Name::Set(label, TCollection_ExtendedString(text.c_str(), true));
}

// document._Materials: each material written once, an XCAFDoc_Material (its name, density in g/cm^3 and the record
// beside it) and an XCAFDoc_VisMaterial per material and base colour.
struct Materials {
  occ::handle<XCAFDoc_MaterialTool> physical;
  occ::handle<XCAFDoc_VisMaterialTool> visual;
  std::map<std::string, TDF_Label> physical_labels;
  std::map<std::pair<std::string, Rgba>, TDF_Label> visual_labels;

  void set(const TDF_Label& label, const Value& material, const Rgba& rgba) {
    const std::string key = material_key(material);
    physical->SetMaterial(label, physical_label(key, material));
    visual->SetShapeMaterial(label, visual_label(key, material, rgba));
  }

  TDF_Label physical_label(const std::string& key, const Value& material) {
    auto found = physical_labels.find(key);
    if (found != physical_labels.end()) return found->second;
    const Value* density = field(material, "material", "density");
    const double grams = density && density->is_number() ? density->number() : 0.0;
    TDF_Label made = physical->AddMaterial(new TCollection_HAsciiString(material_name(material).c_str()),
                                           new TCollection_HAsciiString(""), grams / 1000.0,
                                           new TCollection_HAsciiString("density"),
                                           new TCollection_HAsciiString("MASS_DENSITY_MEASURE"));
    // document._write_extra: the whole record, which XCAF's subset has no place for.
    TDataStd_NamedData::Set(made)->SetString(TCollection_ExtendedString("bd_materials"),
                                             TCollection_ExtendedString(key.c_str(), true));
    return physical_labels[key] = made;
  }

  TDF_Label visual_label(const std::string& key, const Value& material, const Rgba& rgba) {
    auto found = visual_labels.find({key, rgba});
    if (found != visual_labels.end()) return found->second;
    occ::handle<XCAFDoc_VisMaterial> made = new XCAFDoc_VisMaterial();
    XCAFDoc_VisMaterialCommon common;
    const Value* values = field(material, "pbr", "values");
    const Value* emissive = values && values->kind == Value::OBJECT ? values->get("emissive") : nullptr;
    double glow[3] = {0, 0, 0};
    if (emissive && emissive->kind == Value::LIST && emissive->items.size() == 3)
      for (int i = 0; i < 3; ++i) glow[i] = emissive->items[i].number();
    common.EmissiveColor = Quantity_Color(glow[0], glow[1], glow[2], Quantity_TOC_RGB);
    made->SetCommonMaterial(common);
    XCAFDoc_VisMaterialPBR pbr = made->ConvertToPbrMaterial();
    pbr.BaseColor = quantity(rgba);
    pbr.Metallic = (float)pbr_value(material, "metalness", 0.0);
    pbr.Roughness = (float)pbr_value(material, "roughness", 0.5);
    pbr.RefractionIndex = (float)pbr_value(material, "ior", 1.5);
    pbr.IsDefined = true;
    made->SetPbrMaterial(pbr);
    made->UnsetCommonMaterial();
    made->SetAlphaMode(rgba[3] < 1.0 ? Graphic3d_AlphaMode_Blend : Graphic3d_AlphaMode_Opaque, 0.5f);
    return visual_labels[{key, rgba}] = visual->AddMaterial(made, TCollection_AsciiString(material_name(material).c_str()));
  }
};

// export/tree.py's prototypes: a part (an index into the document's) or an assembly (a tree node and its occurrence).
struct Prototype {
  int part = -1;           // the document's part, for a part
  TopoDS_Shape shape;      // made direct
  std::string key;         // document.geometry_key of it
  const Value* node = nullptr;  // an assembly's tree node
  std::string name;
  struct Component {
    int prototype;  // an index into the order
    gp_Trsf placed;
    std::string name;
    std::optional<Rgba> color;  // the component's own, where it is not its part's
  };
  std::vector<Component> components;
};

gp_Trsf trsf_of(const double* m) {
  // A component's placement, always a location of its own (export/tree.py's _located): rows of the 4x4 matrix.
  gp_Trsf trsf;
  trsf.SetValues(m[0], m[4], m[8], m[12], m[1], m[5], m[9], m[13], m[2], m[6], m[10], m[14]);
  return trsf;
}

class Tree {
 public:
  explicit Tree(Document& doc) : doc_(doc) {}

  std::vector<Prototype> order;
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
    Prototype::Component component = leaf(tree, instance.matrix);
    if (identity && !instance.color) {
      root = component.prototype;
      return;
    }
    Prototype made;
    made.node = &tree;
    made.name = text_of(tree, "name");
    made.components.push_back(component);
    order.push_back(std::move(made));
    root = (int)order.size() - 1;
  }

 private:
  Document& doc_;
  std::map<int, int> parts_;  // the document's part to its place in the order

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
    Prototype made;
    made.part = index;
    made.name = given.name;
    made.shape = direct(given.geometry->shape);
    // document.geometry_key: the digest of the shape written and read once, as a build's part is keyed.
    const std::string bytes = shape_bytes(read_shape(write_shape(made.shape)));
    made.key = blake2b_hex(bytes.data(), bytes.size());
    order.push_back(std::move(made));
    return parts_[index] = (int)order.size() - 1;
  }

  Prototype::Component leaf(const Value& node, const double* placed) {
    const Instance& instance = doc_.instances.at(index_of(node, "instance"));
    Prototype::Component component{part(index_of(node, "prototype")), trsf_of(placed), text_of(node, "name"),
                                   std::nullopt};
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
    Prototype made;
    made.node = &node;
    made.name = text_of(node, "name");
    const Value* children = node.get("children");
    for (size_t at = 0; at < children->items.size(); ++at) {
      const Value& child = children->items[at];
      Occurrence below = occurrence;
      below.push_back((int)at);
      const double* placed = local(below, child);
      if (child.get("children")) {
        int inner = assembly(child, below);
        made.components.push_back({inner, trsf_of(placed), text_of(child, "name"), std::nullopt});
      } else {
        made.components.push_back(leaf(child, placed));
      }
    }
    order.push_back(std::move(made));
    return (int)order.size() - 1;
  }

  static constexpr double IDENTITY[16] = {1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1};
};

// document._convert: the XCAF document of the tree, its labels in a conversion's order.
occ::handle<TDocStd_Document> convert(Document& doc, Tree& tree, const std::string& release) {
  occ::handle<TDocStd_Document> xdoc = new TDocStd_Document(TCollection_ExtendedString("BinXCAF"));
  XCAFDoc_DocumentTool::SetLengthUnit(xdoc, 1.0, UnitsMethods_LengthUnit_Millimeter);
  occ::handle<XCAFDoc_ShapeTool> shapes = XCAFDoc_DocumentTool::ShapeTool(xdoc->Main());
  occ::handle<XCAFDoc_ColorTool> colors = XCAFDoc_DocumentTool::ColorTool(xdoc->Main());
  Materials materials{XCAFDoc_DocumentTool::MaterialTool(xdoc->Main()), XCAFDoc_DocumentTool::VisMaterialTool(xdoc->Main()),
                      {}, {}};
  const std::string writer = std::string("cadgen.engine ") + WRITTEN_FORMAT + " (cadgen " + release + ")";
  TDataStd_AsciiString::Set(xdoc->Main(), Standard_GUID(WRITER), TCollection_AsciiString(writer.c_str()));

  std::set<const TopoDS_TShape*> labelled;  // the TShapes an earlier part's label holds
  std::vector<TDF_Label> labels;
  for (Prototype& prototype : tree.order) {
    if (prototype.part < 0) {
      TDF_Label label = shapes->NewShape();
      name(label, prototype.name);
      for (const Prototype::Component& component : prototype.components) {
        TDF_Label placed = shapes->AddComponent(label, labels.at(component.prototype), TopLoc_Location(component.placed));
        name(placed, component.name);
        if (component.color) colors->SetColor(placed, quantity(*component.color), XCAFDoc_ColorSurf);
      }
      labels.push_back(label);
      continue;
    }
    const Part& given = *doc.parts.at(prototype.part);
    const bool shared = !labelled.insert(prototype.shape.TShape().get()).second;
    const TopoDS_Shape shape = shared ? apart(prototype.shape) : prototype.shape;
    TDF_Label label = shapes->AddShape(shape, false, false);
    name(label, prototype.name);
    if (given.color) colors->SetColor(label, quantity(*given.color), XCAFDoc_ColorSurf);
    if (given.material) materials.set(label, *given.material, given.color ? *given.color : DEFAULT_COLOR);
    if (!prototype.key.empty())
      TDataStd_AsciiString::Set(label, Standard_GUID(KEY), TCollection_AsciiString(prototype.key.c_str()));
    ShapeMap faces;
    TopExp::MapShapes(shape, TopAbs_FACE, faces);
    for (int ordinal = 1; ordinal <= faces.Extent(); ++ordinal) {
      auto text = given.face_names.find(ordinal);
      auto rgba = given.face_colors.find(ordinal);
      auto material = given.face_materials.find(ordinal);
      if (text == given.face_names.end() && rgba == given.face_colors.end() && material == given.face_materials.end())
        continue;
      TDF_Label sub;
      if (!shapes->AddSubShape(label, faces.FindKey(ordinal), sub) && sub.IsNull()) continue;
      if (text != given.face_names.end()) name(sub, text->second);
      if (rgba != given.face_colors.end()) colors->SetColor(sub, quantity(rgba->second), XCAFDoc_ColorSurf);
      if (material != given.face_materials.end())
        materials.set(sub, material->second, rgba != given.face_colors.end() ? rgba->second : DEFAULT_COLOR);
    }
    for (auto [named, kind] : {std::pair<const std::map<int, std::string>*, TopAbs_ShapeEnum>{&given.edge_names, TopAbs_EDGE},
                               {&given.vertex_names, TopAbs_VERTEX}}) {
      if (named->empty()) continue;
      ShapeMap elements;
      TopExp::MapShapes(shape, kind, elements);
      for (const auto& [ordinal, text] : *named) {
        if (ordinal < 1 || ordinal > elements.Extent()) continue;
        TDF_Label sub;
        if (shapes->AddSubShape(label, elements.FindKey(ordinal), sub) || !sub.IsNull()) name(sub, text);
      }
    }
    labels.push_back(label);
  }
  shapes->UpdateAssemblies();
  return xdoc;
}

}  // namespace

std::string xbf_bytes(Document& doc, const std::string& given_release) {
  if (doc.loose || doc.xcaf.IsNull()) throw std::runtime_error("the document holds nothing to write as an .xbf");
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
  occ::handle<TDocStd_Document> xdoc = convert(doc, tree, release);
  std::vector<TopoDS_Shape> shapes;
  for (const Prototype& prototype : tree.order)
    if (prototype.part >= 0) shapes.push_back(prototype.shape);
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

}  // namespace cad
