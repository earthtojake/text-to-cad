// mesh/read_stl.cpp: an STL's triangles, binary or ASCII (formats/stl.py), as one part, its corners welded where they
// are the same point (reader._welded), its numbers millimetres (an STL says no unit). Binary or ASCII is told as
// three's STLLoader tells it, but for bytes after the facets: binary where the header, the count and that many 50-byte
// facets fit in the file (bytes after them not read); else ASCII where "solid" opens it (within its first bytes); else
// a binary STL that does not hold the facets its header counts, refused. A vertex that is not a finite number is
// refused. A facet's own normal is not read.
#include <cmath>
#include <cstring>
#include <unordered_map>

#include "../base/numbers.hpp"
#include "../base/text.hpp"
#include "file.hpp"
#include "glb.hpp"

namespace cad {
namespace mesh_file {

namespace {

bool binary(const uint8_t* data, size_t size) {
  if (size >= 84) {
    uint32_t count;
    std::memcpy(&count, data + 80, 4);
    if (84 + 50 * (uint64_t)count <= size) return true;
  }
  for (size_t offset = 0; offset < 5; ++offset)
    if (offset + 5 <= size && std::memcmp(data + offset, "solid", 5) == 0) return false;
  return true;
}

bool space(uint8_t c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v'; }

// The ASCII STL's corners: every "vertex" followed by three numbers, as formats/stl.py's pattern finds them
// (vertex\s+(\S+)\s+(\S+)\s+(\S+)).
std::vector<double> ascii_corners(const uint8_t* data, size_t size, const std::string& name) {
  std::vector<double> corners;
  size_t found = 0;
  const char* text = reinterpret_cast<const char*>(data);
  for (size_t at = 0; at + 6 <= size;) {
    const void* hit = std::memchr(text + at, 'v', size - at);
    if (!hit) break;
    size_t p = (const char*)hit - text;
    if (p + 6 > size || std::memcmp(text + p, "vertex", 6) != 0) { at = p + 1; continue; }
    size_t q = p + 6;
    std::string tokens[3];
    bool matched = true;
    for (int k = 0; k < 3 && matched; ++k) {
      size_t gap = q;
      while (q < size && space(data[q])) ++q;
      if (q == gap) { matched = false; break; }
      size_t from = q;
      while (q < size && !space(data[q])) ++q;
      if (q == from) { matched = false; break; }
      tokens[k].assign(text + from, q - from);
    }
    if (!matched) { at = p + 1; continue; }
    ++found;
    for (const std::string& token : tokens) {
      double value;
      if (!python_float(token, value))
        throw Refused(name + ": a vertex is not three numbers (could not convert string to float: b'" +
                      said(token, 64) + "')");
      corners.push_back(value);
    }
    at = q;
  }
  if (found % 3)
    throw Refused(name + ": an ASCII STL's vertices come three to a facet; it has " + std::to_string(found));
  return corners;
}

// A point's key: its three numbers as they compare (0 and -0 alike).
struct Key {
  double x, y, z;
  bool operator==(const Key& o) const { return x == o.x && y == o.y && z == o.z; }
};
struct KeyHash {
  size_t operator()(const Key& k) const {
    auto bits = [](double v) { if (v == 0) v = 0; uint64_t b; std::memcpy(&b, &v, 8); return b; };
    uint64_t h = bits(k.x) * 0x9E3779B97F4A7C15ull;
    h ^= bits(k.y) + 0x9E3779B97F4A7C15ull + (h << 6) + (h >> 2);
    h ^= bits(k.z) + 0x9E3779B97F4A7C15ull + (h << 6) + (h >> 2);
    return (size_t)h;
  }
};

// The corners, each a finite number; else refused, naming the first that is not as Python's repr names it.
void finite(const std::vector<double>& corners, const std::string& name) {
  for (double value : corners)
    if (!std::isfinite(value))
      throw Refused(name + ": a vertex is not a finite number (" +
                    (std::isnan(value) ? "nan" : value > 0 ? "inf" : "-inf") + ")");
}

}  // namespace

File read_stl(const uint8_t* data, size_t size, const std::string& name) {
  std::vector<double> corners;
  if (binary(data, size)) {
    if (size < 84) throw Refused(said(name, 256) + " is too short to be an STL");
    uint32_t declared;
    std::memcpy(&declared, data + 80, 4);
    const uint64_t count = declared;
    if (84 + 50 * count > size)
      throw Refused(said(name, 256) + " is not a whole STL: its header counts " + std::to_string(count) +
                    " facets of 50 bytes, and " + std::to_string(size - 84) + " bytes follow it");
    corners.resize(count * 9);
    for (uint64_t t = 0; t < count; ++t) {
      float corner[9];
      std::memcpy(corner, data + 84 + 50 * t + 12, 36);
      for (int k = 0; k < 9; ++k) corners[9 * t + k] = corner[k];
    }
  } else {
    corners = ascii_corners(data, size, said(name, 256));
  }
  finite(corners, said(name, 256));
  // reader._welded: each point once, in the order the corners first hold it, and the triangles as its indices.
  const std::string stem = stem_of(name);
  File file;
  file.kind = "stl";
  file.name = stem;
  Part part;
  part.name = stem;
  std::unordered_map<Key, int64_t, KeyHash> index;
  index.reserve(corners.size() / 6);
  const size_t points = corners.size() / 3;
  part.triangles.resize(points);
  for (size_t at = 0; at < points; ++at) {
    Key key{corners[3 * at], corners[3 * at + 1], corners[3 * at + 2]};
    auto found = index.find(key);
    if (found == index.end()) {
      const int64_t made = (int64_t)(part.points.size() / 3);
      if (key.x == key.x && key.y == key.y && key.z == key.z) index.emplace(key, made);
      part.points.insert(part.points.end(), {key.x, key.y, key.z});
      part.triangles[at] = made;
    } else {
      part.triangles[at] = found->second;
    }
  }
  file.parts.push_back(std::move(part));
  Instance placed;
  placed.prototype = 0;
  placed.path = stem + "/" + stem;
  for (int k = 0; k < 16; ++k) placed.matrix[k] = k % 5 == 0 ? 1.0 : 0.0;
  file.instances.push_back(placed);
  file.tree = glb::object();
  glb::put(file.tree, "name", glb::string(stem));
  glb::put(file.tree, "prototype", glb::integer(0));
  glb::put(file.tree, "instance", glb::integer(0));
  return file;
}

}  // namespace mesh_file
}  // namespace cad
