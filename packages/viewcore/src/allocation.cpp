// allocation.cpp: a bound on any one allocation in the module, so a damaged file's huge count is refused rather than
// grown into. OCCT reads a count from the file and allocates that many before it finds the file short; its allocator
// throws Standard_OutOfMemory (and C++'s operator new bad_alloc) where malloc says no, which the ABI's boundary
// refuses in one line. The WebAssembly build links malloc, calloc and realloc through these (core.sh: --wrap); a
// native build has the system's allocator and no bound.
#include <cerrno>
#include <cstddef>
#include <cstdint>

#include "core.hpp"

#if defined(VC_ALLOCATION_LIMIT)
extern "C" {
void* __real_malloc(size_t size);
void* __real_calloc(size_t count, size_t size);
void* __real_realloc(void* ptr, size_t size);
}

namespace {
// No answer of the core allocates a gibibyte in one piece; a read narrows it further (viewcore.cpp).
size_t limit = size_t(1) << 30;

bool allowed(size_t size) {
  if (size <= limit) return true;
  errno = ENOMEM;
  return false;
}
}  // namespace

extern "C" {
void* __wrap_malloc(size_t size) { return allowed(size) ? __real_malloc(size) : nullptr; }
void* __wrap_calloc(size_t count, size_t size) {
  if (size && count > SIZE_MAX / size) { errno = ENOMEM; return nullptr; }
  return allowed(count * size) ? __real_calloc(count, size) : nullptr;
}
void* __wrap_realloc(void* ptr, size_t size) { return allowed(size) ? __real_realloc(ptr, size) : nullptr; }
}
#endif

namespace vc {

AllocationLimit::AllocationLimit(size_t bound) {
#if defined(VC_ALLOCATION_LIMIT)
  held = limit;
  limit = bound < limit ? bound : limit;
#else
  (void)bound;
#endif
}

AllocationLimit::~AllocationLimit() {
#if defined(VC_ALLOCATION_LIMIT)
  limit = held;
#endif
}

void limit_allocations(size_t bound) {
#if defined(VC_ALLOCATION_LIMIT)
  limit = bound;
#else
  (void)bound;
#endif
}

}  // namespace vc
