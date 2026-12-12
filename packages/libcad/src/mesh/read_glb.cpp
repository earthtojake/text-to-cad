// mesh/read_glb.cpp: a GLB (bench/meshes.py's read_gltf and its looks): its scene's mesh nodes, each mesh's
// triangles and the materials its primitives wear, in the viewer's frame.
//
// - Frame: a node's placement is the product of the nodes' down the scene, glTF's Y-up metres turned Z up and times
//   1000, so millimetres; a file whose nodes declare extras.cadUpAxis "z" is read Z up. The uniform scale every
//   placement of a mesh shares is moved into its points, so its placements are rigid.
// - Meshes: a mesh's triangle primitives (TRIANGLES, strips and fans unrolled; points and lines are left out), their
//   positions, normals where every primitive has them, and indices; primitives on the same attributes share their
//   vertices. A primitive is a face of its mesh (from 1, in the file's order).
// - Looks: one material every primitive wears is the part's; of several, the one most of its triangles wear is the
//   part's (of two alike, the first) and each other primitive a painted face.
//
// Accessors are read as the spec has them -- any component type, normalized, strided, sparse. Compressed geometry
// and buffers outside the file are refused by name. Textures, animations, cameras and lights are not read.
#include <algorithm>
#include <cmath>
#include <cstring>
#include <functional>
#include <map>
#include <set>

#include "../base/numbers.hpp"
#include "../base/text.hpp"
#include "file.hpp"
#include "glb.hpp"

