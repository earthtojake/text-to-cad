// exports.cpp: an OCCT document's STL, 3MF and GLB, each written by the mesh writers (mesh/) from the document's
// parts, meshed at cad's one tolerance.
#include <map>
#include <memory>
#include <mutex>
#include <set>

#include "exports.hpp"

namespace cad {

std::shared_ptr<const std::string> part_mesh(Geometry& geometry) {
  if (!geometry.mesh) {
    std::set<int> unmeshed;
    std::map<int, std::string> verdicts;
    geometry.mesh = std::make_shared<const std::string>(mesh_bytes(geometry.bytes, &unmeshed, &verdicts));
    geometry.unmeshed = std::move(unmeshed);
    geometry.verdicts = std::move(verdicts);
  }
  return geometry.mesh;
}

Scene scene_of(Document& doc) {
  // Each part's buffer is held here while the writer reads its arrays: another document's call may let the
  // geometry's own go meanwhile.
  auto held = std::make_shared<std::map<int, std::shared_ptr<const std::string>>>();
  Scene scene{doc, {}, [&doc, held](int index) {
                Geometry& geometry = *doc.parts[index]->geometry;
                std::lock_guard<std::mutex> busy(geometry.lock);
                return mesh_arrays(*((*held)[index] = part_mesh(geometry)));
              }};
  for (const auto& part : doc.parts) scene.parts.push_back(part.get());
  return scene;
}

std::string stl_bytes(Document& doc) { return stl_file(scene_of(doc)); }
std::string threemf_bytes(Document& doc) { return threemf_file(scene_of(doc)); }
std::string glb_bytes(Document& doc) { return glb_file(scene_of(doc)); }

}  // namespace cad
