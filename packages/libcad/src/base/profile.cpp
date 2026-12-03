// profile.cpp: the profile's clock and table (see profile.hpp); empty unless built with -DCAD_PROFILE.
#ifdef CAD_PROFILE
#include "profile.hpp"

#include <cstdlib>
#include <cstring>

#include "facts.hpp"
#include "json.hpp"

namespace cad::profile {

namespace {
const char* NAMES[] = {
#define LIBCAD_NAME(name) #name,
    CAD_PROFILE_IDS(LIBCAD_NAME)
#undef LIBCAD_NAME
};
double seconds[COUNT];
long counts[COUNT];
Scope* current = nullptr;
}  // namespace

Scope::Scope(Id i) : id(i), start(std::chrono::steady_clock::now()), parent(current) { current = this; }

Scope::~Scope() {
  double elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
  seconds[id] += elapsed - children;
  counts[id] += 1;
  if (parent) parent->children += elapsed;
  current = parent;
}

std::string dump_and_reset() {
  Json j;
  j.open().key("switches").open_list();
#ifdef CAD_FACTS_V1
  j.str("CAD_FACTS_V1");
#endif
#ifdef CAD_SHARED_PART
  j.str("CAD_SHARED_PART");
#endif
#ifdef CAD_NO_CHECK
  j.str("CAD_NO_CHECK");
#endif
#ifdef CAD_NO_FACE_BOX
  j.str("CAD_NO_FACE_BOX");
#endif
#ifdef CAD_PLAIN_BOX
  j.str("CAD_PLAIN_BOX");
#endif
#ifdef CAD_OPTIMAL_BOX
  j.str("CAD_OPTIMAL_BOX");
#endif
#ifdef CAD_UNION_BOX
  j.str("CAD_UNION_BOX");
#endif
#ifdef CAD_GPROP_EPS
  j.str("CAD_GPROP_EPS");
#endif
  j.close_list();
  for (int i = 0; i < COUNT; ++i) {
    if (!counts[i]) continue;
    j.key(NAMES[i]).open_list().num(seconds[i]).integer(counts[i]).close_list();
    seconds[i] = 0;
    counts[i] = 0;
  }
  j.close();
  return j.out;
}

}  // namespace cad::profile

extern "C" uint8_t* cad_profile(uint32_t* out_len) {
  std::string text = cad::profile::dump_and_reset();
  uint8_t* out = static_cast<uint8_t*>(std::malloc(text.size()));
  if (!out) return nullptr;
  std::memcpy(out, text.data(), text.size());
  *out_len = (uint32_t)text.size();
  return out;
}
#endif