namespace cad {
namespace mesh_file {

namespace {

constexpr uint32_t MAGIC = 0x46546C67, JSON_CHUNK = 0x4E4F534A, BIN_CHUNK = 0x004E4942;
constexpr int MAX_OCCURRENCES = 250000;  // document.MAX_OCCURRENCES
constexpr int MAX_ASSEMBLY_DEPTH = 64;   // document.MAX_ASSEMBLY_DEPTH

using glb::Mat4;

// What does not read as glTF (Python's KeyError, IndexError, TypeError, ValueError): said as the file's glTF.
struct Unread : std::runtime_error {
  using std::runtime_error::runtime_error;
};

const Value& need(const Value& object, const std::string& key) {
  const Value* found = object.kind == Value::OBJECT ? object.get(key) : nullptr;
  if (!found) throw Unread("KeyError: '" + said(key) + "'");
  return *found;
}

const Value* maybe(const Value* object, const std::string& key) {
  return object && object->kind == Value::OBJECT ? object->get(key) : nullptr;
}

const Value& item(const Value& list, int64_t index) {
  if (list.kind != Value::LIST) throw Unread("TypeError: not a list");
  if (index < 0) index += (int64_t)list.items.size();
  if (index < 0 || index >= (int64_t)list.items.size()) throw Unread("IndexError: list index out of range");
  return list.items[(size_t)index];
}

int64_t whole(const Value& v) {
  if (v.kind == Value::BOOL) return v.flag ? 1 : 0;
  if (!v.is_number()) throw Unread("TypeError: not a number");
  const double x = v.number();
  if (!std::isfinite(x)) throw Unread("ValueError: not a whole number");
  return (int64_t)std::trunc(x);
}

int64_t whole_or(const Value* v, int64_t otherwise) { return v ? whole(*v) : otherwise; }

double real_of(const Value& v) {
  if (v.kind == Value::BOOL) return v.flag ? 1.0 : 0.0;
  if (!v.is_number()) throw Unread("TypeError: not a number");
  return v.number();
}

// A Value's list, or none (glTF's `x or []`).
const std::vector<Value>& listed(const Value* v) {
  static const std::vector<Value> none;
  if (!glb::truthy(v)) return none;
  if (v->kind != Value::LIST) throw Unread("TypeError: not a list");
  return v->items;
}

// str(x or ""): a name as the file gives it.
std::string text_of(const Value* v) {
  if (!glb::truthy(v)) return "";
  if (v->kind == Value::STRING) return v->text;
  if (v->kind == Value::INT) return v->text;
  if (v->kind == Value::BOOL) return "True";
  if (v->kind == Value::REAL) return printed(v->real, 'g', 17);
  return "?";  // a list or an object for a name: no name this reads
}

// base64.b64decode, as Python decodes it unvalidated: characters outside the alphabet passed over.
std::string base64(const std::string& text) {
  std::string out;
  uint32_t bits = 0;
  int held = 0;
  for (char c : text) {
    int v;
    if (c >= 'A' && c <= 'Z') v = c - 'A';
    else if (c >= 'a' && c <= 'z') v = c - 'a' + 26;
    else if (c >= '0' && c <= '9') v = c - '0' + 52;
    else if (c == '+') v = 62;
    else if (c == '/') v = 63;
    else if (c == '=') break;
    else continue;
    bits = (bits << 6) | (uint32_t)v;
    held += 6;
    if (held >= 8) {
      held -= 8;
      out += (char)((bits >> held) & 0xFF);
    }
  }
  return out;
}

// An accessor's values (count x width): floats as doubles, normalized integers as their fractions, integers whole.
struct Values {
  std::vector<double> data;
  size_t count = 0, width = 0;
  double at(size_t row, size_t column) const { return data[row * width + column]; }
};

struct Component {
  size_t size;
  bool real, sign;
  double max;
};

Component component_of(int64_t type) {
  switch (type) {
    case 5120: return {1, false, true, 127.0};
    case 5121: return {1, false, false, 255.0};
    case 5122: return {2, false, true, 32767.0};
    case 5123: return {2, false, false, 65535.0};
    case 5125: return {4, false, false, 4294967295.0};
    case 5126: return {4, true, true, 0.0};
  }
  throw Unread("KeyError: " + std::to_string(type));
}

double element(const uint8_t* p, const Component& c) {
  switch (c.size) {
    case 1: return c.sign ? (double)(int8_t)p[0] : (double)p[0];
    case 2: {
      uint16_t v = (uint16_t)(p[0] | (p[1] << 8));
      return c.sign ? (double)(int16_t)v : (double)v;
    }
    default: {
      uint32_t v = p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24);
      if (c.real) {
        float f;
        std::memcpy(&f, &v, 4);
        return f;
      }
      return (double)v;
    }
  }
}

size_t width_of(const Value& type) {
  static const std::map<std::string, size_t> WIDTHS = {{"SCALAR", 1}, {"VEC2", 2}, {"VEC3", 3}, {"VEC4", 4},
                                                       {"MAT2", 4},   {"MAT3", 9}, {"MAT4", 16}};
  auto found = type.kind == Value::STRING ? WIDTHS.find(type.text) : WIDTHS.end();
  if (found == WIDTHS.end()) throw Unread("KeyError: '" + said(type.kind == Value::STRING ? type.text : "?") + "'");
  return found->second;
}

class Reader {
 public:
  Reader(const Value& gltf, std::vector<std::string> buffers) : gltf_(gltf), buffers_(std::move(buffers)) {}

  // gltf._view: `count` elements of `width` from a buffer view, every byte of them inside it and it inside its buffer.
  std::vector<double> view(int64_t index, int64_t offset, const Component& c, int64_t count, size_t width) {
    const Value& v = item(need(gltf_, "bufferViews"), index);
    const std::string& data = buffers_.at((size_t)check_index(whole_or(maybe(&v, "buffer"), 0), buffers_.size()));
    const int64_t begin = whole_or(maybe(&v, "byteOffset"), 0);
    const int64_t length = whole_or(maybe(&v, "byteLength"), (int64_t)data.size() - begin);
    const int64_t start = begin + offset;
    const int64_t size = (int64_t)(c.size * width);
    const Value* given = maybe(&v, "byteStride");
    const int64_t stride = glb::truthy(given) ? whole(*given) : size;
    if (std::min({begin, length, offset, count}) < 0 || stride < size || begin + length > (int64_t)data.size() ||
        (count && start + (count - 1) * stride + size > begin + length))
      throw Refused("buffer view " + std::to_string(index) + " does not hold the " + std::to_string(count) +
                    " elements an accessor reads");
    std::vector<double> found((size_t)count * width);
    const uint8_t* base = reinterpret_cast<const uint8_t*>(data.data());
    for (int64_t row = 0; row < count; ++row)
      for (size_t k = 0; k < width; ++k) found[(size_t)row * width + k] = element(base + start + row * stride + k * c.size, c);
    return found;
  }

