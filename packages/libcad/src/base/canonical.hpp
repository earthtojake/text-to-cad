// canonical.hpp: the canonical form of a part's shape bytes (canonical.cpp), which a geometry key of the canonical
// rule is the digest of. No kernel: the bytes are read as bytes.
#pragma once

#include <cstddef>
#include <string>

namespace cad {

// The canonical bytes of a part's shape bytes (BinTools format 4, as write_shape writes them), made where they lie:
// the same bytes but for the numbers the kernel's reader makes again at every read -- each location's rotation, and
// each direction and axis system of an elementary curve, surface or 2D curve -- which are each re-made from a value
// on a grid. One pass, no allocation. Bytes that are no shape bytes of that format, that end inside a table or that
// hold a kind no table of theirs has are refused (std::invalid_argument, one line), and nothing past them is read.
void make_canonical(std::string& bytes);

// A placement's twelve numbers (the rows of its 3x4 matrix, as the kernel writes a location's datum) with their
// rotation re-made the same way, where it is one: what a location of a table above becomes.
void canonical_placement(double rows[12]);

}  // namespace cad
