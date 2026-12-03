// exports.hpp: an OCCT document handed to the mesh writers (mesh/scene.hpp): each part's tessellation at cad's
// one tolerance, meshed once per part and read as arrays (export/mesh.py's meshes).
#pragma once

#include "core.hpp"
#include "../mesh/scene.hpp"

namespace cad {

// A part's mesh at the engine's tolerance, made once and kept on the part (what cad_mesh answers too).
const std::string& part_mesh(Part& part);

// The document as the writers read it: its parts' looks, and each part's mesh made when a writer asks for it.
Scene scene_of(Document& doc);

}  // namespace cad
