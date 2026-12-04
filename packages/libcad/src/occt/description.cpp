// description.cpp: a document opened from a description and the parts given by the keys it names (cad_open_parts),
// with no file. The description is document.describe's (cad's engine): what a conversion of a build's tree reads
// (convert.hpp), each part's shape named by its geometry key and each placement by the datums it is made of. The
// document made is the one the engine's conversion makes, label for label, of shapes each read once (parts.cpp); it is
// read as an .xbf's is (read_document), so it answers what the .xbf the engine saves of the same tree answers.
//
// - A placement: the kernel writes a location as its datums, each once for the file, and a reader makes each datum
//   again from its twelve numbers (gp_Trsf::SetValues) and composes a location of them in their order, the next ones
//   times the first to its power. The same is done here of the description's datums, each one datum for the document.
// - A mechanism: written as the engine writes it (mechanism.cpp), of what the description says each of its labels
//   holds.
// - A part's shape: the one kept for its key. A document's shape tool gives one shape one label, so a second part of
//   the same key (parts of one geometry named or painted apart) holds the same shape made again: a topology of its own
//   over the same geometry, whose shape bytes are the first's, kept with the geometry for the next document.
//   Both are parts of the one geometry, and share its mesh and its facts.
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <list>
#include <map>
#include <memory>
#include <set>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>

#include <BRep_Builder.hxx>
#include <BRep_TFace.hxx>
#include <BRep_TVertex.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS_Iterator.hxx>
#include <TopoDS_TShape.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <gp_Trsf.hxx>

#include "../base/canonical.hpp"
#include "convert.hpp"
#include "core.hpp"

namespace cad {

namespace {

[[noreturn]] void refuse(const std::string& what) { throw std::invalid_argument("the description " + what); }

const Value& held(const Value& object, const char* name, Value::Kind kind, const char* what) {
  const Value* found = object.kind == Value::OBJECT ? object.get(name) : nullptr;
  if (!found || found->kind != kind) refuse(std::string("names no ") + what + " (\"" + name + "\")");
  return *found;
}

// A text, or none where the description says null (or nothing).
std::optional<std::string> text_of(const Value& object, const char* name) {
  const Value* found = object.get(name);
  if (!found || found->kind == Value::NUL) return std::nullopt;
  if (found->kind != Value::STRING) refuse(std::string("holds \"") + name + "\" that is no text");
  return found->text;
}

int whole(const Value& value, const char* what) {
  if (value.kind != Value::INT || value.text.size() > 9) refuse(std::string("holds ") + what + " that is no whole number");
  return std::atoi(value.text.c_str());
}

Rgba rgba_of(const Value& value) {
  if (value.kind != Value::LIST || value.items.size() != 4) refuse("holds a colour that is not four numbers");
  Rgba rgba;
  for (int at = 0; at < 4; ++at) {
    if (!value.items[at].is_number()) refuse("holds a colour that is not four numbers");
    rgba[at] = value.items[at].number();
  }
  return rgba;
}

std::optional<Rgba> color_of(const Value& object) {
  const Value* found = object.get("color");
  if (!found || found->kind == Value::NUL) return std::nullopt;
  return rgba_of(*found);
}

// Names by ordinal, from a list by ordinal less one: an element the list gives null has none.
std::map<int, std::string> names_of(const Value* list) {
  std::map<int, std::string> names;
  if (!list || list->kind == Value::NUL) return names;
  if (list->kind != Value::LIST) refuse("holds element names that are no list");
  for (size_t at = 0; at < list->items.size(); ++at) {
    const Value& name = list->items[at];
    if (name.kind == Value::NUL) continue;
    if (name.kind != Value::STRING) refuse("holds an element's name that is no text");
    names[(int)at + 1] = name.text;
  }
  return names;
}

// The shape's topology made again over the same geometry, shape for shape: every sub-shape in its place, at its
// location and orientation as they are (the same location objects), with its flags. A copy by the kernel's modifier
// (BRepBuilderAPI_Copy) moves a located sub-shape's points into place, which writes other bytes; this one writes the
// same.
class Again {
 public:
  TopoDS_Shape of(const TopoDS_Shape& shape) {
    TopoDS_Shape made = shape;
    made.TShape(copy(shape));
    for (const auto& [from, to] : flags_) {
      to->Free(from->Free());
      to->Modified(from->Modified());
      to->Checked(from->Checked());
      to->Orientable(from->Orientable());
      to->Closed(from->Closed());
      to->Infinite(from->Infinite());
      to->Convex(from->Convex());
      to->Locked(from->Locked());
    }
    return made;
  }

