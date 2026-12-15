// exports.hpp: an OCCT document handed to the mesh writers (mesh/scene.hpp): each part's tessellation at cad's
// one tolerance, meshed once per part and read as arrays (export/mesh.py's meshes).
#pragma once

#include "core.hpp"
#include "../mesh/scene.hpp"

namespace cad {

// A geometry's mesh at the engine's tolerance, made once and kept on it (what cad_mesh answers too), its lock held by
// the caller. The buffer is the answer's to hold: it outlives the geometry's letting go of it.
std::shared_ptr<const std::string> part_mesh(Geometry& geometry);

// The document as the writers read it: its parts' looks, and each part's mesh made when a writer asks for it.
Scene scene_of(Document& doc);

}  // namespace cad
