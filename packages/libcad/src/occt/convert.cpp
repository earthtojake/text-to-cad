// convert.cpp: a document made of prototypes, as cad's engine converts a build's tree (document._convert,
// document._Converter, document._Materials): the XCAF document an .xbf is saved from (xbf.cpp).
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <set>
#include <stdexcept>
#include <tuple>

#include <BRepBuilderAPI_Copy.hxx>
#include <Graphic3d_AlphaMode.hxx>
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
#include <TDataStd_TreeNode.hxx>
#include <TDF_ChildIterator.hxx>
#include <TDF_TagSource.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp.hxx>
#include <UnitsMethods_LengthUnit.hxx>
#include <XCAFDoc.hxx>
#include <XCAFDoc_ColorTool.hxx>
#include <XCAFDoc_ColorType.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_MaterialTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <XCAFDoc_VisMaterial.hxx>
#include <XCAFDoc_VisMaterialCommon.hxx>
#include <XCAFDoc_VisMaterialPBR.hxx>
#include <XCAFDoc_VisMaterialTool.hxx>

#include "convert.hpp"

namespace cad {

Unchecked::Unchecked(const std::vector<TopoDS_Shape>& shapes) {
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

Unchecked::~Unchecked() {
  for (const auto& t : cleared_) t->Checked(true);
  for (const auto& t : held_) t->Free(false);
}

TopoDS_Shape direct(const TopoDS_Shape& shape) {
  Unchecked flags({shape});
  TopoDS_Shape found = ShapeCustom::DirectFaces(shape);
  return found.IsNull() ? shape : found;
}

namespace {

// The records a conversion writes: document.KEY_GUID, DECLARATIONS_GUID and PROVENANCE_GUID on a part's label;
// WRITER_GUID, CLOSURE_GUID, ANIMATIONS_GUID and PARAMETERS_GUID on the main label.
const char* KEY = "c8f2d4a6-1b3e-4f5a-9c7d-2e8b6a4f0d13";
const char* DECLARATIONS = "8d3b6f2a-4c71-4e9b-a5d8-1f0c7e2b9a64";
const char* PROVENANCE = "0e4b9a7c-6d21-4f83-b5c0-93a1d8e2f647";
const char* WRITER = "c49e4620-5730-422f-808f-c1e84d7bd163";
const char* CLOSURE = "2f6c9d1e-8a43-4b7e-b5d0-7e1a3c9f4b62";
const char* ANIMATIONS = "196117b9-7763-467d-8c37-7f838602e8a5";
const char* PARAMETERS = "5b0e7c93-2f4d-4a68-9d31-c6a8e04f7b25";

void record(const TDF_Label& label, const char* guid, const std::string& text) {
  TDataStd_AsciiString::Set(label, Standard_GUID(guid), TCollection_AsciiString(text.c_str()));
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

}  // namespace

std::string material_key(const Value& material) {
  std::string out;
  sorted_ascii(material, out);
  return out;
}

int Conversion::material(const Value& record) {
  std::string key = material_key(record);
  for (size_t at = 0; at < materials.size(); ++at)
    if (materials[at].key == key) return (int)at;
  materials.push_back({std::move(key), record});
  return (int)materials.size() - 1;
}

namespace {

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

  void set(const TDF_Label& label, const Conversion::Material& material, const Rgba& rgba) {
    physical->SetMaterial(label, physical_label(material.key, material.record));
    visual->SetShapeMaterial(label, visual_label(material.key, material.record, rgba));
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

}  // namespace

namespace {

bool same(const Conversion::Component& a, const Conversion::Component& b) {
  // A placement by its datums and powers: the kept conversion's datums are the next one's where their numbers are
  // (Conversion::datums), so one placement is the same location in both.
  return a.prototype == b.prototype && a.placed.IsEqual(b.placed) && a.name == b.name && a.color == b.color;
}

// Whether a prototype converts to what another converted to, its shape aside (the caller's).
bool same(const Conversion::Prototype& a, const Conversion::Prototype& b) {
  if (a.part != b.part || a.name != b.name || a.key != b.key || a.color != b.color || a.material != b.material ||
      a.declarations != b.declarations || a.provenance != b.provenance || a.face_names != b.face_names ||
      a.edge_names != b.edge_names || a.vertex_names != b.vertex_names || a.face_colors != b.face_colors ||
      a.face_materials != b.face_materials || a.components.size() != b.components.size())
    return false;
  for (size_t at = 0; at < a.components.size(); ++at)
    if (!same(a.components[at], b.components[at])) return false;
  return true;
}

// The colours, materials and looks a conversion makes, each at its first use, in the order it makes them
// (document._tables): a patch keeps the labels the kept document made of them, so it patches only where they agree.
struct Tables {
  std::vector<Rgba> colours;
  std::vector<std::string> physical;
  std::vector<std::pair<std::string, Rgba>> visual;

  explicit Tables(const Conversion& conversion) {
    auto colour = [&](const Rgba& rgba) {
      if (std::find(colours.begin(), colours.end(), rgba) == colours.end()) colours.push_back(rgba);
    };
    auto material = [&](int at, const Rgba& rgba) {
      const std::string& key = conversion.materials.at(at).key;
      if (std::find(physical.begin(), physical.end(), key) == physical.end()) physical.push_back(key);
      if (std::find(visual.begin(), visual.end(), std::make_pair(key, rgba)) == visual.end()) visual.emplace_back(key, rgba);
    };
    for (const Conversion::Prototype& prototype : conversion.order) {
      for (const Conversion::Component& component : prototype.components)
        if (component.color) colour(*component.color);
      if (!prototype.part) continue;
      if (prototype.color) colour(*prototype.color);
      if (prototype.material >= 0) material(prototype.material, prototype.color ? *prototype.color : DEFAULT_COLOR);
      // The faces a conversion labels, by ordinal: those named, coloured or given a material.
      std::set<int> ordinals;
      for (const auto& entry : prototype.face_names) ordinals.insert(entry.first);
      for (const auto& entry : prototype.face_colors) ordinals.insert(entry.first);
      for (const auto& entry : prototype.face_materials) ordinals.insert(entry.first);
      for (int ordinal : ordinals) {
        auto rgba = prototype.face_colors.find(ordinal);
        if (rgba != prototype.face_colors.end()) colour(rgba->second);
        auto found = prototype.face_materials.find(ordinal);
        if (found != prototype.face_materials.end())
          material(found->second, rgba != prototype.face_colors.end() ? rgba->second : DEFAULT_COLOR);
      }
    }
  }
  bool operator==(const Tables& other) const {
    return colours == other.colours && physical == other.physical && visual == other.visual;
  }
};

// A label's place in its document: its entry's tags.
std::vector<int> place(const TDF_Label& label) {
  std::vector<int> tags;
  for (TDF_Label at = label; !at.IsNull() && !at.IsRoot(); at = at.Father()) tags.push_back(at.Tag());
  std::reverse(tags.begin(), tags.end());
  return tags;
}

// document._reorder: the references of tree `guid` to `label` in the order a whole conversion leaves them, by their
// labels' places, `descending` where the kernel puts each new one first.
void reorder(const TDF_Label& label, const Standard_GUID& guid, bool descending) {
  occ::handle<TDataStd_TreeNode> father;
  if (!label.FindAttribute(guid, father) || !father->HasFirst()) return;
  std::vector<std::pair<std::vector<int>, occ::handle<TDataStd_TreeNode>>> children;
  for (occ::handle<TDataStd_TreeNode> child = father->First(); !child.IsNull(); child = child->Next())
    children.emplace_back(place(child->Label()), child);
  if (children.size() < 2) return;
  std::stable_sort(children.begin(), children.end(), [&](const auto& a, const auto& b) {
    return descending ? b.first < a.first : a.first < b.first;
  });
  for (auto& [where, child] : children) {
    child->Remove();
    father->Append(child);
  }
}

}  // namespace

// What a conversion's document is made of and holds, kept to be patched to the next conversion (KeptConversion).
struct KeptConversion::State {
  Conversion conversion;
  occ::handle<TDocStd_Document> xdoc;
  occ::handle<XCAFDoc_ShapeTool> shapes;
  occ::handle<XCAFDoc_ColorTool> colors;
  Materials materials;
  std::vector<TDF_Label> labels;
  std::vector<bool> apart;  // whether each part's label holds its own topology over its shape's geometry
  Tables tables;

  explicit State(Conversion made)
      : conversion(std::move(made)),
        xdoc(new TDocStd_Document(TCollection_ExtendedString("BinXCAF"))),
        materials{}, tables(conversion) {
    XCAFDoc_DocumentTool::SetLengthUnit(xdoc, 1.0, UnitsMethods_LengthUnit_Millimeter);
    shapes = XCAFDoc_DocumentTool::ShapeTool(xdoc->Main());
    colors = XCAFDoc_DocumentTool::ColorTool(xdoc->Main());
    materials = Materials{XCAFDoc_DocumentTool::MaterialTool(xdoc->Main()),
                          XCAFDoc_DocumentTool::VisMaterialTool(xdoc->Main()), {}, {}};
    record(xdoc->Main(), WRITER, conversion.writer);
    if (conversion.closure) record(xdoc->Main(), CLOSURE, *conversion.closure);
    if (conversion.animations) record(xdoc->Main(), ANIMATIONS, *conversion.animations);
    if (conversion.parameters) record(xdoc->Main(), PARAMETERS, *conversion.parameters);
    apart = sharing(conversion);
    labels.reserve(conversion.order.size());
    for (size_t at = 0; at < conversion.order.size(); ++at) labels.push_back(make(at));
    shapes->UpdateAssemblies();
  }

  // Which parts hold a shape an earlier part's label holds: each of those is added as its own topology.
  static std::vector<bool> sharing(const Conversion& conversion) {
    std::set<const TopoDS_TShape*> labelled;
    std::vector<bool> found;
    for (const Conversion::Prototype& prototype : conversion.order)
      found.push_back(prototype.part && !labelled.insert(prototype.shape.TShape().get()).second);
    return found;
  }

  // Prototype `at`'s label, made at the shape tool's next tag.
  TDF_Label make(size_t at) {
    const Conversion::Prototype& prototype = conversion.order[at];
    if (!prototype.part) {
      TDF_Label label = shapes->NewShape();
      name(label, prototype.name);
      for (const Conversion::Component& component : prototype.components) {
        TDF_Label placed = shapes->AddComponent(label, labels.at(component.prototype), component.placed);
        name(placed, component.name);
        if (component.color) colors->SetColor(placed, quantity(*component.color), XCAFDoc_ColorSurf);
      }
      return label;
    }
    const TopoDS_Shape shape = apart[at] ? cad::apart(prototype.shape) : prototype.shape;
    TDF_Label label = shapes->AddShape(shape, false, false);
    name(label, prototype.name);
    if (prototype.color) colors->SetColor(label, quantity(*prototype.color), XCAFDoc_ColorSurf);
    if (prototype.material >= 0)
      materials.set(label, conversion.materials.at(prototype.material), prototype.color ? *prototype.color : DEFAULT_COLOR);
    if (!prototype.key.empty()) record(label, KEY, prototype.key);
    if (!prototype.declarations.empty()) record(label, DECLARATIONS, prototype.declarations);
    if (!prototype.provenance.empty()) record(label, PROVENANCE, prototype.provenance);
    ShapeMap faces;
    TopExp::MapShapes(shape, TopAbs_FACE, faces);
    for (int ordinal = 1; ordinal <= faces.Extent(); ++ordinal) {
      auto text = prototype.face_names.find(ordinal);
      auto rgba = prototype.face_colors.find(ordinal);
      auto material = prototype.face_materials.find(ordinal);
      if (text == prototype.face_names.end() && rgba == prototype.face_colors.end() &&
          material == prototype.face_materials.end())
        continue;
      TDF_Label sub;
      if (!shapes->AddSubShape(label, faces.FindKey(ordinal), sub) && sub.IsNull()) continue;
      if (text != prototype.face_names.end()) name(sub, text->second);
      if (rgba != prototype.face_colors.end()) colors->SetColor(sub, quantity(rgba->second), XCAFDoc_ColorSurf);
      if (material != prototype.face_materials.end())
        materials.set(sub, conversion.materials.at(material->second),
                      rgba != prototype.face_colors.end() ? rgba->second : DEFAULT_COLOR);
    }
    for (auto [named, kind] : {std::pair<const std::map<int, std::string>*, TopAbs_ShapeEnum>{&prototype.edge_names, TopAbs_EDGE},
                               {&prototype.vertex_names, TopAbs_VERTEX}}) {
      if (named->empty()) continue;
      ShapeMap elements;
      TopExp::MapShapes(shape, kind, elements);
      for (const auto& [ordinal, text] : *named) {
        if (ordinal < 1 || ordinal > elements.Extent()) continue;
        TDF_Label sub;
        if (shapes->AddSubShape(label, elements.FindKey(ordinal), sub) || !sub.IsNull()) name(sub, text);
      }
    }
    return label;
  }

  // document._patch: this document made the one a whole conversion makes of `next`, each prototype whose label holds
  // what that conversion would make of it untouched and every other one cleared and made again at its tag, then the
  // references a whole conversion orders by its labels' places put back in that order. False, the document
  // untouched, where only a whole conversion makes it: another number of prototypes, other colours, materials or
  // looks, or other records on the main label than its own.
  bool patch(Conversion& next, std::vector<size_t>& dirty) {
    if (next.order.size() != conversion.order.size() || next.materials.size() != conversion.materials.size() ||
        next.closure.has_value() != conversion.closure.has_value() ||
        next.animations.has_value() != conversion.animations.has_value() ||
        next.parameters.has_value() != conversion.parameters.has_value())
      return false;
    for (size_t at = 0; at < next.materials.size(); ++at)
      if (next.materials[at].key != conversion.materials[at].key) return false;
    Tables made(next);
    if (!(made == tables)) return false;
    const std::vector<bool> shared = sharing(next);
    // An assembly placing a prototype made again is made again: its components hold their prototypes' shapes.
    std::vector<bool> marked(next.order.size(), false);
    for (size_t at = 0; at < next.order.size(); ++at) {
      const Conversion::Prototype& now = next.order[at];
      bool again = !same(now, conversion.order[at]) || shared[at] != apart[at] ||
                   (now.part && !now.shape.IsSame(conversion.order[at].shape));
      for (const Conversion::Component& component : now.components) again = again || marked[component.prototype];
      if (again) marked[at] = true, dirty.push_back(at);
    }
    for (auto [guid, text, held] : {std::tuple<const char*, const std::optional<std::string>*, std::optional<std::string>*>{
                                        CLOSURE, &next.closure, &conversion.closure},
                                    {ANIMATIONS, &next.animations, &conversion.animations},
                                    {PARAMETERS, &next.parameters, &conversion.parameters}})
      if (*text && **text != **held) record(xdoc->Main(), guid, **text);
    if (next.writer != conversion.writer) record(xdoc->Main(), WRITER, next.writer);
    conversion = std::move(next);
    apart = shared;
    if (dirty.empty()) return true;
    for (size_t at : dirty) labels[at].ForgetAllAttributes(true);
    occ::handle<TDF_TagSource> tags = TDF_TagSource::Set(shapes->Label());
    for (size_t at : dirty) {
      // The tag before this prototype's: the shape tool makes its label at the next one.
      tags->Set((int)at);
      TDF_Label label = make(at);
      if (label != labels[at]) throw std::logic_error("a prototype made again landed at another tag than its own");
    }
    tags->Set((int)conversion.order.size());
    shapes->UpdateAssemblies();
    for (const TDF_Label& label : held(colors->Label())) reorder(label, XCAFDoc::ColorRefGUID(XCAFDoc_ColorSurf), true);
    for (const auto& [key, label] : materials.physical_labels) reorder(label, XCAFDoc::MaterialRefGUID(), false);
    for (const auto& [key, label] : materials.visual_labels) reorder(label, XCAFDoc::VisMaterialRefGUID(), true);
    for (size_t at = 0; at < labels.size(); ++at)
      if (!marked[at]) reorder(labels[at], XCAFDoc::ShapeRefGUID(), false);
    return true;
  }

  // The children of `label` that hold an attribute.
  static std::vector<TDF_Label> held(const TDF_Label& label) {
    std::vector<TDF_Label> found;
    for (TDF_ChildIterator child(label, false); child.More(); child.Next())
      if (child.Value().HasAttribute()) found.push_back(child.Value());
    return found;
  }
};

KeptConversion::KeptConversion() = default;
KeptConversion::~KeptConversion() = default;

const occ::handle<TDocStd_Document>& KeptConversion::make(Conversion conversion, std::vector<TDF_Label>& labels,
                                                          bool& again) {
  std::vector<size_t> dirty;
  again = true;
  if (state_ && state_->patch(conversion, dirty)) {
    again = !dirty.empty();
  } else {
    state_.reset();
    state_ = std::make_unique<State>(std::move(conversion));
  }
  labels = state_->labels;
  return state_->xdoc;
}

const Conversion& KeptConversion::conversion() const { return state_->conversion; }

occ::handle<TDocStd_Document> convert(const Conversion& conversion, std::vector<TDF_Label>* made_labels) {
  KeptConversion::State made(conversion);
  if (made_labels) *made_labels = made.labels;
  return made.xdoc;
}

}  // namespace cad