 private:
  std::map<const TopoDS_TShape*, occ::handle<TopoDS_TShape>> made_;
  std::vector<std::pair<occ::handle<TopoDS_TShape>, occ::handle<TopoDS_TShape>>> flags_;

  occ::handle<TopoDS_TShape> copy(const TopoDS_Shape& shape) {
    const occ::handle<TopoDS_TShape>& from = shape.TShape();
    auto found = made_.find(from.get());
    if (found != made_.end()) return found->second;
    occ::handle<TopoDS_TShape> to = from->EmptyCopy();
    // What an empty copy leaves behind: a vertex's places on curves and surfaces, a face's natural restriction.
    if (from->ShapeType() == TopAbs_VERTEX) {
      occ::handle<BRep_TVertex> source = occ::down_cast<BRep_TVertex>(from), target = occ::down_cast<BRep_TVertex>(to);
      if (!source.IsNull() && !target.IsNull())
        for (const auto& point : source->Points()) target->ChangePoints().Append(point);
    } else if (from->ShapeType() == TopAbs_FACE) {
      occ::handle<BRep_TFace> source = occ::down_cast<BRep_TFace>(from), target = occ::down_cast<BRep_TFace>(to);
      if (!source.IsNull() && !target.IsNull()) target->NaturalRestriction(source->NaturalRestriction());
    }
    TopoDS_Shape holder;
    holder.TShape(to);
    holder.Orientation(TopAbs_FORWARD);
    BRep_Builder builder;
    for (TopoDS_Iterator child(shape, false, false); child.More(); child.Next()) {
      TopoDS_Shape placed = child.Value();  // its location and orientation in its parent, kept
      placed.TShape(copy(child.Value()));
      builder.Add(holder, placed);
    }
    flags_.emplace_back(from, to);
    made_[from.get()] = to;
    return to;
  }
};

// The shapes a document being opened made again of the geometries it names more than once: kept with each geometry
// for the next document once this one has opened (Geometry::KEPT_AGAIN at most), and gone with a refused open.
using Fresh = std::vector<std::pair<std::shared_ptr<Geometry>, TopoDS_Shape>>;

// The shape a document's `nth` part of this geometry holds (0 the first): the one kept, then each made again, one
// kept from an earlier document where there is one. Made under no lock of the geometry's: its shape is read alone,
// which nothing writes, so an open never waits for a call that is in the geometry (a part being meshed).
TopoDS_Shape shape_of(const std::shared_ptr<Geometry>& geometry, size_t nth, Fresh& fresh) {
  if (!nth) return geometry->shape;
  {
    std::lock_guard<std::mutex> ours(geometry->copying);
    if (nth <= geometry->again.size()) return geometry->again[nth - 1];
  }
  TopoDS_Shape made = Again().of(geometry->shape);
  std::string written = shape_bytes(made);
  if (geometry->canonical) make_canonical(written);
  if (written != geometry->bytes)
    throw std::runtime_error("a part's shape made again for a second part of its geometry is not written as the first is");
  fresh.emplace_back(geometry, made);
  return made;
}

void keep(Fresh& fresh) {
  for (auto& [geometry, made] : fresh) {
    std::lock_guard<std::mutex> ours(geometry->copying);
    if (geometry->again.size() < Geometry::KEPT_AGAIN) geometry->again.push_back(made);
  }
  fresh.clear();
}

// A model's document kept from one file saved of its description to the next (xbf_of_parts), by the stem its
// description names: the conversion's document patched to the next description (KeptConversion), the datums its
// placements are made of, and the mechanism it holds. A description's datum whose numbers a kept one has is that
// datum, so a placement the next description makes again is the location the document holds.
struct Kept {
  KeptConversion conversion;
  // Each datum by its numbers (and the rule they are read by), in the order a description holds those numbers.
  std::map<std::string, std::vector<TopLoc_Location>> datums;
  std::optional<std::string> mechanism;  // its text (material_key's), and the root it is of
};

// The models whose documents are kept, the one saved last first: at most KEPT_MODELS, the one saved longest ago
// let go past them.
constexpr size_t KEPT_MODELS = 8;
std::list<std::pair<std::string, Kept>> kept_models;

// What a description makes, before a document is read of it or a file saved of it: the XCAF document its conversion
// makes, with its mechanism, each prototype's label, how its parts are read, and the shapes it made again. With
// `kept`, the document is the kept one patched (Kept), and the conversion the kept one's.
struct Made {
  Conversion conversion;
  occ::handle<TDocStd_Document> xdoc;
  std::vector<TDF_Label> labels;
  Reading reading;
  Fresh fresh;
  bool canonical = false;
  std::string stem;
  bool keeping = false;  // the model's document kept (kept_models), by its stem
  Kept* kept = nullptr;
  size_t remade = 0;  // the prototypes whose labels were made: every one but where a kept document was patched
  const Conversion& made() const { return kept ? kept->conversion.conversion() : conversion; }
};

// The model of this stem's kept document, made the first of them; one past KEPT_MODELS lets go of the one saved
// longest ago.
Kept& kept_for(const std::string& stem) {
  auto found = std::find_if(kept_models.begin(), kept_models.end(), [&](const auto& model) { return model.first == stem; });
  if (found != kept_models.end()) {
    kept_models.splice(kept_models.begin(), kept_models, found);
  } else {
    kept_models.emplace_front(std::piecewise_construct, std::forward_as_tuple(stem), std::forward_as_tuple());
    while (kept_models.size() > KEPT_MODELS) kept_models.pop_back();
  }
  return kept_models.front().second;
}

void make(const char* description, size_t size, Made& made) {
  if (!description || !size) throw std::invalid_argument("no description");
  Value said;
  try {
    said = Value::parse(std::string(description, size));
  } catch (const std::exception&) {
    refuse("is no JSON");
  }
  if (said.kind != Value::OBJECT) refuse("is no JSON object");
  const Value* version = said.get("description");
  if (!version || version->kind != Value::INT || version->text != "1")
    refuse("is of another version than this library reads (\"description\": 1)");
  const std::optional<std::string> stem = text_of(said, "stem");
  made.stem = stem ? *stem : std::string();
  if (made.keeping) made.kept = &kept_for(made.stem);

  Conversion& conversion = made.conversion;
  conversion.writer = held(said, "writer", Value::STRING, "writer record").text;
  // The rule its parts' keys follow is the one its writer record says, as a file's is: the document saved of it
  // carries that record and claims those keys.
  const bool canonical = made.canonical = canonical_writer(conversion.writer);
  conversion.closure = text_of(said, "closure");
  conversion.animations = text_of(said, "animations");
  conversion.parameters = text_of(said, "parameters");
  for (const Value& material : held(said, "materials", Value::LIST, "materials").items) {
    if (material.kind != Value::STRING) refuse("holds a material that is no text");
    Value record;
    try {
      record = Value::parse(material.text);
    } catch (const std::exception&) {
      refuse("holds a material that is no JSON");
    }
    conversion.materials.push_back({material.text, std::move(record)});
  }
  auto material_of = [&](const Value* value) {
    if (!value || value->kind == Value::NUL) return -1;
    const int index = whole(*value, "a material");
    if (index < 0 || index >= (int)conversion.materials.size()) refuse("names a material it does not hold");
    return index;
  };

  // Each datum once, made as a reader makes it of the twelve numbers its file holds; the kept document's own where it
  // holds one of these numbers.
  std::vector<TopLoc_Location> datums;
  std::map<std::string, std::vector<TopLoc_Location>> numbered;
  for (const Value& datum : held(said, "datums", Value::LIST, "datums").items) {
    if (datum.kind != Value::LIST || datum.items.size() != 12) refuse("holds a datum that is not twelve numbers");
    double v[12];
    for (int at = 0; at < 12; ++at) {
      if (!datum.items[at].is_number() || !std::isfinite(datum.items[at].number()))
        refuse("holds a datum that is not twelve numbers");
      v[at] = datum.items[at].number();
    }
    std::string numbers(canonical ? "c" : "r");
    numbers.append(reinterpret_cast<const char*>(v), sizeof v);
    std::vector<TopLoc_Location>& alike = numbered[numbers];
    if (made.kept) {
      auto found = made.kept->datums.find(numbers);
      if (found != made.kept->datums.end() && alike.size() < found->second.size()) {
        alike.push_back(found->second[alike.size()]);
        datums.push_back(alike.back());
        continue;
      }
    }
    gp_Trsf trsf;
    trsf.SetValues(v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], v[8], v[9], v[10], v[11]);
    // The canonical rule: the canonical placement of what a reader makes of the numbers, as a file's datum becomes.
    alike.push_back(TopLoc_Location(canonical ? canonical_placement(trsf) : trsf));
    datums.push_back(alike.back());
  }

