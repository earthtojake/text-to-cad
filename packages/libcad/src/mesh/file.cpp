// mesh/file.cpp: what the three readers share (a material from glTF's, the file's stem, numbers as Python reads
// them), and a mesh file written as another: its parts as the writers' arrays (bench/meshes.mesh_of), given the
// viewer's normals where its format carries none and the file is a GLB (bench/meshes.shaded), placed in its tree's
// order (export.View.of) and written by the mesh writers.
#include <algorithm>
#include <cmath>
#include <map>
#include <numeric>

#include "../base/numbers.hpp"
#include "../base/text.hpp"
#include "file.hpp"
#include "glb.hpp"

namespace cad {
namespace mesh_file {

std::string stem_of(const std::string& name) {
  const size_t dot = name.rfind('.');
  return dot != std::string::npos && dot > 0 && dot + 1 < name.size() ? name.substr(0, dot) : name;
}

bool python_float(const std::string& text, double& value) {
  size_t first = 0, last = text.size();
  while (first < last && ascii_space(text[first])) ++first;
  while (last > first && ascii_space(text[last - 1])) --last;
  const std::string bare = text.substr(first, last - first);
  if (bare.empty() || bare.find_first_of("xX(") != std::string::npos) return false;  // strtod's, not Python's
  char* end = nullptr;
  value = strtod_c(bare.c_str(), &end);
  return end == bare.c_str() + bare.size();
}

bool python_int(const std::string& text, int64_t& value) {
  size_t first = 0, last = text.size();
  while (first < last && ascii_space(text[first])) ++first;
  while (last > first && ascii_space(text[last - 1])) --last;
  size_t at = first;
  bool negative = false;
  if (at < last && (text[at] == '+' || text[at] == '-')) negative = text[at++] == '-';
  if (at == last) return false;
  uint64_t found = 0;
  for (; at < last; ++at) {
    if (!ascii_digit(text[at])) return false;
    found = found * 10 + (uint64_t)(text[at] - '0');
    if (found > (uint64_t)INT64_MAX) return false;
  }
  value = negative ? -(int64_t)found : (int64_t)found;
  return true;
}

// colors.srgb_to_linear and linear_to_srgb.
double srgb_to_linear(double c) { return c <= 0.04045 ? c / 12.92 : std::pow((c + 0.055) / 1.055, 2.4); }
double linear_to_srgb(double c) { return c <= 0.0031308 ? c * 12.92 : 1.055 * std::pow(c, 1 / 2.4) - 0.055; }

namespace {

double number_of(const Value* v, double otherwise) {
  if (!v || v->kind == Value::NUL) return otherwise;
  if (!v->is_number()) throw std::invalid_argument("a material's number is no number");
  return v->number();
}

Value reals_of(const std::vector<double>& values) { return glb::reals(values.data(), values.size()); }

// formats/gltf.preview_alpha
double preview_alpha(double alpha, double transmission) {
  return alpha >= 1.0 && transmission > 0 ? round_places(std::max(0.15, 1.0 - 0.7 * transmission), 4) : alpha;
}

}  // namespace

Value material_of(const Value& entry) {
  const Value* pbr = entry.get("pbrMetallicRoughness");
  if (pbr && pbr->kind != Value::OBJECT) pbr = nullptr;
  std::vector<double> color = {1.0, 1.0, 1.0, 1.0};
  if (const Value* given = pbr ? pbr->get("baseColorFactor") : nullptr) {
    if (given->kind != Value::LIST || given->items.size() < 4) throw std::invalid_argument("a base colour is four numbers");
    color.clear();
    for (const Value& c : given->items) color.push_back(number_of(&c, 0.0));
  }
  const Value* mode = entry.get("alphaMode");
  if (!(mode && mode->kind == Value::STRING && mode->text == "BLEND")) color[3] = 1.0;
  for (double& c : color) c = round_places(c, 6);
  const Value* named = entry.get("name");
  std::string name = named && named->kind == Value::STRING ? named->text : "";
  if (name.empty()) name = "glTF material";
  const double metallic = number_of(pbr ? pbr->get("metallicFactor") : nullptr, 1.0);
  const double roughness = number_of(pbr ? pbr->get("roughnessFactor") : nullptr, 1.0);
  std::vector<double> emissive = {0.0, 0.0, 0.0};
  if (const Value* given = entry.get("emissiveFactor")) {
    if (given->kind != Value::LIST) throw std::invalid_argument("an emissive factor is three numbers");
    emissive.clear();
    for (const Value& c : given->items) emissive.push_back(number_of(&c, 0.0));
  }
  // formats/gltf.look_extensions
  const Value* extensions = entry.get("extensions");
  auto extension = [&](const char* key) -> const Value* {
    const Value* found = extensions && extensions->kind == Value::OBJECT ? extensions->get(key) : nullptr;
    return found && found->kind == Value::OBJECT ? found : nullptr;
  };
  auto present = [&](const char* key) {
    return extensions && extensions->kind == Value::OBJECT && extensions->get(key) != nullptr;
  };
  std::optional<double> ior, transmission, distance, clearcoat, coat_roughness, anisotropy, rotation, strength;
  std::optional<std::vector<double>> attenuation;
  if (present("KHR_materials_ior")) ior = number_of(extension("KHR_materials_ior") ? extension("KHR_materials_ior")->get("ior") : nullptr, 1.5);
  if (present("KHR_materials_transmission")) {
    const Value* t = extension("KHR_materials_transmission");
    transmission = number_of(t ? t->get("transmissionFactor") : nullptr, 0.0);
    const Value* volume = extension("KHR_materials_volume");
    if (volume) {
      const Value* d = volume->get("attenuationDistance");
      if (d && d->kind != Value::NUL) distance = number_of(d, 0.0);
      const Value* c = volume->get("attenuationColor");
      if (glb::truthy(c)) {
        if (c->kind != Value::LIST) throw std::invalid_argument("an attenuation colour is three numbers");
        attenuation.emplace();
        for (const Value& x : c->items) attenuation->push_back(number_of(&x, 0.0));
      }
    }
  }
  if (present("KHR_materials_clearcoat")) {
    const Value* c = extension("KHR_materials_clearcoat");
    clearcoat = number_of(c ? c->get("clearcoatFactor") : nullptr, 0.0);
    coat_roughness = number_of(c ? c->get("clearcoatRoughnessFactor") : nullptr, 0.0);
  }
  if (present("KHR_materials_anisotropy")) {
    const Value* a = extension("KHR_materials_anisotropy");
    anisotropy = number_of(a ? a->get("anisotropyStrength") : nullptr, 0.0);
    rotation = number_of(a ? a->get("anisotropyRotation") : nullptr, 0.0);
  }
  if (present("KHR_materials_emissive_strength")) {
    const Value* e = extension("KHR_materials_emissive_strength");
    strength = number_of(e ? e->get("emissiveStrength") : nullptr, 1.0);
  }
  // The record material_json writes of FinishedMaterial(RangeMaterial(name), pbr=PbrProperties(values)): its values in
  // PbrValues' order, those it has none of left out.
  Value values = glb::object();
  std::vector<double> srgb;
  for (int k = 0; k < 3; ++k) srgb.push_back(linear_to_srgb(color[k]));
  glb::put(values, "color", reals_of(srgb));
  glb::put(values, "metalness", glb::real(metallic));
  glb::put(values, "roughness", glb::real(roughness));
  glb::put(values, "ior", glb::real(ior ? *ior : 1.5));
  glb::put(values, "emissive", reals_of(emissive));
  if (strength) glb::put(values, "emissiveIntensity", glb::real(*strength));
  if (transmission) glb::put(values, "transmission", glb::real(*transmission));
  glb::put(values, "opacity", glb::real(preview_alpha(color[3], transmission ? *transmission : 0.0)));
  if (clearcoat) glb::put(values, "clearcoat", glb::real(*clearcoat));
  if (coat_roughness) glb::put(values, "clearcoatRoughness", glb::real(*coat_roughness));
  if (anisotropy) glb::put(values, "anisotropy", glb::real(*anisotropy));
  if (rotation) glb::put(values, "anisotropyRotation", glb::real(*rotation));
  if (attenuation) glb::put(values, "attenuationColor", reals_of(*attenuation));
  if (distance) glb::put(values, "attenuationDistance", glb::real(*distance));
  Value material = glb::object();
  glb::put(material, "name", glb::string(name));
  glb::put(material, "density", Value());
  glb::put(material, "family", Value());
  glb::put(material, "transparent", glb::boolean(false));
  Value look = glb::object();
  glb::put(look, "id", glb::string(name));
  glb::put(look, "name", glb::string(name));
  glb::put(look, "source", glb::string("glTF"));
  glb::put(look, "url", glb::string(""));
  glb::put(look, "license", glb::string(""));
  glb::put(look, "values", values);
  glb::put(look, "textures", glb::object());
  Value record = glb::object();
  glb::put(record, "type", glb::string("RangeMaterial"));
  glb::put(record, "material", material);
  glb::put(record, "pbr", look);
  return record;
}

Rgba material_color(const Value& material) {
  const Value* pbr = material.get("pbr");
  const Value* values = pbr ? pbr->get("values") : nullptr;
  const Value* color = values ? values->get("color") : nullptr;
  Rgba found = {0.8, 0.8, 0.8, 1.0};
  if (color && color->kind == Value::LIST && color->items.size() >= 3)
    for (int k = 0; k < 3; ++k) found[k] = color->items[k].number();
  for (int k = 0; k < 3; ++k) found[k] = round_places(srgb_to_linear(found[k]), 6);
  const Value* opacity = values ? values->get("opacity") : nullptr;
  found[3] = opacity && opacity->is_number() ? opacity->number() : 1.0;
  return found;
}

namespace {

// A part's arrays as the writers read them (bench/meshes.mesh_of): positions in float32, its triangles ordered
// by face (a stable sort), each face a range of them; normals made unit (a normal of no length (0, 0, 1)).
struct Arrays {
  std::vector<float> positions, normals;
  std::vector<uint32_t> indices, faces;
  MeshArrays view() const {
    MeshArrays m;
    m.positions = positions.data();
    m.normals = normals.empty() ? nullptr : normals.data();
    m.indices = indices.data();
    m.faces = faces.data();
    m.nodes = (uint32_t)(positions.size() / 3);
    m.nindices = (uint32_t)indices.size();
    m.nfaces = (uint32_t)(faces.size() / 3);
    return m;
  }
};

Arrays arrays_of(const Part& part) {
  Arrays a;
  const size_t count = part.triangles.size() / 3;
  size32(part.points.size() / 3, "a part's vertex count");
  a.positions.resize(part.points.size());
  for (size_t k = 0; k < part.points.size(); ++k) a.positions[k] = (float)part.points[k];
  std::vector<int64_t> ordinals = part.faces.empty() ? std::vector<int64_t>(count, 1) : part.faces;
  std::vector<size_t> order(count);
  std::iota(order.begin(), order.end(), 0);
  if (!part.faces.empty())
    std::stable_sort(order.begin(), order.end(), [&](size_t x, size_t y) { return ordinals[x] < ordinals[y]; });
  a.indices.resize(count * 3);
  size32(count * 3, "a part's index count");
  for (size_t t = 0; t < count; ++t)
    for (int k = 0; k < 3; ++k) a.indices[3 * t + k] = (uint32_t)part.triangles[3 * order[t] + k];
  for (size_t t = 0; t < count; ++t) {
    const int64_t ordinal = ordinals[order[t]];
    if (t == 0 || ordinal != ordinals[order[t - 1]]) a.faces.insert(a.faces.end(), {(uint32_t)ordinal, (uint32_t)(3 * t), 0});
    a.faces.back() += 3;
  }
  if (a.faces.empty()) a.faces = {1, 0, 0};
  if (!part.normals.empty()) {
    a.normals.resize(part.normals.size());
    for (size_t v = 0; v + 2 < part.normals.size(); v += 3) {
      const double x = part.normals[v], y = part.normals[v + 1], z = part.normals[v + 2];
      const double length = std::sqrt((x * x + y * y) + z * z);
      if (length > 1e-12) {
        a.normals[v] = (float)(x / length);
        a.normals[v + 1] = (float)(y / length);
        a.normals[v + 2] = (float)(z / length);
      } else {
        a.normals[v] = 0.0f;
        a.normals[v + 1] = 0.0f;
        a.normals[v + 2] = 1.0f;
      }
    }
  }
  return a;
}

using Vec = std::array<double, 3>;

// formats/buffer._unit_normals: (c - b) x (a - b), made unit (zero for a triangle of no area).
Vec unit_normal(const Vec& a, const Vec& b, const Vec& c) {
  const Vec x = {c[0] - b[0], c[1] - b[1], c[2] - b[2]}, y = {a[0] - b[0], a[1] - b[1], a[2] - b[2]};
  Vec n = {x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0]};
  const double length = std::sqrt((n[0] * n[0] + n[1] * n[1]) + n[2] * n[2]);
  if (length > 0) return {n[0] / length, n[1] / length, n[2] / length};
  return {0.0, 0.0, 0.0};
}

constexpr size_t CREASED_MAX = 10000;          // buffer.CREASED_MAX: triangles, above which normals are flat
constexpr uint64_t CREASE_PAIRS_MAX = 4000000;  // buffer.CREASE_PAIRS_MAX: corner pairs a crease compares

// bench/meshes.shaded for a mesh that brings no normals: the viewer's (formats/buffer.creased_normals at 30 degrees up
// to CREASED_MAX triangles, flat above), its corners drawn apart, three to a triangle; a face keeps its range.
void shade(Arrays& a) {
  const size_t count = a.indices.size() / 3;
  std::vector<Vec> corners(count * 3);
  for (size_t k = 0; k < corners.size(); ++k) {
    const float* p = &a.positions[3 * (size_t)a.indices[k]];
    corners[k] = {p[0], p[1], p[2]};
  }
  std::vector<Vec> faces(count);
  for (size_t t = 0; t < count; ++t) faces[t] = unit_normal(corners[3 * t], corners[3 * t + 1], corners[3 * t + 2]);
  std::vector<Vec> normals(corners.size());
  bool flat = count > CREASED_MAX;
  if (!flat) {
    // Corners at one point: their coordinates over 1e-2, truncated (three's ~~), alike.
    std::map<std::array<int64_t, 3>, std::vector<size_t>> groups;
    for (size_t k = 0; k < corners.size(); ++k) {
      std::array<int64_t, 3> cell;
      for (int c = 0; c < 3; ++c) cell[c] = (int64_t)std::trunc(corners[k][c] / 1e-2);
      groups[cell].push_back(k);
    }
    uint64_t pairs = 0;
    for (const auto& [cell, members] : groups) pairs += (uint64_t)members.size() * members.size();
    flat = pairs > CREASE_PAIRS_MAX;
    if (!flat) {
      const double crease = std::cos(30.0 * (3.141592653589793 / 180.0));
      for (const auto& [cell, members] : groups) {
        for (size_t own : members) {
          const Vec& mine = faces[own / 3];
          Vec summed = {0.0, 0.0, 0.0};
          for (size_t other : members) {
            const Vec& theirs = faces[other / 3];
            // numpy's einsum("ij,ij->i") of three: its two lanes, (x0 + x2) + x1.
            const double dot = (mine[0] * theirs[0] + mine[2] * theirs[2]) + mine[1] * theirs[1];
            if (dot > crease)
              for (int c = 0; c < 3; ++c) summed[c] = summed[c] + theirs[c];
          }
          const double length = std::sqrt((summed[0] * summed[0] + summed[1] * summed[1]) + summed[2] * summed[2]);
          normals[own] = length > 0 ? Vec{summed[0] / length, summed[1] / length, summed[2] / length} : Vec{0, 0, 0};
        }
      }
    }
  }
  if (flat)
    for (size_t k = 0; k < corners.size(); ++k) normals[k] = faces[k / 3];
  a.positions.resize(corners.size() * 3);
  a.normals.resize(corners.size() * 3);
  for (size_t k = 0; k < corners.size(); ++k) {
    Vec n = normals[k];
    if (!(std::sqrt((n[0] * n[0] + n[1] * n[1]) + n[2] * n[2]) > 1e-12)) n = {0.0, 0.0, 1.0};
    for (int c = 0; c < 3; ++c) {
      a.positions[3 * k + c] = (float)corners[k][c];
      a.normals[3 * k + c] = (float)n[c];
    }
  }
  std::iota(a.indices.begin(), a.indices.end(), 0u);
}

// The tree's leaves' instances in its order (export.View.of): the order the writers place them in.
void leaves(const Value& node, std::vector<int>& found) {
  const Value* children = node.get("children");
  if (!children) {
    found.push_back((int)node.get("instance")->number());
    return;
  }
  for (const Value& child : children->items) leaves(child, found);
}

void renumber(Value& node, const std::vector<int>& at) {
  Value* children = glb::at(node, "children");
  if (!children) {
    glb::put(node, "instance", glb::integer(at[(size_t)glb::at(node, "instance")->number()]));
    return;
  }
  for (Value& child : children->items) renumber(child, at);
}

const char* label(const std::string& kind) { return kind == "stl" ? "STL" : kind == "3mf" ? "3MF" : "GLB"; }

}  // namespace

std::string convert(const uint8_t* data, size_t size, const std::string& from, const std::string& to,
                    const std::string& name) {
  for (const std::string& kind : {from, to})
    if (kind != "stl" && kind != "3mf" && kind != "glb")
      throw std::invalid_argument("no mesh format " + said(kind) + ": stl, 3mf or glb");
  if (from == to)
    throw Refused(std::string(to == "stl" ? "an " : "a ") + label(to) + " is not written from another " + label(to) +
                  ": the file already is one");
  File file = from == "stl" ? read_stl(data, size, name) : from == "3mf" ? read_3mf(data, size, name)
                                                                         : read_glb(data, size, name);
  bool any = false;
  for (const Part& part : file.parts) any = any || part.triangles.size() >= 3;
  if (!any) throw Refused(said(name, 256) + " holds no triangles");
  // Placed in the tree's order, each leaf's instance renumbered to its place.
  std::vector<int> order;
  leaves(file.tree, order);
  std::vector<int> at(file.instances.size(), 0);
  std::vector<Instance> placed;
  for (size_t k = 0; k < order.size(); ++k) {
    at[order[k]] = (int)k;
    placed.push_back(file.instances[order[k]]);
  }
  renumber(file.tree, at);
  file.instances = std::move(placed);
  std::vector<Arrays> arrays;
  arrays.reserve(file.parts.size());
  for (const Part& part : file.parts) {
    arrays.push_back(arrays_of(part));
    if (to == "glb" && part.normals.empty()) shade(arrays.back());
  }
  Scene scene{file, {}, [&arrays](int index) { return arrays[index].view(); }};
  for (const Part& part : file.parts) scene.parts.push_back(&part);
  return to == "stl" ? stl_file(scene) : to == "3mf" ? threemf_file(scene) : glb_file(scene);
}

}  // namespace mesh_file
}  // namespace cad
