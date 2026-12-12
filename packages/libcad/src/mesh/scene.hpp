// mesh/scene.hpp: what the mesh writers (STL, 3MF, GLB) write from, with no kernel in it: each part's looks and its
// mesh as arrays, each placement, the tree, and what a document records of its motion. A document read into OCCT
// (exports.cpp) and a mesh file read by the core's own readers (mesh/file.hpp) are each handed to the writers as one.
// Nothing under src/mesh/ includes an OCCT header, directly or through another file (a policy test holds it).
#pragma once

#include <array>
#include <cstdint>
#include <cstring>
#include <functional>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "../base/value.hpp"

namespace cad {

using Rgba = std::array<double, 4>;

// mesh.DEFAULT_COLOR: a part with no colour of its own.
constexpr std::array<double, 4> DEFAULT_COLOR = {0.8, 0.8, 0.8, 1.0};

// A size written in 32 bits (an answer's length in the ABI, a GLB's and its chunks', a zip's sizes and offsets, an
// XBM2 array's, an STL's triangle count, what zlib is handed at once): refused in one line past 4 GiB, never wrapped.
inline uint32_t size32(uint64_t size, const char* what) {
  if (size > 0xFFFFFFFFull)
    throw std::length_error(std::string(what) + " would be " + std::to_string(size >> 20) +
                            " MB: past the 4 GiB a 32-bit length holds, so it is refused rather than cut short");
  return (uint32_t)size;
}

// A part's mesh as its arrays (mesh_format.Mesh): positions and normals (nodes x 3, float32), the triangles' indices,
// and each face's range of them (faces x 3: ordinal, first index, index count). It points into memory its holder
// keeps: an XBM2 buffer (mesh_arrays), or a mesh file's part.
struct MeshArrays {
  const float* positions = nullptr;  // nodes x 3
  const float* normals = nullptr;    // nodes x 3
  const uint32_t* indices = nullptr;
  const uint32_t* faces = nullptr;   // faces x 3: ordinal, first index, index count
  uint32_t nodes = 0, nindices = 0, nfaces = 0;
  uint32_t triangles() const { return nindices / 3; }
};

// An XBM2 buffer read as its arrays (mesh_format.Mesh.from_bytes), pointing into the buffer.
inline MeshArrays mesh_arrays(const std::string& data) {
  MeshArrays m;
  if (data.size() < 80 || data.compare(0, 4, "XBM2") != 0) throw std::runtime_error("not a mesh buffer");
  uint32_t header[20];
  std::memcpy(header, data.data(), 80);
  m.nodes = header[2];
  m.nindices = header[3];
  m.nfaces = header[4];
  const char* base = data.data();
  m.positions = reinterpret_cast<const float*>(base + header[8]);
  m.normals = reinterpret_cast<const float*>(base + header[9]);
  m.indices = reinterpret_cast<const uint32_t*>(base + header[10]);
  m.faces = reinterpret_cast<const uint32_t*>(base + header[11]);
  return m;
}

// A part's looks (a structure's prototype): its name, its colour, its material (the record cad writes, as
// material_json writes it), and its faces' colours and materials where theirs differ.
struct Looks {
  std::string name;
  std::optional<Rgba> color;
  std::optional<Value> material;
  std::map<int, Rgba> face_colors;
  std::map<int, Value> face_materials;
};

// A placement (a structure's instance): its prototype, its path of names from the root, its 4x4 column-major matrix,
// its own colour where it has one.
struct Instance {
  int prototype = 0;
  std::string path;
  double matrix[16];
  std::optional<Rgba> color;
};

// An occurrence: component indices from the root (document.Loaded.instance_paths, worlds' keys).
using Occurrence = std::vector<int>;

// The document as a whole: its name (the tree root's), its tree (a structure's: each leaf's "instance" an index into
// `instances`), its placements, and what the GLB plays: the mechanism (mechanism.block's JSON, where it has one), the
// animations record as the file holds it, and each occurrence's placement in its assembly's frame (4x4 column-major).
struct Assembly {
  std::string name;
  Value tree;
  std::vector<Instance> instances;
  std::optional<std::string> kinematics;
  std::string animations_record;
  std::map<Occurrence, std::array<double, 16>> locals;
};

// What a mesh writer writes: the assembly, each prototype's looks by its index, and its mesh, which the writer asks
// for once per prototype it places (made by whoever holds it: meshed from its B-rep, or read from the file).
struct Scene {
  const Assembly& assembly;
  std::vector<const Looks*> parts;
  std::function<MeshArrays(int)> mesh;
};

// mesh.look_of: a look, the base colour and the part's or face's material (none for a colour alone).
struct Look {
  std::array<double, 4> rgba;
  std::optional<Value> material;
  bool operator==(const Look& o) const {
    return rgba == o.rgba && material.has_value() == o.material.has_value() && (!material || *material == *o.material);
  }
};

// mesh.groups: a part's triangles by look -- its painted faces' colours and materials, its own (or `color`, a
// placement's own colour) for the rest -- in the order their looks first appear; each the indices it draws.
std::vector<std::pair<Look, std::vector<uint32_t>>> look_groups(const MeshArrays& mesh, const Looks& part,
                                                               const std::optional<Rgba>& color,
                                                               bool painted = true);

// The writers (mesh/writers.cpp, mesh/glb.cpp): each the whole scene as cad's export/*.py writes it.
std::string stl_file(const Scene& scene);
std::string threemf_file(const Scene& scene);
std::string glb_file(const Scene& scene);
// Named texts in a zip, as the 3MF writer packs its parts (mesh/writers.cpp's zipped): each deflated by the core's
// zlib, so the same texts make the same bytes on every machine.
std::string zip_file(const std::vector<std::pair<std::string, std::string>>& entries);

}  // namespace cad