  Reading& reading = made.reading;
  std::map<std::string, size_t> named;  // how many parts so far name each key
  Fresh& fresh = made.fresh;
  std::vector<std::string> lacking;     // in the order named, each once
  std::set<std::string> lacked;
  // How deep each prototype's tree is and how many occurrences it holds, itself among them, as a document's walk
  // counts them (read_document): a description past either bound is refused here, in the walk's words, before the
  // document is made, since the kernel updates an assembly's shape level within level, with no bound of its own.
  std::vector<int> depths, occurrences;
  const Value& order = held(said, "order", Value::LIST, "prototypes");
  for (const Value& entry : order.items) {
    if (entry.kind != Value::OBJECT) refuse("holds a prototype that is no object");
    Conversion::Prototype prototype;
    if (const Value* key = entry.get("part")) {
      if (key->kind != Value::STRING) refuse("names a part by what is no key");
      prototype.part = true;
      prototype.name = held(entry, "name", Value::STRING, "part's name").text;
      if (auto claim = text_of(entry, "key")) prototype.key = *claim;
      prototype.color = color_of(entry);
      prototype.material = material_of(entry.get("material"));
      if (auto declared = text_of(entry, "declarations")) prototype.declarations = *declared;
      if (auto made = text_of(entry, "provenance")) prototype.provenance = *made;
      if (const Value* faces = entry.get("faces"); faces && faces->kind == Value::OBJECT) {
        prototype.face_names = names_of(faces->get("names"));
        if (const Value* colors = faces->get("colors"); colors && colors->kind == Value::LIST)
          for (const Value& row : colors->items) {
            if (row.kind != Value::LIST || row.items.size() != 2) refuse("holds a face's colour that is no ordinal and colour");
            prototype.face_colors[whole(row.items[0], "a face's ordinal")] = rgba_of(row.items[1]);
          }
        if (const Value* materials = faces->get("materials"); materials && materials->kind == Value::LIST)
          for (const Value& row : materials->items) {
            if (row.kind != Value::LIST || row.items.size() != 2) refuse("holds a face's material that is no ordinal and material");
            const int material = material_of(&row.items[1]);
            if (material >= 0) prototype.face_materials[whole(row.items[0], "a face's ordinal")] = material;
          }
      }
      prototype.edge_names = names_of(entry.get("edges"));
      prototype.vertex_names = names_of(entry.get("vertices"));
      std::shared_ptr<Geometry> geometry = given_part(key->text, canonical);
      if (!geometry) {
        if (lacked.insert(key->text).second) lacking.push_back(key->text);
      } else if (lacking.empty()) {
        prototype.shape = shape_of(geometry, named[key->text]++, fresh);
        reading.pooled[prototype.shape.TShape().get()] = geometry;
      }
      depths.push_back(0);
      occurrences.push_back(1);
    } else {
      int depth = 0, count = 1;
      prototype.name = held(entry, "assembly", Value::STRING, "part or assembly").text;
      for (const Value& placed : held(entry, "components", Value::LIST, "assembly's components").items) {
        if (placed.kind != Value::OBJECT) refuse("holds a component that is no object");
        Conversion::Component component;
        component.prototype = whole(held(placed, "of", Value::INT, "component's prototype"), "a component's prototype");
        if (component.prototype < 0 || component.prototype >= (int)conversion.order.size())
          refuse("places a prototype before it holds it");
        component.name = held(placed, "name", Value::STRING, "component's name").text;
        component.color = color_of(placed);
        // The location of the chain: the next ones times the first datum to its power, as a reader composes it.
        const Value& chain = held(placed, "at", Value::LIST, "component's placement");
        for (size_t at = chain.items.size(); at-- > 0;) {
          const Value& link = chain.items[at];
          if (link.kind != Value::LIST || link.items.size() != 2) refuse("holds a placement that is no datums and powers");
          const int datum = whole(link.items[0], "a datum"), power = whole(link.items[1], "a datum's power");
          if (datum < 0 || datum >= (int)datums.size()) refuse("places by a datum it does not hold");
          component.placed = component.placed * datums[datum].Powered(power);
        }
        depth = std::max(depth, depths[component.prototype] + 1);
        count = std::min(count + occurrences[component.prototype], MAX_OCCURRENCES + 1);
        prototype.components.push_back(std::move(component));
      }
      if (count > MAX_OCCURRENCES) throw std::runtime_error("the assembly names too many occurrences");
      if (depth > MAX_ASSEMBLY_DEPTH) throw std::runtime_error("the assembly is too deep");
      depths.push_back(depth);
      occurrences.push_back(count);
    }
    conversion.order.push_back(std::move(prototype));
  }
  if (!lacking.empty()) {
    // The keys said, the first few: the host gives those (cad_parts_lacking lists them all).
    std::string keys;
    for (size_t at = 0; at < lacking.size() && at < 8; ++at) keys += (at ? ", " : "") + lacking[at];
    if (lacking.size() > 8) keys += " and " + std::to_string(lacking.size() - 8) + " more";
    throw std::invalid_argument("the description names " + std::to_string(lacking.size()) +
                                (lacking.size() == 1 ? " part" : " parts") + " not given: " + keys);
  }
  if (conversion.order.empty()) refuse("holds no prototype");
  const int root = whole(held(said, "root", Value::INT, "root"), "a root");
  if (root < 0 || root >= (int)conversion.order.size()) refuse("names a root it does not hold");