  // gltf._accessor
  Values accessor(int64_t index) {
    const Value& a = item(need(gltf_, "accessors"), index);
    const Component c = component_of(whole(need(a, "componentType")));
    Values found;
    found.width = width_of(need(a, "type"));
    const int64_t count = whole(need(a, "count"));
    if (const Value* view_index = maybe(&a, "bufferView")) {
      found.data = view(whole(*view_index), whole_or(maybe(&a, "byteOffset"), 0), c, count, found.width);
    } else {
      uint64_t room = 0;
      for (const std::string& data : buffers_) room += data.size();
      if (count < 0 || (uint64_t)count > room)
        throw Refused("accessor " + std::to_string(index) + " names " + std::to_string(count) +
                      " elements its file has no room for");
      found.data.assign((size_t)count * found.width, 0.0);
    }
    found.count = (size_t)count;
    const Value* sparse = maybe(&a, "sparse");
    if (glb::truthy(sparse)) {
      const Value& indices = need(*sparse, "indices");
      const Value& values = need(*sparse, "values");
      const int64_t replaced = whole(need(*sparse, "count"));
      if (replaced < 0 || replaced > count)
        throw Refused("accessor " + std::to_string(index) + " replaces " + text_of(&need(*sparse, "count")) + " of its " +
                      std::to_string(count) + " elements");
      const std::vector<double> at = view(whole(need(indices, "bufferView")), whole_or(maybe(&indices, "byteOffset"), 0),
                                          component_of(whole(need(indices, "componentType"))), replaced, 1);
      const std::vector<double> given = view(whole(need(values, "bufferView")),
                                             whole_or(maybe(&values, "byteOffset"), 0), c, replaced, found.width);
      for (size_t k = 0; k < at.size(); ++k) {
        int64_t row = (int64_t)at[k];
        if (row < 0) row += count;
        if (row < 0 || row >= count) throw Unread("IndexError: a sparse index past its accessor");
        for (size_t w = 0; w < found.width; ++w) found.data[(size_t)row * found.width + w] = given[k * found.width + w];
      }
    }
    if (!c.real && glb::truthy(maybe(&a, "normalized")))
      for (double& x : found.data) x = std::max(x / c.max, -1.0);
    return found;
  }

 private:
  const Value& gltf_;
  std::vector<std::string> buffers_;

