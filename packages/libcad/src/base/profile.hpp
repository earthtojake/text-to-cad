// profile.hpp: where a call's time goes, by fact component (compiled in with -DCAD_PROFILE, off by default).
//
// CAD_TIMED(ID, statement) runs the statement and charges its wall time to ID; scopes nest, and each is charged only
// its own time (its children's are taken out), so the categories add up to the calls' total. cad_profile() (exported
// only by a profiling build) answers the seconds and counts so far as JSON and starts again. Without CAD_PROFILE the
// macros are the bare statement.
//
// Measurement switches, all off by default (each changes an answer; tools/profile.py measures them): CAD_FACTS_V1 (the
// facts' first rules, core.hpp), CAD_NO_CHECK, CAD_NO_FACE_BOX, CAD_PLAIN_BOX, CAD_OPTIMAL_BOX, CAD_GPROP_EPS=<eps>.
#pragma once

#ifdef CAD_PROFILE
#include <chrono>
#include <cstdint>
#include <optional>
#include <string>

namespace cad::profile {

#define CAD_PROFILE_IDS(X)                                                                                              \
  X(read) X(maps)                                                                                                      \
  X(face_gprop) X(face_gprop_freeform) X(face_adaptor) X(box_scan) X(box_analytic) X(box_analytic_torus) X(box_plain) X(box_support_setup) X(box_support_distance) \
  X(check_analyzer) X(check_probed)                                                                                    \
  X(edge_encode) X(edge_ancestors) X(edge_owners) X(edge_class) X(edge_gprop) X(edge_curve) X(edge_ends) X(vertex)    \
  X(groups_encode) X(groups_ancestors) X(groups_solids) X(groups_edges) X(groups_chains)                              \
  X(measure_solids) X(measure_volume)                                                                                  \
  X(mesh_deflection) X(mesh_brepmesh) X(mesh_extract) X(mesh_assemble)                                                 \
  X(elements_rest) X(groups_rest) X(measure_rest) X(mesh_rest) X(fact_rest) X(open_rest)

enum Id {
#define CAD_ID(name) name,
  CAD_PROFILE_IDS(CAD_ID)
#undef CAD_ID
  COUNT
};

struct Scope {
  Id id;
  std::chrono::steady_clock::time_point start;
  double children = 0;
  Scope* parent;
  explicit Scope(Id i);
  ~Scope();
};

std::string dump_and_reset();

}  // namespace cad::profile

#define CAD_TIMED(ID, ...)                         \
  do {                                            \
    ::cad::profile::Scope cad_scope_(::cad::profile::ID); \
    __VA_ARGS__;                                  \
  } while (0)
#define CAD_SCOPE(ID) ::cad::profile::Scope cad_scope_whole_(::cad::profile::ID)
// CAD_TIMED with the category chosen at run time (`using namespace cad::profile` in the expression).
#define CAD_TIMED_AS(EXPR, ...)                                                   \
  do {                                                                           \
    ::cad::profile::Scope cad_scope_([&] { using namespace ::cad::profile; return EXPR; }()); \
    __VA_ARGS__;                                                                 \
  } while (0)
// Consecutive phases of one function: each CAD_PHASE ends the one before (no other scope may be open across it).
#define CAD_PHASES() std::optional<::cad::profile::Scope> cad_phase_
#define CAD_PHASE(ID) (cad_phase_.reset(), cad_phase_.emplace(::cad::profile::ID))
#else
#define CAD_TIMED(ID, ...) \
  do {                    \
    __VA_ARGS__;          \
  } while (0)
#define CAD_SCOPE(ID) ((void)0)
#define CAD_TIMED_AS(EXPR, ...) \
  do {                         \
    __VA_ARGS__;               \
  } while (0)
#define CAD_PHASES() ((void)0)
#define CAD_PHASE(ID) ((void)0)
#endif