  quiet_messages();
  // document.to_xcaf: the shape tool names no label itself while the document is made.
  const bool naming = XCAFDoc_ShapeTool::AutoNaming();
  XCAFDoc_ShapeTool::SetAutoNaming(false);
  struct Restore { bool naming; ~Restore() { XCAFDoc_ShapeTool::SetAutoNaming(naming); } } restore{naming};
  std::vector<TDF_Label>& labels = made.labels;
  const Value* mechanism = said.get("mechanism");
  if (mechanism && mechanism->kind == Value::NUL) mechanism = nullptr;
  bool again = true;
  if (made.kept) {
    made.kept->datums = std::move(numbered);
    made.xdoc = made.kept->conversion.make(std::move(conversion), labels, again, made.remade);
    // Its mechanism written again where it, or a label it names, is another.
    std::optional<std::string> record;
    if (mechanism) record = std::to_string(root) + " " + material_key(*mechanism);
    if (!again && record == made.kept->mechanism) mechanism = nullptr;
    else forget_mechanism(made.xdoc);
    made.kept->mechanism = std::move(record);
  } else {
    made.remade = conversion.order.size();
    made.xdoc = convert(conversion, &labels);
  }
  const occ::handle<TDocStd_Document>& xdoc = made.xdoc;
  const Conversion& converted = made.made();
  if (mechanism) {
    // document._Converter.occurrence: the root's label, then each component's down the path.
    write_mechanism(xdoc, *mechanism, [&](const std::vector<int>& path) {
      std::vector<TDF_Label> found{labels[root]};
      int node = root;
      for (int at : path) {
        const Conversion::Prototype& holder = converted.order[node];
        if (holder.part || at >= (int)holder.components.size()) refuse("holds a mechanism of an occurrence it does not place");
        found.push_back(labels[node].FindChild(at + 1, false));
        node = holder.components[at].prototype;
      }
      return found;
    });
  }
}

}  // namespace