  static int64_t check_index(int64_t index, size_t size) {
    if (index < 0) index += (int64_t)size;
    if (index < 0 || index >= (int64_t)size) throw Unread("IndexError: list index out of range");
    return index;
  }
};

// gltf._local: a node's own transform, 4x4 acting on columns.
Mat4 local_of(const Value& node) {
  if (const Value* given = maybe(&node, "matrix")) {
    if (given->kind != Value::LIST || given->items.size() != 16) throw Unread("ValueError: a matrix is sixteen numbers");
    double m[16];
    for (int k = 0; k < 16; ++k) m[k] = real_of(given->items[k]);
    return glb::from_column(m);
  }
  auto three = [](const Value* v, std::array<double, 4> otherwise, size_t n) {
    if (!v) return otherwise;
    if (v->kind != Value::LIST || v->items.size() != n) throw Unread("ValueError: a transform's numbers");
    std::array<double, 4> found{};
    for (size_t k = 0; k < n; ++k) found[k] = real_of(v->items[k]);
    return found;
  };
  const auto q = three(maybe(&node, "rotation"), {0, 0, 0, 1}, 4);
  const double x = q[0], y = q[1], z = q[2], w = q[3];
  const double rotation[9] = {1 - 2 * (y * y + z * z), 2 * (x * y - z * w),     2 * (x * z + y * w),
                              2 * (x * y + z * w),     1 - 2 * (x * x + z * z), 2 * (y * z - x * w),
                              2 * (x * z - y * w),     2 * (y * z + x * w),     1 - 2 * (x * x + y * y)};
  const auto s = three(maybe(&node, "scale"), {1, 1, 1, 0}, 3);
  const auto t = three(maybe(&node, "translation"), {0, 0, 0, 0}, 3);
  Mat4 m = glb::eye();
  for (int r = 0; r < 3; ++r) {
    for (int c = 0; c < 3; ++c) m[r * 4 + c] = rotation[r * 3 + c] * s[c];
    m[r * 4 + 3] = t[r];
  }
  return m;
}

// gltf._triangles: a primitive's indices as triangles, a list (4), a strip (5) or a fan (6).
std::vector<int64_t> triangles_of(int64_t mode, const std::vector<int64_t>& corners) {
  std::vector<int64_t> rows;
  const size_t n = corners.size();
  if (mode == 4) {
    rows.assign(corners.begin(), corners.begin() + n / 3 * 3);
    return rows;
  }
  if (n < 3) return rows;
  for (size_t k = 0; k + 2 < n; ++k) {
    if (mode == 5) {
      if (k % 2) rows.insert(rows.end(), {corners[k + 1], corners[k], corners[k + 2]});
      else rows.insert(rows.end(), {corners[k], corners[k + 1], corners[k + 2]});
    } else {
      rows.insert(rows.end(), {corners[0], corners[k + 1], corners[k + 2]});
    }
  }
  return rows;
}

// The determinant of a 4x4's upper 3x3, by cofactors along its first row.
double det3(const Mat4& m) {
  const double a = m[0], b = m[1], c = m[2], d = m[4], e = m[5], f = m[6], g = m[8], h = m[9], i = m[10];
  return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g);
}

bool isclose(double a, double b) {
  if (a == b) return true;
  if (std::isinf(a) || std::isinf(b)) return false;
  const double diff = std::fabs(b - a);
  return diff <= std::fabs(1e-9 * b) || diff <= std::fabs(1e-9 * a);
}

struct Mesh {
  std::string name;
  std::vector<double> points, normals;
  bool has_normals = false;
  std::vector<int64_t> triangles, faces;
  std::vector<std::optional<Value>> looks;
};

}  // namespace

