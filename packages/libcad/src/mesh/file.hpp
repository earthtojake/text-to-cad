// mesh/file.hpp: a mesh file (an STL, a 3MF, a GLB) read as a document of its own kind, and written as another of
// the three -- what cad's Python read and its writers wrote (bench/meshes.py, the reference), with no kernel and
// nothing of OCCT.
//
// The document is a structure's: each part (a prototype) its triangles, with the names, colours, materials and
// placements its format carries, every number in millimetres. An STL is one part, its corners welded where they are
// the same point; a 3MF its objects placed by its build, its triangles' colours and display properties, its numbers
// in its declared unit made millimetres; a GLB its scene's mesh nodes placed as the viewer places them (glTF's Y-up
// metres as Z-up millimetres), a mesh a part and its primitives' materials its looks. A GLB's textures, animations,
// cameras and lights are not read: what is written of it is its triangles, their placements and their scalar looks.
#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include "scene.hpp"

namespace cad {
namespace mesh_file {

// A part as read: its looks, its points (V x 3, millimetres, as the file's numbers read), its normals (V x 3, or
// none where the format carries none), its triangles (M x 3 indices into the points) and each triangle's face
// ordinal (from 1; none: one face).
struct Part : Looks {
  std::vector<double> points;
  std::vector<double> normals;
  std::vector<int64_t> triangles;
  std::vector<int64_t> faces;
};

// A mesh file as a document: its name (the file's stem), its kind ("stl", "threemf", "glb"), its parts, and its
// placements and tree (Assembly: each instance's path "<stem>/<part>").
struct File : Assembly {
  std::string kind;
  std::vector<Part> parts;
};

// A file whose bytes do not read as its format, refused in one line naming the file.
struct Refused : std::runtime_error {
  using std::runtime_error::runtime_error;
};

// The readers: `name` is the file's name, which refusals say and whose stem names the document.
File read_stl(const uint8_t* data, size_t size, const std::string& name);
File read_3mf(const uint8_t* data, size_t size, const std::string& name);
File read_glb(const uint8_t* data, size_t size, const std::string& name);

// The file `data` (`from`: "stl", "3mf" or "glb") written as `to` (another of the three), as `cad export` writes it:
// export/stl.py's, export/threemf.py's or export/glb.py's bytes for the document bench/meshes.py reads. A file
// written as its own kind, one that does not read, or one that holds no triangle is refused (Refused).
std::string convert(const uint8_t* data, size_t size, const std::string& from, const std::string& to,
                    const std::string& name);

// Path(name).stem, as Python takes it: the name without its last suffix.
std::string stem_of(const std::string& name);

// Python's float() and int() of a number's text (whitespace around it allowed; no hexadecimal): false where Python
// raises ValueError.
bool python_float(const std::string& text, double& value);
bool python_int(const std::string& text, int64_t& value);

// formats/gltf.material_of: a glTF material (its JSON) as the structure's material, the record cad writes
// (material_json's shape), glTF's defaults where it says nothing; and document.material_color of such a record.
Value material_of(const Value& entry);
Rgba material_color(const Value& material);

}  // namespace mesh_file
}  // namespace cad