std::unique_ptr<Document> open_parts(const char* description, size_t size) {
  Made made;
  make(description, size, made);
  std::unique_ptr<Document> doc = read_document(made.xdoc, made.stem, made.reading);
  // Made of the parts' canonical shapes and of canonical placements: settled as it is.
  doc->canonical = doc->settled = made.canonical;
  doc->described = true;
  keep(made.fresh);
  return doc;
}

std::string xbf_of_parts(const char* description, size_t size, size_t* remade) {
  Made made;
  made.keeping = true;
  try {
    make(description, size, made);
    if (!made.canonical)
      throw std::invalid_argument("the description's parts are keyed by the read-once rule: a file of them would hold "
                                  "shapes a reader reads a second time, and is not written");
    // The shapes the document's part labels hold (a copy kept apart is its label's own), saved as cad_xbf saves the
    // document opened of the same description: the same bytes, with no document read of it.
    std::vector<TopoDS_Shape> shapes;
    const Conversion& converted = made.made();
    for (size_t at = 0; at < converted.order.size(); ++at) {
      TopoDS_Shape held;
      if (converted.order[at].part && XCAFDoc_ShapeTool::GetShape(made.labels[at], held) && !held.IsNull())
        shapes.push_back(held);
    }
    std::string data = saved_xbf(made.xdoc, shapes);
    keep(made.fresh);
    if (remade) *remade = made.remade;
    return data;
  } catch (...) {
    // A refused or failed save keeps no document: one half patched is made whole by the next.
    if (made.kept) kept_models.remove_if([&](const auto& model) { return &model.second == made.kept; });
    throw;
  }
}

void let_go_kept(const std::vector<std::string>& keys) {
  const std::set<std::string> named(keys.begin(), keys.end());
  kept_models.remove_if([&](const auto& model) {
    if (!model.second.conversion.made()) return true;
    for (const auto& prototype : model.second.conversion.conversion().order)
      if (prototype.part && !prototype.key.empty() && !named.count(prototype.key)) return true;
    return false;
  });
}

}  // namespace cad