File read_glb(const uint8_t* data, size_t size, const std::string& given_name) {
  const std::string name = said(given_name, 256);
  auto u32 = [&](size_t at) { uint32_t v; std::memcpy(&v, data + at, 4); return v; };
  if (size < 20 || u32(0) != MAGIC) throw Refused(name + " is not a GLB (binary glTF): it does not begin with glTF");
  Value gltf;
  bool read = false;
  std::string binary;
  for (size_t at = 12; at + 8 <= size;) {
    const uint32_t length = u32(at), kind = u32(at + 4);
    const size_t from = at + 8, to = std::min<uint64_t>(size, (uint64_t)from + length);
    if (kind == JSON_CHUNK && !read) {
      try {
        gltf = Value::parse(std::string(reinterpret_cast<const char*>(data + from), to - from));
      } catch (const std::exception& error) {
        throw Refused(name + ": its JSON does not read (" + error.what() + ")");
      }
      read = true;
    } else if (kind == BIN_CHUNK && binary.empty()) {
      binary.assign(reinterpret_cast<const char*>(data + from), to - from);
    }
    at += 8 + (uint64_t)length + ((4 - length % 4) % 4);
  }
  if (!read || gltf.kind != Value::OBJECT) throw Refused(name + ": a GLB's first chunk is its JSON");
  std::vector<std::string> compressed;
  for (const Value& used : listed(gltf.get("extensionsUsed")))
    if (used.kind == Value::STRING && (used.text == "KHR_draco_mesh_compression" || used.text == "EXT_meshopt_compression"))
      compressed.push_back(used.text);
  if (!compressed.empty()) {
    std::string listed_names;
    for (const std::string& c : compressed) listed_names += (listed_names.empty() ? "" : ", ") + c;
    throw Refused(name + " is compressed (" + listed_names + "): its numbers are not read");
  }

  const std::string stem = stem_of(given_name);
  File file;
  file.kind = "glb";
  file.name = stem;
  std::vector<Mesh> meshes_read;
  struct Placed {
    int part;
    Mat4 matrix;
    std::string name;
  };
  std::vector<Placed> placed;
  try {
    std::vector<std::string> buffers;
    int index = 0;
    for (const Value& buffer : listed(gltf.get("buffers"))) {
      const Value* uri = maybe(&buffer, "uri");
      if (!uri || uri->kind == Value::NUL) {
        buffers.push_back(binary);
      } else {
        const std::string text = uri->kind == Value::STRING ? uri->text : text_of(uri);
        const size_t mark = text.find(";base64,");
        if (text.compare(0, 5, "data:") == 0 && mark != std::string::npos)
          buffers.push_back(base64(text.substr(mark + 8)));
        else
          throw Refused(name + ": buffer " + std::to_string(index) + " is a file beside it (" + said(text, 256) +
                        "); a GLB is read whole from itself");
      }
      ++index;
    }
    Reader reader(gltf, std::move(buffers));
    const std::vector<Value>& nodes = listed(gltf.get("nodes"));
    std::vector<Value> materials;
    for (const Value& entry : listed(gltf.get("materials")))
      materials.push_back(material_of(entry.kind == Value::OBJECT ? entry : glb::object()));
    bool z_up = false;
    for (const Value& node : nodes) {
      const Value* axis = maybe(maybe(&node, "extras"), "cadUpAxis");
      std::string said_axis = text_of(axis);
      for (char& c : said_axis) c = ascii_lower(c);
      z_up = z_up || said_axis == "z";
    }
    // glTF's Y up as Z up, (x, y, z) -> (x, -z, y), and its metres as millimetres.
    const Mat4 frame = z_up ? Mat4{1000, 0, 0, 0, 0, 1000, 0, 0, 0, 0, 1000, 0, 0, 0, 0, 1}
                            : Mat4{1000, 0, 0, 0, 0, 0, -1000, 0, 0, 1000, 0, 0, 0, 0, 0, 1};
    std::vector<int64_t> roots;
    const std::vector<Value>& scenes = listed(gltf.get("scenes"));
    if (!scenes.empty()) {
      const Value& scene = item(*gltf.get("scenes"), whole_or(gltf.get("scene"), 0));
      for (const Value& root : listed(maybe(&scene, "nodes"))) roots.push_back(whole(root));
    } else {
      std::set<int64_t> children;
      for (const Value& node : nodes)
        for (const Value& child : listed(maybe(&node, "children"))) children.insert(whole(child));
      for (int64_t k = 0; k < (int64_t)nodes.size(); ++k)
        if (!children.count(k)) roots.push_back(k);
    }
    std::map<int64_t, int> part_of;
    auto part = [&](int64_t mesh_index) -> int {
      auto found = part_of.find(mesh_index);
      if (found != part_of.end()) return found->second;
      const Value& mesh = item(*gltf.get("meshes"), mesh_index);
      Mesh made;
      std::map<std::pair<int64_t, int64_t>, std::pair<int64_t, int64_t>> shared;
      bool every_normal = true, any = false;
      int64_t base = 0;
      for (const Value& primitive : listed(maybe(&mesh, "primitives"))) {
        const int64_t mode = whole_or(maybe(&primitive, "mode"), 4);
        const Value* attributes = maybe(&primitive, "attributes");
        if (!(mode == 4 || mode == 5 || mode == 6) || !maybe(attributes, "POSITION")) continue;
        const Value* normal = maybe(attributes, "NORMAL");
        const std::pair<int64_t, int64_t> key = {whole(*maybe(attributes, "POSITION")),
                                                 normal && normal->kind != Value::NUL ? whole(*normal) : -1};
        if (!shared.count(key)) {
          const Values points = reader.accessor(key.first);
          shared[key] = {base, (int64_t)points.count};
          for (size_t row = 0; row < points.count; ++row)
            for (size_t k = 0; k < 3; ++k) made.points.push_back(k < points.width ? points.at(row, k) : 0.0);
          any = true;
          if (key.second < 0) {
            every_normal = false;
          } else {
            const Values normals = reader.accessor(key.second);
            for (size_t row = 0; row < normals.count; ++row)
              for (size_t k = 0; k < 3; ++k) made.normals.push_back(k < normals.width ? normals.at(row, k) : 0.0);
          }
          base += (int64_t)points.count;
        }
        const auto [first, count] = shared[key];
        std::vector<int64_t> corners;
        if (const Value* indices = maybe(&primitive, "indices")) {
          const Values given = reader.accessor(whole(*indices));
          for (double v : given.data) corners.push_back((int64_t)v);
        } else {
          for (int64_t k = 0; k < count; ++k) corners.push_back(k);
        }
        std::vector<int64_t> rows = triangles_of(mode, corners);
        for (int64_t v : rows)
          if (v < 0 || v >= count)
            throw Refused(name + ": mesh " + std::to_string(mesh_index) + " has a triangle naming a vertex it lacks");
        if (const Value* material = maybe(&primitive, "material"))
          made.looks.emplace_back(materials.at((size_t)whole(*material)));
        else
          made.looks.emplace_back(std::nullopt);
        for (int64_t v : rows) made.triangles.push_back(v + first);
        made.faces.insert(made.faces.end(), rows.size() / 3, (int64_t)made.looks.size());
      }
      made.has_normals = any && every_normal;
      if (!made.has_normals) made.normals.clear();
      made.name = text_of(maybe(&mesh, "name"));
      if (made.name.empty()) made.name = "mesh" + std::to_string(mesh_index + 1);
      meshes_read.push_back(std::move(made));
      part_of[mesh_index] = (int)meshes_read.size() - 1;
      return part_of[mesh_index];
    };
    int visited = 0;
    std::function<void(int64_t, const Mat4&, std::vector<int64_t>&)> visit = [&](int64_t index, const Mat4& parent,
                                                                                std::vector<int64_t>& trail) {
      if (std::find(trail.begin(), trail.end(), index) != trail.end())
        throw Refused(name + ": node " + std::to_string(index) + " holds itself");
      if ((int)trail.size() >= MAX_ASSEMBLY_DEPTH)
        throw Refused(name + ": its node tree is deeper than " + std::to_string(MAX_ASSEMBLY_DEPTH) + " levels");
      if (++visited > MAX_OCCURRENCES)
        throw Refused(name + ": its node tree names more than " + std::to_string(MAX_OCCURRENCES) + " occurrences");
      const Value& node = item(*gltf.get("nodes"), index);
      const Mat4 world = glb::matmul(parent, local_of(node));
      if (const Value* mesh = maybe(&node, "mesh")) {
        const int64_t mesh_index = whole(*mesh);
        std::string label = text_of(maybe(&node, "name"));
        if (label.empty()) label = text_of(maybe(&item(*gltf.get("meshes"), mesh_index), "name"));
        if (label.empty()) label = "node" + std::to_string(index);
        placed.push_back({part(mesh_index), world, label});
      }
      trail.push_back(index);
      for (const Value& child : listed(maybe(&node, "children"))) visit(whole(child), world, trail);
      trail.pop_back();
    };
    for (int64_t root : roots) {
      std::vector<int64_t> trail;
      visit(root, frame, trail);
    }
  } catch (const Refused&) {
    throw;
  } catch (const std::bad_alloc&) {
    throw;
  } catch (const std::exception& error) {
    throw Refused(name + ": its glTF does not read (" + error.what() + ")");
  }
  // Each part's scale, when every placement of it shares one: moved into its points.
  std::map<int, double> scales;
  std::vector<int> scaled;  // the parts in the order their first placement names them
  for (const Placed& p : placed) {
    double scale = std::cbrt(std::fabs(det3(p.matrix)));
    if (scale == 0) scale = 1.0;
    auto found = scales.find(p.part);
    if (found == scales.end()) {
      scales[p.part] = scale;
      scaled.push_back(p.part);
    } else if (!isclose(found->second, scale)) {
      found->second = NAN;
    } else {
      found->second = scale;
    }
  }
  for (Placed& p : placed) {
    const double scale = scales[p.part];
    if (!std::isnan(scale))
      for (int r = 0; r < 3; ++r)
        for (int c = 0; c < 3; ++c) p.matrix[r * 4 + c] /= scale;
  }
  for (int index : scaled) {
    const double scale = scales[index];
    if (!std::isnan(scale))
      for (double& x : meshes_read[index].points) x = x * scale;
  }
  // The parts and their looks (bench/meshes._glb).
  for (Mesh& mesh : meshes_read) {
    Part part;
    part.name = mesh.name;
    part.points = std::move(mesh.points);
    part.normals = std::move(mesh.normals);
    part.triangles = std::move(mesh.triangles);
    const auto& looks = mesh.looks;
    const bool one = looks.size() <= 1 || std::all_of(looks.begin(), looks.end(), [&](const std::optional<Value>& l) {
                       return l.has_value() == looks[0].has_value() && (!l || *l == *looks[0]);
                     });
    if (one) {
      if (!looks.empty() && looks[0]) {
        part.material = *looks[0];
        part.color = material_color(*looks[0]);
      }
    } else {
      std::vector<int64_t> worn(looks.size() + 1, 0);
      for (int64_t f : mesh.faces) ++worn[(size_t)f];
      size_t most = 1;
      for (size_t k = 2; k < worn.size(); ++k)
        if (worn[k] > worn[most]) most = k;
      const std::optional<Value> own = looks[most - 1];
      auto same = [&](const std::optional<Value>& l) { return l.has_value() == own.has_value() && (!l || *l == *own); };
      for (size_t at = 1; at <= looks.size(); ++at) {
        const auto& look = looks[at - 1];
        if (same(look)) continue;
        part.face_colors[(int)at] = look ? material_color(*look) : DEFAULT_COLOR;
        if (look) part.face_materials[(int)at] = *look;
      }
      if (own) {
        part.material = *own;
        part.color = material_color(*own);
      }
      part.faces = std::move(mesh.faces);
    }
    file.parts.push_back(std::move(part));
  }
  Value leaves = glb::list();
  for (size_t at = 0; at < placed.size(); ++at) {
    const Placed& p = placed[at];
    Instance instance;
    instance.prototype = p.part;
    instance.path = stem + "/" + p.name;
    for (int r = 0; r < 4; ++r)
      for (int c = 0; c < 4; ++c) instance.matrix[c * 4 + r] = p.matrix[r * 4 + c];
    file.instances.push_back(instance);
    Value leaf = glb::object();
    glb::put(leaf, "name", glb::string(p.name));
    glb::put(leaf, "prototype", glb::integer(p.part));
    glb::put(leaf, "instance", glb::integer((long long)at));
    leaves.items.push_back(leaf);
  }
  if (leaves.items.size() == 1) {
    file.tree = leaves.items[0];
  } else {
    file.tree = glb::object();
    glb::put(file.tree, "name", glb::string(stem));
    glb::put(file.tree, "children", leaves);
  }
  return file;
}

}  // namespace mesh_file
}  // namespace cad
