// exports.cpp: an OCCT document's STL, 3MF and GLB, each written by the mesh writers (mesh/) from the document's
// parts, meshed at the engine's one tolerance.
#include <map>
#include <set>

#include "exports.hpp"

namespace vc {

const std::string& part_mesh(Part& part) {
  if (!part.meshed) {
    std::set<int> unmeshed;
    std::map<int, std::string> verdicts;
    part.mesh = mesh_bytes(part.bytes, &unmeshed, &verdicts);
    part.unmeshed = unmeshed;
    part.verdicts = verdicts;
    part.meshed = true;
  }
  return part.mesh;
}

Scene scene_of(Document& doc) {
  Scene scene{doc, {}, [&doc](int index) { return mesh_arrays(part_mesh(*doc.parts[index])); }};
  for (const auto& part : doc.parts) scene.parts.push_back(part.get());
  return scene;
}

std::string stl_bytes(Document& doc) { return stl_file(scene_of(doc)); }
std::string threemf_bytes(Document& doc) { return threemf_file(scene_of(doc)); }
std::string glb_bytes(Document& doc) { return glb_file(scene_of(doc)); }

}  // namespace vc
